#!/usr/bin/env python3
"""Step 4 / 7a: Mechanical quality gate & SHA-256 fingerprint issuer.

Enforces:
1. Asset IR YAML schema & lock compliance
2. Anti-hallucination verbatim evidence grounding against staging/sanitized (or normalized)
3. DLP zero-leak check across all IR files
4. Cross-reference & conflict integrity
5. Source coverage accounting (in --stage final)
6. Issues validation/asset_gate_report.json stamped with per-file SHA-256 digests
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from lifecycle import lifecycle
from claim_checks import fact_errors
from common import (
    ensure_utf8_stdio,
    load_jsonl,
    load_yaml_file,
    normalize_for_match,
    parse_frontmatter,
    sha256_file,
    sha256_text,
)
from pii_scanner import scan_text_for_pii

VALID_TYPES = {"FACT", "DECISION", "SOP", "PITFALL", "PLAYBOOK", "ENTITY"}
VALID_STATUSES = {"draft", "active", "deprecated", "conflicted"}
VALID_CONFIDENTIALITY = {"L1_PUBLIC", "L2_INTERNAL", "L3_CONFIDENTIAL"}
VALID_CONFIDENCE = {"high", "medium"}
VALID_TIERS = {"S", "A"}
ASSET_ID_RE = re.compile(r"^(FACT|DECISION|SOP|PITFALL|PLAYBOOK|ENTITY)-\d{4}-\d{4}$")
LOC_RE = re.compile(r"^(.+?)(?:#L(\d+)(?:-L?(\d+))?)?$")


def verify_evidence_item(
    ev: Any,
    idx: int,
    staging_dir: Path,
    manifest_by_id: Dict[str, Dict[str, Any]],
    fingerprints: Optional[Dict[str, str]] = None,
) -> List[str]:
    errors: List[str] = []
    if not isinstance(ev, dict):
        return [f"evidence[{idx}] must be a mapping"]

    sid = str(ev.get("source_id") or "").strip()
    sha = str(ev.get("source_sha256") or "").strip()
    loc = str(ev.get("location") or "").strip()
    quote = str(ev.get("quote") or "").strip()

    if not sid:
        errors.append(f"evidence[{idx}]: missing source_id")
        return errors
    if sid not in manifest_by_id:
        errors.append(f"evidence[{idx}]: source_id '{sid}' not found in source_manifest.json")
        return errors

    src_rec = manifest_by_id[sid]
    valid_hashes = {
        str(src_rec.get("source_sha256") or ""),
        str(src_rec.get("normalized_sha256") or ""),
        str(src_rec.get("sanitized_sha256") or ""),
    } - {""}
    if not sha or sha not in valid_hashes:
        errors.append(
            f"evidence[{idx}]: source_sha256 mismatch for {sid} "
            f"(expected {src_rec.get('source_sha256', '')[:12]}...)"
        )

    if len(quote) < 6:
        errors.append(f"evidence[{idx}]: quote too short (< 6 chars); provide verbatim evidence")
        return errors

    m = LOC_RE.match(loc)
    if not m:
        errors.append(f"evidence[{idx}]: invalid location format '{loc}' (expected sanitized/SRC-xxx.md#Lstart-Lend)")
        return errors

    rel_file, start_s, end_s = m.group(1), m.group(2), m.group(3)
    target_path = (staging_dir / rel_file).resolve()
    try:
        target_path.relative_to(staging_dir.resolve())
    except ValueError:
        errors.append(f"evidence[{idx}]: location escapes staging directory: '{rel_file}'")
        return errors

    if not target_path.exists():
        # Fallback try sanitized path from manifest if agent omitted subdir
        fallback_rel = src_rec.get("sanitized_path") or src_rec.get("normalized_path")
        if fallback_rel and (staging_dir / fallback_rel).exists():
            errors.append(
                f"evidence[{idx}]: location file '{rel_file}' not found (did you mean '{fallback_rel}'?)"
            )
        else:
            errors.append(f"evidence[{idx}]: location file '{rel_file}' does not exist")
        return errors

    source_kind = next((kind for kind in ("sanitized", "normalized")
                        if src_rec.get(f"{kind}_path") == rel_file), None)
    if not source_kind or not target_path.is_file():
        return errors + [f"evidence[{idx}]: location does not belong to {sid}"]
    digest = sha256_file(target_path)
    if digest != src_rec.get(f"{source_kind}_sha256"):
        return errors + [f"evidence[{idx}]: {source_kind} SHA-256 mismatch for {sid}"]
    if fingerprints is not None:
        fingerprints[rel_file] = digest
    file_lines = target_path.read_text(encoding="utf-8").splitlines()
    if start_s:
        start_ln = int(start_s)
        end_ln = int(end_s) if end_s else start_ln
        if start_ln < 1 or end_ln < start_ln or start_ln > len(file_lines):
            errors.append(
                f"evidence[{idx}]: line range L{start_ln}-L{end_ln} out of bounds "
                f"(file has {len(file_lines)} lines)"
            )
            return errors
        # Allow ±2 line tolerance around cited span for ergonomic resilience while blocking hallucinations
        lo = max(0, start_ln - 3)
        hi = min(len(file_lines), end_ln + 2)
        window_text = "\n".join(file_lines[lo:hi])
    else:
        errors.append(f"evidence[{idx}]: location must include explicit line range (#Lstart-Lend)")
        return errors

    norm_quote = normalize_for_match(quote)
    norm_window = normalize_for_match(window_text)
    if norm_quote not in norm_window:
        # Check if quote exists elsewhere in the file to give a super helpful diagnostic
        norm_full = normalize_for_match("\n".join(file_lines))
        if norm_quote in norm_full:
            errors.append(
                f"evidence[{idx}]: quote found in '{rel_file}' but NOT within cited lines L{start_ln}-L{end_ln} "
                f"(fix line numbers)"
            )
        else:
            errors.append(
                f"evidence[{idx}]: HALLUCINATION_BLOCK — verbatim quote not found in '{rel_file}' "
                f"(L{start_ln}-L{end_ln}). Copy exact characters from sanitized source."
            )
    return errors


def validate_workspace(workspace_dir: Path, stage: str, *, write_report: bool = True) -> Dict[str, Any]:
    staging_dir = workspace_dir / "staging"
    ir_dir = workspace_dir / "assets" / "ir"
    val_dir = workspace_dir / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)

    blocking_issues: List[Dict[str, str]] = []
    warnings: List[Dict[str, str]] = []

    manifest_path = staging_dir / "source_manifest.json"
    if not manifest_path.exists():
        blocking_issues.append({"scope": "workspace", "error": "Missing staging/source_manifest.json"})
        manifest = {"sources": []}
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    manifest_by_id: Dict[str, Dict[str, Any]] = {
        s["source_id"]: s for s in manifest.get("sources", []) if s.get("status") == "active"
    }

    lock_path = workspace_dir / "asset_lock.yaml"
    lock_data: Dict[str, Any] = {}
    domains_allowed: Optional[Set[str]] = None
    if lock_path.exists():
        lock_data = load_yaml_file(lock_path)
        if type((lock_data.get("value_gate") or {}).get("block_overdue", False)) is not bool:
            blocking_issues.append({"scope": "asset_lock.yaml", "error": "block_overdue must be boolean"})
        if lock_data.get("domains_allowed"):
            domains_allowed = set(str(x) for x in lock_data["domains_allowed"])
    elif stage == "final":
        blocking_issues.append({"scope": "workspace", "error": "Missing asset_lock.yaml before final validation"})

    profile_path = workspace_dir / "company_profile.yaml"
    profile_data: Dict[str, Any] = load_yaml_file(profile_path) if profile_path.exists() else {}

    # Honor explicit user choice to preserve full work-node details without redaction
    lock_dlp = lock_data.get("dlp_hard_rules") or {}
    prof_dlp = profile_data.get("dlp_policy") or {}
    if "block_unmasked_pii" in lock_dlp:
        block_unmasked_pii = bool(lock_dlp["block_unmasked_pii"])
    elif lock_dlp.get("dlp_mode") in ("preserve", "off"):
        block_unmasked_pii = False
    elif "redact_pii_before_llm" in prof_dlp and not bool(prof_dlp["redact_pii_before_llm"]):
        block_unmasked_pii = False
    else:
        block_unmasked_pii = True

    ir_files = sorted(ir_dir.glob("*.md")) if ir_dir.exists() else []
    if not ir_files:
        blocking_issues.append({"scope": "assets/ir", "error": "No Asset IR (.md) files found in assets/ir/"})

    parsed_assets: Dict[str, Dict[str, Any]] = {}
    ir_fingerprints: Dict[str, str] = {}
    cited_source_ids: Set[str] = set()
    evidence_fingerprints: Dict[str, str] = {}
    total_evidence_items = 0
    grounded_evidence_items = 0

    for fpath in ir_files:
        raw_text = fpath.read_text(encoding="utf-8")
        ir_fingerprints[fpath.name] = sha256_file(fpath)

        try:
            meta, body = parse_frontmatter(raw_text)
        except Exception as exc:
            blocking_issues.append({"scope": fpath.name, "error": f"Invalid YAML frontmatter: {exc}"})
            continue

        if not meta:
            blocking_issues.append({"scope": fpath.name, "error": "Missing YAML frontmatter"})
            continue

        aid = str(meta.get("asset_id") or "").strip()
        if not aid or not ASSET_ID_RE.match(aid):
            blocking_issues.append(
                {"scope": fpath.name, "error": f"Invalid asset_id '{aid}' (expected TYPE-YYYY-NNNN)"}
            )
        elif fpath.stem != aid:
            blocking_issues.append(
                {"scope": fpath.name, "error": f"Filename stem '{fpath.stem}' must equal asset_id '{aid}'"}
            )
        elif aid in parsed_assets:
            blocking_issues.append({"scope": fpath.name, "error": f"Duplicate asset_id '{aid}'"})
        else:
            parsed_assets[aid] = meta

        atype = str(meta.get("type") or "")
        if atype not in VALID_TYPES:
            blocking_issues.append({"scope": fpath.name, "error": f"Invalid type '{atype}'"})
        elif aid and not aid.startswith(f"{atype}-"):
            blocking_issues.append(
                {"scope": fpath.name, "error": f"asset_id prefix must match type '{atype}'"}
            )

        domain = str(meta.get("domain") or "").strip()
        if not domain:
            blocking_issues.append({"scope": fpath.name, "error": "Missing domain"})
        elif domains_allowed is not None and domain not in domains_allowed:
            blocking_issues.append(
                {
                    "scope": fpath.name,
                    "error": f"Domain '{domain}' not in asset_lock.yaml domains_allowed {sorted(domains_allowed)}",
                }
            )

        status = str(meta.get("status") or "")
        if status not in VALID_STATUSES:
            blocking_issues.append({"scope": fpath.name, "error": f"Invalid status '{status}'"})

        conf = str(meta.get("confidentiality") or "")
        if conf not in VALID_CONFIDENTIALITY:
            blocking_issues.append({"scope": fpath.name, "error": f"Invalid confidentiality '{conf}'"})

        confidence = str(meta.get("confidence") or "")
        if confidence not in VALID_CONFIDENCE:
            blocking_issues.append({"scope": fpath.name, "error": f"Invalid confidence '{confidence}'"})

        tier = str(meta.get("value_tier") or "")
        if tier not in VALID_TIERS:
            blocking_issues.append({"scope": fpath.name, "error": f"Invalid value_tier '{tier}' (must be S or A)"})

        try:
            lifecycle(meta)
        except ValueError as exc:
            blocking_issues.append({"scope": fpath.name, "error": str(exc)})

        title = str(meta.get("title") or "").strip()
        summary = str(meta.get("summary") or "").strip()
        if not title:
            blocking_issues.append({"scope": fpath.name, "error": "Missing title"})
        if not summary:
            blocking_issues.append({"scope": fpath.name, "error": "Missing summary"})
        elif len(summary) > 180:
            warnings.append({"scope": fpath.name, "warning": f"summary exceeds 180 chars ({len(summary)})"})

        if "## 核心内容" not in body or len(body.strip()) < 30:
            blocking_issues.append(
                {"scope": fpath.name, "error": "Body must include '## 核心内容' section with substantive content"}
            )

        if status == "conflicted" and not (meta.get("conflicts_with") or []):
            blocking_issues.append(
                {"scope": fpath.name, "error": "status is 'conflicted' but conflicts_with list is empty"}
            )

        # Gate 2: Evidence Grounding
        evidence = meta.get("evidence")
        if not isinstance(evidence, list) or len(evidence) == 0:
            blocking_issues.append({"scope": fpath.name, "error": "Missing non-empty evidence[] list"})
        else:
            for idx, ev in enumerate(evidence):
                total_evidence_items += 1
                ev_errs = verify_evidence_item(ev, idx, staging_dir, manifest_by_id, evidence_fingerprints)
                if ev_errs:
                    for e in ev_errs:
                        blocking_issues.append({"scope": fpath.name, "error": e})
                else:
                    grounded_evidence_items += 1
                    cited_source_ids.add(str(ev["source_id"]))

            withdrawn = {ev.get("source_id") for ev in evidence if isinstance(ev, dict)
                         and manifest_by_id.get(str(ev.get("source_id")), {}).get("withdrawn_at")}
            if not withdrawn.issubset(meta.get("withdrawn_sources") or []):
                blocking_issues.append({"scope": fpath.name, "error": "Withdrawn evidence requires a publication hold"})
            if atype == "FACT":
                quotes = [str(ev.get("quote", "")) for ev in evidence if isinstance(ev, dict)]
                for message in fact_errors(summary, body, quotes):
                    blocking_issues.append({"scope": fpath.name, "error": "CLAIM_REVIEW_REQUIRED: " + message})

        # Gate 3: DLP Zero-Leak Scan (blocking in 'redact' mode; advisory-only when user enables preserve/no-redaction)
        pii_hits = scan_text_for_pii(raw_text, profile_data=profile_data)
        if pii_hits:
            for hit in pii_hits:
                if block_unmasked_pii:
                    blocking_issues.append(
                        {
                            "scope": fpath.name,
                            "error": f"DLP_LEAK_BLOCK: unmasked {hit['type']} detected at line {hit['line']} ({hit['masked_preview']})",
                        }
                    )
                else:
                    warnings.append(
                        {
                            "scope": fpath.name,
                            "warning": f"DLP_PRESERVED ({hit['type']} at line {hit['line']}): retained verbatim per block_unmasked_pii=false",
                        }
                    )

    # Gate 4: Cross-reference & Graph Integrity
    all_ids = set(parsed_assets.keys())
    for aid, meta in parsed_assets.items():
        for field in ("related_assets", "supersedes", "conflicts_with"):
            refs = meta.get(field) or []
            if not isinstance(refs, list):
                blocking_issues.append({"scope": aid, "error": f"{field} must be a list"})
                continue
            for ref in refs:
                ref_s = str(ref)
                if ref_s == aid:
                    blocking_issues.append({"scope": aid, "error": f"{field} contains self-reference '{aid}'"})
                elif ref_s not in all_ids:
                    if stage == "final":
                        blocking_issues.append(
                            {"scope": aid, "error": f"Dead reference in {field}: '{ref_s}' not found in assets/ir/"}
                        )
                    else:
                        warnings.append(
                            {"scope": aid, "warning": f"Forward reference in {field}: '{ref_s}' not yet authored"}
                        )
                elif field == "supersedes" and parsed_assets[ref_s].get("status") != "deprecated":
                    blocking_issues.append(
                        {
                            "scope": aid,
                            "error": f"supersedes '{ref_s}', but '{ref_s}' status is '{parsed_assets[ref_s].get('status')}' (expected deprecated)",
                        }
                    )

    # Gate 5: Discard Ledger & Source Coverage Accounting
    discard_path = staging_dir / "discard_ledger.jsonl"
    discard_items = load_jsonl(discard_path)
    discarded_source_ids: Set[str] = set()
    manual_exclusions: Set[str] = set()
    for item in discard_items:
        if item.get("_parse_error"):
            blocking_issues.append(
                {"scope": "discard_ledger.jsonl", "error": f"Invalid JSON at line {item['_line']}"}
            )
            continue
        if item.get("source_id") and str(item.get("reason") or "").strip():
            sid = str(item["source_id"])
            discarded_source_ids.add(sid)
            if item.get("category") == "manual_exclusion":
                manual_exclusions.add(sid)

    pending = []
    for sid, src in manifest_by_id.items():
        if sid in manual_exclusions and sid not in cited_source_ids:
            continue
        if (src.get("normalize_error") or not src.get("normalized_path")
                or not (staging_dir / src["normalized_path"]).is_file()):
            pending.append(f"{sid} (normalization incomplete)")
        elif src.get("needs_ocr") or sid in manifest.get("ocr_needed_sources", []):
            pending.append(f"{sid} (OCR pending)")
    if stage == "final" and pending:
        blocking_issues.append({"scope": "source_accounting", "error":
                                f"Retry processing or record manual_exclusion with reason: {pending}"})

    unaccounted_sources = sorted(
        [
            sid
            for sid in manifest_by_id
            if sid not in cited_source_ids
            and sid not in discarded_source_ids
        ]
    )
    if stage == "final" and unaccounted_sources:
        blocking_issues.append(
            {
                "scope": "source_accounting",
                "error": (
                    f"{len(unaccounted_sources)} active source(s) neither cited in assets/ir/ "
                    f"nor logged in staging/discard_ledger.jsonl: {unaccounted_sources}"
                ),
            }
        )

    # Gate 6: Human Receipt Integrity Verification (Anti-Tamper Approval / Resolution Check)
    def _verify_receipt(receipt_path: Path, hash_key: str) -> Optional[str]:
        if not receipt_path.exists():
            return None
        try:
            doc = json.loads(receipt_path.read_text(encoding="utf-8"))
        except Exception as exc:
            blocking_issues.append({"scope": receipt_path.name, "error": f"Invalid receipt JSON: {exc}"})
            return None
        stamped_h = doc.get(hash_key)
        if stamped_h:
            clean = {k: v for k, v in doc.items() if not k.endswith("_sha256")}
            recomputed = sha256_text(json.dumps(clean, ensure_ascii=False, sort_keys=True))
            if recomputed != stamped_h:
                blocking_issues.append(
                    {
                        "scope": receipt_path.name,
                        "error": f"RECEIPT_TAMPER_BLOCK: {hash_key} mismatch (file was altered outside authorized UI/sync flow)",
                    }
                )
            return str(stamped_h)
        return sha256_file(receipt_path)

    approval_hash = _verify_receipt(staging_dir / "human_approval.json", "approval_sha256")
    resolutions_hash = _verify_receipt(staging_dir / "human_resolutions.json", "resolution_sha256")
    if lock_data.get("approval_sha256") and approval_hash and str(lock_data["approval_sha256"]) != approval_hash:
        blocking_issues.append(
            {
                "scope": "asset_lock.yaml",
                "error": "RECEIPT_MISMATCH_BLOCK: asset_lock.yaml approval_sha256 does not match staging/human_approval.json",
            }
        )

    grounding_rate = (
        round(grounded_evidence_items / total_evidence_items * 100.0, 2)
        if total_evidence_items > 0
        else 0.0
    )

    passed = len(blocking_issues) == 0
    report = {
        "schema": "asset-gate-report/v1",
        "stage": stage,
        "status": "passed" if passed else "failed",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metrics": {
            "total_ir_assets": len(ir_files),
            "total_evidence_items": total_evidence_items,
            "grounded_evidence_items": grounded_evidence_items,
            "evidence_grounding_rate_pct": grounding_rate,
            "cited_sources_count": len(cited_source_ids),
            "discarded_sources_count": len(discarded_source_ids),
            "unaccounted_sources_count": len(unaccounted_sources),
            "pending_sources_count": len(pending),
            "blocking_errors": len(blocking_issues),
            "warnings": len(warnings),
        },
        "lock_sha256": sha256_file(lock_path) if lock_path.exists() else None,
        "manifest_sha256": sha256_file(manifest_path) if manifest_path.exists() else None,
        "human_approval_sha256": approval_hash,
        "human_resolutions_sha256": resolutions_hash,
        "discard_ledger_sha256": sha256_file(discard_path) if discard_path.exists() else None,
        "ir_fingerprints": ir_fingerprints,
        "evidence_fingerprints": evidence_fingerprints,
        "blocking_issues": blocking_issues,
        "warnings": warnings,
    }

    report_path = val_dir / "asset_gate_report.json"
    if write_report:
        report_path.write_bytes(json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8"))
    return report


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Validate Asset IR quality gates and stamp SHA-256 report.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--stage", choices=("early", "final"), default="final")
    args = parser.parse_args()

    report = validate_workspace(Path(args.workspace), stage=args.stage)
    m = report["metrics"]
    icon = "[PASS]" if report["status"] == "passed" else "[FAIL]"
    print(
        f"{icon} Validation ({report['stage']}): Assets={m['total_ir_assets']} "
        f"| Grounding={m['grounded_evidence_items']}/{m['total_evidence_items']} ({m['evidence_grounding_rate_pct']}%) "
        f"| BlockingErrors={m['blocking_errors']} | Warnings={m['warnings']}"
    )
    for err in report["blocking_issues"][:15]:
        print(f"  [BLOCK] {err['scope']}: {err['error']}")
    if len(report["blocking_issues"]) > 15:
        print(f"  ... ({len(report['blocking_issues']) - 15} more blocking errors in validation/asset_gate_report.json)")
    for w in report["warnings"][:5]:
        print(f"  [WARN]  {w['scope']}: {w['warning']}")

    sys.exit(0 if report["status"] == "passed" else 1)


if __name__ == "__main__":
    main()
