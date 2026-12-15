# 星云智数科技有限公司 — 按业务域索引（Data Asset Records）

## 业务域：`delivery/onboarding`（5 条）

| 资产ID | 类型 | 等级 | 状态 | 密级 | 一句话核心结论 | 生效日期 |
|---|---|---|---|---|---|---|
| [PITFALL-2026-0002](assets/delivery__onboarding/PITFALL-2026-0002.md) | `PITFALL` | `Tier S` | 生效中 | `L2_INTERNAL` | 对接制造业 SAP ERP 须加 batch_id+sku 幂等唯一索引，并在月初 1 号财务结账期将重试退避调至 120 秒。 | `2026-07-12` |
| [SOP-2026-0001](assets/delivery__onboarding/SOP-2026-0001.md) | `SOP` | `Tier S` | 生效中 | `L2_INTERNAL` | 私有化升级须按“48h容量与大表巡检→2h全量备份→单节点10分钟冒烟灰度→异常立刻回滚”四步执行。 | `2026-09-05` |
| [ENTITY-2026-0001](assets/delivery__onboarding/ENTITY-2026-0001.md) | `ENTITY` | `Tier A` | 生效中 | `L2_INTERNAL` | 年合同额 120 万的金融银行大客，全离线信创部署（麒麟OS+达梦兼容层），日志留存 >= 180 天，仅周六凌晨可变更。 | `2026-09-01` |
| [ENTITY-2026-0002](assets/delivery__onboarding/ENTITY-2026-0002.md) | `ENTITY` | `Tier A` | 生效中 | `L2_INTERNAL` | 年合同额 68 万的离散制造客户，混合云专有集群，每 15 分钟同步 SAP ERP BOM，高峰 QPS 达 3200。 | `2026-09-01` |
| [FACT-2026-0004](assets/delivery__onboarding/FACT-2026-0004.md) | `FACT` | `Tier A` | 生效中 | `L2_INTERNAL` | 完成环境前置验收后，企业版标准私有化交付周期为 10 个工作日（不含定制单点登录二开）。 | `2026-09-01` |

## 业务域：`engineering/architecture`（1 条）

| 资产ID | 类型 | 等级 | 状态 | 密级 | 一句话核心结论 | 生效日期 |
|---|---|---|---|---|---|---|
| [DECISION-2026-0001](assets/engineering__architecture/DECISION-2026-0001.md) | `DECISION` | `Tier S` | 生效中 | `L2_INTERNAL` | 审计日志总线统一选型 Apache Kafka（KRaft 无 ZK 模式）以支撑 8 万/秒峰值与 7 天回溯，否决 RabbitMQ。 | `2026-06-18` |

## 业务域：`engineering/incident`（1 条）

| 资产ID | 类型 | 等级 | 状态 | 密级 | 一句话核心结论 | 生效日期 |
|---|---|---|---|---|---|---|
| [PITFALL-2026-0001](assets/engineering__incident/PITFALL-2026-0001.md) | `PITFALL` | `Tier S` | 生效中 | `L2_INTERNAL` | 超过 500 万行的审计表严禁直接执行同步 ADD INDEX，否则触发长时间写锁导致登录审批超时，须改用 gh-ost。 | `2026-08-20` |

## 业务域：`product/specs`（3 条）

| 资产ID | 类型 | 等级 | 状态 | 密级 | 一句话核心结论 | 生效日期 |
|---|---|---|---|---|---|---|
| [FACT-2026-0003](assets/product__specs/FACT-2026-0003.md) | `FACT` | `Tier S` | 生效中 | `L3_CONFIDENTIAL` | 企业版标准年费 30 万/年起（200并发），常规销售底线 8.5 折，大客年度框架底价 7.2 折且须 CFO+VP 双批。 | `2026-09-01` |
| [FACT-2026-0001](assets/product__specs/FACT-2026-0001.md) | `FACT` | `Tier S` | 冲突待裁决 | `L2_INTERNAL` | 产品商务 v2 最终版规定企业版年度核心服务可用性 SLA 为 99.9%，P0 生产中断响应 <= 15 分钟。 | `2026-09-01` |
| [FACT-2026-0002](assets/product__specs/FACT-2026-0002.md) | `FACT` | `Tier S` | 冲突待裁决 | `L2_INTERNAL` | 技术运维部指出当前双活容灾与跨机房切换尚未上线，企业版实际可用性 SLA 仅支撑 99.5%。 | `2026-09-10` |

## 业务域：`sales/playbook`（1 条）

| 资产ID | 类型 | 等级 | 状态 | 密级 | 一句话核心结论 | 生效日期 |
|---|---|---|---|---|---|---|
| [PLAYBOOK-2026-0001](assets/sales__playbook/PLAYBOOK-2026-0001.md) | `PLAYBOOK` | `Tier S` | 生效中 | `L2_INTERNAL` | 采购首次比价嫌贵 30% 时严禁直接破 8.5 折，应切入隐性 TCO 并推动客户架构师做 3 天定向 POC 锚定价值。 | `2026-09-08` |
