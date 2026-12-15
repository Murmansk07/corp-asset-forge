# 星云智数科技有限公司 — 企业数据资产知识库（Markdown Vault）

- **运行批次**：`RUN-20261215-XINGYUN-01` | **编译时间**：`2026-12-15 05:40 UTC`
- **门禁验签状态**：`PASSED`（Gate SHA-256: `00c1317c6666d034`）| **证据溯源验真率**：`100.0%`

## 沉淀漏斗总览

| 指标 | 数值 |
|---|---|
| 扫描原始文件总数 | 11 |
| 精确去重剔除（SHA-256） | 1 |
| 有效归一化源文件 | 9 |
| 沉淀正式资产总数 | **11**（生效 9 · 冲突待裁决 2 · 已废止 0） |
| 弃置噪音条目 | 2 |

## 快速导航

- [按业务域索引（INDEX_BY_DOMAIN.md）](INDEX_BY_DOMAIN.md)
- [按六大原语类型索引（INDEX_BY_TYPE.md）](INDEX_BY_TYPE.md)
- [冲突待裁决清单（CONFLICTS.md）](CONFLICTS.md) — 当前待裁决 **2** 条
- [弃置噪音与去重账本（DISCARD_LEDGER.md）](DISCARD_LEDGER.md)

## 核心资产（Tier S）速览

| 资产ID | 类型 | 业务域 | 状态 | 一句话核心结论 |
|---|---|---|---|---|
| [PITFALL-2026-0002](assets/delivery__onboarding/PITFALL-2026-0002.md) | `PITFALL` | `delivery/onboarding` | 生效中 | 对接制造业 SAP ERP 须加 batch_id+sku 幂等唯一索引，并在月初 1 号财务结账期将重试退避调至 120 秒。 |
| [SOP-2026-0001](assets/delivery__onboarding/SOP-2026-0001.md) | `SOP` | `delivery/onboarding` | 生效中 | 私有化升级须按“48h容量与大表巡检→2h全量备份→单节点10分钟冒烟灰度→异常立刻回滚”四步执行。 |
| [DECISION-2026-0001](assets/engineering__architecture/DECISION-2026-0001.md) | `DECISION` | `engineering/architecture` | 生效中 | 审计日志总线统一选型 Apache Kafka（KRaft 无 ZK 模式）以支撑 8 万/秒峰值与 7 天回溯，否决 RabbitMQ。 |
| [PITFALL-2026-0001](assets/engineering__incident/PITFALL-2026-0001.md) | `PITFALL` | `engineering/incident` | 生效中 | 超过 500 万行的审计表严禁直接执行同步 ADD INDEX，否则触发长时间写锁导致登录审批超时，须改用 gh-ost。 |
| [FACT-2026-0003](assets/product__specs/FACT-2026-0003.md) | `FACT` | `product/specs` | 生效中 | 企业版标准年费 30 万/年起（200并发），常规销售底线 8.5 折，大客年度框架底价 7.2 折且须 CFO+VP 双批。 |
| [PLAYBOOK-2026-0001](assets/sales__playbook/PLAYBOOK-2026-0001.md) | `PLAYBOOK` | `sales/playbook` | 生效中 | 采购首次比价嫌贵 30% 时严禁直接破 8.5 折，应切入隐性 TCO 并推动客户架构师做 3 天定向 POC 锚定价值。 |
| [FACT-2026-0001](assets/product__specs/FACT-2026-0001.md) | `FACT` | `product/specs` | 冲突待裁决 | 产品商务 v2 最终版规定企业版年度核心服务可用性 SLA 为 99.9%，P0 生产中断响应 <= 15 分钟。 |
| [FACT-2026-0002](assets/product__specs/FACT-2026-0002.md) | `FACT` | `product/specs` | 冲突待裁决 | 技术运维部指出当前双活容灾与跨机房切换尚未上线，企业版实际可用性 SLA 仅支撑 99.5%。 |
