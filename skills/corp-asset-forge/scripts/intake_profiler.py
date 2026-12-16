#!/usr/bin/env python3
"""Step 1a: Physical intake profiling, safe ZIP unpacking, SHA-256 exact dedup, and version chains."""
from __future__ import annotations

import argparse
import json
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from common import (
    ensure_utf8_stdio,
    safe_filename,
    sha256_file,
    strip_version_suffix,
    version_rank_score,
)

SUPPORTED_EXTENSIONS = {
    ".docx",
    ".pdf",
    ".pptx",
    ".xlsx",
    ".csv",
    ".tsv",
    ".md",
    ".txt",
    ".json",
    ".jsonl",
    ".log",
    ".eml",
    ".html",
    ".htm",
}

ARCHIVE_EXTENSIONS = {".zip"}
IGNORED_PREFIXES = ("~$", "._")
IGNORED_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}

MAX_ZIP_FILES = 1000
MAX_ZIP_UNCOMPRESSED_BYTES = 200 * 1024 * 1024  # 200 MB Zip Bomb ceiling


def is_ignored_file(path: Path) -> bool:
    name_lower = path.name.lower()
    if name_lower in IGNORED_NAMES:
        return True
    if any(path.name.startswith(p) for p in IGNORED_PREFIXES):
        return True
    if "__MACOSX" in path.parts:
        return True
    return False


def _canonical_path_priority(rel_path: str) -> Tuple[int, int, str]:
    """Lower tuple = preferred canonical file when deduplicating identical SHA-256 copies."""
    lower = rel_path.lower()
    copy_penalty = 1 if any(k in lower for k in ("副本", "copy", "转发", "临时", "tmp", "temp", "backup")) else 0
    return (copy_penalty, len(rel_path), lower)


def safe_unpack_zip(zip_path: Path, dest_root: Path) -> Tuple[List[Path], List[Dict[str, str]]]:
    """Safely unpack a .zip archive with Zip Slip path-traversal and Zip Bomb guards."""
    extracted: List[Path] = []
    warnings: List[Dict[str, str]] = []
    target_dir = (dest_root / safe_filename(zip_path.stem)).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    file_count = 0

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            for info in infos:
                if info.is_dir():
                    continue
                # Fix common Windows/macOS GBK zip filename encoding issues when UTF-8 flag (0x800) unset
                raw_name = info.filename
                if not (info.flag_bits & 0x800):
                    try:
                        raw_name = raw_name.encode("cp437").decode("gb18030")
                    except Exception:
                        pass
                if "__MACOSX" in Path(raw_name).parts:
                    continue

                # Guard 1: Zip Slip path traversal check
                clean_rel = Path(raw_name.replace("\\", "/"))
                if clean_rel.is_absolute() or ".." in clean_rel.parts:
                    warnings.append(
                        {"archive": zip_path.name, "warning": f"ZIP_SLIP_BLOCKED: unsafe path '{raw_name}'"}
                    )
                    continue
                out_file = (target_dir / clean_rel).resolve()
                try:
                    out_file.relative_to(target_dir)
                except ValueError:
                    warnings.append(
                        {"archive": zip_path.name, "warning": f"ZIP_SLIP_BLOCKED: escaped target '{raw_name}'"}
                    )
                    continue

                # Guard 2: Zip Bomb count & uncompressed size check
                file_count += 1
                total_bytes += info.file_size
                if file_count > MAX_ZIP_FILES or total_bytes > MAX_ZIP_UNCOMPRESSED_BYTES:
                    warnings.append(
                        {
                            "archive": zip_path.name,
                            "warning": (
                                f"ZIP_BOMB_LIMIT: exceeded safety limit "
                                f"({MAX_ZIP_FILES} files / {MAX_ZIP_UNCOMPRESSED_BYTES // (1024*1024)} MB)"
                            ),
                        }
                    )
                    break

                out_file.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_f, out_file.open("wb") as dst_f:
                    while True:
                        chunk = src_f.read(65536)
                        if not chunk:
                            break
                        dst_f.write(chunk)
                if not is_ignored_file(out_file):
                    extracted.append(out_file)
    except Exception as exc:
        warnings.append({"archive": zip_path.name, "warning": f"ZIP_OPEN_FAILED: {exc}"})

    return extracted, warnings


def profile_inbox(
    input_dir: Path,
    workspace_dir: Path,
    incremental: bool = False,
    unpack_archives: bool = True,
) -> Dict[str, Any]:
    staging_dir = workspace_dir / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = staging_dir / "source_manifest.json"

    existing_sources: List[Dict[str, Any]] = []
    previous_paths: Dict[str, str] = {}
    seen_sha256: Dict[str, str] = {}
    next_id_num = 1

    if incremental and manifest_path.exists():
        old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        existing_sources = old_manifest.get("sources", [])
        for src in existing_sources:
            if src.get("absolute_path") and src.get("status") == "active":
                previous_paths[str(Path(src["absolute_path"]).resolve())] = src["source_id"]
            if src.get("source_sha256") and src.get("status") == "active":
                seen_sha256[src["source_sha256"]] = src["source_id"]
            sid = src.get("source_id", "")
            if sid.startswith("SRC-") and sid[4:].isdigit():
                next_id_num = max(next_id_num, int(sid[4:]) + 1)

    # Discover files + safely unpack .zip archives into staging/unpacked/
    discovered: List[Tuple[Path, str]] = []
    archive_warnings: List[Dict[str, str]] = []
    unpacked_archives: List[str] = []
    unpacked_root = staging_dir / "unpacked"

    for fpath in input_dir.rglob("*"):
        if not fpath.is_file() or is_ignored_file(fpath) or ".vault" in fpath.relative_to(input_dir).parts:
            continue
        rel_path = fpath.relative_to(input_dir).as_posix()
        if unpack_archives and fpath.suffix.lower() in ARCHIVE_EXTENSIONS:
            unpacked_archives.append(rel_path)
            sub_files, warns = safe_unpack_zip(fpath, unpacked_root)
            archive_warnings.extend(warns)
            arc_dest = (unpacked_root / safe_filename(fpath.stem)).resolve()
            for sf in sub_files:
                inner_rel = sf.relative_to(arc_dest).as_posix()
                discovered.append((sf, f"{rel_path}!/{inner_rel}"))
        else:
            discovered.append((fpath, rel_path))

    discovered.sort(key=lambda item: _canonical_path_priority(item[1]))

    new_sources: List[Dict[str, Any]] = []
    skipped_unsupported: List[Dict[str, Any]] = []
    exact_duplicates: List[Dict[str, Any]] = []
    already_ingested: List[Dict[str, Any]] = []
    ext_counter: Counter = Counter()

    for fpath, rel_path in discovered:
        ext = fpath.suffix.lower()
        size_bytes = fpath.stat().st_size
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        if ext not in SUPPORTED_EXTENSIONS:
            skipped_unsupported.append(
                {
                    "relative_path": rel_path,
                    "extension": ext or "(none)",
                    "size_bytes": size_bytes,
                    "reason": "unsupported_format",
                }
            )
            continue

        ext_counter[ext] += 1
        digest = sha256_file(fpath)

        if digest in seen_sha256:
            dup_entry = {
                "relative_path": rel_path,
                "absolute_path": str(fpath.resolve()),
                "source_sha256": digest,
                "size_bytes": size_bytes,
                "duplicate_of": seen_sha256[digest],
            }
            if incremental and any(
                s["source_id"] == seen_sha256[digest] for s in existing_sources
            ):
                already_ingested.append(dup_entry)
            else:
                exact_duplicates.append(dup_entry)
            continue

        previous = previous_paths.get(str(fpath.resolve()))
        source_id = f"SRC-{next_id_num:03d}"
        next_id_num += 1
        seen_sha256[digest] = source_id

        base_stem = strip_version_suffix(fpath.stem)
        rank_score, v_num = version_rank_score(fpath.stem)
        new_sources.append(
            {
                "source_id": source_id,
                "status": "active",
                "relative_path": rel_path,
                "absolute_path": str(fpath.resolve()),
                "filename": fpath.name,
                "extension": ext,
                "size_bytes": size_bytes,
                "mtime_utc": mtime_iso,
                "source_sha256": digest,
                "version_group_key": f"{base_stem.lower()}::{ext}",
                "version_base_stem": base_stem,
                "version_rank": rank_score,
                "version_num": v_num,
                "version_role": "standalone",
                "superseded_by": None,
                "normalized_path": None,
                "sanitized_path": None,
                "is_new_batch": True,
                **({"revises_source": previous} if previous else {}),
            }
        )

    for old in existing_sources:
        old["is_new_batch"] = False

    all_sources = existing_sources + new_sources

    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for src in all_sources:
        if src.get("status") == "active":
            groups[src["version_group_key"]].append(src)

    version_chains: List[Dict[str, Any]] = []
    for _, members in groups.items():
        if len(members) <= 1:
            members[0]["version_role"] = "standalone"
            members[0]["superseded_by"] = None
            continue
        ordered = sorted(
            members,
            key=lambda m: (m.get("version_rank", 0), m.get("mtime_utc", ""), m.get("filename", "")),
            reverse=True,
        )
        latest = ordered[0]
        latest["version_role"] = "latest"
        latest["superseded_by"] = None
        for older in ordered[1:]:
            older["version_role"] = "superseded_draft"
            older["superseded_by"] = latest["source_id"]
        version_chains.append(
            {
                "base_stem": latest["version_base_stem"],
                "latest_source_id": latest["source_id"],
                "latest_path": latest["relative_path"],
                "superseded_drafts": [
                    {"source_id": o["source_id"], "path": o["relative_path"]} for o in ordered[1:]
                ],
            }
        )

    manifest = {
        "schema": "source-manifest/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input_dir": str(input_dir.resolve()),
        "incremental": incremental,
        "stats": {
            "scanned_raw_files": len(discovered),
            "unpacked_archives_count": len(unpacked_archives),
            "active_unique_sources": len([s for s in all_sources if s["status"] == "active"]),
            "new_batch_sources": len(new_sources),
            "exact_duplicates_skipped": len(exact_duplicates),
            "already_ingested_skipped": len(already_ingested),
            "unsupported_skipped": len(skipped_unsupported),
            "version_chains_detected": len(version_chains),
            "superseded_drafts_flagged": sum(len(c["superseded_drafts"]) for c in version_chains),
            "by_extension": dict(sorted(ext_counter.items())),
        },
        "sources": all_sources,
        "version_chains": version_chains,
        "exact_duplicates": exact_duplicates,
        "already_ingested": already_ingested,
        "skipped_unsupported": skipped_unsupported,
        "unpacked_archives": unpacked_archives,
        "archive_warnings": archive_warnings,
    }

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_lines = [
        "# 物理体检摘要（Intake Summary）",
        "",
        f"- **原始目录**：`{input_dir.resolve()}`",
        f"- **扫描文件总数**：{manifest['stats']['scanned_raw_files']} 份（含安全解压 `.zip` {len(unpacked_archives)} 个）",
        f"- **去重后有效源文件**：{manifest['stats']['active_unique_sources']} 份（本次新增 {len(new_sources)} 份）",
        f"- **SHA-256 精确重复剔除**：{len(exact_duplicates)} 份",
        f"- **识别版本演进链**：{len(version_chains)} 组（标记旧版草稿 {manifest['stats']['superseded_drafts_flagged']} 份）",
        f"- **跳过不支持格式**：{len(skipped_unsupported)} 份",
        f"- **格式分布**：" + ", ".join(f"`{k}`×{v}" for k, v in sorted(ext_counter.items())),
        "",
        "## 有效源文件清单",
        "| ID | 原始相对路径 | 格式 | 大小(KB) | 版本角色 |",
        "|---|---|---|---|---|",
    ]
    for s in all_sources:
        role = s["version_role"]
        if role == "superseded_draft" and s.get("superseded_by"):
            role = f"superseded_draft (→ {s['superseded_by']})"
        summary_lines.append(
            f"| {s['source_id']} | `{s['relative_path']}` | `{s['extension']}` | "
            f"{s['size_bytes']/1024:.1f} | {role} |"
        )

    if version_chains:
        summary_lines += ["", "## 版本演进链（建议以最新版为主提炼）"]
        for c in version_chains:
            olds = ", ".join(f"{d['source_id']}(`{d['path']}`)" for d in c["superseded_drafts"])
            summary_lines.append(
                f"- **`{c['base_stem']}`**：最新 `{c['latest_source_id']}` (`{c['latest_path']}`) ← 旧版 {olds}"
            )

    if exact_duplicates:
        summary_lines += ["", "## SHA-256 精确重复文件（已自动剔除）"]
        for d in exact_duplicates:
            summary_lines.append(
                f"- `{d['relative_path']}` == `{d['duplicate_of']}` (sha256: `{d['source_sha256'][:12]}...`)"
            )

    if archive_warnings:
        summary_lines += ["", "## 压缩包安全告警"]
        for w in archive_warnings:
            summary_lines.append(f"- `{w['archive']}`: {w['warning']}")

    if skipped_unsupported:
        summary_lines += ["", "## 跳过的不支持格式"]
        for u in skipped_unsupported:
            summary_lines.append(f"- `{u['relative_path']}` ({u['extension']})")

    (staging_dir / "intake_summary.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Profile raw messy inbox, safely unpack ZIPs, and deduplicate.")
    parser.add_argument("--input", required=True, help="Path to raw messy inbox folder")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--incremental", action="store_true", help="Append only unseen SHA-256 files")
    parser.add_argument("--no-unpack", action="store_true", help="Disable automatic safe .zip unpacking")
    args = parser.parse_args()

    input_dir = Path(args.input)
    workspace_dir = Path(args.workspace)
    if not input_dir.exists() or not input_dir.is_dir():
        raise SystemExit(f"[ERROR] Input directory not found: {input_dir}")

    manifest = profile_inbox(
        input_dir,
        workspace_dir,
        incremental=args.incremental,
        unpack_archives=not args.no_unpack,
    )
    st = manifest["stats"]
    print(f"[OK] Intake profiling complete -> {workspace_dir / 'staging' / 'intake_summary.md'}")
    print(
        f"     Raw={st['scanned_raw_files']} (Zips={st['unpacked_archives_count']}) "
        f"| Active={st['active_unique_sources']} | ExactDup={st['exact_duplicates_skipped']} "
        f"| VersionChains={st['version_chains_detected']} | Unsupported={st['unsupported_skipped']}"
    )
    print(f"     Formats: {st['by_extension']}")
    for w in manifest.get("archive_warnings", []):
        print(f"  [WARN] {w['archive']}: {w['warning']}")


if __name__ == "__main__":
    main()
