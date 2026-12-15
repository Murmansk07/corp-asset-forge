---
name: corp-asset-forge
description: >
  Industrial-grade enterprise data precipitation and experience accumulation workflow.
  Ingests messy local multi-format company files (Word .docx, PDF, Excel .xlsx/.csv,
  PPT .pptx, Markdown, TXT, and IM chat exports), filters noise, scans PII, extracts
  evidence-grounded Asset IR cards (FACT/DECISION/SOP/PITFALL/PLAYBOOK/ENTITY),
  detects cross-document duplicates and conflicts via local BM25, verifies provenance
  and SHA-256 gate fingerprints, and compiles user-selected deliverables in Excel
  (.xlsx) and/or structured Markdown (.md). Use when the user asks to organize messy
  company documents, precipitate enterprise data assets, extract team experience or
  SOPs/postmortems, deduplicate/audit knowledge files, or convert raw folders into
  structured xlsx or Markdown data asset records.
metadata:
  version: "1.0.0-mvp"
  standard: "agentskills/v1"
  python_min: "3.9"
---

# Corp Asset Forge Skill

`corp-asset-forge` is a routed enterprise data-precipitation workflow. This entry owns global execution discipline, path anchoring, vocabulary, and route selection only; each selected route owns its detailed procedure.

## Mandatory Load Order

**Hard rule — paths before commands**: Retain the host-provided absolute directory containing this file as `SKILL_DIR`. In every shell command, expand `${SKILL_DIR}` explicitly (for example `python "${SKILL_DIR}/scripts/intake_profiler.py" ...`). **Never run `cd`**, never rely on CWD to locate Skill scripts, and never guess script paths. On Windows, if `python3` is unavailable or hits the Store stub, use `python`.

1. Read this file.
2. Read `${SKILL_DIR}/workflows/routing.md` using the concrete absolute path.
3. Select **exactly one** top-level route (and optional profile) from `routing.md`.
4. Read **only** the selected route file and the role references it explicitly triggers.

| Selected Route / Profile | Runtime Authority |
|---|---|
| Onboard new company standards | [`workflows/onboard-company.md`](workflows/onboard-company.md) |
| Bootstrap vault — Default (full pipeline) | [`workflows/bootstrap-vault.md`](workflows/bootstrap-vault.md) |
| Bootstrap vault — Fast Explore profile | [`workflows/profiles/fast-explore.md`](workflows/profiles/fast-explore.md) |
| Incremental ingest into existing vault | [`workflows/incremental-ingest.md`](workflows/incremental-ingest.md) |
| Audit vault freshness & compile business Skill | [`workflows/audit-and-evolve.md`](workflows/audit-and-evolve.md) |

**Hard rule — single sovereignty**: Once one route/profile is selected, **never** load another top-level route or competing profile into context. Failure recovery rules live in [`workflows/governance/failure-recovery.md`](workflows/governance/failure-recovery.md) and are loaded only when an error or blocked gate occurs.

---

## Core Vocabulary

One meaning per term across every file in this Skill:

| Term | Exact Meaning |
|---|---|
| **Raw Inbox** | Read-only folder of messy local files (`.docx`, `.pdf`, `.xlsx`, `.csv`, `.pptx`, `.md`, `.txt`, chat `.json`). |
| **Workspace** | Output/working directory (`staging/`, `assets/ir/`, `validation/`, `output/`). |
| **Company Profile** | `company_profile.yaml` holding one company's domains, glossary, noise rules, and DLP policy. |
| **Asset IR** | Constrained YAML+Markdown card in `assets/ir/<ASSET_ID>.md`; compiles to `.xlsx` and/or `.md`. |
| **Six Primitives** | `FACT`, `DECISION`, `SOP`, `PITFALL`, `PLAYBOOK`, `ENTITY`. |
| **Value Tier** | `S` (Core), `A` (Reference), `N` (Noise → logged in `staging/discard_ledger.jsonl`). |
| **Delivery Target** | User-selected output: `xlsx`, `markdown`, `both`, `rag-jsonl`, `business-skill`, or `all`. |
| **Evidence Grounding** | Verbatim `quote` + `source_sha256` + `#Lstart-Lend` verified mechanically by `validate_assets.py`. |
| **Gate Fingerprint** | SHA-256 digest map in `validation/asset_gate_report.json` checked by `compile_assets.py`. |

---

## Global Execution Discipline

1. **Physical profiling first** — Never estimate file counts, formats, duplicates, or PII by guessing. Always run `intake_profiler.py`, `normalize_sources.py`, and `pii_scanner.py` before planning.
2. **Blocking gates stop** — At every `⛔ BLOCKING` gate (Scope/Target/DLP confirmation, Early Gate failure, unresolved `CONFLICT` decision, or Final Validation failure), stop and wait for explicit user confirmation or root-cause fix. Never forge user approvals or silently downgrade quality.
3. **Evidence or discard** — Never invent facts, numbers, dates, or quotes not present in normalized sources. Low-value chatter, duplicates, and ungrounded opinions go to `discard_ledger.jsonl`, never padded into fake assets.
4. **Never guess conflicts** — When two authoritative sources contradict each other without a clear superseding timeline, mark status `conflicted` and surface to the user.
5. **Token-safe script output** — Scripts write verbose JSON details to `staging/` or `validation/` and print compact summaries to stdout. Do not dump entire raw JSON reports into context unless inspecting specific blocking error items.
6. **Fingerprint-locked delivery** — Never deliver compiled `xlsx` or `markdown` artifacts by bypassing `validate_assets.py` and `compile_assets.py`. Any edit to an Asset IR file after validation requires re-running final validation before compilation.
7. **Act at the owning layer** — Fix single-asset issues in that IR file, schema/domain gaps in `asset_lock.yaml` (with user consent), and parser issues at the source normalization layer.

## Communication Rules

- Match the user's language (Chinese or English) for all chat explanations, confirmation prompts, and compiled asset text; keep Asset IR frontmatter keys and enum IDs (`FACT`, `L2_INTERNAL`, etc.) in exact canonical English.
- Before switching roles (`Strategist` / `Extractor` / `Reconciler`), read the target role file and emit:

```markdown
## [Role Switch: <Role Name>]
📖 Loaded role: references/<filename>.md
📋 Task: <one-line objective>
```
