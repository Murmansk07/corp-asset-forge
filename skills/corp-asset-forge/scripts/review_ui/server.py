#!/usr/bin/env python3
"""Sprint 2B: Zero-dependency pure Python stdlib local Web Review & Conflict Console.

Provides:
- Tab 1 (Stage 1 Plan Approval): Visualizes intake/PII stats, editable domains, delivery format
  choice (xlsx / markdown / both), value threshold & DLP toggles -> writes SHA-256 stamped
  `staging/human_approval.json` (physically isolated from `agent_proposal.json`) + `asset_lock.yaml`.
- Tab 2 (Stage 2 Conflict Resolution): Side-by-side comparison of conflicting Asset IR pairs with
  verbatim quotes & sources -> writes SHA-256 stamped `staging/human_resolutions.json` and updates
  `assets/ir/*.md` statuses/supersedes cleanly.

Works 100% offline with zero external JS/CSS/npm dependencies.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common import (  # noqa: E402
    dump_yaml_frontmatter,
    ensure_utf8_stdio,
    load_yaml_file,
    parse_frontmatter,
    sha256_text,
)


def compute_receipt_sha256(payload: Dict[str, Any]) -> str:
    clean = {k: v for k, v in payload.items() if not k.endswith("_sha256")}
    return sha256_text(json.dumps(clean, ensure_ascii=False, sort_keys=True))


def _load_conflict_pairs(workspace_dir: Path) -> List[Dict[str, Any]]:
    ir_dir = workspace_dir / "assets" / "ir"
    if not ir_dir.exists():
        return []
    by_id: Dict[str, Dict[str, Any]] = {}
    for p in sorted(ir_dir.glob("*.md")):
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        aid = str(meta.get("asset_id") or p.stem)
        by_id[aid] = {"meta": meta, "body": body.strip(), "path": p}

    manifest_path = workspace_dir / "staging" / "source_manifest.json"
    src_by_id: Dict[str, Dict[str, Any]] = {}
    if manifest_path.exists():
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        src_by_id = {s["source_id"]: s for s in m.get("sources", [])}

    def summarize_side(aid: str) -> Dict[str, Any]:
        meta = by_id[aid]["meta"]
        evs = meta.get("evidence") or []
        ev0 = evs[0] if evs else {}
        sid = str(ev0.get("source_id") or "")
        return {
            "asset_id": aid,
            "title": str(meta.get("title") or ""),
            "domain": str(meta.get("domain") or ""),
            "type": str(meta.get("type") or ""),
            "valid_from": str(meta.get("valid_from") or ""),
            "summary": str(meta.get("summary") or ""),
            "conflict_note": str(meta.get("conflict_note") or ""),
            "quote": str(ev0.get("quote") or ""),
            "source_id": sid,
            "source_file": src_by_id.get(sid, {}).get("relative_path", sid),
            "author": str(ev0.get("author_or_speaker") or ""),
            "date": str(ev0.get("date") or ""),
        }

    pairs: List[Dict[str, Any]] = []
    seen_pairs: set = set()
    for aid, rec in by_id.items():
        meta = rec["meta"]
        if meta.get("status") != "conflicted":
            continue
        peers = [str(x) for x in (meta.get("conflicts_with") or []) if str(x) in by_id]
        for pid in peers:
            key = tuple(sorted([aid, pid]))
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            pairs.append(
                {
                    "pair_id": f"{key[0]}__{key[1]}",
                    "left": summarize_side(key[0]),
                    "right": summarize_side(key[1]),
                }
            )
    return pairs


def build_ui_state(workspace_dir: Path, default_mode: str = "auto") -> Dict[str, Any]:
    staging = workspace_dir / "staging"
    manifest_path = staging / "source_manifest.json"
    pii_path = staging / "pii_report.json"
    proposal_path = staging / "agent_proposal.json"
    profile_path = workspace_dir / "company_profile.yaml"
    lock_path = workspace_dir / "asset_lock.yaml"
    approval_path = staging / "human_approval.json"
    resolutions_path = staging / "human_resolutions.json"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    pii = json.loads(pii_path.read_text(encoding="utf-8")) if pii_path.exists() else {}
    proposal = json.loads(proposal_path.read_text(encoding="utf-8")) if proposal_path.exists() else {}
    profile = load_yaml_file(profile_path) if profile_path.exists() else {}
    lock = load_yaml_file(lock_path) if lock_path.exists() else {}
    conflicts = _load_conflict_pairs(workspace_dir)

    # Default domains: lock -> proposal -> profile -> sensible starter list
    domains = (
        lock.get("domains_allowed")
        or proposal.get("domains_allowed")
        or [d["slug"] for d in (profile.get("domains") or []) if isinstance(d, dict) and d.get("slug")]
        or ["product/specs", "engineering/architecture", "engineering/incident", "delivery/onboarding", "sales/playbook"]
    )
    company_id = str(lock.get("company_id") or proposal.get("company_id") or profile.get("company_id") or "company")
    company_name = str(lock.get("company_name") or proposal.get("company_name") or profile.get("company_name") or company_id)
    delivery_format = str(
        lock.get("delivery_format")
        or proposal.get("delivery_format")
        or (profile.get("dlp_policy") or {}).get("default_delivery_format")
        or "both"
    )
    min_tier = str((lock.get("value_gate") or {}).get("min_tier_to_publish") or proposal.get("min_tier_to_publish") or "A")
    lock_dlp = lock.get("dlp_hard_rules") or {}
    prof_dlp = profile.get("dlp_policy") or {}
    dlp_mode = str(
        lock_dlp.get("dlp_mode")
        or ("preserve" if ("block_unmasked_pii" in lock_dlp and not lock_dlp["block_unmasked_pii"]) else "")
        or ("preserve" if ("redact_pii_before_llm" in prof_dlp and not prof_dlp["redact_pii_before_llm"]) else "")
        or "redact"
    )
    mask_customers = bool(prof_dlp.get("mask_customer_names", False))

    lock_model = lock.get("model_policy") or {}
    extraction_model = str(lock_model.get("extraction_model") or proposal.get("extraction_model") or "host_default")
    ocr_engine = str(lock_model.get("ocr_engine") or proposal.get("ocr_engine") or ("host_vision" if manifest.get("ocr_needed_sources") else "none"))

    active_tab = default_mode
    if active_tab == "auto":
        active_tab = "conflicts" if conflicts else "plan"

    return {
        "workspace": str(workspace_dir.resolve()),
        "active_tab": active_tab,
        "company_id": company_id,
        "company_name": company_name,
        "run_id": str(lock.get("run_id") or proposal.get("run_id") or f"RUN-{datetime.now(timezone.utc).strftime('%Y%m%d')}-01"),
        "intake_stats": manifest.get("stats", {}),
        "ocr_needed_sources": manifest.get("ocr_needed_sources", []),
        "version_chains": manifest.get("version_chains", []),
        "pii_summary": {
            "total_pii_detected": pii.get("total_pii_detected", pii.get("total_pii_redacted", 0)),
            "total_pii_redacted": pii.get("total_pii_redacted", 0),
            "by_type": pii.get("by_type", {}),
            "l3_advisory_files": pii.get("l3_advisory_files", []),
        },
        "plan_defaults": {
            "delivery_format": delivery_format,
            "domains_allowed": domains,
            "min_tier_to_publish": min_tier,
            "dlp_mode": dlp_mode,
            "extraction_model": extraction_model,
            "ocr_engine": ocr_engine,
            "mask_customer_names": mask_customers,
            "custom_forbidden": "\n".join(
                str(x) for x in ((lock.get("dlp_hard_rules") or {}).get("forbidden") or [])
            ),
        },
        "existing_approval": json.loads(approval_path.read_text(encoding="utf-8")) if approval_path.exists() else None,
        "existing_resolutions": json.loads(resolutions_path.read_text(encoding="utf-8")) if resolutions_path.exists() else None,
        "conflicts": conflicts,
    }


def apply_plan_approval(workspace_dir: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    staging = workspace_dir / "staging"
    staging.mkdir(parents=True, exist_ok=True)

    delivery_format = str(payload.get("delivery_format") or "both").lower()
    if delivery_format not in ("xlsx", "markdown", "both", "rag-jsonl", "business-skill", "all"):
        raise ValueError(f"Invalid delivery_format: {delivery_format}")

    domains = [str(d).strip() for d in (payload.get("domains_allowed") or []) if str(d).strip()]
    if not domains:
        raise ValueError("domains_allowed must contain at least one domain slug")

    min_tier = str(payload.get("min_tier_to_publish") or "A").upper()
    if min_tier not in ("S", "A"):
        raise ValueError("min_tier_to_publish must be 'S' or 'A'")

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    company_id = str(payload.get("company_id") or "company").strip()
    company_name = str(payload.get("company_name") or company_id).strip()
    run_id = str(payload.get("run_id") or f"RUN-{datetime.now(timezone.utc).strftime('%Y%m%d')}-01").strip()
    dlp_mode = str(payload.get("dlp_mode") or "redact").lower()
    if dlp_mode not in ("redact", "preserve", "off"):
        raise ValueError(f"Invalid dlp_mode: {dlp_mode}")
    block_pii = dlp_mode == "redact"
    mask_customers = bool(payload.get("mask_customer_names", False)) and block_pii
    forbidden_lines = [
        ln.strip() for ln in str(payload.get("custom_forbidden") or "").splitlines() if ln.strip()
    ]
    if not forbidden_lines:
        forbidden_lines = (
            ["严禁出现真实个人手机号、身份证号、银行卡号、明文私钥或数据库连接串 (policy)"]
            if block_pii
            else ["内部全节点留痕模式：按确认保留原始工作节点信息，严禁未经授权外传 (user)"]
        )

    extraction_model = str(payload.get("extraction_model") or "host_default").strip()
    ocr_engine = str(payload.get("ocr_engine") or "none").strip()

    approval_doc: Dict[str, Any] = {
        "schema": "human-approval/v1",
        "written_by": "review_ui_server",
        "approved_at_utc": now_utc,
        "run_id": run_id,
        "company_id": company_id,
        "company_name": company_name,
        "delivery_format": delivery_format,
        "domains_allowed": domains,
        "min_tier_to_publish": min_tier,
        "dlp_mode": dlp_mode,
        "block_unmasked_pii": block_pii,
        "extraction_model": extraction_model,
        "ocr_engine": ocr_engine,
        "mask_customer_names": mask_customers,
        "forbidden": forbidden_lines,
        "approver_note": str(payload.get("approver_note") or "").strip(),
    }
    approval_doc["approval_sha256"] = compute_receipt_sha256(approval_doc)
    (staging / "human_approval.json").write_text(
        json.dumps(approval_doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Keep the existing publication constraints when updating unrelated choices.
    old_path = workspace_dir / "asset_lock.yaml"
    prior_lock = load_yaml_file(old_path) if old_path.exists() else {}
    lock_doc = {
        "lock_schema": "asset-lock/v1",
        "run_id": run_id,
        "company_id": company_id,
        "company_name": company_name,
        "route": "bootstrap-vault",
        "delivery_format": delivery_format,
        "approval_sha256": approval_doc["approval_sha256"],
        "domains_allowed": domains,
        "value_gate": {
            "block_overdue": (prior_lock.get("value_gate") or {}).get("block_overdue", False),
            "min_tier_to_publish": min_tier,
            "require_verbatim_evidence": True,
        },
        "model_policy": {
            "extraction_model": extraction_model,
            "ocr_engine": ocr_engine,
        },
        "dlp_hard_rules": {
            "dlp_mode": dlp_mode,
            "use_sanitized_sources": block_pii,
            "max_public_level": (prior_lock.get("dlp_hard_rules") or {}).get("max_public_level", "L2_INTERNAL"),
            "block_unmasked_pii": block_pii,
            "mask_customer_names": mask_customers,
            "forbidden": forbidden_lines,
        },
    }
    # Write clean YAML without --- markers for config file
    fm = dump_yaml_frontmatter(lock_doc)
    yaml_body = fm.removeprefix("---\n").removesuffix("---\n") if hasattr(str, "removeprefix") else fm[4:-4]
    (workspace_dir / "asset_lock.yaml").write_text(
        "# Locked via review_ui_server (human-verified)\n" + yaml_body, encoding="utf-8"
    )
    return approval_doc


def apply_conflict_resolutions(workspace_dir: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    ir_dir = workspace_dir / "assets" / "ir"
    staging = workspace_dir / "staging"
    staging.mkdir(parents=True, exist_ok=True)

    decisions = payload.get("decisions") or []
    if not isinstance(decisions, list):
        raise ValueError("decisions must be a list")

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_date = now_utc[:10]
    applied_records: List[Dict[str, Any]] = []
    updated_files: List[str] = []

    for item in decisions:
        left_id = str(item.get("left_id") or "").strip()
        right_id = str(item.get("right_id") or "").strip()
        choice = str(item.get("choice") or "defer").strip()
        rationale = str(item.get("rationale") or "").strip()

        if choice == "defer" or not left_id or not right_id:
            continue
        lp = ir_dir / f"{left_id}.md"
        rp = ir_dir / f"{right_id}.md"
        if not lp.exists() or not rp.exists():
            raise ValueError(f"Asset IR file missing for conflict pair ({left_id}, {right_id})")

        l_meta, l_body = parse_frontmatter(lp.read_text(encoding="utf-8"))
        r_meta, r_body = parse_frontmatter(rp.read_text(encoding="utf-8"))

        if choice == "left_wins":
            l_meta["status"] = "active"
            l_meta["conflicts_with"] = [x for x in (l_meta.get("conflicts_with") or []) if str(x) != right_id]
            l_sups = list(l_meta.get("supersedes") or [])
            if right_id not in l_sups:
                l_sups.append(right_id)
            l_meta["supersedes"] = l_sups
            l_meta["conflict_note"] = f"[Web裁决采信 {now_date}] {rationale or '人工确认以此口径为准'}"

            r_meta["status"] = "deprecated"
            r_meta["conflicts_with"] = [x for x in (r_meta.get("conflicts_with") or []) if str(x) != left_id]
            r_meta["conflict_note"] = f"[已被 {left_id} 替代 {now_date}] {rationale or '人工裁决废止'}"

            applied_records.append(
                {"winner_id": left_id, "deprecated_ids": [right_id], "decision_type": "left_wins", "rationale": rationale, "resolved_at_utc": now_utc}
            )
        elif choice == "right_wins":
            r_meta["status"] = "active"
            r_meta["conflicts_with"] = [x for x in (r_meta.get("conflicts_with") or []) if str(x) != left_id]
            r_sups = list(r_meta.get("supersedes") or [])
            if left_id not in r_sups:
                r_sups.append(left_id)
            r_meta["supersedes"] = r_sups
            r_meta["conflict_note"] = f"[Web裁决采信 {now_date}] {rationale or '人工确认以此口径为准'}"

            l_meta["status"] = "deprecated"
            l_meta["conflicts_with"] = [x for x in (l_meta.get("conflicts_with") or []) if str(x) != right_id]
            l_meta["conflict_note"] = f"[已被 {right_id} 替代 {now_date}] {rationale or '人工裁决废止'}"

            applied_records.append(
                {"winner_id": right_id, "deprecated_ids": [left_id], "decision_type": "right_wins", "rationale": rationale, "resolved_at_utc": now_utc}
            )
        elif choice == "keep_both":
            for m_self, other_id in ((l_meta, right_id), (r_meta, left_id)):
                m_self["status"] = "active"
                m_self["conflicts_with"] = [x for x in (m_self.get("conflicts_with") or []) if str(x) != other_id]
                rels = list(m_self.get("related_assets") or [])
                if other_id not in rels:
                    rels.append(other_id)
                m_self["related_assets"] = rels
                m_self["conflict_note"] = f"[双方均保留 {now_date}] {rationale or '人工确认不同适用口径各自保留'}"
            applied_records.append(
                {"kept_ids": [left_id, right_id], "decision_type": "keep_both", "rationale": rationale, "resolved_at_utc": now_utc}
            )
        else:
            raise ValueError(f"Unsupported choice: {choice}")

        lp.write_text(dump_yaml_frontmatter(l_meta) + "\n" + l_body.lstrip("\n"), encoding="utf-8")
        rp.write_text(dump_yaml_frontmatter(r_meta) + "\n" + r_body.lstrip("\n"), encoding="utf-8")
        updated_files.extend([lp.name, rp.name])

    res_path = staging / "human_resolutions.json"
    existing: List[Dict[str, Any]] = []
    if res_path.exists():
        existing = json.loads(res_path.read_text(encoding="utf-8")).get("resolutions", [])
    res_doc: Dict[str, Any] = {
        "schema": "human-resolutions/v1",
        "written_by": "review_ui_server",
        "updated_at_utc": now_utc,
        "resolutions": existing + applied_records,
    }
    res_doc["resolution_sha256"] = compute_receipt_sha256(res_doc)
    res_path.write_text(json.dumps(res_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"receipt": res_doc, "applied_count": len(applied_records), "updated_files": sorted(set(updated_files))}


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Corp Asset Forge — 企业数据资产人机审核与冲突裁决台</title>
<style>
  :root {
    --navy: #1b365d; --slate: #334e68; --bg: #f1f5f9; --card: #ffffff;
    --border: #cbd5e1; --text: #0f172a; --muted: #64748b;
    --ok: #15803d; --warn: #b45309; --danger: #b91c1c; --accent: #2563eb;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif; background: var(--bg); color: var(--text); }
  header { background: var(--navy); color: #fff; padding: 18px 28px; display: flex; justify-content: space-between; align-items: center; }
  header h1 { margin: 0; font-size: 19px; font-weight: 600; }
  header .sub { font-size: 12px; opacity: .82; margin-top: 4px; }
  .tabs { display: flex; gap: 8px; padding: 14px 28px 0; border-bottom: 1px solid var(--border); background: #fff; }
  .tab { padding: 10px 18px; cursor: pointer; border: none; background: transparent; font-size: 14px; font-weight: 600; color: var(--muted); border-bottom: 3px solid transparent; }
  .tab.active { color: var(--navy); border-bottom-color: var(--accent); }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; margin-left: 6px; background: #fee2e2; color: var(--danger); }
  main { max-width: 1120px; margin: 22px auto; padding: 0 20px 60px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 20px 24px; margin-bottom: 18px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }
  .card h2 { margin: 0 0 12px; font-size: 16px; color: var(--navy); }
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
  .kpi { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 12px; text-align: center; }
  .kpi .num { font-size: 22px; font-weight: 700; color: var(--navy); }
  .kpi .lbl { font-size: 12px; color: var(--muted); margin-top: 4px; }
  .field { margin-bottom: 14px; }
  .field label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; color: var(--slate); }
  input[type=text], textarea, select { width: 100%; padding: 9px 11px; border: 1px solid var(--border); border-radius: 6px; font-size: 14px; font-family: inherit; }
  .radio-row { display: flex; gap: 14px; flex-wrap: wrap; }
  .radio-card { flex: 1; min-width: 180px; border: 2px solid var(--border); border-radius: 8px; padding: 12px; cursor: pointer; background: #fff; }
  .radio-card.selected { border-color: var(--accent); background: #eff6ff; }
  .btn { background: var(--navy); color: #fff; border: none; border-radius: 7px; padding: 11px 22px; font-size: 14px; font-weight: 600; cursor: pointer; }
  .btn:hover { background: var(--accent); }
  .toast { padding: 12px 16px; border-radius: 8px; margin-bottom: 16px; font-size: 14px; display: none; }
  .toast.ok { display: block; background: #dcfce7; color: var(--ok); border: 1px solid #86efac; }
  .toast.err { display: block; background: #fee2e2; color: var(--danger); border: 1px solid #fca5a5; }
  .conflict-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 12px 0; }
  .side { border: 1px solid var(--border); border-radius: 8px; padding: 14px; background: #f8fafc; }
  .side .id { font-weight: 700; color: var(--navy); font-size: 14px; }
  .quote { background: #fff; border-left: 3px solid var(--warn); padding: 8px 10px; font-size: 13px; margin: 10px 0; color: #334155; }
  .meta { font-size: 12px; color: var(--muted); }
  .hidden { display: none; }
  @media (max-width: 780px) { .conflict-grid { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <div>
    <h1>Corp Asset Forge · 企业数据资产审核与冲突裁决台</h1>
    <div class="sub" id="hdr-sub">加载工作区状态中...</div>
  </div>
  <div class="sub">物理防代签：回执仅由本服务经人工点击签发 SHA-256</div>
</header>

<div class="tabs">
  <button class="tab" id="tab-plan" onclick="switchTab('plan')">Stage 1 · 方案与格式确认</button>
  <button class="tab" id="tab-conflicts" onclick="switchTab('conflicts')">Stage 2 · 冲突裁决台 <span class="badge" id="conf-badge">0</span></button>
</div>

<main>
  <div id="toast" class="toast"></div>

  <section id="panel-plan" class="hidden">
    <div class="card">
      <h2>1. 数据物理体检与 DLP 脱敏摘要</h2>
      <div class="kpi-grid" id="kpi-box"></div>
    </div>
    <div class="card">
      <h2>2. 确认目标交付形态、业务域与脱敏红线</h2>
      <div class="field">
        <label>公司名称 / 标识</label>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
          <input type="text" id="inp-company-name" placeholder="公司名称" />
          <input type="text" id="inp-company-id" placeholder="company-id (英文短横线)" />
        </div>
      </div>
      <div class="field">
        <label>目标数据资产交付格式（可随时按需切换重编译）</label>
        <div class="radio-row" id="fmt-row">
          <div class="radio-card" data-fmt="xlsx" onclick="pickFmt('xlsx')"><strong>Excel 台账 (.xlsx)</strong><div class="meta">5 工作表：总览看板 / 资产台账 / 溯源明细 / 冲突表 / 噪音账本</div></div>
          <div class="radio-card" data-fmt="markdown" onclick="pickFmt('markdown')"><strong>Markdown 知识库 (.md)</strong><div class="meta">Git / Obsidian 友好，双链资产卡片 + 分域/分型索引</div></div>
          <div class="radio-card" data-fmt="both" onclick="pickFmt('both')"><strong>双格式同时输出 (both)</strong><div class="meta">同一份验签 Asset IR 零额外 Token 同步编译双成品</div></div>
        </div>
      </div>
      <div class="field">
        <label>允许收录的业务域列表（每行一个 slug，如 delivery/onboarding）</label>
        <textarea id="inp-domains" rows="5"></textarea>
      </div>
      <div class="field" style="display:grid;grid-template-columns:1fr 1fr;gap:14px;">
        <div>
          <label>最低入库价值门槛</label>
          <select id="inp-tier">
            <option value="A">Tier S + Tier A（核心资产 + 参考背景）</option>
            <option value="S">仅 Tier S（最严格核心资产）</option>
          </select>
        </div>
        <div>
          <label>脱敏策略（是否保留原始工作节点信息）</label>
          <select id="inp-dlp-mode">
            <option value="redact">redact — 自动脱敏手机号/身份证/密钥（适合共享）</option>
            <option value="preserve">preserve — 不脱敏，完整保留每个工作节点原文（仅审计提醒）</option>
            <option value="off">off — 完全关闭敏感扫描，原文透传</option>
          </select>
        </div>
      </div>
      <div class="field" style="display:grid;grid-template-columns:1fr 1fr;gap:14px;">
        <div>
          <label>提炼 / 审计所用模型策略</label>
          <select id="inp-ext-model">
            <option value="host_default">host_default — 使用当前宿主默认模型</option>
            <option value="flagship">flagship — 全程高精度旗舰模型（复杂冲突优先）</option>
            <option value="fast_batch_flagship_audit">fast_batch_flagship_audit — 轻量模型分批初筛 + 旗舰模型复核</option>
            <option value="custom">custom — 按下方备注指定自定义模型</option>
          </select>
        </div>
        <div>
          <label>扫描件 PDF 视觉 / OCR 模型策略</label>
          <select id="inp-ocr-engine">
            <option value="none">none — 无扫描件或暂跳过扫描件</option>
            <option value="host_vision">host_vision — 使用当前宿主多模态视觉模型</option>
            <option value="local_ocr">local_ocr — 本地离线 OCR 引擎（零外传）</option>
            <option value="custom_vision">custom_vision — 按备注指定外部视觉模型</option>
          </select>
        </div>
      </div>
      <div class="field">
        <label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;">
          <input type="checkbox" id="inp-mask-cust" /> 启用客户/项目名可逆假名化（仅在 redact 模式下生效，映射表隔离存于 .secrets/）
        </label>
      </div>
      <div class="field">
        <label>强制合规与脱敏红线（每行一条）</label>
        <textarea id="inp-forbidden" rows="3"></textarea>
      </div>
      <div class="field">
        <label>审批备注（可选）</label>
        <input type="text" id="inp-note" placeholder="如：仅对外发布 L2 级，L3 定价底线保留在内部审查" />
      </div>
      <button class="btn" onclick="submitPlan()">确认方案并签发 SHA-256 执行锁</button>
    </div>
  </section>

  <section id="panel-conflicts" class="hidden">
    <div class="card">
      <h2>跨文档口径冲突裁决（严禁 AI 擅自猜谁对，请业务负责人拍板）</h2>
      <div id="conflicts-container"></div>
      <button class="btn" id="btn-submit-conf" onclick="submitConflicts()" style="margin-top:10px;">提交裁决并更新资产库</button>
    </div>
  </section>
</main>

<script>
let STATE = null;
let SELECTED_FMT = 'both';

function showToast(msg, ok=true) {
  const el = document.getElementById('toast');
  el.className = 'toast ' + (ok ? 'ok' : 'err');
  el.textContent = msg;
  window.scrollTo({top: 0, behavior: 'smooth'});
}

function switchTab(name) {
  document.getElementById('tab-plan').classList.toggle('active', name === 'plan');
  document.getElementById('tab-conflicts').classList.toggle('active', name === 'conflicts');
  document.getElementById('panel-plan').classList.toggle('hidden', name !== 'plan');
  document.getElementById('panel-conflicts').classList.toggle('hidden', name !== 'conflicts');
}

function pickFmt(fmt) {
  SELECTED_FMT = fmt;
  document.querySelectorAll('.radio-card').forEach(c => {
    c.classList.toggle('selected', c.dataset.fmt === fmt);
  });
}

async function loadState() {
  const res = await fetch('/api/state');
  STATE = await res.json();
  document.getElementById('hdr-sub').textContent = `工作区: ${STATE.workspace}`;
  document.getElementById('conf-badge').textContent = STATE.conflicts.length;

  const st = STATE.intake_stats || {};
  const pii = STATE.pii_summary || {};
  const kpis = [
    ['扫描原始文件', st.scanned_raw_files ?? '-'],
    ['精确去重剔除', st.exact_duplicates_skipped ?? 0],
    ['有效源文件', st.active_unique_sources ?? '-'],
    ['识别版本链', st.version_chains_detected ?? 0],
    ['自动脱敏敏感项', pii.total_pii_redacted ?? 0],
    ['L3 机密提醒', (pii.l3_advisory_files || []).length],
  ];
  document.getElementById('kpi-box').innerHTML = kpis.map(([l, n]) =>
    `<div class="kpi"><div class="num">${n}</div><div class="lbl">${l}</div></div>`
  ).join('');

  document.getElementById('inp-company-name').value = STATE.company_name;
  document.getElementById('inp-company-id').value = STATE.company_id;
  document.getElementById('inp-domains').value = (STATE.plan_defaults.domains_allowed || []).join('\n');
  document.getElementById('inp-tier').value = STATE.plan_defaults.min_tier_to_publish || 'A';
  document.getElementById('inp-dlp-mode').value = STATE.plan_defaults.dlp_mode || 'redact';
  document.getElementById('inp-ext-model').value = STATE.plan_defaults.extraction_model || 'host_default';
  document.getElementById('inp-ocr-engine').value = STATE.plan_defaults.ocr_engine || 'none';
  document.getElementById('inp-mask-cust').checked = !!STATE.plan_defaults.mask_customer_names;
  document.getElementById('inp-forbidden').value = STATE.plan_defaults.custom_forbidden || '';
  pickFmt(STATE.plan_defaults.delivery_format || 'both');

  renderConflicts();
  switchTab(STATE.active_tab || 'plan');
}

function renderConflicts() {
  const box = document.getElementById('conflicts-container');
  const btn = document.getElementById('btn-submit-conf');
  if (!STATE.conflicts.length) {
    box.innerHTML = '<p class="meta">当前工作区无待裁决冲突资产。</p>';
    btn.style.display = 'none';
    return;
  }
  btn.style.display = 'inline-block';
  box.innerHTML = STATE.conflicts.map((p, idx) => `
    <div class="card" style="background:#fffbeb;border-color:#fcd34d;" data-pair="${idx}">
      <div><strong>冲突 #${idx+1} · 业务域 <code>${p.left.domain}</code></strong></div>
      <div class="conflict-grid">
        <div class="side">
          <div class="id">左侧：${p.left.asset_id} — ${p.left.title}</div>
          <div class="meta">生效日期: ${p.left.valid_from} | 出处: ${p.left.source_file} (${p.left.author || '未知'})</div>
          <p style="font-size:13px;margin:8px 0;"><strong>主张：</strong>${p.left.summary}</p>
          <div class="quote">「${p.left.quote}」</div>
        </div>
        <div class="side">
          <div class="id">右侧：${p.right.asset_id} — ${p.right.title}</div>
          <div class="meta">生效日期: ${p.right.valid_from} | 出处: ${p.right.source_file} (${p.right.author || '未知'})</div>
          <p style="font-size:13px;margin:8px 0;"><strong>主张：</strong>${p.right.summary}</p>
          <div class="quote">「${p.right.quote}」</div>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:260px 1fr;gap:10px;align-items:center;">
        <select id="choice-${idx}">
          <option value="defer">暂缓挂起（保持冲突状态）</option>
          <option value="left_wins">采信左侧（${p.left.asset_id} 生效 / 右侧废止）</option>
          <option value="right_wins">采信右侧（${p.right.asset_id} 生效 / 左侧废止）</option>
          <option value="keep_both">双方均保留（独立适用口径）</option>
        </select>
        <input type="text" id="rationale-${idx}" placeholder="填写裁决依据备注（可选，例如：管理层确认先按 99.5% 签合同）" />
      </div>
    </div>
  `).join('');
}

async function submitPlan() {
  const payload = {
    run_id: STATE.run_id,
    company_id: document.getElementById('inp-company-id').value.trim(),
    company_name: document.getElementById('inp-company-name').value.trim(),
    delivery_format: SELECTED_FMT,
    domains_allowed: document.getElementById('inp-domains').value.split('\n').map(s => s.trim()).filter(Boolean),
    min_tier_to_publish: document.getElementById('inp-tier').value,
    dlp_mode: document.getElementById('inp-dlp-mode').value,
    extraction_model: document.getElementById('inp-ext-model').value,
    ocr_engine: document.getElementById('inp-ocr-engine').value,
    mask_customer_names: document.getElementById('inp-mask-cust').checked,
    custom_forbidden: document.getElementById('inp-forbidden').value,
    approver_note: document.getElementById('inp-note').value.trim(),
  };
  const res = await fetch('/api/approve-plan', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
  });
  const data = await res.json();
  if (!res.ok) { showToast('提交失败：' + (data.error || res.statusText), false); return; }
  showToast(`已锁定执行契约 asset_lock.yaml 并签发回执 (SHA-256: ${data.approval_sha256.slice(0,16)}...)，可返回对话继续执行！`, true);
}

async function submitConflicts() {
  const decisions = STATE.conflicts.map((p, idx) => ({
    left_id: p.left.asset_id,
    right_id: p.right.asset_id,
    choice: document.getElementById(`choice-${idx}`).value,
    rationale: document.getElementById(`rationale-${idx}`).value.trim(),
  }));
  const res = await fetch('/api/resolve-conflicts', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({decisions})
  });
  const data = await res.json();
  if (!res.ok) { showToast('裁决提交失败：' + (data.error || res.statusText), false); return; }
  showToast(`已完成 ${data.applied_count} 组冲突裁决并更新 IR 文件 (SHA-256: ${data.receipt.resolution_sha256.slice(0,16)}...)，请重新运行终检与编译！`, true);
  await loadState();
}

loadState();
</script>
</body>
</html>
"""


def create_server(
    workspace_dir: Path,
    host: str = "127.0.0.1",
    port: int = 0,
    default_mode: str = "auto",
    stop_on_submit: bool = False,
) -> Tuple[ThreadingHTTPServer, threading.Event]:
    submitted_event = threading.Event()

    class ReviewHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep terminal stdout clean and token-safe

        def _send_json(self, code: int, data: Any) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                body = INDEX_HTML.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/api/state":
                self._send_json(HTTPStatus.OK, build_ui_state(workspace_dir, default_mode=default_mode))
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})
                return

            try:
                if self.path == "/api/approve-plan":
                    receipt = apply_plan_approval(workspace_dir, payload)
                    self._send_json(HTTPStatus.OK, receipt)
                    if stop_on_submit:
                        submitted_event.set()
                    return
                if self.path == "/api/resolve-conflicts":
                    result = apply_conflict_resolutions(workspace_dir, payload)
                    self._send_json(HTTPStatus.OK, result)
                    if stop_on_submit:
                        submitted_event.set()
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    server = ThreadingHTTPServer((host, port), ReviewHandler)
    return server, submitted_event


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Zero-dependency local Web review & conflict resolution console.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--mode", choices=("auto", "plan", "conflicts"), default="auto")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="Port (0 picks an ephemeral free port)")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser")
    parser.add_argument("--timeout", type=int, default=600, help="Auto-shutdown timeout in seconds (0 = infinite)")
    parser.add_argument("--stay-open", action="store_true", help="Keep server alive after submission")
    args = parser.parse_args()

    ws = Path(args.workspace)
    server, submitted_event = create_server(
        ws,
        host=args.host,
        port=args.port,
        default_mode=args.mode,
        stop_on_submit=not args.stay_open,
    )
    actual_port = server.server_address[1]
    url = f"http://{args.host}:{actual_port}/"
    print(f"[OK] Review UI listening at {url} (mode={args.mode})")

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        if args.timeout > 0:
            triggered = submitted_event.wait(timeout=args.timeout)
            if triggered:
                print("[OK] Human receipt recorded via Web UI. Shutting down server cleanly.")
            else:
                print("[TIMEOUT] Review UI timed out without submission; fallback to chat confirmation.")
        else:
            submitted_event.wait()
    except KeyboardInterrupt:
        print("\n[INFO] Review UI stopped by user.")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
