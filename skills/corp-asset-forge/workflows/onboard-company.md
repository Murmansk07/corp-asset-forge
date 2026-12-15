# Route: Onboard Company (Create / Update Company Profile)

Use this route when setting up reusable precipitation standards for a new company (or updating an existing company's taxonomy, glossary, and DLP redlines) before processing large file dumps.

## Step 1 — Gather Context

Switch role to **Strategist** (`references/strategist-core.md`).

1. If the user provided 2–5 representative sample files (company handbook, org chart, product deck, past postmortem), run lightweight profiling and normalization on them to extract real vocabulary and structure.
2. Otherwise, interview the user concisely (at most 5 bundled questions in one turn):
   - Industry & core business lines (to shape `domains`)
   - Most valuable experience types to capture (e.g., delivery pitfalls, pricing/quotes, technical ADRs, sales playbooks, manufacturing specs)
   - Typical recurring noise to exclude (e.g., daily attendance, automated bot alerts, blank templates)
   - **DLP / redaction preference**: retain full work-node details without redaction (`preserve` / `off`) vs auto-redact PII (`redact`, optional customer pseudonymization)
   - **Default delivery format & model preference**: `xlsx` / `markdown` / `both` / `rag-jsonl` / `business-skill`, plus preferred extraction/OCR model tier

## Step 2 — Clone Closest Industry Seed & Confirm `company_profile.yaml` (`⛔ BLOCKING`)

1. Pick the closest industry seed from [`templates/industry-seeds/README.md`](../templates/industry-seeds/README.md) (5 vertical seeds: SaaS R&D, E-Commerce, Manufacturing, B2B Sales/Consulting, Customer Support/Ops) or fallback to [`templates/company-profile.template.yaml`](../templates/company-profile.template.yaml), and tailor `<workspace>/company_profile.yaml`.
2. Present a readable summary table of domains, glossary entries, value priorities, noise rules, and DLP policy (including whitelists and optional pseudonymization).
3. Wait for user confirmation (`⛔ BLOCKING`), finalize `company_profile.yaml`, and stop cleanly (ready for future `bootstrap-vault` or `incremental-ingest` runs).
