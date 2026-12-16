<div align="center">

# Corp Asset Forge

**Industrial Agent Skill that turns messy local company files into verified Excel / Markdown / RAG & executable `SKILL.md` — offline-first, with evidence checks.**

[English](README.md) | [简体中文](README_CN.md)

[![CI](https://github.com/Murmansk07/corp-asset-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/Murmansk07/corp-asset-forge/actions/workflows/ci.yml)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-v1_Standard-1b365d?style=flat-square)](skills/corp-asset-forge/SKILL.md)
[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](requirements.txt)
[![Tests](https://img.shields.io/badge/Tests-60%2F60_Passing-15803d?style=flat-square)](tests/)
[![License](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)
[![Hosts](https://img.shields.io/badge/Hosts-Claude_Code_%7C_Cursor_%7C_Antigravity_%7C_Codex-2563eb?style=flat-square)](#quick-install)

```bash
# One-line install via Agent Skills CLI (Claude Code / Cursor / Codex / Antigravity)
npx skills add Murmansk07/corp-asset-forge
```

</div>

---

## Visual Showcase

**In 20 seconds, see how scattered files become a reusable AI skill.**

![From local files to verified assets and an AI skill](docs/assets/demo-workflow-en.gif)

<details>
<summary>View full-resolution screenshots and validation results</summary>

### 1. Messy Local Folder &rarr; Verified 5-Sheet Excel Ledger + Auto-Compiled Company `SKILL.md`
![Before and After Showcase](docs/assets/01-before-after-showcase.png)

### 2. Built-In Zero-Dependency Local Web Console (Side-by-Side Conflict Resolution)
![Web Conflict Resolution Console](docs/assets/02-web-conflict-console.png)

### 3. Six Physical Gates: Anti-Hallucination & SHA-256 Post-Validation Tamper Protection
![Anti-Hallucination and SHA-256 Gate Showcase](docs/assets/03-anti-hallucination-sha256-gate.png)

</details>

---

## What It Does

`corp-asset-forge` is a cross-platform **Agent Skill** for enterprise data precipitation and organizational knowledge retention. Point it at any chaotic local folder of company documents, spreadsheets, slides, emails, and IM chat exports, and it turns raw chaos into audited, structured corporate data assets:

- **Multi-Format Local Ingestion**: Parses `.docx`, `.pdf` (dual `pypdf` + `pymupdf` fallback + scanned PDF OCR stage), `.xlsx`/`.csv`/`.tsv` (auto statistical profiling for large tables > 120 rows), `.pptx` (built-in stdlib OOXML fallback including **speaker notes**), `.md`/`.txt`, WeChat/Feishu chat exports (`.json`/`.jsonl`/multi-line `.txt`), `.eml` emails (strips nested reply chains), `.html`, and `.zip` archives (with **Zip Slip** & **Zip Bomb** guards).
- **Signal-over-Noise Extraction**: Filters casual chatter, duplicates, and superseded drafts into an auditable `discard_ledger.jsonl`, distilling durable experience into six universal primitives — **`FACT`**, **`DECISION`**, **`SOP`**, **`PITFALL`**, **`PLAYBOOK`**, and **`ENTITY`**.
- **Proactive User Choices (Zero Silent Defaults)**: Never silently strips work-node details or guesses models. Always runs non-destructive profiling first, then proactively asks the user to choose **DLP mode** (`preserve` full work-node details vs `redact` PII vs `off`), **delivery target**, and **extraction/OCR models**.
- **Four Verified Targets + Excel Roundtrip**: After passing 6 physical gates and SHA-256 fingerprinting, compiles losslessly into:
  1. **Excel Asset Ledger (`.xlsx`)** — 5 formatted sheets (`Dashboard`, `Asset Ledger`, `Evidence Audit`, `Pending Conflicts`, `Discard Ledger`) with **safe Excel-to-IR roundtrip sync** (`sync_from_xlsx.py`) so business managers can edit/resolve conflicts directly in Excel!
  2. **Markdown Vault (`.md`)** — Git/Obsidian-ready bidirectional linked records with domain & primitive indexes.
  3. **RAG-Ready Chunks (`.jsonl`)** — Tagged with confidentiality, status, entity, and source metadata (auto-excludes `deprecated`, `conflicted`, and `L3_CONFIDENTIAL`).
  4. **Executable Company Business Skill (`SKILL.md`)** — Automatically compiles verified SOPs, pitfalls, and playbooks into a standalone company `SKILL.md` bundled with a zero-dependency offline BM25 retriever (`search_knowledge.py`).

---

## Why `corp-asset-forge`?

Dumping hundreds of messy company files directly into an LLM summarizer or vector database fails in six predictable ways:

| Real-World Failure Mode | Typical AI Summary / Naive RAG | `corp-asset-forge` Engineering Solution |
| :--- | :--- | :--- |
| **Noise-as-Asset** | Summarizes lunch chatter and obsolete drafts into fake wikis | **3-Tier Value Funnel + `discard_ledger.jsonl`**: explicit noise accounting, zero padding |
| **Hallucinations & Lost Provenance** | Invents metrics or drops who/when/where | **Evidence-First Asset IR**: every card binds `source_sha256 + line range + verbatim quote`, verified mechanically |
| **Cross-Doc Contradictions** | Sales says 99.9% SLA, Ops says 99.5%; AI guesses or stacks both | **Pure-Stdlib Okapi BM25 + Numeric Divergence Detector**: surfaces conflicts to human owners |
| **Context Overflow & Drift** | Drops files or forgets taxonomy halfway through 500 files | **SQLite Topic/Token Batcher (`batch_planner.py`) + Early Gate + Split Window Resume** |
| **Business Teams Can't Edit Markdown** | Managers won't edit YAML frontmatter; AI skips human sign-off | **Local Web Console (`review_ui/server.py`)** + **Excel Roundtrip Sync (`sync_from_xlsx.py`)** with SHA-256 receipts |
| **Static Docs Gather Dust** | Wiki sits unread; every new company requires rewriting prompts | **5 Industry Seed Profiles** + **Auto-Compiled Company `SKILL.md`** that equips team AI agents directly |

---

## End-to-End Compiler Architecture

[![Local processing, human review, validation, four output formats and Excel feedback](docs/assets/architecture-en.svg)](docs/assets/architecture-en.svg)

<details>
<summary>View the Mermaid flowchart</summary>

```mermaid
flowchart LR
    A["Messy Local Files<br/>Word / PDF / Excel / PPT<br/>IM Chat / EML / HTML / ZIP"] --> B["Physical Profiler & Parser<br/>Safe ZIP · Dedup · Version Chain<br/>Big-Table Stats · OCR Stage"]
    B --> C["Configurable DLP Engine<br/>Preserve Raw / Redact PII<br/>Reversible Pseudonymization"]
    C --> D["SQLite Batch Planner<br/>Early Gate + Split Resume"]
    D --> E["Local BM25 Conflict Audit<br/>Web Console / Human Sign-Off"]
    E --> F["Constrained Asset IR<br/>6 Universal Primitives"]
    F --> G{"6 Physical Gates<br/>Verbatim Check · DLP · Receipts<br/>SHA-256 Gate Stamp"}
    G -->|"Verified"| H1["Excel Ledger<br/>5 Sheets (.xlsx)"]
    G -->|"Verified"| H2["Markdown Vault<br/>Bidirectional (.md)"]
    G -->|"Verified"| H3["RAG Chunks<br/>Metadata (.jsonl)"]
    G -->|"Verified"| H4["Company Business Skill<br/>SKILL.md + Offline BM25"]
    H1 -.->|"Manager resolves conflicts in Excel"| Sync["sync_from_xlsx.py<br/>Read-Only Evidence Guard"]
    Sync -.-> G
```

</details>

---

## Quick Install

### Option 1: One-Line Skills CLI (Recommended)

```bash
npx skills add Murmansk07/corp-asset-forge
pip install -r requirements.txt
```

### Option 2: Claude Code Plugin Marketplace

```bash
/plugin marketplace add Murmansk07/corp-asset-forge
/plugin install corp-asset-forge@corp-asset-forge
```

### Option 3: Manual Clone & Mount (Any Agent Host)

```bash
git clone https://github.com/Murmansk07/corp-asset-forge.git
cd corp-asset-forge
pip install -r requirements.txt
```

Copy or symlink `skills/corp-asset-forge/` into your host's skills directory:

| Host | Project Path | Global Path |
| :--- | :--- | :--- |
| **Claude Code** | `.claude/skills/corp-asset-forge/` | `~/.claude/skills/corp-asset-forge/` |
| **Cursor / Codex** | `.agents/skills/corp-asset-forge/` or `.cursor/skills/corp-asset-forge/` | `~/.agents/skills/corp-asset-forge/` |
| **Antigravity** | `.agents/skills/corp-asset-forge/` | Global skills directory |

> Core Okapi BM25 retrieval, SimHash, SHA-256 gates, local Web console, Markdown/Skill compilation, and OOXML fallback parsing (`.pptx`/`.docx`/`.xlsx`) use **Python 3.9+ stdlib only**. Lightweight packages (`openpyxl`, `pypdf`, `python-docx`, `pyyaml`) unlock rich Excel formatting and PDF extraction.

---

## Natural-Language Usage Examples

Once mounted, simply speak naturally — [`routing.md`](skills/corp-asset-forge/workflows/routing.md) activates exactly one mutually exclusive route:

- **Bootstrap a messy company archive** (`bootstrap-vault`)
  > "Organize all messy historical docs in `D:\company_archive` into verified data assets — ask me whether to redact or keep full work-node details, and compile into Excel + Markdown."
- **Quick value probe** (`fast-explore`)
  > "Run a quick scan on `D:\raw_dump` to see what high-value lessons are hidden inside."
- **Incremental weekly ingest** (`incremental-ingest`)
  > "Absorb the new Q4 meeting transcripts and incident reports in `D:\inbox_q4` into our existing vault `D:\acme_vault`, flagging any contradictions."
- **Onboard a new company from industry seeds** (`onboard-company`)
  > "We are a discrete manufacturing company — create a tailored domain taxonomy, glossary, and DLP policy from your industry seeds."
- **Audit freshness & compile an executable business Skill** (`audit-and-evolve`)
  > "Audit `D:\acme_vault` for stale records and compile our mature non-confidential SOPs and pitfalls into a ready-to-use company `SKILL.md`."

---

## Live Demo & Verified 5-KPI Benchmark (`examples/acme-demo`)

The repository includes a full messy enterprise dataset (11 mixed files: versioned `.docx` + exact byte duplicate, `.xlsx` with PII/DB URI, `.pptx` with speaker notes, `.pdf` P0 postmortem, Feishu chat `.json` with cross-doc SLA conflict + API key, `.md` SOP/Playbook, social chatter `.txt`, and `.png`) with all compiled outputs checked in for instant inspection:

| Benchmark KPI (`evals/score_eval.py`) | Measured Score | Target Threshold | Result |
| :--- | :---: | :---: | :---: |
| Signal Recall | **100.0%** | &ge; 85% | PASS |
| Noise Rejection Precision | **100.0%** | &ge; 90% | PASS |
| Evidence Grounding Rate (Mechanical Check) | **100.0%** (13/13) | **100%** | PASS |
| Cross-Doc Conflict Detection Recall | **100.0%** (SLA 99.9% vs 99.5%) | &ge; 85% | PASS |
| PII Zero-Leak Rate (in `redact` mode) | **100.0%** (4/4 blocked) | **100%** | PASS |

**Inspect live demo outputs directly on GitHub**:
- 5-Sheet Excel Ledger: [xingyun-saas_data_assets.xlsx](examples/acme-demo/workspace/output/xingyun-saas_data_assets.xlsx)
- Markdown Vault: [markdown_vault/README.md](examples/acme-demo/workspace/output/markdown_vault/README.md)
- Filtered RAG JSONL: [xingyun-saas_rag_chunks.jsonl](examples/acme-demo/workspace/output/xingyun-saas_rag_chunks.jsonl)
- Auto-Compiled Company Skill: [xingyun-saas-playbook-skill/SKILL.md](examples/acme-demo/workspace/output/business_skills/xingyun-saas-playbook-skill/SKILL.md)
- Vault Health & 5-KPI Scorecard: [vault_health_report.md](examples/acme-demo/workspace/validation/vault_health_report.md) &middot; [eval_scorecard.md](examples/acme-demo/workspace/validation/eval_scorecard.md)

---

## v1.2 incremental updates and version history

Stage changes in a private draft, inspect their impact and publish a verified revision. A restore creates a new revision under the current policy. The audit shows owners, review deadlines and upcoming expirations. Expired and withdrawn cards are withheld from new RAG and Skill releases.

Use `vault_update.py --workspace <workspace> begin --input <inbox>`, curate candidate cards and decisions in the returned draft, then run `preview` and `commit` with the same output format. Use `history` to list revisions and `begin --restore 000001` to stage a restore. Keep `.vault/` private.

[Workflow](skills/corp-asset-forge/workflows/incremental-ingest.md) · [Regression tests](tests/test_vault_update.py)

## Upgrading to v1.1

- Run `validate_assets.py --workspace <workspace> --stage final` before recompiling existing workspaces. Older reports lack manifest and evidence fingerprints. Retry failed parsing or pending OCR. Log an approved skip with `source_id`, category `manual_exclusion` and a nonempty `reason` in the discard ledger.
- FACT checks cover common quantities, units and exclusions. Excel edits to key numbers or scope terms pause the entire sync. Review evidence, body and summary together. Semantic review still belongs to the owner.
- RAG and business Skills enforce the tier floor, domain and stricter of the requested and locked confidentiality ceilings. Excel and Markdown contain the complete internal audit record. Distribute only the requested artifacts. Keep old Skill builds in `staging/previous_packages/` private.
- Incremental scans include new-to-new pairs. Give conflict cards distinctive topic tags. Escalate `[PENDING]` tag matches and `[EMPTY]` queries to a business owner.
- The table above measures the included workspace. Grounding measures quote matches. Conflict recall includes recorded resolutions. The leak check searches for planted tokens in cards, text artifacts and Excel cells. A failed final gate fails the scorecard.

## Six Physical Security & Integrity Gates

1. **Offline-First, Zero Cloud Vector DB**: All parsing, DLP, BM25 indexing, Web review UI, and compilation execute locally.
2. **Configurable 3-Mode DLP (`preserve` / `redact` / `off`)**: Retain 100% verbatim work-node details internally (`preserve`), or auto-redact PII/secrets with custom Profile whitelists and reversible customer pseudonymization isolated in `.secrets/entity_vault_map.json` (auto-gitignored).
3. **Anti-Hallucination Grounding Gate**: `validate_assets.py` verifies every `evidence[].quote` against the exact cited line window and SHA-256 of the normalized source (`HALLUCINATION_BLOCK`).
4. **Anti-Tamper Human Receipt Gate**: `review_ui/server.py` and `sync_from_xlsx.py` stamp SHA-256 digests onto `human_approval.json` / `human_resolutions.json` (`RECEIPT_TAMPER_BLOCK`).
5. **Read-Only Evidence Protection**: `sync_from_xlsx.py` rejects any manual edits to the `Evidence Audit` sheet in Excel.
6. **SHA-256 Locked Compilation**: `compile_assets.py` recomputes live SHA-256 digests across every Asset IR file before compiling; modifying even 1 byte after final validation aborts export.

---

## Repository Structure

```text
corp-asset-forge/
├── README.md                               # English documentation (default)
├── README_CN.md                            # 简体中文文档
├── LICENSE                                 # MIT License
├── requirements.txt                        # Lightweight optional Python deps
├── .claude-plugin/marketplace.json         # Claude Code Marketplace manifest
├── .github/workflows/ci.yml                # Automated cross-OS CI (60 tests + Prompt Ops CI)
├── docs/assets/                            # High-DPI visual showcase screenshots
├── skills/
│   ├── .claude-plugin/plugin.json          # Plugin manifest
│   └── corp-asset-forge/                   # Distributable Agent Skill package
│       ├── SKILL.md                        # [L1] Thin entry, SKILL_DIR anchoring, global discipline
│       ├── workflows/                      # [L2] Single-sovereignty routing + 4 routes + profile + OCR stage
│       ├── references/                     # [L3] Strategist / Extractor / Reconciler + Asset IR contract
│       ├── templates/                      # [L4] Profile/Lock templates + 5 industry seed YAMLs
│       └── scripts/                        # [L5] 12 deterministic Python 3.9+ scripts + Web Review UI
├── evals/                                  # 3-industry golden dirty datasets + 5-KPI eval scorer
├── tests/                                  # 60 offline unit & end-to-end integration tests
└── examples/acme-demo/                     # Checked-in multi-format messy demo & 4-target outputs
```

---

## Verification & CLI Commands

```bash
# 1. Run all 60 offline unit & integration tests
python -m unittest discover -s tests -v

# 2. Run Prompt Ops CI (token budgets, dead links, duplicate rule ownership)
python skills/corp-asset-forge/scripts/prompt_audit.py

# 3. Audit vault health, compile all 4 targets, and run 5-KPI benchmark scorer
python skills/corp-asset-forge/scripts/audit_vault.py --workspace examples/acme-demo/workspace
python skills/corp-asset-forge/scripts/compile_assets.py --workspace examples/acme-demo/workspace --format all
python evals/score_eval.py --workspace examples/acme-demo/workspace --ground-truth examples/acme-demo/ground_truth.json

# 4. Launch zero-dependency local Web approval & conflict console
python skills/corp-asset-forge/scripts/review_ui/server.py --workspace examples/acme-demo/workspace --port 8765

# 5. Preview or apply Excel roundtrip sync after business-owner edits
python skills/corp-asset-forge/scripts/sync_from_xlsx.py --workspace examples/acme-demo/workspace --dry-run
```

---

## Contributing

PRs are very welcome! Great starting contributions (`good first issue`):
- Add a new vertical industry seed profile under `skills/corp-asset-forge/templates/industry-seeds/` (e.g., healthcare, legal, finance audit, game dev).
- Add parsers for additional local/enterprise export formats.
- Before opening a PR, please ensure both `python -m unittest discover -s tests -v` and `python skills/corp-asset-forge/scripts/prompt_audit.py` pass with `0` failures.
