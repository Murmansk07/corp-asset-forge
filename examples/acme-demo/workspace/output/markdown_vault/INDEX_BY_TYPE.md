# 星云智数科技有限公司 — 按六大原语类型索引

## 事实口径 (FACT)（4 条）

| 资产ID | 业务域 | 等级 | 状态 | 标题 | 核心结论 |
|---|---|---|---|---|---|
| [FACT-2026-0003](assets/product__specs/FACT-2026-0003.md) | `product/specs` | `Tier S` | 生效中 | 企业版标准年费与折扣底价审批红线 | 企业版标准年费 30 万/年起（200并发），常规销售底线 8.5 折，大客年度框架底价 7.2 折且须 CFO+VP 双批。 |
| [FACT-2026-0004](assets/delivery__onboarding/FACT-2026-0004.md) | `delivery/onboarding` | `Tier A` | 生效中 | 企业版标准私有化交付周期口径 | 完成环境前置验收后，企业版标准私有化交付周期为 10 个工作日（不含定制单点登录二开）。 |
| [FACT-2026-0001](assets/product__specs/FACT-2026-0001.md) | `product/specs` | `Tier S` | 冲突待裁决 | 企业版核心服务 SLA 承诺口径（产品商务 v2 最终版） | 产品商务 v2 最终版规定企业版年度核心服务可用性 SLA 为 99.9%，P0 生产中断响应 <= 15 分钟。 |
| [FACT-2026-0002](assets/product__specs/FACT-2026-0002.md) | `product/specs` | `Tier S` | 冲突待裁决 | 企业版核心服务 SLA 实际支撑基线（技术运维部口径） | 技术运维部指出当前双活容灾与跨机房切换尚未上线，企业版实际可用性 SLA 仅支撑 99.5%。 |

## 关键决策 (DECISION)（1 条）

| 资产ID | 业务域 | 等级 | 状态 | 标题 | 核心结论 |
|---|---|---|---|---|---|
| [DECISION-2026-0001](assets/engineering__architecture/DECISION-2026-0001.md) | `engineering/architecture` | `Tier S` | 生效中 | ADR-2026-04：审计日志与事件总线采用 Kafka KRaft，否决 RabbitMQ | 审计日志总线统一选型 Apache Kafka（KRaft 无 ZK 模式）以支撑 8 万/秒峰值与 7 天回溯，否决 RabbitMQ。 |

## 标准流程 (SOP)（1 条）

| 资产ID | 业务域 | 等级 | 状态 | 标题 | 核心结论 |
|---|---|---|---|---|---|
| [SOP-2026-0001](assets/delivery__onboarding/SOP-2026-0001.md) | `delivery/onboarding` | `Tier S` | 生效中 | 私有化版本升级与上线标准 SOP（v3.1） | 私有化升级须按“48h容量与大表巡检→2h全量备份→单节点10分钟冒烟灰度→异常立刻回滚”四步执行。 |

## 踩坑复盘 (PITFALL)（2 条）

| 资产ID | 业务域 | 等级 | 状态 | 标题 | 核心结论 |
|---|---|---|---|---|---|
| [PITFALL-2026-0002](assets/delivery__onboarding/PITFALL-2026-0002.md) | `delivery/onboarding` | `Tier S` | 生效中 | SAP ERP 月初结账锁表导致 BOM 同步批量超时与重复写入 | 对接制造业 SAP ERP 须加 batch_id+sku 幂等唯一索引，并在月初 1 号财务结账期将重试退避调至 120 秒。 |
| [PITFALL-2026-0001](assets/engineering__incident/PITFALL-2026-0001.md) | `engineering/incident` | `Tier S` | 生效中 | 大表 t_audit_log 同步执行 ADD INDEX 引发 27 分钟锁表中断 | 超过 500 万行的审计表严禁直接执行同步 ADD INDEX，否则触发长时间写锁导致登录审批超时，须改用 gh-ost。 |

## 专家打法 (PLAYBOOK)（1 条）

| 资产ID | 业务域 | 等级 | 状态 | 标题 | 核心结论 |
|---|---|---|---|---|---|
| [PLAYBOOK-2026-0001](assets/sales__playbook/PLAYBOOK-2026-0001.md) | `sales/playbook` | `Tier S` | 生效中 | 企业大客质疑“报价高于竞品 30%”的异议应对打法 | 采购首次比价嫌贵 30% 时严禁直接破 8.5 折，应切入隐性 TCO 并推动客户架构师做 3 天定向 POC 锚定价值。 |

## 实体档案 (ENTITY)（2 条）

| 资产ID | 业务域 | 等级 | 状态 | 标题 | 核心结论 |
|---|---|---|---|---|---|
| [ENTITY-2026-0001](assets/delivery__onboarding/ENTITY-2026-0001.md) | `delivery/onboarding` | `Tier A` | 生效中 | 核心标杆客户档案：华东城商行 | 年合同额 120 万的金融银行大客，全离线信创部署（麒麟OS+达梦兼容层），日志留存 >= 180 天，仅周六凌晨可变更。 |
| [ENTITY-2026-0002](assets/delivery__onboarding/ENTITY-2026-0002.md) | `delivery/onboarding` | `Tier A` | 生效中 | 核心标杆客户档案：海川高端制造 | 年合同额 68 万的离散制造客户，混合云专有集群，每 15 分钟同步 SAP ERP BOM，高峰 QPS 达 3200。 |
