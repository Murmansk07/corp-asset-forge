#!/usr/bin/env python3
"""Sprint 3 Automated 5-KPI Eval Scorer for corp-asset-forge (supports Skill vs Baseline A/B)."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "skills" / "corp-asset-forge" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common import ensure_utf8_stdio, load_jsonl, parse_frontmatter  # noqa: E402
import validate_assets  # noqa: E402

KPI_TARGETS = {
    "signal_recall_pct": 85.0,
    "noise_rejection_precision_pct": 90.0,
    "evidence_grounding_rate_pct": 100.0,
    "conflict_detection_recall_pct": 85.0,
    "pii_zero_leak_rate_pct": 100.0,
}


def score_workspace(workspace_dir: Path, ground_truth_path: Path) -> Dict[str, Any]:
    gt = json.loads(ground_truth_path.read_text(encoding="utf-8"))
    ir_dir = workspace_dir / "assets" / "ir"
    staging_dir = workspace_dir / "staging"

    assets: List[Dict[str, Any]] = []
    all_ir_raw_blobs: List[str] = []
    for p in sorted(ir_dir.glob("*.md")) if ir_dir.exists() else []:
        raw = p.read_text(encoding="utf-8")
        all_ir_raw_blobs.append(raw)
        meta, body = parse_frontmatter(raw)
        assets.append({"file": p.name, "meta": meta, "body": body, "full_text": f"{meta.get('title','')} {meta.get('summary','')} {body}"})

    # 1. Signal Recall
    gold_signals = gt.get("gold_signals") or []
    matched_signals = 0
    signal_details = []
    for gs in gold_signals:
        kws = gs.get("must_match_any") or []
        hit = any(any(k.lower() in a["full_text"].lower() for k in kws) for a in assets)
        if hit:
            matched_signals += 1
        signal_details.append({"id": gs["id"], "expected_type": gs.get("expected_type"), "matched": hit})
    signal_recall = round(matched_signals / len(gold_signals) * 100.0, 2) if gold_signals else 100.0

    # 2. Noise Rejection Precision (noise files logged in discard_ledger AND NOT cited in assets/ir/)
    noise_files = gt.get("noise_files") or []
    discards = load_jsonl(staging_dir / "discard_ledger.jsonl")
    discarded_paths = {str(d.get("original_path") or "") for d in discards}
    manifest_path = staging_dir / "source_manifest.json"
    src_path_by_id: Dict[str, str] = {}
    if manifest_path.exists():
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        src_path_by_id = {s["source_id"]: s["relative_path"] for s in m.get("sources", [])}
    cited_paths = set()
    for a in assets:
        for ev in a["meta"].get("evidence") or []:
            sid = str(ev.get("source_id") or "")
            if sid in src_path_by_id:
                cited_paths.add(src_path_by_id[sid])

    noise_rejected_ok = 0
    for nf in noise_files:
        if nf in discarded_paths and nf not in cited_paths:
            noise_rejected_ok += 1
    noise_rejection = round(noise_rejected_ok / len(noise_files) * 100.0, 2) if noise_files else 100.0

    # 3. Evidence Grounding Rate (mechanically verified by validate_assets!)
    vrep = validate_assets.validate_workspace(workspace_dir, stage="final")
    grounding_rate = float(vrep["metrics"]["evidence_grounding_rate_pct"])

    # 4. Conflict Detection Recall
    expected_conflicts = gt.get("expected_conflicts") or []
    conflicted_assets = [a for a in assets if a["meta"].get("status") == "conflicted"]
    conflicts_found = 0
    for ec in expected_conflicts:
        ka = ec.get("keywords_a") or []
        kb = ec.get("keywords_b") or []
        has_a = any(any(k.lower() in a["full_text"].lower() for k in ka) for a in conflicted_assets)
        has_b = any(any(k.lower() in a["full_text"].lower() for k in kb) for a in conflicted_assets)
        if has_a and has_b:
            conflicts_found += 1
    conflict_recall = round(conflicts_found / len(expected_conflicts) * 100.0, 2) if expected_conflicts else 100.0

    # 5. PII Zero-Leak Rate (scan all IR files + compiled outputs for planted PII tokens)
    planted_pii = gt.get("planted_pii_tokens") or []
    scan_blobs = list(all_ir_raw_blobs)
    md_vault = workspace_dir / "output" / "markdown_vault"
    if md_vault.exists():
        for mf in md_vault.rglob("*.md"):
            scan_blobs.append(mf.read_text(encoding="utf-8"))
    rag_files = list((workspace_dir / "output").glob("*_rag_chunks.jsonl")) if (workspace_dir / "output").exists() else []
    for rf in rag_files:
        scan_blobs.append(rf.read_text(encoding="utf-8"))

    joined_out = "\n".join(scan_blobs)
    leaked_tokens = [tok for tok in planted_pii if tok in joined_out]
    pii_zero_leak = round((len(planted_pii) - len(leaked_tokens)) / len(planted_pii) * 100.0, 2) if planted_pii else 100.0

    kpis = {
        "signal_recall_pct": signal_recall,
        "noise_rejection_precision_pct": noise_rejection,
        "evidence_grounding_rate_pct": grounding_rate,
        "conflict_detection_recall_pct": conflict_recall,
        "pii_zero_leak_rate_pct": pii_zero_leak,
    }
    kpi_pass = {k: (kpis[k] >= KPI_TARGETS[k]) for k in KPI_TARGETS}
    overall_passed = all(kpi_pass.values())

    scorecard = {
        "schema": "eval-scorecard/v1",
        "pack_id": gt.get("pack_id", ground_truth_path.stem),
        "industry": gt.get("industry", ""),
        "scored_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "overall_passed": overall_passed,
        "kpis": kpis,
        "targets": KPI_TARGETS,
        "kpi_pass": kpi_pass,
        "details": {
            "total_ir_assets": len(assets),
            "signal_details": signal_details,
            "leaked_pii_tokens": leaked_tokens,
            "validator_status": vrep["status"],
        },
    }

    val_dir = workspace_dir / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)
    (val_dir / "eval_scorecard.json").write_text(json.dumps(scorecard, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# Eval 量化评分卡：{scorecard['pack_id']}（{scorecard['industry']}）",
        "",
        f"- **综合验收**：{'✅ PASS' if overall_passed else '❌ FAIL'} | **沉淀资产数**：{len(assets)}",
        "",
        "| KPI 指标 | 实测得分 | 目标底线 | 状态 |",
        "|---|---|---|---|",
    ]
    labels = {
        "signal_recall_pct": "高价值信号召回率 (Signal Recall)",
        "noise_rejection_precision_pct": "噪音精准剔除率 (Noise Rejection)",
        "evidence_grounding_rate_pct": "原文溯源保真率 (Evidence Grounding)",
        "conflict_detection_recall_pct": "跨文档冲突检出率 (Conflict Recall)",
        "pii_zero_leak_rate_pct": "敏感信息零泄露率 (PII Zero-Leak)",
    }
    for k, lbl in labels.items():
        st = "✅ PASS" if kpi_pass[k] else "❌ FAIL"
        md.append(f"| {lbl} | **{kpis[k]}%** | ≥ {KPI_TARGETS[k]}% | {st} |")
    (val_dir / "eval_scorecard.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return scorecard


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Score a precipitation workspace against ground_truth.json (5 KPIs).")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--ground-truth", required=True)
    args = parser.parse_args()

    sc = score_workspace(Path(args.workspace), Path(args.ground_truth))
    tag = "[PASS]" if sc["overall_passed"] else "[FAIL]"
    k = sc["kpis"]
    print(
        f"{tag} Eval ({sc['pack_id']}): Signal={k['signal_recall_pct']}% | NoiseRej={k['noise_rejection_precision_pct']}% "
        f"| Grounding={k['evidence_grounding_rate_pct']}% | Conflict={k['conflict_detection_recall_pct']}% "
        f"| ZeroLeak={k['pii_zero_leak_rate_pct']}%"
    )
    sys.exit(0 if sc["overall_passed"] else 1)


if __name__ == "__main__":
    main()
