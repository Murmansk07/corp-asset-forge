# Route: Incremental Ingest (Existing Vault Update)

Use this route when `<workspace>/assets/ir/` already holds verified enterprise assets and the user brings a new batch of local files (`<new_inbox>`) to absorb without re-processing historical files.

## Step 1 — Incremental Intake, Normalization & DLP Scan

```bash
python "${SKILL_DIR}/scripts/intake_profiler.py" --input "<new_inbox>" --workspace "<workspace>" --incremental
python "${SKILL_DIR}/scripts/normalize_sources.py" --workspace "<workspace>" --incremental
python "${SKILL_DIR}/scripts/pii_scanner.py" --workspace "<workspace>" --incremental --dlp-mode preserve
```

Verify only newly added / modified files enter the new staging batch; files matching existing historical SHA-256 hashes are automatically skipped as `already_ingested`.

## Step 2 — Proactive Choice Confirmation (`⛔ BLOCKING`)

1. Read existing `<workspace>/asset_lock.yaml` and `<workspace>/company_profile.yaml`.
2. Proactively confirm with the user in one concise turn:
   - **DLP mode**: continue existing locked `dlp_mode` (`preserve` / `redact` / `off`) or switch for this batch (especially if new work-node/sensitive items were detected);
   - **OCR / Model selection**: if `NeedsOCR > 0` or a large delta batch triggers subagents, ask which OCR/extraction model to use;
   - **Target format & new domains**: confirm whether to keep current `delivery_format` and whether new domains should be added.
3. If the confirmed `dlp_mode` differs from `preserve`, re-run `pii_scanner.py --incremental --dlp-mode <chosen>`.

## Step 3 — Extract Candidate Delta IRs

Switch role to **Extractor** (`references/extractor-core.md` + `references/asset-ir-contract.md`).

- Write newly extracted candidate Asset IRs into `<workspace>/staging/delta_ir/` (do **not** overwrite existing `assets/ir/` directly before BM25 reconciliation).
- Append noise items to `<workspace>/staging/discard_ledger.jsonl`.

## Step 4 — BM25 Against Existing Vault & Reconcile

Switch role to **Reconciler** (`references/reconciler-core.md`).

```bash
python "${SKILL_DIR}/scripts/asset_bm25_index.py" --workspace "<workspace>" --mode delta-vs-vault
```

For each candidate in `staging/delta_ir/`:
- **`CREATE`**: Move into `assets/ir/` with next sequential ID.
- **`MERGE`**: Append new `evidence[]` and enriched details into the existing Asset IR in `assets/ir/`; remove candidate file.
- **`SUPERSEDE`**: Move new IR into `assets/ir/` with `supersedes: [<old_id>]`; mark `<old_id>` as `status: deprecated`.
- **`CONFLICT`**: Move new IR into `assets/ir/` with `status: conflicted`, cross-link `conflicts_with` on both sides, and surface to the user for decision.

## Step 5 — Re-Validate & Re-Compile

```bash
python "${SKILL_DIR}/scripts/validate_assets.py" --workspace "<workspace>" --stage final
python "${SKILL_DIR}/scripts/compile_assets.py" --workspace "<workspace>" --format "<xlsx|markdown|both>"
```

Deliver a delta summary showing: new assets created, existing assets merged, obsolete assets deprecated, conflicts surfaced, and refreshed `.xlsx` / Markdown paths.
