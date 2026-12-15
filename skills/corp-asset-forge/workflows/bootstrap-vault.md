# Route: Bootstrap Vault (Default Full Pipeline)

Use this route to transform a messy local company file bundle into verified, evidence-grounded enterprise data assets compiled into user-selected **Excel (`.xlsx`)** and/or **Markdown (`.md`)** deliverables.

---

## Step 1 — Physical Intake, Normalization & DLP Scan (Deterministic Scripts)

Run all three scripts via `${SKILL_DIR}/scripts/` against `<raw_inbox>` and `<workspace>`. Do not manually browse raw binary files before profiling completes.

```bash
python "${SKILL_DIR}/scripts/intake_profiler.py" --input "<raw_inbox>" --workspace "<workspace>"
python "${SKILL_DIR}/scripts/normalize_sources.py" --workspace "<workspace>"
python "${SKILL_DIR}/scripts/pii_scanner.py" --workspace "<workspace>"
python "${SKILL_DIR}/scripts/batch_planner.py" --workspace "<workspace>" --plan
```

Verify stdout summaries:
- Total raw files, exact duplicates dropped (`SHA-256`), version chains grouped (`SimHash` / filename pattern), unsupported files skipped.
- Normalized line-numbered Markdown files generated under `<workspace>/staging/normalized/`.
- PII/secret hits flagged and sanitized copies written to `<workspace>/staging/sanitized/`.

> **Rule**: Always read `<workspace>/staging/sanitized/` (not raw files) during extraction whenever PII redaction is enabled.

---

## Step 2 — Strategy, Scope Lock & Output Format Choice (`⛔ BLOCKING`)

Switch role to **Strategist** (`references/strategist-core.md`).

1. Inspect the compact intake summary (`staging/intake_summary.md` and `staging/pii_summary.md`), plus `<workspace>/company_profile.yaml` if present (otherwise draft one using `templates/company-profile.template.yaml`).
2. Draft `<workspace>/curation_spec.md` (via `templates/curation-spec.template.md`) summarizing data health, proposed `domains_allowed`, noise criteria (`Tier S/A` vs `Tier N`), and output choices (`xlsx` / `markdown` / `both`).
3. Present the summary — optionally launching `python "${SKILL_DIR}/scripts/review_ui/server.py" --workspace "<workspace>" --mode plan` (auto-degrading to chat confirmation if headless) — and **STOP (`⛔ BLOCKING`)** until the user confirms target format, domains/noise rules, and confidentiality/PII policy.
4. Once confirmed (via Web UI receipt or explicit chat confirmation), ensure `<workspace>/asset_lock.yaml` and `<workspace>/staging/human_approval.json` are written before proceeding.

---

## Step 3 — Sample Batch Extraction (Batch 01)

Switch role to **Extractor** (`references/extractor-core.md` + `references/asset-ir-contract.md`).

1. Query `batch_planner.py --workspace "<workspace>" --next-batch` to fetch `BATCH-01` (automatically assembled across diverse formats).
2. Read its sanitized files (`staging/sanitized/SRC-xxx.md`) with line numbers and apply the 3-tier value funnel:
   - **`Tier S` / `Tier A`**: Author atomic Asset IR files in `<workspace>/assets/ir/<TYPE>-<YYYY>-<NNNN>.md` with exact `source_id`, `source_sha256`, `location` (`#Lstart-Lend`), and verbatim `quote`.
   - **`Tier N` (Noise / Superseded Draft)**: Append one JSON line to `<workspace>/staging/discard_ledger.jsonl` with `source_id`, `original_path`, `category`, and `reason`.
3. Mark completion in SQLite: `python "${SKILL_DIR}/scripts/batch_planner.py" --workspace "<workspace>" --mark-batch BATCH-01 --status extracted`.

---

## Step 4 — Early Gate & Systematic Calibration (`⛔ BLOCKING` if method fault)

Run the validator in early mode immediately after Batch 01:

```bash
python "${SKILL_DIR}/scripts/validate_assets.py" --workspace "<workspace>" --stage early
```

Before fixing individual errors, emit one explicit diagnostic line in chat:

```text
gate-signal: method=<none or systemic bias> | asset-local=<count> | coverage-gap=<missing primitives or domains>
```

- If **≥ 2 assets share the same directional error** (e.g., quotes paraphrased instead of verbatim, domain slug outside `asset_lock.yaml`, granularity too coarse/fine, noise leaking in), treat as a **method fault**: fix the extraction rule/approach and repair Batch 01 first.
- Re-run `--stage early` until 0 blocking errors before scaling to remaining batches.

---

## Step 5 — Full Batch Extraction & Long-Run Anti-Drift

Loop with `python "${SKILL_DIR}/scripts/batch_planner.py" --workspace "<workspace>" --next-batch` until `[DONE]` (prefer isolated subagents per batch for > 15 files):

1. Whenever `--next-batch` emits `[REMINDER] Re-read asset_lock.yaml`, silently re-read `<workspace>/asset_lock.yaml` before extracting.
2. Whenever `--next-batch` emits `Split Resume` (or context grows heavy), stop cleanly after marking the current batch; a fresh chat window picks up seamlessly from `staging/pipeline_state.sqlite`.
3. Mark each finished batch via `--mark-batch <BATCH_ID> --status extracted`, ensuring every active source lands in `assets/ir/` or `staging/discard_ledger.jsonl`.

---

## Step 6 — Local BM25 Deduplication & Conflict Audit

Switch role to **Reconciler** (`references/reconciler-core.md`).

1. Run the zero-dependency BM25 similarity and conflict scanner across all extracted Asset IR files:

```bash
python "${SKILL_DIR}/scripts/asset_bm25_index.py" --workspace "<workspace>" --mode self-audit
```

2. Inspect flagged candidate pairs in `<workspace>/staging/reconcile_candidates.json` (only the flagged top pairs, not full corpora):
   - **Duplicate / Complementary** → `MERGE` into one richer Asset IR (combine `evidence[]` lists, delete redundant duplicate IR).
   - **Clear Newer Revision** → `SUPERSEDE` (add old ID to new asset's `supersedes`, mark old asset `status: deprecated`).
   - **Contradictory Facts / Rules without clear authority** → Mark both `status: conflicted`, populate `conflicts_with`, and record the conflict summary.
3. If any `status: conflicted` assets exist:
   - Present conflicting quotes side-by-side — optionally opening `review_ui/server.py --mode conflicts` — and pause (`⛔ BLOCKING`) for user resolution, **or** let the user defer resolution into Excel (`冲突待裁决表`) and later sync back via `sync_from_xlsx.py`.

---

## Step 7 — Final Hard Validation, SHA-256 Gate & Multi-Target Compilation

### Step 7a — Final Validation Gate

```bash
python "${SKILL_DIR}/scripts/validate_assets.py" --workspace "<workspace>" --stage final
```

Enforces schema compliance, verbatim provenance grounding, zero unmasked PII, link/coverage accounting, and stamps `<workspace>/validation/asset_gate_report.json` with SHA-256 digests. Repair any blocking error at the owning layer and re-run until `status == "passed"`.

### Step 7b — Fingerprint-Verified Compilation

```bash
python "${SKILL_DIR}/scripts/compile_assets.py" --workspace "<workspace>" --format "<xlsx|markdown|both>"
```

Recomputes live SHA-256 digests of all IR files before exporting; refuses to run if stale or unverified.

### Step 7c — Final Delivery Report

Summarize funnel counts (raw → deduped/discarded → verified assets by primitive & tier), `100%` grounding rate, pending conflicts, and exact clickable output paths under `<workspace>/output/`.
