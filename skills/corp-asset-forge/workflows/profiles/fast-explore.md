# Profile: Fast Explore (Quick Value Probe)

**Mutually exclusive with `bootstrap-vault.md`.** Use only when the user explicitly wants a rapid probe of a messy folder to see what valuable assets exist before committing to a formal company-wide precipitation run.

## Procedure

1. Run physical profiling, normalization, and **non-destructive** PII audit (`--dlp-mode preserve`):
   ```bash
   python "${SKILL_DIR}/scripts/intake_profiler.py" --input "<raw_inbox>" --workspace "<workspace>"
   python "${SKILL_DIR}/scripts/normalize_sources.py" --workspace "<workspace>"
   python "${SKILL_DIR}/scripts/pii_scanner.py" --workspace "<workspace>" --dlp-mode preserve
   ```
2. **Proactive 1-Turn Check (`⛔ BLOCKING` if any choice is unset)**: Before extracting, proactively ask the user in one concise prompt for any unspecified choices among:
   - **DLP mode** (especially if `total_pii_detected > 0`): `preserve` (不脱敏，保留工作节点原文) vs `redact` (脱敏) vs `off`;
   - **Delivery format**: `xlsx` / `markdown` / `both`;
   - **Model / OCR choice** (only if `NeedsOCR > 0` or user wants a specific model for extraction).
   If the user picks `redact` or `off`, re-run `pii_scanner.py --dlp-mode <chosen>`, then write draft `<workspace>/asset_lock.yaml` (`min_tier_to_publish: "S"`).
3. Read `references/extractor-core.md` and `references/asset-ir-contract.md`.
4. Extract top high-signal assets (focus on `Tier S` across up to 15 highest-signal files) into `<workspace>/assets/ir/` and log obvious noise into `staging/discard_ledger.jsonl`.
5. Run final validation and compilation (never bypass the provenance/DLP/SHA-256 gate even in Fast Explore):
   ```bash
   python "${SKILL_DIR}/scripts/validate_assets.py" --workspace "<workspace>" --stage final
   python "${SKILL_DIR}/scripts/compile_assets.py" --workspace "<workspace>" --format "<xlsx|markdown|both>"
   ```
6. Deliver a compact **Value Discovery Brief** showing: estimated signal-to-noise ratio, top discovered insights, detected risks/PII/conflicts, and paths to the compiled preview outputs.
