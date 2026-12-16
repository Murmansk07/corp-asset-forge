# Failure Recovery & Graceful Degradation Governance

Load this file only when a script fails, a gate blocks execution, or source inputs are corrupted/incomplete.

## Golden Rule 1 — Hard Gates Stop; Convenience Layers Degrade

| Situation | Severity | Required Action |
|---|---|---|
| `validate_assets.py` fails (hallucinated quote, missing `source_sha256`, unmasked PII leak, schema violation) | **Hard Block** | Stop compilation immediately. Repair offending IR files at the owning layer and re-run `--stage final`. Never delete or weaken validation checks. |
| `compile_assets.py` detects SHA-256 fingerprint mismatch | **Hard Block** | Re-run `validate_assets.py --stage final` to inspect and re-stamp the modified IR files before compiling again. |
| `openpyxl` missing when `--format xlsx` requested | **Recoverable** | Report missing dependency clearly (`pip install openpyxl`). Offer to either install it or compile `--format markdown` immediately as an interim deliverable. |
| Parse failure or pending OCR | **Final Block** | Retry or complete OCR. For a user-approved skip, log `source_id`, `category: manual_exclusion` and a nonempty `reason` in `discard_ledger.jsonl`. Report exclusions. |
| `CLAIM_REVIEW_REQUIRED` or `REVIEW_REQUIRED` | **Hard Block** | Recheck values, units and exceptions against the cited text. Update evidence, body and summary together after owner review. |
| Missing `python-pptx` / `python-docx` optional parsers | **Auto Fallback** | `normalize_sources.py` automatically falls back to Python stdlib OOXML (`zipfile` + `xml.etree.ElementTree`) extraction and logs `parser: stdlib_ooxml` in the source manifest. |
| `review_ui/server.py` port busy, headless SSH, or timeout | **Auto Degrade** | Never block the workflow on UI failure; seamlessly fall back to structured chat confirmation or Excel roundtrip (`sync_from_xlsx.py`). |
| Human edited read-only `证据溯源明细` in `.xlsx` | **Protect & Warn** | `sync_from_xlsx.py` ignores evidence edits and prints `[READ-ONLY IGNORED]` so unverified quotes can never enter Asset IR. |
| Tampered `human_approval.json` / `human_resolutions.json` | **Hard Block** | `validate_assets.py` triggers `RECEIPT_TAMPER_BLOCK`; re-confirm via Web UI or explicit user re-approval. |

## Golden Rule 2 — Repair at the Shallowest Owning Layer

- **Single Asset IR error** (e.g., bad quote, wrong enum, missing section) → edit only that `assets/ir/<ID>.md`, then re-run `validate_assets.py`.
- **Batch-wide extraction drift** (caught at Early Gate) → adjust extraction granularity or terminology alignment, fix affected batch IRs, never restart Step 1 intake.
- **New unexpected domain or confidentiality tier** discovered mid-run → pause, obtain user confirmation, update `asset_lock.yaml` (and `company_profile.yaml`), then resume from current batch.
- **Unresolved factual conflict** → never guess; mark `status: conflicted`, compile into the dedicated conflict register (`冲突待裁决表` / `CONFLICTS.md`), and hand the decision back to the business owner.
