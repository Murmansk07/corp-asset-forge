# Audit freshness, maintain policies and compile

## 1. Inspect

```bash
python "${SKILL_DIR}/scripts/audit_vault.py" --workspace "<workspace>"
```

Read `validation/vault_health_report.md`. Report overdue reviews by owner, held assets, upcoming expiry, conflicts, isolated cards and recommended domains. An explicit valid_until is inclusive. Overdue review blocks publication only if value_gate.block_overdue is enabled.

## 2. Obtain decisions

Confirm the actions, DLP, format, confidentiality ceiling and model if extraction is needed. Keep original valid_from when reviewing. For a history-only request, use `vault_update.py --workspace "<workspace>" history` with optional `--version 000001` and stop.

## 3. Stage governance edits

For approved edits use `vault_update.py --workspace "<workspace>" begin` without an inbox, or `begin --restore 000001` for an approved restore preview. Work on the returned draft. Excel sync or the conflict review UI should target this draft. For review, expiry extension, retirement or source withdrawal, edit draft plan.json, for example:

```json
{"actions":[{"op":"REVIEW","id":"SOP-2026-0001","reason":"Owner verified current procedure","valid_until":"2027-06-30"}]}
```

DEPRECATE takes an active asset ID, WITHDRAW takes a source ID. Both require a reason. Run `vault_update.py --workspace "<workspace>" preview --format "<target>"`. Present draft validation/change_report.md, including reactivated and impacted cards, for confirmation. On approval run the same command with `commit` replacing `preview`.

## 4. Compile only

When no edits are needed, or for a specific domain or stricter ceiling, run:

```bash
python "${SKILL_DIR}/scripts/validate_assets.py" --workspace "<workspace>" --stage final
python "${SKILL_DIR}/scripts/compile_assets.py" --workspace "<workspace>" --format "<target>" --max-confidentiality "<level>"
```

Respect the stricter of requested and locked levels. Only provide selected deliverables. Excel and Markdown include full internal history.
