# Asset IR Minimal Contract (`asset-ir/v1`)

Every extracted asset is stored as one standalone file: `<workspace>/assets/ir/<ASSET_ID>.md` (where `<ASSET_ID>` follows `<TYPE>-<YYYY>-<NNNN>`, e.g., `PITFALL-2026-0001`).

## Canonical Example

```markdown
---
asset_schema: asset-ir/v1
asset_id: PITFALL-2026-0001
company_id: acme-saas
type: PITFALL
domain: delivery/enterprise-onboarding
title: "私有化升级 v4.2 时审计表超 500 万行直接加索引触发锁表"
summary: "审计日志表 t_audit_log 超 500 万行时禁止直接执行同步 ADD INDEX，须改用 gh-ost 在线变更。"
status: active
confidentiality: L2_INTERNAL
confidence: high
value_tier: S
valid_from: "2026-08-19"
tags: ["私有化部署", "MySQL锁表", "升级迁移"]
entities: ["product:acme-core", "table:t_audit_log"]
supersedes: []
conflicts_with: []
conflict_note: ""
related_assets: ["SOP-2026-0002"]
evidence:
  - source_id: "SRC-004"
    source_sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    location: "sanitized/SRC-004_故障复盘.md#L18-L24"
    quote: "生产表 t_audit_log 达 4200 万行，直接执行 ADD INDEX 导致写入阻塞 27 分钟"
    author_or_speaker: "张工"
    date: "2026-08-20"
---

## 核心内容
（清晰、结构化、可直接复用的事实 / 决策 / 步骤 / 根因与方案；严禁写成空泛心得。）

## 适用边界与注意事项
（生效前提、例外情况、防复发红线或反模式。）
```

## Semantic Boundaries

FACT quotes must cover measured values and units in the summary and body. Retain exclusions in the summary. Use distinctive topic tags for unresolved conflicts.

Optional fields: `owner`, inclusive `valid_until`, `reviewed_on` (YYYY-MM-DD) and positive integer `review_cycle_days`. A review preserves `valid_from`.

1. **`summary` must be standalone**: One crisp sentence (≤ 80 Chinese chars / 160 ASCII chars) usable directly as the Excel ledger's core takeaway cell and Markdown table preview.
2. **Exact verbatim `quote`**: Must appear verbatim inside the cited `sanitized/` (or `normalized/`) file; copy straight from the file rather than retyping from memory.
3. **Honest `confidence`**: Use `high` only when backed by official doc/data or ≥ 2 corroborating sources; use `medium` when from a single informal meeting/chat note.
4. **Discard Ledger format** (`<workspace>/staging/discard_ledger.jsonl`, one JSON object per line):
   ```json
   {"source_id": "SRC-009", "original_path": "群聊_团建报名.txt", "category": "social_chatter", "reason": "纯日常团建接龙与寒暄，无业务决策或可复用经验"}
   ```

*(All enum sets, required keys, date formats, SHA-256 matching, verbatim grounding checks, and DLP scans are mechanically enforced by `scripts/validate_assets.py`.)*
