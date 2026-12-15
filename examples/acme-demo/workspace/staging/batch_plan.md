# 分批提炼执行计划（Batch Plan）

- **总批次数**：5（单批上限 ≤ 8 文件 / ≤ 15000 估算 Token）

| 批次ID | 主题分组 | 早检批 | 文件数 | 估算Token | 状态 | 包含源文件 |
|---|---|---|---|---|---|---|
| `BATCH-01` | `early-gate-representative` | 是 | 5 | 1848 | `pending` | SRC-001, SRC-004, SRC-006, SRC-008, SRC-009 |
| `BATCH-02` | `交付记录` | 否 | 1 | 538 | `pending` | SRC-005 |
| `BATCH-03` | `产品与报价` | 否 | 1 | 104 | `pending` | SRC-007 |
| `BATCH-04` | `日常杂项` | 否 | 1 | 168 | `pending` | SRC-002 |
| `BATCH-05` | `销售打法` | 否 | 1 | 238 | `pending` | SRC-003 |
