"""Local revision history, impact reports and staged incremental updates."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import audit_vault
import compile_assets
from common import ensure_utf8_stdio, load_yaml_file, sha256_file, sha256_text
from delta_actions import apply_actions, read_cards
from intake_profiler import profile_inbox
from lifecycle import LABELS, publication_state, today
from normalize_sources import normalize_workspace
from pii_scanner import scan_workspace
from validate_assets import validate_workspace

# Only these inputs are restored. Local DLP rules, the approval and alias map stay current.
DATA = ("assets/ir", "staging/normalized", "staging/sanitized", "staging/source_manifest.json",
        "staging/discard_ledger.jsonl", "staging/human_resolutions.json")
POLICY = ("asset_lock.yaml", "company_profile.yaml", "staging/human_approval.json")
ALIASES = ".secrets/entity_vault_map.json"
REPORTS = ("intake_summary.md", "normalize_report.json", "pii_summary.md", "pii_report.json",
           "reconcile_candidates.json", "batch_plan.json", "batch_plan.md", "pipeline_state.sqlite")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True).encode())


def copy_parts(src, dst, parts):
    for name in parts:
        path, target = src / name, dst / name
        if path.is_dir():
            shutil.copytree(path, target)
        elif path.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def files(root, parts):
    for rel in parts:
        path = root / rel
        paths = path.rglob("*") if path.is_dir() else [path]
        for p in paths:
            if p.is_file():
                yield p.relative_to(root).as_posix(), p


def fingerprints(root, parts):
    return {key: sha256_file(p) for key, p in files(root, parts)}


def fingerprint(obj):
    return sha256_text(json.dumps(obj, sort_keys=True, ensure_ascii=False))


def versions(ws):
    return sorted((ws / ".vault/versions").glob("*.json"))


def snapshot(ws, root, report):
    """Deduplicate immutable file bytes across revisions. The index is committed last."""
    objects = ws / ".vault/objects"
    objects.mkdir(parents=True, exist_ok=True)
    index = {}
    for name, path in files(root, DATA):
        h = sha256_file(path)
        blob = objects / h
        if not blob.exists():
            tmp = objects / (h + ".tmp")
            shutil.copyfile(path, tmp)
            tmp.replace(blob)
        if sha256_file(blob) != h:
            raise ValueError(f"Damaged revision data: {name}")
        index[name] = h
    return {"files": index, "policy": fingerprints(root, POLICY), "report": report,
            "created_at": datetime.now(timezone.utc).isoformat()}


def save_version(ws, entry):
    dest = ws / ".vault/versions" / (entry["report"]["version"] + ".json")
    if dest.exists():
        raise ValueError("Revision already exists")
    tmp = dest.with_suffix(".tmp")
    write(tmp, entry)
    tmp.replace(dest)


def load_version(ws, revision):
    if not re.fullmatch(r"\d{6,}", revision):
        raise ValueError("Use a version from history, e.g. 000001")
    return read(ws / ".vault/versions" / (revision + ".json"))


def restore(ws, target, revision):
    saved = load_version(ws, revision)
    for name, digest in saved["files"].items():
        dest = (target / name).resolve()
        if (dest != target.resolve() / name or not dest.is_relative_to(target.resolve())
                or not re.fullmatch("[a-f0-9]{64}", digest)
                or not any(name == n or name.startswith(n + "/") for n in DATA)):
            raise ValueError("Invalid snapshot entry")
        blob = ws / ".vault/objects" / digest
        if sha256_file(blob) != digest:
            raise ValueError(f"Damaged snapshot: {name}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(blob, dest)


def summarize(before, after, version, actions, restored=None):
    old = read_cards(before / "assets/ir") if before else {}
    new = read_cards(after / "assets/ir")
    lock = load_yaml_file(after / "asset_lock.yaml")
    changes = []
    for aid in sorted(old.keys() | new.keys()):
        a, b = old.get(aid, ({}, "")), new.get(aid, ({}, ""))
        if a == b:
            continue
        fields = sorted(k for k in a[0].keys() | b[0].keys() if a[0].get(k) != b[0].get(k))
        if a[1].strip() != b[1].strip():
            fields.append("body")
        changes.append({
            "id": aid, "kind": "added" if aid not in old else "removed" if aid not in new else "updated",
            "before": publication_state(a[0], lock) if a[0] else None,
            "after": publication_state(b[0], lock) if b[0] else None,
            "before_summary": a[0].get("summary"), "after_summary": b[0].get("summary"),
            "fields": fields, "owner": str((b[0] or a[0]).get("owner", "")),
        })
    changed = {row["id"] for row in changes}
    impacted = {}
    for aid, (meta, _) in new.items():
        if meta["status"] == "active" and aid not in changed:
            refs = sorted(changed.intersection(meta.get("related_assets") or []))
            if refs:
                impacted[aid] = refs

    def sources(root):
        return {s["source_id"]: s for s in read(root / "staging/source_manifest.json")["sources"]} if root else {}

    previous, current = sources(before), sources(after)
    modified = {sid: rec["revises_source"] for sid, rec in current.items()
                if sid not in previous and rec.get("revises_source")}
    return {
        "version": version, "date": today().isoformat(), "restore_from": restored,
        "added_sources": sorted(current.keys() - previous.keys()), "revised_sources": modified,
        "removed_sources": sorted(previous.keys() - current.keys()),
        "withdrawn_sources": sorted(sid for sid, rec in current.items()
                                    if rec.get("withdrawn_at") and not previous.get(sid, {}).get("withdrawn_at")),
        "changes": changes, "impacted": impacted, "actions": actions,
        "counts": {k: sum(c["kind"] == k for c in changes) for k in ("added", "updated", "removed")},
    }


def write_report(root, report):
    target = root / "validation/change_report.json"
    write(target, report)
    count = report["counts"]
    lines = [f"# 知识库变更 · {report['version']}", "",
             f"{report['date']} · 新增 {count['added']} 条 · 更新 {count['updated']} 条 · 移出 {count['removed']} 条",
             f"新增来源 {len(report['added_sources'])} 份，其中同路径修订 {len(report['revised_sources'])} 份。"
             f"撤回 {len(report['withdrawn_sources'])} 份，移出 {len(report['removed_sources'])} 份。"]
    if report.get("restore_from"):
        lines.append(f"恢复自版本 {report['restore_from']}，沿用当前发布策略。")
    lines += ["", "## 审核记录", ""]
    for action in report["actions"]:
        lines.append(f"- {action['op']} {action['id']} {action.get('target', '')} · {action['reason']}")
    if report.get("intake"):
        stats = report["intake"]
        lines += ["", f"已入库跳过 {stats['already_ingested_skipped']} 份，批内去重 "
                  f"{stats['exact_duplicates_skipped']} 份，不支持 {stats['unsupported_skipped']} 份。"]
    lines += ["", "## 资产变化", ""]
    for change in report["changes"]:
        fields = " · " + ", ".join(change["fields"]) if change["kind"] == "updated" else ""
        lines.append(f"- {change['id']} · {LABELS.get(change['before'], '—')} → "
                     f"{LABELS.get(change['after'], '—')} · {change['owner'] or '未指定负责人'}{fields}")
        if change["before_summary"] != change["after_summary"]:
            lines.append(f"  - {change['before_summary'] or '—'} → {change['after_summary'] or '—'}")
        else:
            lines.append(f"  - {change['after_summary']}")
    lines += ["", "## 建议复核的关联资产", ""]
    if not report["impacted"]:
        lines.append("没有其他直接引用这些资产的生效卡片。")
    for aid, refs in report["impacted"].items():
        status = "暂停发布，需核对旧数值" if aid in report["dependency_holds"] else "建议复核"
        lines.append(f"- {aid} 引用了 {', '.join(refs)} · {status}")
    lines += ["", "## 时效提醒", "", f"暂停发布 {report['held_count']} 条，"
              f"待复核 {report['review_due_count']} 条，未来 30 天到期 {report['expiring_count']} 条。"]
    target.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def check(root):
    gate = validate_workspace(root, "final")
    if gate["status"] != "passed":
        raise ValueError(f"Validation failed: {gate['blocking_issues'][:5]}")


def current_stamp(ws):
    return fingerprint(fingerprints(ws, DATA + POLICY + (ALIASES, "output")))


def begin(ws, inbox=None, revision=None, dlp_mode=None):
    pending = ws / ".vault/pending"
    if pending.exists():
        raise ValueError("Open draft exists. Resume or cancel it first.")
    if inbox and revision:
        raise ValueError("Choose either input or restore")
    if inbox and (not inbox.is_dir() or ws.resolve().is_relative_to(inbox.resolve())
                  or inbox.resolve().is_relative_to((ws / ".vault").resolve())):
        raise ValueError("Input must be an existing folder that does not contain the workspace")
    head = versions(ws)
    previous = read(head[-1]) if head else None
    if not previous or previous["files"] != fingerprints(ws, DATA) or previous["policy"] != fingerprints(ws, POLICY):
        # Record a valid initial vault or independent Excel/UI edits before opening a draft.
        gate = validate_workspace(ws, "final", write_report=False)
        if gate["status"] != "passed":
            raise ValueError(f"Baseline invalid: {gate['blocking_issues'][:5]}")
        with tempfile.TemporaryDirectory(dir=ws / ".vault") as tmp:
            if previous:
                restore(ws, Path(tmp), head[-1].stem)
            report = summarize(Path(tmp) if previous else None, ws, f"{len(head)+1:06d}", [])
            save_version(ws, snapshot(ws, ws, report))
        head = versions(ws)
    stamp = current_stamp(ws)
    with tempfile.TemporaryDirectory(dir=ws / ".vault") as tmp:
        root = Path(tmp) / "draft"
        copy_parts(ws, root, POLICY + (ALIASES,))
        restore(ws, root, revision or head[-1].stem)
        stats = {}
        if inbox:
            batch = profile_inbox(inbox, root, incremental=True)
            stats = dict(batch["stats"])
            if stats["new_batch_sources"]:
                norm = normalize_workspace(root, incremental=True)
                policy = load_yaml_file(ws / "asset_lock.yaml").get("dlp_hard_rules") or {}
                if dlp_mode and dlp_mode != "redact" and policy.get("block_unmasked_pii"):
                    raise ValueError("This vault requires redaction. Review the live policy before starting.")
                pii = scan_workspace(root, incremental=True, dlp_mode=dlp_mode,
                                     pseudonymize=policy.get("mask_customer_names"))
                stats.update(failed=norm["failed_count"], ocr=norm["ocr_needed_count"], dlp=pii["dlp_mode"])
            else:
                shutil.copyfile(ws / "staging/source_manifest.json", root / "staging/source_manifest.json")
        (root / "staging/delta_ir").mkdir(exist_ok=True)
        write(root / "plan.json", {"actions": []})
        write(root / "base.json", {"stamp": stamp, "version": head[-1].stem, "restore": revision, "stats": stats})
        root.rename(pending)
    return {"draft": str(pending), "base": head[-1].stem, "restore": revision, "intake": stats}


def install(ws, build, entry, pending):
    """Switch managed paths after compilation. On an ordinary I/O failure unwind in reverse."""
    archive = ws / ".vault/retired" / entry["report"]["version"]
    archive.mkdir(parents=True, exist_ok=False)
    prior = read(versions(ws)[-1])["files"]
    names = prior.keys() | entry["files"].keys()
    parts = sorted(name for name in names if prior.get(name) != entry["files"].get(name))
    parts += ["validation", "output"] + ["staging/" + n for n in REPORTS]
    if (build / ALIASES).is_file():
        parts.append(ALIASES)
    moved = []
    try:
        for rel in parts:
            dst, src, old = ws / rel, build / rel, archive / rel
            if dst.exists():
                old.parent.mkdir(parents=True, exist_ok=True)
                dst.rename(old)
                moved.append((old, dst))
            if src.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.rename(dst)
                moved.append((dst, src))
        # Keep the review plan and any extra files. Identical private working copies
        # already in the new vault can leave with the transient build directory.
        for name, path in files(pending, DATA + (ALIASES,)):
            live = ws / name
            if live.is_file() and sha256_file(live) == sha256_file(path):
                scratch = build.parent / "duplicates" / name
                scratch.parent.mkdir(parents=True, exist_ok=True)
                path.rename(scratch)
                moved.append((scratch, path))
        pending.rename(archive / "draft")
        moved.append((archive / "draft", pending))
        save_version(ws, entry)
    except BaseException:
        for src, dst in reversed(moved):
            src.rename(dst)
        if any(archive.iterdir()):
            archive.rename(archive.with_name(archive.name + "-failed-" + datetime.now().strftime("%H%M%S%f")))
        else:
            archive.rmdir()
        raise


def publish(ws, commit=False, fmt=None):
    pending = ws / ".vault/pending"
    base = read(pending / "base.json")
    head = versions(ws)
    if head[-1].stem != base["version"] or current_stamp(ws) != base["stamp"]:
        raise ValueError("Live vault changed since begin. Cancel the draft and rebase.")
    if fingerprints(ws, POLICY) != fingerprints(pending, POLICY):
        raise ValueError("Policy changes must be approved in the live vault before begin")
    actions = read(pending / "plan.json")["actions"]
    settings = load_yaml_file(ws / "asset_lock.yaml")
    fmt = fmt or settings.get("delivery_format", "both")
    if fmt not in FORMATS:
        raise ValueError(f"Unknown target: {fmt}")
    with tempfile.TemporaryDirectory(dir=ws / ".vault") as tmp:
        build = Path(tmp) / "build"
        copy_parts(pending, build, DATA + POLICY + (ALIASES,) + tuple("staging/" + n for n in REPORTS))
        apply_actions(build, pending / "staging/delta_ir", actions)
        check(build)
        audit = audit_vault.audit_vault(build)
        health = audit["summary"]
        version = f"{int(base['version']) + 1:06d}"
        report = summarize(ws, build, version, actions, base["restore"])
        report.update(held_count=health["held_count"], dependency_holds=audit["dependency_holds"],
                      review_due_count=health["stale_review_due_count"],
                      expiring_count=health["expiring_30_days_count"], intake=base["stats"], format=fmt)
        index = fingerprints(build, DATA)
        report["unchanged"] = index == read(head[-1])["files"]
        report["preview_id"] = fingerprint([report, index, fingerprints(build, (ALIASES,))])
        if not commit:
            write_report(pending, report)
            return report
        preview = pending / "validation/change_report.json"
        if not preview.is_file() or read(preview).get("preview_id") != report["preview_id"]:
            raise ValueError("Run preview again with this plan and output format before commit")
        if report["unchanged"]:
            cancel(ws)
            return report
        write_report(build, report)
        with contextlib.redirect_stdout(io.StringIO()):
            compile_assets.compile_workspace(build, fmt)
        if current_stamp(ws) != base["stamp"]:
            raise ValueError("Vault changed during compilation")
        entry = snapshot(ws, build, report)
        install(ws, build, entry, pending)
        return report


def cancel(ws):
    pending = ws / ".vault/pending"
    dest = ws / ".vault/cancelled" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    dest.parent.mkdir(exist_ok=True)
    pending.rename(dest)
    return {"archived": str(dest)}


FORMATS = ("xlsx", "markdown", "both", "rag-jsonl", "business-skill", "all")


def run(workspace, command, *, inbox=None, revision=None, dlp_mode=None, fmt=None):
    ws = Path(workspace).resolve()
    if not (ws / "asset_lock.yaml").is_file():
        raise ValueError("Expected an existing vault with asset_lock.yaml")
    vault = ws / ".vault"
    vault.mkdir(exist_ok=True)
    if not (vault / ".gitignore").exists():
        (vault / ".gitignore").write_text("*\n", encoding="utf-8")
    lock = vault / "busy"
    try:
        lock.touch(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError(f"Another vault operation is active: {lock}") from exc
    try:
        if command == "history":
            if revision:
                return load_version(ws, revision)["report"]
            return [{"created_at": e["created_at"], "version": e["report"]["version"],
                     "counts": e["report"]["counts"], "restore": e["report"]["restore_from"]}
                    for e in map(read, versions(ws))]
        if command == "begin":
            return begin(ws, inbox, revision, dlp_mode)
        if command == "cancel":
            return cancel(ws)
        if command in ("preview", "commit"):
            return publish(ws, command == "commit", fmt)
        raise ValueError(f"Invalid command {command}")
    finally:
        lock.unlink()


def main():
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    subs = parser.add_subparsers(dest="command", required=True)
    start = subs.add_parser("begin")
    source = start.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path)
    source.add_argument("--restore", dest="revision")
    start.add_argument("--dlp-mode", choices=("redact", "preserve", "off"))
    for cmd in ("preview", "commit"):
        subs.add_parser(cmd).add_argument("--format", dest="fmt", choices=FORMATS)
    subs.add_parser("history").add_argument("--version", dest="revision")
    subs.add_parser("cancel")
    args = vars(parser.parse_args())
    if "input" in args:
        args["inbox"] = args.pop("input")
    try:
        result = run(**args)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        parser.exit(1, f"[BLOCKED] {exc}\n")
    if args["command"] in ("preview", "commit"):
        ref = args["workspace"]
        if args["command"] == "preview":
            ref = ref / ".vault/pending"
        if result["unchanged"]:
            print("[UNCHANGED] No new revision")
        else:
            print(f"[OK] {args['command']} {result['version']} {result['counts']} -> {ref / 'validation/change_report.md'}")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
