#!/usr/bin/env python3
"""Sprint 2B: Safe Excel (.xlsx) roundtrip diff importer -> Asset IR + human_resolutions.json.

Allows business owners to review compiled `<company>_data_assets.xlsx`, fill conflict decisions
in `冲突待裁决表` and tweak status/tier/confidentiality/summary/tags in `数据资产台账`, then
safely sync changes back into `assets/ir/` WITHOUT allowing unverified evidence fabrication.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from claim_checks import needs_review
from common import (
    dump_yaml_frontmatter,
    ensure_utf8_stdio,
    parse_frontmatter,
    sha256_text,
)

STATUS_REVERSE = {
    "生效中": "active",
    "已废止": "deprecated",
    "冲突待裁决": "conflicted",
    "草稿": "draft",
    "active": "active",
    "deprecated": "deprecated",
    "conflicted": "conflicted",
    "draft": "draft",
}

CONF_REVERSE = {
    "L1 公开": "L1_PUBLIC",
    "L2 内部": "L2_INTERNAL",
    "L3 机密": "L3_CONFIDENTIAL",
    "L1_PUBLIC": "L1_PUBLIC",
    "L2_INTERNAL": "L2_INTERNAL",
    "L3_CONFIDENTIAL": "L3_CONFIDENTIAL",
}

TIER_REVERSE = {
    "Tier S": "S",
    "Tier A": "A",
    "S": "S",
    "A": "A",
}

ACCEPT_KEYWORDS = ("采信", "保留", "胜出", "生效", "以此为准", "采用", "accept", "keep", "win", "approve")
REJECT_KEYWORDS = ("废止", "淘汰", "作废", "弃用", "不采信", "驳回", "reject", "deprecate", "drop")
KEEP_BOTH_KEYWORDS = ("双方均保留", "均保留", "都保留", "各自生效", "keep both", "both")


def _parse_decision_intent(text: str) -> Optional[str]:
    """Parse human resolution text in Excel column H into 'accept' | 'reject' | 'keep_both' | None."""
    s = text.strip()
    if not s:
        return None
    low = s.lower()
    if any(k in low for k in KEEP_BOTH_KEYWORDS):
        return "keep_both"
    # Check reject first when phrases like "不采信" appear
    if any(k in low for k in REJECT_KEYWORDS):
        return "reject"
    if any(k in low for k in ACCEPT_KEYWORDS):
        return "accept"
    return None


def _compute_receipt_sha256(payload: Dict[str, Any]) -> str:
    body = {k: v for k, v in payload.items() if not k.endswith("_sha256")}
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True)
    return sha256_text(canonical)


def _find_default_xlsx(workspace_dir: Path) -> Path:
    out_dir = workspace_dir / "output"
    cands = sorted(out_dir.glob("*_data_assets.xlsx")) if out_dir.exists() else []
    if not cands:
        raise SystemExit(f"[ERROR] No *_data_assets.xlsx found in {out_dir}. Pass --xlsx explicitly.")
    return cands[0]


def _read_sheet_dicts(ws: Any) -> List[Dict[str, Any]]:
    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        return []
    headers = [str(h or "").strip() for h in rows[0]]
    result: List[Dict[str, Any]] = []
    for r in rows[1:]:
        if not any(v is not None and str(v).strip() != "" for v in r):
            continue
        item = {}
        for idx, h in enumerate(headers):
            if h:
                item[h] = r[idx] if idx < len(r) else None
        result.append(item)
    return result


def sync_from_xlsx(
    workspace_dir: Path,
    xlsx_path: Optional[Path] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:
        raise SystemExit("[ERROR] openpyxl is required for sync_from_xlsx.py. Install: pip install openpyxl") from exc

    target_xlsx = xlsx_path or _find_default_xlsx(workspace_dir)
    if not target_xlsx.exists():
        raise SystemExit(f"[ERROR] Excel file not found: {target_xlsx}")

    ir_dir = workspace_dir / "assets" / "ir"
    staging_dir = workspace_dir / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    # Load all current Asset IRs into memory
    ir_map: Dict[str, Tuple[Path, Dict[str, Any], str]] = {}
    for p in sorted(ir_dir.glob("*.md")):
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        aid = str(meta.get("asset_id") or p.stem)
        ir_map[aid] = (p, meta, body)

    wb = openpyxl.load_workbook(str(target_xlsx), data_only=True)
    changes: List[Dict[str, Any]] = []
    warnings: List[str] = []
    errors: List[str] = []
    resolutions_recorded: List[Dict[str, Any]] = []
    modified_ids: set = set()

    # 1. Detect unauthorized edits in read-only '证据溯源明细' sheet (warn & ignore!)
    if "证据溯源明细" in wb.sheetnames:
        ev_rows = _read_sheet_dicts(wb["证据溯源明细"])
        ev_by_asset: Dict[str, List[str]] = {}
        for row in ev_rows:
            aid = str(row.get("资产ID") or "").strip()
            q = str(row.get("原文摘录(已机检验真)") or "").strip()
            if aid:
                ev_by_asset.setdefault(aid, []).append(q)
        for aid, excel_quotes in ev_by_asset.items():
            if aid not in ir_map:
                continue
            ir_quotes = [str(e.get("quote") or "").strip() for e in (ir_map[aid][1].get("evidence") or [])]
            if excel_quotes != ir_quotes:
                warnings.append(
                    f"[READ-ONLY IGNORED] {aid}: 检测到 `证据溯源明细` 被手工修改。为保证防幻觉底线，系统严禁通过 Excel 回写证据摘录，已忽略该表改动。"
                )

    # 2. Process '冲突待裁决表' human decisions first (highest authority on status/supersedes)
    conflict_resolved_ids: set = set()
    if "冲突待裁决表" in wb.sheetnames:
        conf_rows = _read_sheet_dicts(wb["冲突待裁决表"])
        decisions_by_id: Dict[str, Tuple[str, str]] = {}
        for row in conf_rows:
            aid = str(row.get("资产ID") or "").strip()
            if not aid or aid.startswith("(") or aid not in ir_map:
                continue
            raw_decision = str(row.get("业务Owner裁决意见(待填)") or "").strip()
            if not raw_decision:
                continue
            intent = _parse_decision_intent(raw_decision)
            if intent is None:
                warnings.append(
                    f"[UNRECOGNIZED DECISION] {aid}: 无法识别裁决意见 '{raw_decision}'（请包含 采信/保留/废止/双方均保留 等明确关键词）。"
                )
                continue
            decisions_by_id[aid] = (intent, raw_decision)

        # Validate pair consistency before mutating
        for aid, (intent, raw_text) in decisions_by_id.items():
            peers = [str(x) for x in (ir_map[aid][1].get("conflicts_with") or []) if str(x) in ir_map]
            if intent == "accept":
                for pid in peers:
                    if pid in decisions_by_id and decisions_by_id[pid][0] == "accept":
                        errors.append(
                            f"冲突双方 {aid} 与 {pid} 均填写了“采信”，相互矛盾！若希望双方均生效，请填写“双方均保留”。"
                        )

        if not errors:
            for aid, (intent, raw_text) in decisions_by_id.items():
                if aid in conflict_resolved_ids:
                    continue
                _, meta, _ = ir_map[aid]
                peers = [str(x) for x in (meta.get("conflicts_with") or []) if str(x) in ir_map]
                now_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

                if intent == "accept":
                    meta["status"] = "active"
                    meta["conflicts_with"] = []
                    meta["conflict_note"] = f"[已裁决 {now_date}] {raw_text}"
                    sups = list(meta.get("supersedes") or [])
                    for pid in peers:
                        if pid not in sups:
                            sups.append(pid)
                        pmeta = ir_map[pid][1]
                        pmeta["status"] = "deprecated"
                        pmeta["conflicts_with"] = []
                        pmeta["conflict_note"] = f"[已被 {aid} 替代 {now_date}] {raw_text}"
                        modified_ids.add(pid)
                        conflict_resolved_ids.add(pid)
                        changes.append(
                            {"asset_id": pid, "field": "status", "old": "conflicted", "new": "deprecated", "source": "冲突待裁决表"}
                        )
                    meta["supersedes"] = sups
                    modified_ids.add(aid)
                    conflict_resolved_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "status", "old": "conflicted", "new": "active", "source": "冲突待裁决表"}
                    )
                    resolutions_recorded.append(
                        {
                            "winner_id": aid,
                            "deprecated_ids": peers,
                            "decision_type": "accept_one",
                            "rationale": raw_text,
                            "resolved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        }
                    )

                elif intent == "reject":
                    meta["status"] = "deprecated"
                    meta["conflicts_with"] = []
                    meta["conflict_note"] = f"[已裁决废止 {now_date}] {raw_text}"
                    modified_ids.add(aid)
                    conflict_resolved_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "status", "old": "conflicted", "new": "deprecated", "source": "冲突待裁决表"}
                    )
                    # If there is a single peer that wasn't also rejected, promote it to active
                    if len(peers) == 1 and (peers[0] not in decisions_by_id or decisions_by_id[peers[0]][0] != "reject"):
                        pid = peers[0]
                        pmeta = ir_map[pid][1]
                        pmeta["status"] = "active"
                        pmeta["conflicts_with"] = [x for x in (pmeta.get("conflicts_with") or []) if str(x) != aid]
                        sups = list(pmeta.get("supersedes") or [])
                        if aid not in sups:
                            sups.append(aid)
                        pmeta["supersedes"] = sups
                        pmeta["conflict_note"] = f"[对手 {aid} 已废止 {now_date}] {raw_text}"
                        modified_ids.add(pid)
                        conflict_resolved_ids.add(pid)
                        changes.append(
                            {"asset_id": pid, "field": "status", "old": "conflicted", "new": "active", "source": "冲突待裁决表"}
                        )
                    resolutions_recorded.append(
                        {
                            "winner_id": peers[0] if len(peers) == 1 else None,
                            "deprecated_ids": [aid],
                            "decision_type": "reject_one",
                            "rationale": raw_text,
                            "resolved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        }
                    )

                elif intent == "keep_both":
                    meta["status"] = "active"
                    meta["conflicts_with"] = []
                    meta["conflict_note"] = f"[双方均保留 {now_date}] {raw_text}"
                    rel = list(meta.get("related_assets") or [])
                    for pid in peers:
                        if pid not in rel:
                            rel.append(pid)
                        pmeta = ir_map[pid][1]
                        pmeta["status"] = "active"
                        pmeta["conflicts_with"] = []
                        pmeta["conflict_note"] = f"[双方均保留 {now_date}] {raw_text}"
                        prel = list(pmeta.get("related_assets") or [])
                        if aid not in prel:
                            prel.append(aid)
                        pmeta["related_assets"] = prel
                        modified_ids.add(pid)
                        conflict_resolved_ids.add(pid)
                        changes.append(
                            {"asset_id": pid, "field": "status", "old": "conflicted", "new": "active", "source": "冲突待裁决表"}
                        )
                    meta["related_assets"] = rel
                    modified_ids.add(aid)
                    conflict_resolved_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "status", "old": "conflicted", "new": "active", "source": "冲突待裁决表"}
                    )
                    resolutions_recorded.append(
                        {
                            "kept_ids": [aid] + peers,
                            "decision_type": "keep_both",
                            "rationale": raw_text,
                            "resolved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        }
                    )

    # 3. Process '数据资产台账' allowed field edits
    if "数据资产台账" in wb.sheetnames and not errors:
        ledger_rows = _read_sheet_dicts(wb["数据资产台账"])
        for row in ledger_rows:
            aid = str(row.get("资产ID") or "").strip()
            if not aid or aid not in ir_map:
                continue
            _, meta, _ = ir_map[aid]

            # Status (skip if already updated by conflict resolution sheet)
            if aid not in conflict_resolved_ids and row.get("状态") is not None:
                raw_st = str(row["状态"]).strip()
                mapped_st = STATUS_REVERSE.get(raw_st)
                if mapped_st and mapped_st != str(meta.get("status")):
                    if meta.get("status") == "conflicted":
                        errors.append(f"[REVIEW_REQUIRED] {aid} 请通过冲突待裁决表统一处理双方状态。")
                        continue
                    old_st = str(meta.get("status"))
                    meta["status"] = mapped_st
                    if mapped_st != "conflicted":
                        meta["conflicts_with"] = []
                    modified_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "status", "old": old_st, "new": mapped_st, "source": "数据资产台账"}
                    )

            # Value Tier
            if row.get("价值等级") is not None:
                mapped_tier = TIER_REVERSE.get(str(row["价值等级"]).strip())
                if mapped_tier and mapped_tier != str(meta.get("value_tier")):
                    old_v = str(meta.get("value_tier"))
                    meta["value_tier"] = mapped_tier
                    modified_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "value_tier", "old": old_v, "new": mapped_tier, "source": "数据资产台账"}
                    )

            # Confidentiality
            if row.get("密级") is not None:
                mapped_conf = CONF_REVERSE.get(str(row["密级"]).strip())
                if mapped_conf and mapped_conf != str(meta.get("confidentiality")):
                    old_v = str(meta.get("confidentiality"))
                    meta["confidentiality"] = mapped_conf
                    modified_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "confidentiality", "old": old_v, "new": mapped_conf, "source": "数据资产台账"}
                    )

            # Summary
            if row.get("一句话核心结论") is not None:
                new_sum = str(row["一句话核心结论"]).strip()
                old_sum = str(meta.get("summary") or "").strip()
                if new_sum and new_sum != old_sum:
                    if needs_review(old_sum, new_sum):
                        errors.append(
                            f"[REVIEW_REQUIRED] {aid} 的数字、单位或适用条件发生变化。"
                            "请先复核依据，在资产卡中同步修订引文、正文与结论，再执行终检。"
                        )
                        continue
                    meta["summary"] = new_sum
                    modified_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "summary", "old": old_sum, "new": new_sum, "source": "数据资产台账"}
                    )

            # Tags
            if row.get("标签") is not None:
                raw_tags = str(row["标签"]).strip()
                new_tags = [t.strip() for t in re.split(r"[,，;；]", raw_tags) if t.strip()]
                old_tags = [str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()]
                if new_tags != old_tags:
                    meta["tags"] = new_tags
                    modified_ids.add(aid)
                    changes.append(
                        {"asset_id": aid, "field": "tags", "old": old_tags, "new": new_tags, "source": "数据资产台账"}
                    )

    wb.close()

    if errors:
        return {
            "status": "error",
            "dry_run": dry_run,
            "errors": errors,
            "warnings": warnings,
            "changes": [],
            "resolutions_count": 0,
        }

    # 4. Write updated Asset IR files & stamped human_resolutions.json unless dry_run
    if not dry_run:
        for aid in sorted(modified_ids):
            fpath, meta, body = ir_map[aid]
            clean_body = body.lstrip("\n")
            fpath.write_text(dump_yaml_frontmatter(meta) + "\n" + clean_body, encoding="utf-8")

        if resolutions_recorded:
            res_path = staging_dir / "human_resolutions.json"
            existing_res: List[Dict[str, Any]] = []
            if res_path.exists():
                existing_res = json.loads(res_path.read_text(encoding="utf-8")).get("resolutions", [])
            res_payload: Dict[str, Any] = {
                "schema": "human-resolutions/v1",
                "written_by": "sync_from_xlsx",
                "source_xlsx": str(target_xlsx.resolve()),
                "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "resolutions": existing_res + resolutions_recorded,
            }
            res_payload["resolution_sha256"] = _compute_receipt_sha256(res_payload)
            res_path.write_text(json.dumps(res_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        # Write readable sync diff audit report
        diff_lines = [
            "# Excel 双向回流同步报告（Sync Diff Report）",
            "",
            f"- **来源 Excel**：`{target_xlsx.resolve()}`",
            f"- **同步时间 (UTC)**：`{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%SZ')}`",
            f"- **修改资产数**：{len(modified_ids)} 条 | **字段变更项**：{len(changes)} 处 | **冲突裁决**：{len(resolutions_recorded)} 组",
            "",
            "| 资产ID | 来源表 | 字段 | 原值 | 新值 |",
            "|---|---|---|---|---|",
        ]
        for ch in changes:
            diff_lines.append(
                f"| `{ch['asset_id']}` | {ch['source']} | `{ch['field']}` | `{ch['old']}` | `{ch['new']}` |"
            )
        if warnings:
            diff_lines += ["", "## 保护告警"]
            for w in warnings:
                diff_lines.append(f"- {w}")
        (staging_dir / "sync_diff_report.md").write_text("\n".join(diff_lines) + "\n", encoding="utf-8")

    return {
        "status": "ok",
        "dry_run": dry_run,
        "xlsx_path": str(target_xlsx.resolve()),
        "modified_assets": sorted(list(modified_ids)),
        "changes": changes,
        "resolutions_count": len(resolutions_recorded),
        "warnings": warnings,
        "errors": [],
    }


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Safely sync human conflict decisions and ledger edits from Excel back into Asset IR.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--xlsx", default=None, help="Path to human-edited .xlsx file (auto-detected if omitted)")
    parser.add_argument("--dry-run", action="store_true", help="Preview diff without writing Asset IR files")
    args = parser.parse_args()

    res = sync_from_xlsx(
        Path(args.workspace),
        xlsx_path=Path(args.xlsx) if args.xlsx else None,
        dry_run=args.dry_run,
    )
    if res["status"] == "error":
        for err in res["errors"]:
            print(f"[ERROR] {err}")
        sys.exit(1)

    mode_tag = "DRY-RUN" if res["dry_run"] else "APPLIED"
    print(
        f"[OK] Excel Roundtrip Sync ({mode_tag}): "
        f"ModifiedAssets={len(res['modified_assets'])} | Changes={len(res['changes'])} "
        f"| ConflictsResolved={res['resolutions_count']}"
    )
    for ch in res["changes"][:15]:
        print(f"  - {ch['asset_id']}.{ch['field']}: {ch['old']} -> {ch['new']} ({ch['source']})")
    for w in res["warnings"]:
        print(f"  {w}")
    if not res["dry_run"] and res["modified_assets"]:
        print("  -> Next step: re-run validate_assets.py --stage final and compile_assets.py to re-stamp SHA-256!")


if __name__ == "__main__":
    main()
