# Deterministic Scripts Reference (For Human Maintainers Only — Do Not Load at Runtime)

All scripts require Python 3.9+ and accept explicit paths so the Agent never relies on `cd`.

| Script | Stage | Inputs | Outputs | Exit Codes |
|---|---|---|---|---|
| `vault_update.py` | Versioned updates | `--workspace <ws> begin [--input <inbox> \| --restore <revision>]`, `preview`, `commit`, `cancel`, `history [--version <revision>]` | private `.vault/`, `validation/change_report.{md,json}`, selected outputs | nonzero on stale draft, invalid plans, validation or build failure |
| `intake_profiler.py` | Step 1a | `--input <raw_inbox> --workspace <ws> [--incremental] [--no-unpack]` | `staging/source_manifest.json`, `staging/intake_summary.md`, `staging/unpacked/` | `0` OK, non-zero invalid dir |
| `normalize_sources.py` | Step 1b | `--workspace <ws> [--incremental]` | `staging/normalized/SRC-*.md`, `staging/normalize_report.json` | `0` OK |
| `pii_scanner.py` | Step 1c | `--workspace <ws> [--dlp-mode redact\|preserve\|off] [--incremental] [--profile <yaml>] [--pseudonymize] [--restore-file <f>]` | `staging/sanitized/SRC-*.md`, `staging/pii_report.json`, `.secrets/entity_vault_map.json` | `0` OK |
| `batch_planner.py` | Step 1d / 3 / 5 | `--workspace <ws> [--plan \| --next-batch \| --mark-batch <ID> --status <S>]` | `staging/pipeline_state.sqlite`, `staging/batch_plan.md`, `staging/batch_plan.json` | `0` OK |
| `asset_bm25_index.py` | Step 6 | `--workspace <ws> --mode <self-audit\|delta-vs-vault>` | `staging/reconcile_candidates.json` | `0` OK |
| `validate_assets.py` | Step 4 / 7a | `--workspace <ws> --stage <early\|final>` | `validation/asset_gate_report.json` | `0` passed, `1` blocking errors |
| `compile_assets.py` | Step 7b | `--workspace <ws> [--format xlsx\|markdown\|both\|rag-jsonl\|business-skill\|all] [--max-confidentiality L2_INTERNAL]` | `output/*.xlsx`, `output/markdown_vault/`, `output/*_rag_chunks.jsonl`, `output/business_skills/<slug>/` | `0` compiled, non-zero gate failed/tampered |
| `audit_vault.py` | Audit Route | `--workspace <ws> [--as-of YYYY-MM-DD]` | `validation/vault_health_report.json`, `validation/vault_health_report.md` | `0` OK |
| `extract_pdf_pages.py` | OCR Stage | `--workspace <ws> [--dpi 150] \| [--apply-ocr SRC-xxx --text-file <md>]` | `staging/ocr_pages/<SRC_ID>/page_*.png`, updates `staging/normalized/` | `0` OK |
| `sync_from_xlsx.py` | Post-Delivery Sync | `--workspace <ws> [--xlsx <path>] [--dry-run]` | Updates `assets/ir/*.md`, `staging/human_resolutions.json`, `staging/sync_diff_report.md` | `0` synced, `1` contradictory decision |
| `review_ui/server.py` | Step 2 / Step 6 UI | `--workspace <ws> [--mode auto\|plan\|conflicts] [--port 8765] [--no-open]` | `staging/human_approval.json`, `staging/human_resolutions.json`, updates `asset_lock.yaml` / `assets/ir/*.md` | `0` OK |
| `prompt_audit.py` | CI | `[--skill-dir <path>]` | stdout audit report | `0` OK, `1` violation |
