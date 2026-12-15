# Profile: Fast Explore (Quick Value Probe)

**Mutually exclusive with `bootstrap-vault.md`.** Use only when the user explicitly wants a rapid probe of a messy folder to see what valuable assets exist before committing to a formal company-wide precipitation run.

## Procedure

1. Run physical profiling, normalization, and PII scanning:
   ```bash
   python "${SKILL_DIR}/scripts/intake_profiler.py" --input "<raw_inbox>" --workspace "<workspace>"
   python "${SKILL_DIR}/scripts/normalize_sources.py" --workspace "<workspace>"
   python "${SKILL_DIR}/scripts/pii_scanner.py" --workspace "<workspace>"
   ```
2. Auto-generate a draft `<workspace>/asset_lock.yaml` with conservative defaults (`min_tier_to_publish: "S"`, strict PII masking enabled, target format = user requested or `both` if unspecified) — skip the blocking planning ceremony.
3. Read `references/extractor-core.md` and `references/asset-ir-contract.md`.
4. Extract top high-signal assets (focus on `Tier S` across up to 15 highest-signal files) into `<workspace>/assets/ir/` and log obvious noise into `staging/discard_ledger.jsonl`.
5. Run final validation and compilation (never bypass the provenance/DLP/SHA-256 gate even in Fast Explore):
   ```bash
   python "${SKILL_DIR}/scripts/validate_assets.py" --workspace "<workspace>" --stage final
   python "${SKILL_DIR}/scripts/compile_assets.py" --workspace "<workspace>" --format "<xlsx|markdown|both>"
   ```
6. Deliver a compact **Value Discovery Brief** showing: estimated signal-to-noise ratio, top discovered insights, detected risks/PII/conflicts, and paths to the compiled preview outputs.
