# Incremental ingest and revision history

Use an existing verified vault. Keep all work inside a private draft until the owner reviews the impact. Historical files missing from a new batch remain valid.

## 1. Open one draft

Read the current lock and company profile. Confirm DLP choice, output format, and any OCR or model choice with the user. Never weaken the approved policy. Use the chosen mode.

```bash
python "${SKILL_DIR}/scripts/vault_update.py" --workspace "<workspace>" begin --input "<new_inbox>" --dlp-mode "<mode>"
```

The command snapshots verified work and processes new hashes. Use its returned `draft` path for extraction, OCR, reports, and reconciliation. Resume an existing draft if present. Never cancel someone else's work. Report failed parsing and OCR, repair or document approved exclusions before preview.

## 2. Propose changes

Switch to Extractor using `references/extractor-core.md` and `references/asset-ir-contract.md`. Write each candidate with a new ID under `<draft>/staging/delta_ir/`. Leave supersedes and conflicts_with empty. Log noise with a reason in the draft discard ledger.

Switch to Reconciler using `references/reconciler-core.md`.

```bash
python "${SKILL_DIR}/scripts/asset_bm25_index.py" --workspace "<draft>" --mode delta-vs-vault
```

Review both within-batch and new-to-existing pairs. Put one decision per candidate in `<draft>/plan.json`. Example:

```json
{"actions":[{"op":"SUPERSEDE","id":"FACT-2026-0005","target":"FACT-2026-0004","reason":"Approved new delivery policy"}]}
```

- CREATE adds a distinct card. MERGE appends evidence to the target and keeps its ID and text. SUPERSEDE retires the target. CONFLICT holds both for resolution. For two new conflicting cards, CREATE the first, then CONFLICT the second against it.
- WITHDRAW takes a source ID and holds all citing cards. Only use for explicit withdrawals. REVIEW records a new review date and optionally a confirmed valid_until. DEPRECATE retires an active card. Always include a reason.

## 3. Preview and commit

```bash
python "${SKILL_DIR}/scripts/vault_update.py" --workspace "<workspace>" preview --format "<target>"
```

Read `<draft>/validation/change_report.md`, summarize impacts, replacements and unresolved conflicts, and wait for the owner's decision. Re-preview after edits. Commit only the approved plan with the same format.

```bash
python "${SKILL_DIR}/scripts/vault_update.py" --workspace "<workspace>" commit --format "<target>"
```

Report the revision, affected IDs and selected outputs. Only share authorized deliverables. The private archive and internal ledger can contain sensitive data.

## 4. History and recovery

Use `vault_update.py --workspace "<workspace>" history` with optional `--version 000001`. To restore, use `begin --restore 000001` instead of intake. Preview and commit as above, reviewing any reactivated knowledge. Restoration creates a new version under current policy.
