# Route: Audit & Evolve (Vault Health, Freshness & Business-Skill Compilation)

Use this route when `<workspace>/assets/ir/` already holds verified enterprise assets and the user wants to audit freshness, prune/deprecate stale items, resolve overdue conflicts, or compile mature domains into RAG JSONL or an executable company `SKILL.md`.

## Step 1 — Run Vault Health & Readiness Audit

```bash
python "${SKILL_DIR}/scripts/audit_vault.py" --workspace "<workspace>"
```

Read `<workspace>/validation/vault_health_report.md` and summarize:
- Freshness rate (`freshness_rate_pct`) and stale items past `review_cycle_days`.
- Overdue `conflicted` pairs awaiting owner resolution.
- Orphan assets (single source, no graph edges).
- Domains flagged `ready_for_business_skill` (`≥ 2` active high-confidence non-L3 assets with `SOP`/`PITFALL`/`PLAYBOOK`).

## Step 2 — Owner Action Plan (`⛔ BLOCKING`)

Present concrete actions to the user and wait for explicit approval:
1. Which stale assets to **deprecate** (`status: deprecated`), **keep & refresh `valid_from`**, or **re-verify against new files**.
2. Resolve pending conflicts (via `review_ui/server.py --mode conflicts`, Excel roundtrip `sync_from_xlsx.py`, or chat confirmation).
3. Select compilation target(s): `xlsx`, `markdown`, `both`, `rag-jsonl`, `business-skill`, or `all`, confirm confidentiality ceiling (`L2_INTERNAL` vs `L3_CONFIDENTIAL`), confirm DLP mode (`preserve` raw work-node info vs `redact`), and confirm which model to use if re-extracting stale files.

## Step 3 — Apply Approved Governance Edits

- Update approved `status` / `valid_from` / `related_assets` edits directly in `assets/ir/*.md` (never alter `evidence[]` quotes without verified source re-ingestion).

## Step 4 — Re-Validate SHA-256 Gate & Compile

```bash
python "${SKILL_DIR}/scripts/validate_assets.py" --workspace "<workspace>" --stage final
python "${SKILL_DIR}/scripts/compile_assets.py" --workspace "<workspace>" --format "<target>" --max-confidentiality "<L2_INTERNAL|L3_CONFIDENTIAL>"
```

Deliver the updated health report and paths to newly compiled deliverables (including any generated `<workspace>/output/business_skills/<company>-playbook-skill/SKILL.md`).
