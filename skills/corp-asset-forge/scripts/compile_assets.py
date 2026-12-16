#!/usr/bin/env python3
"""Step 7b: SHA-256 fingerprint-verified multi-target compiler (xlsx / markdown / both).

Refuses to compile unless validation/asset_gate_report.json exists, passed --stage final
with 0 blocking errors, AND every Asset IR file's live SHA-256 matches the stamped report.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from lifecycle import LABELS, dependency_holds, lifecycle, publication_state
from common import (
    ensure_utf8_stdio,
    load_jsonl,
    load_yaml_file,
    parse_frontmatter,
    safe_filename,
    sha256_file,
)

TYPE_LABELS = {
    "FACT": "事实口径 (FACT)",
    "DECISION": "关键决策 (DECISION)",
    "SOP": "标准流程 (SOP)",
    "PITFALL": "踩坑复盘 (PITFALL)",
    "PLAYBOOK": "专家打法 (PLAYBOOK)",
    "ENTITY": "实体档案 (ENTITY)",
}

STATUS_LABELS = {
    "active": "生效中",
    "deprecated": "已废止",
    "conflicted": "冲突待裁决",
    "draft": "草稿",
}

CONF_LABELS = {
    "L1_PUBLIC": "L1 公开",
    "L2_INTERNAL": "L2 内部",
    "L3_CONFIDENTIAL": "L3 机密",
}


def verify_sha256_gate(workspace_dir: Path) -> Dict[str, Any]:
    """Hard tamper-proof gate: recompute SHA-256 of every IR file against final report."""
    report_path = workspace_dir / "validation" / "asset_gate_report.json"
    if not report_path.exists():
        sys.exit(
            "[BLOCKED] Missing validation/asset_gate_report.json.\n"
            "          Run validate_assets.py --stage final before compiling!"
        )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("stage") != "final":
        sys.exit(
            f"[BLOCKED] Gate report stage is '{report.get('stage')}', expected 'final'.\n"
            "          Run validate_assets.py --stage final before compiling!"
        )
    if report.get("status") != "passed" or report.get("metrics", {}).get("blocking_errors", 1) != 0:
        sys.exit(
            "[BLOCKED] Final validation did not pass (blocking errors > 0).\n"
            "          Fix all blocking issues and re-run validate_assets.py --stage final!"
        )

    ir_dir = workspace_dir / "assets" / "ir"
    live_files = sorted(ir_dir.glob("*.md")) if ir_dir.exists() else []
    stamped: Dict[str, str] = report.get("ir_fingerprints") or {}

    live_map = {p.name: sha256_file(p) for p in live_files}
    if set(live_map.keys()) != set(stamped.keys()):
        added = sorted(set(live_map.keys()) - set(stamped.keys()))
        removed = sorted(set(stamped.keys()) - set(live_map.keys()))
        sys.exit(
            f"[BLOCKED] Asset IR file set changed after final validation!\n"
            f"          Added: {added} | Removed: {removed}\n"
            "          Re-run validate_assets.py --stage final to re-stamp fingerprints."
        )

    mismatched = [name for name, h in live_map.items() if stamped.get(name) != h]
    if mismatched:
        sys.exit(
            f"[BLOCKED] SHA-256 fingerprint mismatch detected on modified Asset IR(s): {mismatched}\n"
            "          Never bypass final validation after editing an asset. Re-run validate_assets.py --stage final!"
        )

    lock_path = workspace_dir / "asset_lock.yaml"
    if report.get("lock_sha256"):
        if not lock_path.is_file() or sha256_file(lock_path) != report["lock_sha256"]:
            sys.exit(
                "[BLOCKED] asset_lock.yaml changed after final validation!\n"
                "          Re-run validate_assets.py --stage final to verify lock compliance."
            )

    manifest = workspace_dir / "staging" / "source_manifest.json"
    if not manifest.is_file() or sha256_file(manifest) != report.get("manifest_sha256"):
        sys.exit("[BLOCKED] Source manifest missing, changed or unstamped. Re-run final validation.")
    for rel, digest in report["evidence_fingerprints"].items():
        source = workspace_dir / "staging" / rel
        if not source.is_file() or sha256_file(source) != digest:
            sys.exit(f"[BLOCKED] Evidence changed: {rel}. Re-run final validation.")
    ledger = workspace_dir / "staging" / "discard_ledger.jsonl"
    if (sha256_file(ledger) if ledger.is_file() else None) != report.get("discard_ledger_sha256"):
        sys.exit("[BLOCKED] Discard ledger changed. Re-run final validation.")
    return report


def split_body_sections(body: str) -> Tuple[str, str]:
    """Extract '## 核心内容' and '## 适用边界与注意事项' cleanly."""
    core = ""
    boundary = ""
    parts = re.split(r"(?m)^##\s+", body.strip())
    for p in parts:
        p = p.strip()
        if not p:
            continue
        lines = p.splitlines()
        heading = lines[0].strip()
        content = "\n".join(lines[1:]).strip()
        if "核心内容" in heading:
            core = content
        elif "适用边界" in heading or "注意事项" in heading or "红线" in heading:
            boundary = content
        elif not core:
            core = p
        else:
            boundary = (boundary + "\n\n" + p).strip()
    return core or body.strip(), boundary


def load_all_assets(workspace_dir: Path) -> List[Dict[str, Any]]:
    ir_dir = workspace_dir / "assets" / "ir"
    assets: List[Dict[str, Any]] = []
    for fpath in sorted(ir_dir.glob("*.md")):
        meta, body = parse_frontmatter(fpath.read_text(encoding="utf-8"))
        core, boundary = split_body_sections(body)
        rec = dict(meta)
        rec["_filename"] = fpath.name
        rec["_body"] = body.strip()
        rec["_core_content"] = core
        rec["_boundary_notes"] = boundary
        assets.append(rec)
    # Sort: active first, conflicted second, deprecated last; then Tier S before A; then asset_id
    status_order = {"active": 0, "conflicted": 1, "draft": 2, "deprecated": 3}
    tier_order = {"S": 0, "A": 1}
    assets.sort(
        key=lambda a: (
            status_order.get(str(a.get("status")), 9),
            tier_order.get(str(a.get("value_tier")), 9),
            str(a.get("domain") or ""),
            str(a.get("asset_id") or ""),
        )
    )
    return assets


def compile_xlsx(
    workspace_dir: Path,
    assets: List[Dict[str, Any]],
    manifest: Dict[str, Any],
    discards: List[Dict[str, Any]],
    gate_report: Dict[str, Any],
    lock_data: Dict[str, Any],
) -> Path:
    try:
        import openpyxl  # type: ignore
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # type: ignore
        from openpyxl.utils import get_column_letter  # type: ignore
    except ImportError as exc:
        raise SystemExit(
            "[ERROR] openpyxl is required for --format xlsx. Install with: pip install openpyxl\n"
            "        Or re-run with --format markdown for zero-dependency Markdown export."
        ) from exc

    output_dir = workspace_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    company_id = safe_filename(str(lock_data.get("company_id") or "company"))
    company_name = str(lock_data.get("company_name") or company_id)
    out_path = output_dir / f"{company_id}_data_assets.xlsx"

    wb = openpyxl.Workbook()

    # Palette & Reusable Styles
    NAVY = "1B365D"
    SLATE = "334E68"
    ZEBRA = "F7FAFC"
    BORDER_CLR = "CBD5E1"
    thin_side = Side(style="thin", color=BORDER_CLR)
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    header_fill = PatternFill("solid", fgColor=NAVY)
    subhdr_fill = PatternFill("solid", fgColor=SLATE)
    zebra_fill = PatternFill("solid", fgColor=ZEBRA)
    title_font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
    header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
    bold_font = Font(name="Microsoft YaHei", size=10, bold=True, color="0F172A")
    body_font = Font(name="Microsoft YaHei", size=10, color="1E293B")
    muted_font = Font(name="Microsoft YaHei", size=10, color="64748B")

    badge_fills = {
        "S": PatternFill("solid", fgColor="FEF3C7"),
        "A": PatternFill("solid", fgColor="E0F2FE"),
        "L3_CONFIDENTIAL": PatternFill("solid", fgColor="FEE2E2"),
        "L2_INTERNAL": PatternFill("solid", fgColor="EFF6FF"),
        "L1_PUBLIC": PatternFill("solid", fgColor="DCFCE7"),
        "conflicted": PatternFill("solid", fgColor="FFEDD5"),
        "deprecated": PatternFill("solid", fgColor="E2E8F0"),
        "active": PatternFill("solid", fgColor="DCFCE7"),
        "PITFALL": PatternFill("solid", fgColor="FFE4E6"),
        "SOP": PatternFill("solid", fgColor="CCFBF1"),
        "DECISION": PatternFill("solid", fgColor="E0E7FF"),
        "FACT": PatternFill("solid", fgColor="DBEAFE"),
        "PLAYBOOK": PatternFill("solid", fgColor="F3E8FF"),
        "ENTITY": PatternFill("solid", fgColor="F1F5F9"),
    }

    src_by_id = {s["source_id"]: s for s in manifest.get("sources", [])}
    m_stats = manifest.get("stats", {})
    g_metrics = gate_report.get("metrics", {})
    gate_sig = sha256_file(workspace_dir / "validation" / "asset_gate_report.json")[:16]

    def style_header_row(ws: Any, row_idx: int, col_count: int) -> None:
        ws.row_dimensions[row_idx].height = 28
        for c in range(1, col_count + 1):
            cell = ws.cell(row=row_idx, column=c)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = cell_border

    # ================= Sheet 1: 总览看板 =================
    ws_dash = wb.active
    ws_dash.title = "总览看板"
    ws_dash.views.sheetView[0].showGridLines = True

    ws_dash.merge_cells("A1:F1")
    ws_dash["A1"] = f"{company_name} — 企业数据资产沉淀台账总览"
    ws_dash["A1"].fill = header_fill
    ws_dash["A1"].font = title_font
    ws_dash["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_dash.row_dimensions[1].height = 38

    meta_rows = [
        ("公司标识", company_id, "运行批次 ID", str(lock_data.get("run_id") or "-"), "质检门禁验签", f"PASSED ({gate_sig})"),
        (
            "编译时间 (UTC)",
            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "证据溯源验真率",
            f"{g_metrics.get('evidence_grounding_rate_pct', 0)}%",
            "DLP 零泄露检查",
            "0 阻断项 (已通过)",
        ),
    ]
    for r_offset, r_vals in enumerate(meta_rows, start=2):
        ws_dash.row_dimensions[r_offset].height = 22
        for c_idx, val in enumerate(r_vals, start=1):
            cell = ws_dash.cell(row=r_offset, column=c_idx, value=val)
            cell.border = cell_border
            if c_idx in (1, 3, 5):
                cell.font = bold_font
                cell.fill = zebra_fill
            else:
                cell.font = body_font

    # KPI summary block
    active_cnt = sum(1 for a in assets if a.get("status") == "active")
    conflict_cnt = sum(1 for a in assets if a.get("status") == "conflicted")
    deprecated_cnt = sum(1 for a in assets if a.get("status") == "deprecated")
    tier_s_cnt = sum(1 for a in assets if a.get("value_tier") == "S")
    dup_cnt = m_stats.get("exact_duplicates_skipped", 0)
    discard_total = len(discards) + dup_cnt

    ws_dash["A5"] = "核心沉淀指标（漏斗转化）"
    ws_dash["A5"].font = Font(name="Microsoft YaHei", size=11, bold=True, color=NAVY)
    kpi_headers = ["原始扫描文件", "精确去重剔除", "有效归一化源", "沉淀资产总数(生效/冲突/废止)", "核心 S 级资产", "弃置噪音与重复项"]
    kpi_values = [
        m_stats.get("scanned_raw_files", 0),
        dup_cnt,
        m_stats.get("active_unique_sources", 0),
        f"{len(assets)} ({active_cnt} / {conflict_cnt} / {deprecated_cnt})",
        tier_s_cnt,
        discard_total,
    ]
    for c_idx, (h, v) in enumerate(zip(kpi_headers, kpi_values), start=1):
        ch = ws_dash.cell(row=6, column=c_idx, value=h)
        ch.fill = subhdr_fill
        ch.font = header_font
        ch.alignment = Alignment(horizontal="center", vertical="center")
        ch.border = cell_border
        cv = ws_dash.cell(row=7, column=c_idx, value=v)
        cv.font = Font(name="Microsoft YaHei", size=12, bold=True, color=NAVY)
        cv.alignment = Alignment(horizontal="center", vertical="center")
        cv.border = cell_border
    ws_dash.row_dimensions[6].height = 24
    ws_dash.row_dimensions[7].height = 30

    # Distribution tables side by side: Type (A10:C) & Domain (E10:F)
    ws_dash["A9"] = "按原语类型分布"
    ws_dash["A9"].font = Font(name="Microsoft YaHei", size=11, bold=True, color=NAVY)
    ws_dash["E9"] = "按业务域分布"
    ws_dash["E9"].font = Font(name="Microsoft YaHei", size=11, bold=True, color=NAVY)

    for c_idx, h in enumerate(["原语类型", "数量", "占比"], start=1):
        cell = ws_dash.cell(row=10, column=c_idx, value=h)
        cell.fill = subhdr_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border
    for c_idx, h in enumerate(["业务域", "数量"], start=5):
        cell = ws_dash.cell(row=10, column=c_idx, value=h)
        cell.fill = subhdr_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border

    type_counts = Counter(str(a.get("type") or "") for a in assets)
    for idx, tkey in enumerate(["FACT", "DECISION", "SOP", "PITFALL", "PLAYBOOK", "ENTITY"], start=11):
        cnt = type_counts.get(tkey, 0)
        pct = f"{cnt / len(assets) * 100:.1f}%" if assets else "0.0%"
        c1 = ws_dash.cell(row=idx, column=1, value=TYPE_LABELS.get(tkey, tkey))
        c2 = ws_dash.cell(row=idx, column=2, value=cnt)
        c3 = ws_dash.cell(row=idx, column=3, value=pct)
        for c in (c1, c2, c3):
            c.font = body_font
            c.border = cell_border
        c1.fill = badge_fills.get(tkey, zebra_fill)
        c2.alignment = Alignment(horizontal="center", vertical="center")
        c3.alignment = Alignment(horizontal="center", vertical="center")

    domain_counts = Counter(str(a.get("domain") or "") for a in assets)
    for idx, (dom, cnt) in enumerate(domain_counts.most_common(), start=11):
        c5 = ws_dash.cell(row=idx, column=5, value=dom)
        c6 = ws_dash.cell(row=idx, column=6, value=cnt)
        c5.font = body_font
        c6.font = body_font
        c5.border = cell_border
        c6.border = cell_border
        c6.alignment = Alignment(horizontal="center", vertical="center")

    for col_letter, width in [("A", 24), ("B", 18), ("C", 18), ("D", 28), ("E", 28), ("F", 22)]:
        ws_dash.column_dimensions[col_letter].width = width

    # ================= Sheet 2: 数据资产台账 =================
    ws_ledger = wb.create_sheet("数据资产台账")
    ledger_headers = [
        "资产ID",
        "状态",
        "原语类型",
        "业务域",
        "价值等级",
        "密级",
        "置信度",
        "资产标题",
        "一句话核心结论",
        "核心内容明细",
        "适用边界与注意事项",
        "生效日期",
        "关联实体",
        "标签",
        "关联资产",
        "替代旧资产",
        "溯源条数",
        "主溯源出处", "时效状态", "有效至（含）", "上次复核", "建议复核日", "负责人",
    ]
    ws_ledger.append(ledger_headers)
    style_header_row(ws_ledger, 1, len(ledger_headers))
    ws_ledger.freeze_panes = "B2"
    holds = dependency_holds(assets, lock_data)

    for r_idx, a in enumerate(assets, start=2):
        evs = a.get("evidence") or []
        first_src = ""
        if evs:
            sid0 = str(evs[0].get("source_id") or "")
            orig0 = src_by_id.get(sid0, {}).get("relative_path", sid0)
            first_src = f"{sid0} ({orig0})"
        life = lifecycle(a)
        row_vals = [
            str(a.get("asset_id") or ""),
            STATUS_LABELS.get(str(a.get("status") or ""), str(a.get("status") or "")),
            TYPE_LABELS.get(str(a.get("type") or ""), str(a.get("type") or "")),
            str(a.get("domain") or ""),
            f"Tier {a.get('value_tier', '')}",
            CONF_LABELS.get(str(a.get("confidentiality") or ""), str(a.get("confidentiality") or "")),
            str(a.get("confidence") or ""),
            str(a.get("title") or ""),
            str(a.get("summary") or ""),
            str(a.get("_core_content") or ""),
            str(a.get("_boundary_notes") or ""),
            str(a.get("valid_from") or ""),
            ", ".join(str(x) for x in (a.get("entities") or [])),
            ", ".join(str(x) for x in (a.get("tags") or [])),
            ", ".join(str(x) for x in (a.get("related_assets") or [])),
            ", ".join(str(x) for x in (a.get("supersedes") or [])),
            len(evs),
            first_src, LABELS["dependency_hold" if a["asset_id"] in holds else life["state"]],
            life["valid_until"], str(a.get("reviewed_on") or ""),
            life["review_due"], str(a.get("owner") or ""),
        ]
        ws_ledger.append(row_vals)
        is_zebra = r_idx % 2 == 1
        st_raw = str(a.get("status") or "")
        for c_idx in range(1, len(ledger_headers) + 1):
            cell = ws_ledger.cell(row=r_idx, column=c_idx)
            cell.border = cell_border
            cell.font = muted_font if st_raw == "deprecated" else (bold_font if c_idx in (1, 8) else body_font)
            cell.alignment = Alignment(
                horizontal="center" if c_idx in (1, 2, 3, 5, 6, 7, 12, 17) else "left",
                vertical="top",
                wrap_text=True,
            )
            if is_zebra:
                cell.fill = zebra_fill
        # Semantic badge colors
        if st_raw in badge_fills:
            ws_ledger.cell(row=r_idx, column=2).fill = badge_fills[st_raw]
        if str(a.get("type")) in badge_fills:
            ws_ledger.cell(row=r_idx, column=3).fill = badge_fills[str(a.get("type"))]
        if str(a.get("value_tier")) in badge_fills:
            ws_ledger.cell(row=r_idx, column=5).fill = badge_fills[str(a.get("value_tier"))]
        if str(a.get("confidentiality")) in badge_fills:
            ws_ledger.cell(row=r_idx, column=6).fill = badge_fills[str(a.get("confidentiality"))]

        max_lines = max(
            len(str(a.get("_core_content") or "").splitlines()),
            int(len(str(a.get("_core_content") or "")) / 34) + 1,
            2,
        )
        ws_ledger.row_dimensions[r_idx].height = min(max(max_lines * 16, 30), 160)

    ws_ledger.auto_filter.ref = f"A1:{get_column_letter(len(ledger_headers))}{max(len(assets) + 1, 2)}"
    ledger_widths = [18, 12, 18, 22, 10, 12, 10, 32, 38, 48, 34, 13, 22, 20, 18, 18, 10, 28, 16, 18, 16, 16, 20]
    for i, w in enumerate(ledger_widths, start=1):
        ws_ledger.column_dimensions[get_column_letter(i)].width = w

    # ================= Sheet 3: 证据溯源明细 =================
    ws_ev = wb.create_sheet("证据溯源明细")
    ev_headers = ["资产ID", "资产标题", "源文件ID", "原始文件路径", "源文件SHA-256(前16位)", "精准定位", "原文摘录(已机检验真)", "作者/发言人", "日期"]
    ws_ev.append(ev_headers)
    style_header_row(ws_ev, 1, len(ev_headers))
    ws_ev.freeze_panes = "B2"

    ev_row_idx = 2
    for a in assets:
        for ev in a.get("evidence") or []:
            sid = str(ev.get("source_id") or "")
            orig_path = src_by_id.get(sid, {}).get("relative_path", "")
            ws_ev.append(
                [
                    str(a.get("asset_id") or ""),
                    str(a.get("title") or ""),
                    sid,
                    orig_path,
                    str(ev.get("source_sha256") or "")[:16],
                    str(ev.get("location") or ""),
                    str(ev.get("quote") or ""),
                    str(ev.get("author_or_speaker") or ""),
                    str(ev.get("date") or ""),
                ]
            )
            for c_idx in range(1, len(ev_headers) + 1):
                cell = ws_ev.cell(row=ev_row_idx, column=c_idx)
                cell.border = cell_border
                cell.font = bold_font if c_idx == 1 else body_font
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if ev_row_idx % 2 == 1:
                    cell.fill = zebra_fill
            ws_ev.row_dimensions[ev_row_idx].height = 36
            ev_row_idx += 1

    ws_ev.auto_filter.ref = f"A1:{get_column_letter(len(ev_headers))}{max(ev_row_idx - 1, 2)}"
    for i, w in enumerate([18, 30, 12, 30, 20, 32, 52, 16, 13], start=1):
        ws_ev.column_dimensions[get_column_letter(i)].width = w

    # ================= Sheet 4: 冲突待裁决表 =================
    ws_conf = wb.create_sheet("冲突待裁决表")
    conf_headers = ["资产ID", "冲突对手ID", "业务域", "标题", "本方核心结论", "本方原文摘录与出处", "冲突说明", "业务Owner裁决意见(待填)"]
    ws_conf.append(conf_headers)
    style_header_row(ws_conf, 1, len(conf_headers))
    ws_conf.freeze_panes = "B2"

    conf_assets = [a for a in assets if a.get("status") == "conflicted"]
    for idx, a in enumerate(conf_assets, start=2):
        evs = a.get("evidence") or []
        quote_info = f"「{evs[0].get('quote', '')}」 ({evs[0].get('source_id', '')} / {evs[0].get('date', '')})" if evs else ""
        ws_conf.append(
            [
                str(a.get("asset_id") or ""),
                ", ".join(str(x) for x in (a.get("conflicts_with") or [])),
                str(a.get("domain") or ""),
                str(a.get("title") or ""),
                str(a.get("summary") or ""),
                quote_info,
                str(a.get("conflict_note") or "请核对两边出处并确定现行权威口径"),
                "",
            ]
        )
        for c_idx in range(1, len(conf_headers) + 1):
            cell = ws_conf.cell(row=idx, column=c_idx)
            cell.border = cell_border
            cell.font = bold_font if c_idx in (1, 2) else body_font
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.fill = PatternFill("solid", fgColor="FFFBEB") if c_idx == 8 else badge_fills["conflicted"]
        ws_conf.row_dimensions[idx].height = 48

    if not conf_assets:
        ws_conf.append(["(无未裁决冲突)", "", "", "", "", "", "", ""])
    for i, w in enumerate([18, 18, 22, 30, 36, 44, 34, 28], start=1):
        ws_conf.column_dimensions[get_column_letter(i)].width = w

    # ================= Sheet 5: 弃置噪音账本 =================
    ws_disc = wb.create_sheet("弃置噪音账本")
    disc_headers = ["来源ID / 文件", "原始相对路径", "弃置分类", "丢弃原因说明"]
    ws_disc.append(disc_headers)
    style_header_row(ws_disc, 1, len(disc_headers))
    ws_disc.freeze_panes = "A2"

    d_row = 2
    for d in manifest.get("exact_duplicates", []):
        ws_disc.append(
            [
                f"DUP→{d.get('duplicate_of', '')}",
                str(d.get("relative_path") or ""),
                "exact_duplicate_sha256",
                f"与 {d.get('duplicate_of', '')} 文件字节完全一致（SHA-256 精确去重）",
            ]
        )
        d_row += 1
    for item in discards:
        if item.get("_parse_error"):
            continue
        ws_disc.append(
            [
                str(item.get("source_id") or "-"),
                str(item.get("original_path") or ""),
                str(item.get("category") or "noise"),
                str(item.get("reason") or ""),
            ]
        )
        d_row += 1
    for u in manifest.get("skipped_unsupported", []):
        ws_disc.append(
            [
                "SKIPPED",
                str(u.get("relative_path") or ""),
                "unsupported_format",
                f"当前阶段未启用该格式解析（{u.get('extension', '')}）",
            ]
        )
        d_row += 1

    for r_i in range(2, d_row):
        for c_i in range(1, 5):
            cell = ws_disc.cell(row=r_i, column=c_i)
            cell.border = cell_border
            cell.font = body_font
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if r_i % 2 == 1:
                cell.fill = zebra_fill
        ws_disc.row_dimensions[r_i].height = 24
    for i, w in enumerate([18, 36, 24, 58], start=1):
        ws_disc.column_dimensions[get_column_letter(i)].width = w

    wb.save(str(out_path))
    return out_path


def compile_markdown(
    workspace_dir: Path,
    assets: List[Dict[str, Any]],
    manifest: Dict[str, Any],
    discards: List[Dict[str, Any]],
    gate_report: Dict[str, Any],
    lock_data: Dict[str, Any],
) -> Path:
    vault_dir = workspace_dir / "output" / "markdown_vault"
    assets_root = vault_dir / "assets"
    holds = dependency_holds(assets, lock_data)
    assets_root.mkdir(parents=True, exist_ok=True)

    company_id = str(lock_data.get("company_id") or "company")
    company_name = str(lock_data.get("company_name") or company_id)
    src_by_id = {s["source_id"]: s for s in manifest.get("sources", [])}
    m_stats = manifest.get("stats", {})
    g_metrics = gate_report.get("metrics", {})
    gate_sig = sha256_file(workspace_dir / "validation" / "asset_gate_report.json")[:16]

    # Map each asset_id to its vault relative path for bidirectional links
    asset_rel_path: Dict[str, str] = {}
    for a in assets:
        aid = str(a["asset_id"])
        dom_dir = safe_filename(str(a.get("domain") or "general").replace("/", "__"))
        asset_rel_path[aid] = f"assets/{dom_dir}/{aid}.md"

    # 1. Write individual clean Markdown asset records
    for a in assets:
        aid = str(a["asset_id"])
        rel = asset_rel_path[aid]
        out_file = vault_dir / rel
        out_file.parent.mkdir(parents=True, exist_ok=True)

        def fmt_links(ids: List[Any], from_depth: int = 2) -> str:
            if not ids:
                return "无"
            prefix = "../" * from_depth
            parts = []
            for x in ids:
                xs = str(x)
                if xs in asset_rel_path:
                    parts.append(f"[`{xs}`]({prefix}{asset_rel_path[xs]})")
                else:
                    parts.append(f"`{xs}`")
            return ", ".join(parts)

        lines = [
            f"# {aid}：{a.get('title', '')}",
            "",
            f"> **核心结论**：{a.get('summary', '')}",
            "",
            "| 属性 | 值 | 属性 | 值 |",
            "|---|---|---|---|",
            f"| **原语类型** | `{a.get('type')}` | **业务域** | `{a.get('domain')}` |",
            f"| **状态** | **{STATUS_LABELS.get(str(a.get('status')), str(a.get('status')))}** (`{a.get('status')}`) | **价值等级** | `Tier {a.get('value_tier')}` |",
            f"| **密级** | `{a.get('confidentiality')}` | **置信度** | `{a.get('confidence')}` |",
            f"| **时效状态** | {LABELS['dependency_hold' if aid in holds else lifecycle(a)['state']]} | **有效至（含）** | {a.get('valid_until') or '未设置'} |",
            f"| **负责人** | {a.get('owner') or '未指定'} | **建议复核日** | {lifecycle(a)['review_due']} |",
            f"| **生效日期** | `{a.get('valid_from')}` | **实体** | {', '.join(f'`{e}`' for e in (a.get('entities') or [])) or '无'} |",
            f"| **关联资产** | {fmt_links(a.get('related_assets') or [])} | **替代旧资产** | {fmt_links(a.get('supersedes') or [])} |",
        ]
        if a.get("status") == "conflicted":
            lines += [
                "",
                f"> **⚠️ 存在未裁决冲突**：与 {fmt_links(a.get('conflicts_with') or [])} 冲突 —— {a.get('conflict_note') or '待业务负责人确认权威口径。'}",
            ]

        lines += [
            "",
            "## 核心内容",
            "",
            str(a.get("_core_content") or ""),
        ]
        if a.get("_boundary_notes"):
            lines += [
                "",
                "## 适用边界与注意事项",
                "",
                str(a.get("_boundary_notes")),
            ]

        lines += ["", "## 证据溯源（100% 机检验真）", ""]
        for idx, ev in enumerate(a.get("evidence") or [], start=1):
            sid = str(ev.get("source_id") or "")
            orig = src_by_id.get(sid, {}).get("relative_path", sid)
            lines.append(
                f"{idx}. **{sid}** (`{orig}` · `{ev.get('location', '')}` · "
                f"{ev.get('author_or_speaker') or '未知'} · {ev.get('date') or '-'})"
            )
            lines.append(f"   > 「{ev.get('quote', '')}」")
            lines.append(f"   - SHA-256: `{str(ev.get('source_sha256') or '')[:16]}...`")

        out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 2. INDEX_BY_DOMAIN.md
    by_domain: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a in assets:
        by_domain[str(a.get("domain") or "general")].append(a)

    dom_lines = [f"# {company_name} — 按业务域索引（Data Asset Records）", ""]
    for dom in sorted(by_domain.keys()):
        dom_lines += [
            f"## 业务域：`{dom}`（{len(by_domain[dom])} 条）",
            "",
            "| 资产ID | 类型 | 等级 | 状态 | 密级 | 一句话核心结论 | 生效日期 |",
            "|---|---|---|---|---|---|---|",
        ]
        for a in by_domain[dom]:
            aid = str(a["asset_id"])
            dom_lines.append(
                f"| [{aid}]({asset_rel_path[aid]}) | `{a.get('type')}` | `Tier {a.get('value_tier')}` "
                f"| {STATUS_LABELS.get(str(a.get('status')), '')} | `{a.get('confidentiality')}` "
                f"| {str(a.get('summary') or '').replace('|', '/')} | `{a.get('valid_from')}` |"
            )
        dom_lines.append("")
    (vault_dir / "INDEX_BY_DOMAIN.md").write_text("\n".join(dom_lines), encoding="utf-8")

    # 3. INDEX_BY_TYPE.md
    by_type: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a in assets:
        by_type[str(a.get("type") or "")].append(a)

    type_lines = [f"# {company_name} — 按六大原语类型索引", ""]
    for tkey in ["FACT", "DECISION", "SOP", "PITFALL", "PLAYBOOK", "ENTITY"]:
        group = by_type.get(tkey, [])
        type_lines += [
            f"## {TYPE_LABELS[tkey]}（{len(group)} 条）",
            "",
        ]
        if not group:
            type_lines += ["_(暂无此类型资产)_", ""]
            continue
        type_lines += [
            "| 资产ID | 业务域 | 等级 | 状态 | 标题 | 核心结论 |",
            "|---|---|---|---|---|---|",
        ]
        for a in group:
            aid = str(a["asset_id"])
            type_lines.append(
                f"| [{aid}]({asset_rel_path[aid]}) | `{a.get('domain')}` | `Tier {a.get('value_tier')}` "
                f"| {STATUS_LABELS.get(str(a.get('status')), '')} "
                f"| {str(a.get('title') or '').replace('|', '/')} "
                f"| {str(a.get('summary') or '').replace('|', '/')} |"
            )
        type_lines.append("")
    (vault_dir / "INDEX_BY_TYPE.md").write_text("\n".join(type_lines), encoding="utf-8")

    # 4. CONFLICTS.md
    conf_assets = [a for a in assets if a.get("status") == "conflicted"]
    conf_lines = [
        f"# {company_name} — 冲突待裁决清单（Conflict Register）",
        "",
        "> 以下资产来自不同权威数据源但结论相互矛盾，系统已按纪律暂停自动拍板，请业务负责人核对原文后确定最终生效口径。",
        "",
    ]
    if not conf_assets:
        conf_lines.append("当前无未裁决冲突。")
    else:
        conf_lines += [
            "| 资产ID | 冲突对手 | 业务域 | 核心主张 | 原文摘录与出处 | 冲突说明 |",
            "|---|---|---|---|---|---|",
        ]
        for a in conf_assets:
            aid = str(a["asset_id"])
            evs = a.get("evidence") or []
            q = f"「{evs[0].get('quote', '')}」 (`{evs[0].get('source_id', '')}`)" if evs else ""
            peers = ", ".join(f"[{p}]({asset_rel_path.get(str(p), '')})" for p in (a.get("conflicts_with") or []))
            conf_lines.append(
                f"| [{aid}]({asset_rel_path[aid]}) | {peers} | `{a.get('domain')}` "
                f"| {str(a.get('summary') or '').replace('|', '/')} | {q.replace('|', '/')} "
                f"| {str(a.get('conflict_note') or '').replace('|', '/')} |"
            )
    (vault_dir / "CONFLICTS.md").write_text("\n".join(conf_lines) + "\n", encoding="utf-8")

    # 5. DISCARD_LEDGER.md
    disc_lines = [
        f"# {company_name} — 弃置噪音与去重审计账本",
        "",
        "| 来源ID / 标记 | 原始相对路径 | 分类 | 原因说明 |",
        "|---|---|---|---|",
    ]
    for d in manifest.get("exact_duplicates", []):
        disc_lines.append(
            f"| `DUP→{d.get('duplicate_of', '')}` | `{d.get('relative_path', '')}` | `exact_duplicate` | 与 {d.get('duplicate_of', '')} 字节完全一致 |"
        )
    for item in discards:
        if item.get("_parse_error"):
            continue
        disc_lines.append(
            f"| `{item.get('source_id', '-')}` | `{item.get('original_path', '')}` "
            f"| `{item.get('category', 'noise')}` | {str(item.get('reason', '')).replace('|', '/')} |"
        )
    for u in manifest.get("skipped_unsupported", []):
        disc_lines.append(
            f"| `SKIPPED` | `{u.get('relative_path', '')}` | `unsupported_format` | 未启用格式 `{u.get('extension', '')}` |"
        )
    (vault_dir / "DISCARD_LEDGER.md").write_text("\n".join(disc_lines) + "\n", encoding="utf-8")

    # 6. README.md
    active_cnt = sum(1 for a in assets if a.get("status") == "active")
    deprecated_cnt = sum(1 for a in assets if a.get("status") == "deprecated")
    readme_lines = [
        f"# {company_name} — 企业数据资产知识库（Markdown Vault）",
        "",
        f"- **运行批次**：`{lock_data.get('run_id', '-')}` | **编译时间**：`{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}`",
        f"- **门禁验签状态**：`PASSED`（Gate SHA-256: `{gate_sig}`）| **证据溯源验真率**：`{g_metrics.get('evidence_grounding_rate_pct', 0)}%`",
        "",
        "## 沉淀漏斗总览",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        f"| 扫描原始文件总数 | {m_stats.get('scanned_raw_files', 0)} |",
        f"| 精确去重剔除（SHA-256） | {m_stats.get('exact_duplicates_skipped', 0)} |",
        f"| 有效归一化源文件 | {m_stats.get('active_unique_sources', 0)} |",
        f"| 沉淀正式资产总数 | **{len(assets)}**（生效 {active_cnt} · 冲突待裁决 {len(conf_assets)} · 已废止 {deprecated_cnt}） |",
        f"| 弃置噪音条目 | {len(discards)} |",
        "",
        "## 快速导航",
        "",
        "- [按业务域索引（INDEX_BY_DOMAIN.md）](INDEX_BY_DOMAIN.md)",
        "- [按六大原语类型索引（INDEX_BY_TYPE.md）](INDEX_BY_TYPE.md)",
        f"- [冲突待裁决清单（CONFLICTS.md）](CONFLICTS.md) — 当前待裁决 **{len(conf_assets)}** 条",
        f"- [弃置噪音与去重账本（DISCARD_LEDGER.md）](DISCARD_LEDGER.md)",
        "",
        "## 核心资产（Tier S）速览",
        "",
        "| 资产ID | 类型 | 业务域 | 状态 | 一句话核心结论 |",
        "|---|---|---|---|---|",
    ]
    for a in assets:
        if a.get("value_tier") != "S":
            continue
        aid = str(a["asset_id"])
        readme_lines.append(
            f"| [{aid}]({asset_rel_path[aid]}) | `{a.get('type')}` | `{a.get('domain')}` "
            f"| {STATUS_LABELS.get(str(a.get('status')), '')} | {str(a.get('summary') or '').replace('|', '/')} |"
        )
    (vault_dir / "README.md").write_text("\n".join(readme_lines) + "\n", encoding="utf-8")
    return vault_dir


CONF_RANK = {
    "L1_PUBLIC": 1,
    "L2_INTERNAL": 2,
    "L3_CONFIDENTIAL": 3,
}


def _effective_level(requested: str, lock: Dict[str, Any]) -> str:
    ceiling = (lock.get("dlp_hard_rules") or {}).get("max_public_level", requested)
    if requested not in CONF_RANK or ceiling not in CONF_RANK:
        raise ValueError("Invalid confidentiality ceiling")
    return min((requested, ceiling), key=CONF_RANK.__getitem__)


def _filter_publishable_assets(
    assets: List[Dict[str, Any]], lock: Dict[str, Any], max_confidentiality: str,
    domain_filter: str, pending_topics: List[str] | None = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Apply the same publishing policy to RAG, manuals and pending topic labels."""
    max_rank = CONF_RANK[_effective_level(max_confidentiality, lock)]
    holds = dependency_holds(assets, lock)
    min_tier = (lock.get("value_gate") or {}).get("min_tier_to_publish", "A")
    if min_tier not in ("A", "S"):
        raise ValueError("Invalid min_tier_to_publish")
    kept = []
    skipped = {"deprecated": 0, "conflicted": 0, "draft": 0, "over_confidentiality": 0,
               "below_tier": 0, "other_domain": 0}
    for a in assets:
        if domain_filter and a["domain"] != domain_filter:
            skipped["other_domain"] += 1
        elif CONF_RANK[a["confidentiality"]] > max_rank:
            skipped["over_confidentiality"] += 1
        elif a["value_tier"] not in (min_tier, "S"):
            skipped["below_tier"] += 1
        elif a["asset_id"] in holds:
            skipped["dependency_hold"] = skipped.get("dependency_hold", 0) + 1
        elif (state := publication_state(a, lock)) != "current":
            skipped[state] = skipped.get(state, 0) + 1
            if state == "conflicted" and pending_topics is not None:
                pending_topics.extend(str(t) for t in a.get("tags") or [])
        else:
            kept.append(a)
    # Include the effective deadline so an installed Skill can retire a card without recompiling.
    strict = (lock.get("value_gate") or {}).get("block_overdue", False)
    result = []
    for card in kept:
        life = lifecycle(card)
        end = life["valid_until"]
        if strict:
            end = min(end or life["review_due"], life["review_due"])
        result.append({**card, "_publish_until": end, "_review_due": life["review_due"]})
    return result, skipped


def compile_rag_jsonl(
    workspace_dir: Path,
    assets: List[Dict[str, Any]],
    manifest: Dict[str, Any],
    gate_report: Dict[str, Any],
    lock_data: Dict[str, Any],
    max_confidentiality: str = "L2_INTERNAL",
    domain_filter: str = "",
) -> Tuple[Path, int, Dict[str, int]]:
    """Compile active, verified assets into RAG-ready JSONL with rich metadata filters."""
    output_dir = workspace_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    company_id = safe_filename(str(lock_data.get("company_id") or "company"))
    out_path = output_dir / f"{company_id}_rag_chunks.jsonl"

    src_by_id = {s["source_id"]: s for s in manifest.get("sources", [])}
    gate_sig = sha256_file(workspace_dir / "validation" / "asset_gate_report.json")[:16]
    kept, skipped = _filter_publishable_assets(assets, lock_data, max_confidentiality, domain_filter)
    published_ids = {a["asset_id"] for a in kept}

    lines: List[str] = []
    for a in kept:
        aid = str(a.get("asset_id") or "")
        evs = a.get("evidence") or []
        ev_sources = [str(e.get("source_id") or "") for e in evs]
        ev_files = [src_by_id.get(sid, {}).get("relative_path", sid) for sid in ev_sources]
        text_parts = [
            f"# {a.get('title', '')}",
            f"核心结论：{a.get('summary', '')}",
            f"核心内容：\n{a.get('_core_content', '')}",
        ]
        if a.get("_boundary_notes"):
            text_parts.append(f"适用边界与注意事项：\n{a.get('_boundary_notes')}")

        chunk = {
            "doc_id": aid,
            "company_id": str(a.get("company_id") or company_id),
            "title": str(a.get("title") or ""),
            "summary": str(a.get("summary") or ""),
            "text": "\n\n".join(text_parts),
            "metadata": {
                "asset_id": aid,
                "type": str(a.get("type") or ""),
                "domain": str(a.get("domain") or ""),
                "value_tier": str(a.get("value_tier") or ""),
                "confidentiality": str(a.get("confidentiality") or ""),
                "confidence": str(a.get("confidence") or ""),
                "valid_from": str(a.get("valid_from") or ""),
                "valid_until": str(a.get("valid_until") or ""),
                "publish_until": a["_publish_until"],
                "review_due": a["_review_due"],
                "status": "active",
                "tags": list(a.get("tags") or []),
                "entities": list(a.get("entities") or []),
                "related_assets": [aid for aid in a.get("related_assets") or [] if aid in published_ids],
                "evidence_sources": ev_sources,
                "evidence_files": ev_files,
                "gate_sha256": gate_sig,
            },
        }
        lines.append(json.dumps(chunk, ensure_ascii=False))

    with tempfile.TemporaryDirectory(dir=workspace_dir) as tmp:
        draft = Path(tmp) / out_path.name
        draft.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        draft.replace(out_path)
    return out_path, len(kept), skipped


GENERATED_SEARCH_SCRIPT = r'''#!/usr/bin/env python3
"""Zero-dependency local Okapi BM25 retriever bundled inside this auto-compiled company Skill."""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List


def tokenize(text: str) -> List[str]:
    text = text.lower()
    toks = re.findall(r"[a-z0-9][a-z0-9_\-\.]{1,}", text)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        toks.extend(list(run))
        toks.extend(run[i : i + 2] for i in range(len(run) - 1))
    return toks


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="Search compiled company experience assets offline via BM25.")
    parser.add_argument("--query", required=True, help="Search keywords / problem description")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--type", default="", help="Optional filter: FACT|DECISION|SOP|PITFALL|PLAYBOOK|ENTITY")
    args = parser.parse_args()

    idx_path = Path(__file__).resolve().parent.parent / "references" / "knowledge_index.json"
    pending = json.loads(idx_path.with_name("pending_topics.json").read_text(encoding="utf-8"))
    query = args.query.casefold()
    words = set(tokenize(query))
    if any(t in words if t.isascii() else t in query for t in pending):
        print("[PENDING] 该口径待裁决，请联系业务负责人在审核台确认，暂不可据此承诺。")
        return
    docs: List[Dict[str, Any]] = json.loads(idx_path.read_text(encoding="utf-8"))
    today = datetime.now(timezone.utc).date().isoformat()
    docs = [d for d in docs if d["valid_from"] <= today and
            (not d["publish_until"] or today <= d["publish_until"])]
    if args.type:
        docs = [d for d in docs if d.get("type", "").upper() == args.type.upper()]
    if not docs:
        print("[EMPTY] No matching company assets found.")
        return

    q_toks = words
    doc_toks = [tokenize(f"{d['title']} {d['title']} {d['summary']} {' '.join(d.get('tags', []))} {d['text']}") for d in docs]
    n = len(docs)
    avgdl = sum(len(t) for t in doc_toks) / max(n, 1)
    df: Counter = Counter()
    for t in doc_toks:
        for w in set(t):
            df[w] += 1

    scored = []
    for d, toks in zip(docs, doc_toks):
        tf = Counter(toks)
        if not any(len(w) >= 2 and w in tf for w in q_toks):
            continue
        dl = len(toks) or 1
        s = 0.0
        for w in q_toks:
            f = tf.get(w, 0)
            if f == 0:
                continue
            idf = math.log(1.0 + (n - df[w] + 0.5) / (df[w] + 0.5))
            s += idf * (f * 2.5) / (f + 1.5 * (0.25 + 0.75 * dl / avgdl))
        if s > 0:
            scored.append((s, d))

    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        print("[EMPTY] 未找到生效口径，请向业务负责人核实。")
    for score, d in scored[: args.top_k]:
        print(f"[{d['asset_id']} | {d['type']} | {d['domain']}] (score={score:.2f}) {d['title']}")
        print(f"  结论: {d['summary']}")
        print(f"  详情: references/{d['ref_file']}")


if __name__ == "__main__":
    main()
'''


def compile_business_skill(
    workspace_dir: Path,
    assets: List[Dict[str, Any]],
    manifest: Dict[str, Any],
    gate_report: Dict[str, Any],
    lock_data: Dict[str, Any],
    max_confidentiality: str = "L2_INTERNAL",
    domain_filter: str = "",
) -> Tuple[Path, int, Dict[str, int]]:
    """Compile verified active enterprise assets into a standalone executable Agent Skill package."""
    company_id = safe_filename(str(lock_data.get("company_id") or "company")).lower().replace("_", "-")
    company_name = str(lock_data.get("company_name") or company_id)
    gate_sig = sha256_file(workspace_dir / "validation" / "asset_gate_report.json")[:16]
    src_by_id = {s["source_id"]: s for s in manifest.get("sources", [])}

    max_confidentiality = _effective_level(max_confidentiality, lock_data)
    pending_topics: List[str] = []
    kept, skipped = _filter_publishable_assets(assets, lock_data, max_confidentiality, domain_filter, pending_topics)
    suffix = f"-{safe_filename(domain_filter.replace('/', '-'))}" if domain_filter else ""
    skill_slug = f"{company_id}{suffix}-playbook-skill"
    skill_root = workspace_dir / "output" / "business_skills" / skill_slug
    skill_root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=workspace_dir) as tmp:
        draft = Path(tmp) / skill_slug
        _write_skill(draft, company_id, company_name, gate_sig, src_by_id, kept, pending_topics, max_confidentiality)
        refs = draft / "references"
        entries = json.loads((refs / "knowledge_index.json").read_text(encoding="utf-8"))
        if ({e["asset_id"] for e in entries} != {a["asset_id"] for a in kept}
                or {e["ref_file"] for e in entries} != {p.name for p in refs.glob("*.md")}):
            raise ValueError("Skill index and published manuals disagree")
        # Preserve any local additions outside the delivery tree.
        previous = None
        if skill_root.exists():
            previous = workspace_dir / "staging" / "previous_packages" / uuid.uuid4().hex / skill_slug
            previous.parent.mkdir(parents=True)
            skill_root.rename(previous)
        try:
            draft.rename(skill_root)
        except OSError:
            if previous is not None:
                previous.rename(skill_root)
            raise
    return skill_root, len(kept), skipped


def _write_skill(skill_root: Path, company_id: str, company_name: str, gate_sig: str,
                 src_by_id: Dict[str, Any], kept: List[Dict[str, Any]], pending_topics: List[str],
                 max_confidentiality: str) -> None:
    skill_slug = skill_root.name
    refs_dir = skill_root / "references"
    scripts_dir = skill_root / "scripts"
    refs_dir.mkdir(parents=True, exist_ok=True)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    # Group by domain -> one clean progressive-disclosure reference manual per domain
    by_domain: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_tags: Counter = Counter()
    for a in kept:
        by_domain[str(a.get("domain") or "general")].append(a)
        for t in a.get("tags") or []:
            all_tags[str(t)] += 1

    knowledge_index: List[Dict[str, Any]] = []
    domain_menu_rows: List[str] = []

    for dom in sorted(by_domain.keys()):
        dom_assets = by_domain[dom]
        ref_fname = f"{safe_filename(dom.replace('/', '__'))}.md"
        if (refs_dir / ref_fname).exists():
            raise ValueError(f"Domain filename collision: {dom}")
        t_counts = Counter(str(a.get("type") or "") for a in dom_assets)
        t_desc = ", ".join(f"{k}×{v}" for k, v in sorted(t_counts.items()))
        domain_menu_rows.append(f"| `{dom}` | {len(dom_assets)} ({t_desc}) | [`references/{ref_fname}`](references/{ref_fname}) |")

        ref_lines = [
            f"# {company_name} 领域经验手册：`{dom}`",
            "",
            f"> 由 `corp-asset-forge` 经 SHA-256 门禁验签编译（Gate: `{gate_sig}` · 密级上限: `{max_confidentiality}`）。",
            "",
        ]
        for a in dom_assets:
            aid = str(a.get("asset_id") or "")
            evs = a.get("evidence") or []
            ev_cites = ", ".join(
                f"{e.get('source_id', '')} ({src_by_id.get(str(e.get('source_id', '')), {}).get('relative_path', '')})"
                for e in evs
            )
            ref_lines += [
                f"## [{aid}] {a.get('title', '')}",
                "",
                f"- **类型**：`{a.get('type')}` | **等级**：`Tier {a.get('value_tier')}` | **生效日期**：`{a.get('valid_from')}` | **置信度**：`{a.get('confidence')}`",
                f"- **可引用至（含）** {a['_publish_until'] or '未设置'} · **建议复核日** {a['_review_due']}",
                f"- **一句话结论**：{a.get('summary', '')}",
                "",
                "### 执行指引 / 核心内容",
                str(a.get("_core_content") or ""),
                "",
            ]
            if a.get("_boundary_notes"):
                ref_lines += [
                    "### 边界与红线",
                    str(a.get("_boundary_notes")),
                    "",
                ]
            ref_lines += [
                f"- **验证出处**：{ev_cites}",
                "",
                "---",
                "",
            ]
            knowledge_index.append(
                {
                    "asset_id": aid,
                    "type": str(a.get("type") or ""),
                    "domain": dom,
                    "title": str(a.get("title") or ""),
                    "summary": str(a.get("summary") or ""),
                    "tags": list(a.get("tags") or []),
                    "text": f"{a.get('_core_content', '')}\n{a.get('_boundary_notes', '')}",
                    "ref_file": ref_fname,
                    "valid_from": str(a["valid_from"]),
                    "publish_until": a["_publish_until"],
                    "review_due": a["_review_due"],
                }
            )
        (refs_dir / ref_fname).write_text("\n".join(ref_lines), encoding="utf-8")

    (refs_dir / "knowledge_index.json").write_text(
        json.dumps(knowledge_index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (scripts_dir / "search_knowledge.py").write_text(GENERATED_SEARCH_SCRIPT, encoding="utf-8")

    # Surface top high-priority PITFALL & SOP guardrails right in SKILL.md (Recall First!)
    redlines = [a for a in kept if a.get("type") in ("PITFALL", "DECISION") and a.get("value_tier") == "S"]
    sop_playbooks = [a for a in kept if a.get("type") in ("SOP", "PLAYBOOK")]
    top_tags = ", ".join(t for t, _ in all_tags.most_common(12))

    skill_lines = [
        "---",
        f"name: {skill_slug}",
        "description: >",
        f"  {company_name} verified operational playbooks, SOPs, architecture decisions, and pitfall guardrails.",
        f"  Auto-compiled from evidence-grounded corporate assets (domains: {', '.join(sorted(by_domain.keys()))};",
        f"  topics: {top_tags or 'enterprise operations'}). Use whenever advising on or executing tasks related",
        f"  to {company_name} workflows, specs, incidents, onboarding, or sales playbooks.",
        "metadata:",
        '  standard: "agentskills/v1"',
        f'  company_id: "{company_id}"',
        f'  compiled_from_gate_sha256: "{gate_sig}"',
        f'  max_confidentiality: "{max_confidentiality}"',
        "---",
        "",
        f"# {company_name} 企业经验执行技能（Auto-Compiled Skill）",
        "",
        "## 使用纪律（Progressive Disclosure + Evidence First）",
        "",
        "1. 记住宿主传入的本目录绝对路径为 `SKILL_DIR`（严禁 `cd`）。",
        "2. 回答或执行相关业务任务前，先按下方**领域召回菜单**按需读取对应 `references/*.md`，或运行离线检索脚本：",
        '   ```bash',
        '   python "${SKILL_DIR}/scripts/search_knowledge.py" --query "<你的业务问题关键词>"',
        '   ```',
        "3. 引用任何规范、口径或红线时，务必附带其 `[ASSET_ID]`，严禁超出已验真经验之外自行编造数字或承诺。",
        "4. 引用前必须运行检索，过期条目不得使用。遇到 [PENDING] 或 [EMPTY] 时暂停承诺，提示业务负责人复核。",
        "",
        "## 必守红线与核心决策（Top Pitfalls & Decisions）",
        "",
    ]
    if redlines:
        for r in redlines[:10]:
            skill_lines.append(f"- **`[{r['asset_id']}]` ({r['type']})**（可引用至 {r['_publish_until'] or '未设置'}） {r['summary']}")
    else:
        skill_lines.append("- _(暂无 S 级踩坑/决策红线)_")

    if sop_playbooks:
        skill_lines += ["", "## 标准操作流程与实战打法速查（SOP & Playbooks）", ""]
        for sp in sop_playbooks[:10]:
            skill_lines.append(f"- **`[{sp['asset_id']}]` ({sp['type']})**（可引用至 {sp['_publish_until'] or '未设置'}） {sp['summary']}")

    skill_lines += [
        "",
        "## 领域知识手册召回菜单（按需读取）",
        "",
        "| 业务域 | 收录资产 | 详细手册 |",
        "|---|---|---|",
    ] + domain_menu_rows + [""]

    (skill_root / "SKILL.md").write_text("\n".join(skill_lines), encoding="utf-8")
    # No pending claims, numbers, asset IDs or evidence in the published topic list.
    active_text = "\n".join([*all_tags, *(a["title"] + " " + a["summary"] for a in kept)]).casefold()
    topics = sorted({t.strip().casefold() for t in pending_topics
                     if 2 <= len(t.strip()) <= 48 and t.strip().casefold() not in active_text
                     and not re.search(r"\d", t)})
    (refs_dir / "pending_topics.json").write_text(json.dumps(topics, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Compile verified Asset IR into xlsx, markdown, rag-jsonl, and/or executable business-skill."
    )
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument(
        "--format",
        choices=("xlsx", "markdown", "both", "rag-jsonl", "business-skill", "all"),
        default=None,
        help="Target delivery format (defaults to asset_lock.yaml delivery_format or 'both')",
    )
    parser.add_argument(
        "--max-confidentiality",
        choices=("L1_PUBLIC", "L2_INTERNAL", "L3_CONFIDENTIAL"),
        default="L2_INTERNAL",
        help="Confidentiality ceiling for rag-jsonl and business-skill exports (default: L2_INTERNAL)",
    )
    parser.add_argument("--domain", default="", help="Optional domain slug filter for rag-jsonl / business-skill")
    args = parser.parse_args()

    compile_workspace(Path(args.workspace), args.format, args.max_confidentiality, args.domain)


def compile_workspace(workspace_dir: Path, target_format=None, max_confidentiality="L2_INTERNAL", domain=""):
    gate_report = verify_sha256_gate(workspace_dir)

    lock_path = workspace_dir / "asset_lock.yaml"
    lock_data = load_yaml_file(lock_path) if lock_path.exists() else {}
    target_format = target_format or str(lock_data.get("delivery_format") or "both").lower()
    if target_format not in ("xlsx", "markdown", "both", "rag-jsonl", "business-skill", "all"):
        target_format = "both"

    manifest_path = workspace_dir / "staging" / "source_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    discards = load_jsonl(workspace_dir / "staging" / "discard_ledger.jsonl")
    assets = load_all_assets(workspace_dir)

    print(
        f"[OK] SHA-256 Gate Verified ({len(assets)} IR assets matched). Compiling format='{target_format}'..."
    )
    if target_format in ("xlsx", "both", "all"):
        xlsx_path = compile_xlsx(workspace_dir, assets, manifest, discards, gate_report, lock_data)
        print(f"  -> Excel Ledger compiled:    {xlsx_path}")
    if target_format in ("markdown", "both", "all"):
        md_dir = compile_markdown(workspace_dir, assets, manifest, discards, gate_report, lock_data)
        print(f"  -> Markdown Vault compiled:  {md_dir / 'README.md'}")
    if target_format in ("rag-jsonl", "all"):
        rag_path, rag_cnt, rag_skip = compile_rag_jsonl(
            workspace_dir,
            assets,
            manifest,
            gate_report,
            lock_data,
            max_confidentiality=max_confidentiality,
            domain_filter=domain,
        )
        print(f"  -> RAG JSONL compiled:       {rag_path} (chunks={rag_cnt}, filtered={rag_skip})")
    if target_format in ("business-skill", "all"):
        sk_dir, sk_cnt, sk_skip = compile_business_skill(
            workspace_dir,
            assets,
            manifest,
            gate_report,
            lock_data,
            max_confidentiality=max_confidentiality,
            domain_filter=domain,
        )
        print(f"  -> Business Skill compiled:  {sk_dir / 'SKILL.md'} (assets={sk_cnt}, filtered={sk_skip})")


if __name__ == "__main__":
    main()
