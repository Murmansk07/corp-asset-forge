# Deterministic Routing Authority

Select **exactly one** top-level route below. Once selected, read only that route file. Never load two competing routes into the same session.

## Decision Tree (Evaluate Top-to-Bottom)

| # | Observable Condition | Active Route / Profile |
|---|---|---|
| 1 | User wants to define/update a company's taxonomy, glossary, or DLP standards **without** processing a full data dump yet | [`onboard-company.md`](onboard-company.md) |
| 2 | Target workspace already has verified `assets/ir/` **and** user asks to audit freshness, clean expired entries, sync Excel decisions, or compile RAG / company business `SKILL.md` | [`audit-and-evolve.md`](audit-and-evolve.md) |
| 3 | Target workspace already has verified `assets/ir/` **and** user brings a new batch of files to merge/update | [`incremental-ingest.md`](incremental-ingest.md) |
| 4 | User explicitly asks for a quick value probe ("先快速扫一下看看有啥干货", "跳过确认试跑") on a raw folder | [`profiles/fast-explore.md`](profiles/fast-explore.md) |
| 5 | User supplies a local messy file folder to precipitate into formal `xlsx`, `markdown`, `rag-jsonl`, or `business-skill` assets | [`bootstrap-vault.md`](bootstrap-vault.md) |

Supporting stages (never standalone routes): [`stages/parse-multimodal.md`](stages/parse-multimodal.md) attaches only when `NeedsOCR > 0`.

## Clarifying Question Rule

- If the user has **not** provided a local input path (`raw_inbox`), ask **one direct question** for the source folder path and target workspace path.
- If the user has **not** specified the preferred output format (`xlsx` / `markdown` / `both`), **do not delay routing** — proceed into `bootstrap-vault.md` Step 1 (physical profiling) and confirm the target format cleanly inside Step 2's single confirmation checkpoint alongside scope and DLP settings.
- Never show the internal route names (`bootstrap-vault`, `fast-explore`, etc.) as a technical menu to the user.

## Supported Local Input Formats

- Documents & Web Exports: `.docx`, `.pdf`, `.pptx`, `.md`, `.txt`, `.html`, `.htm`
- Spreadsheets & Large Tables: `.xlsx`, `.csv`, `.tsv` (tables > 120 rows auto-profiled statistically)
- Chat, Email & Archives: `.json` / `.jsonl` (Feishu/WeChat/DingTalk/Slack exports), multi-line WeChat `.txt`, `.eml` (auto-strips quoted reply chains), `.log`, `.zip` (safe sandbox unpack with Zip Slip/Bomb guards)

Unsupported binary files (images without OCR, video/audio, executables, encrypted archives) are cataloged transparently in `intake_report.json` under `skipped_unsupported` and never silently ignored.
