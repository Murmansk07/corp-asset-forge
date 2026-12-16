---
name: xingyun-saas-playbook-skill
description: >
  星云智数科技有限公司 verified operational playbooks, SOPs, architecture decisions, and pitfall guardrails.
  Auto-compiled from evidence-grounded corporate assets (domains: delivery/onboarding, engineering/architecture, engineering/incident, sales/playbook;
  topics: 客户档案, ERP集成, 幂等设计, 超时重试, 制造业交付, 私有化升级, 发布SOP, 无锁变更, 回滚, ADR, Kafka, 消息队列). Use whenever advising on or executing tasks related
  to 星云智数科技有限公司 workflows, specs, incidents, onboarding, or sales playbooks.
metadata:
  standard: "agentskills/v1"
  company_id: "xingyun-saas"
  compiled_from_gate_sha256: "00610a9c532e6759"
  max_confidentiality: "L2_INTERNAL"
---

# 星云智数科技有限公司 企业经验执行技能（Auto-Compiled Skill）

## 使用纪律（Progressive Disclosure + Evidence First）

1. 记住宿主传入的本目录绝对路径为 `SKILL_DIR`（严禁 `cd`）。
2. 回答或执行相关业务任务前，先按下方**领域召回菜单**按需读取对应 `references/*.md`，或运行离线检索脚本：
   ```bash
   python "${SKILL_DIR}/scripts/search_knowledge.py" --query "<你的业务问题关键词>"
   ```
3. 引用任何规范、口径或红线时，务必附带其 `[ASSET_ID]`，严禁超出已验真经验之外自行编造数字或承诺。
4. 引用前必须运行检索，过期条目不得使用。遇到 [PENDING] 或 [EMPTY] 时暂停承诺，提示业务负责人复核。

## 必守红线与核心决策（Top Pitfalls & Decisions）

- **`[PITFALL-2026-0002]` (PITFALL)**（可引用至 未设置） 对接制造业 SAP ERP 须加 batch_id+sku 幂等唯一索引，并在月初 1 号财务结账期将重试退避调至 120 秒。
- **`[DECISION-2026-0001]` (DECISION)**（可引用至 未设置） 审计日志总线统一选型 Apache Kafka（KRaft 无 ZK 模式）以支撑 8 万/秒峰值与 7 天回溯，否决 RabbitMQ。
- **`[PITFALL-2026-0001]` (PITFALL)**（可引用至 未设置） 超过 500 万行的审计表严禁直接执行同步 ADD INDEX，否则触发长时间写锁导致登录审批超时，须改用 gh-ost。

## 标准操作流程与实战打法速查（SOP & Playbooks）

- **`[SOP-2026-0001]` (SOP)**（可引用至 未设置） 私有化升级须按“48h容量与大表巡检→2h全量备份→单节点10分钟冒烟灰度→异常立刻回滚”四步执行。
- **`[PLAYBOOK-2026-0001]` (PLAYBOOK)**（可引用至 未设置） 采购首次比价嫌贵 30% 时严禁直接破 8.5 折，应切入隐性 TCO 并推动客户架构师做 3 天定向 POC 锚定价值。

## 领域知识手册召回菜单（按需读取）

| 业务域 | 收录资产 | 详细手册 |
|---|---|---|
| `delivery/onboarding` | 5 (ENTITY×2, FACT×1, PITFALL×1, SOP×1) | [`references/delivery__onboarding.md`](references/delivery__onboarding.md) |
| `engineering/architecture` | 1 (DECISION×1) | [`references/engineering__architecture.md`](references/engineering__architecture.md) |
| `engineering/incident` | 1 (PITFALL×1) | [`references/engineering__incident.md`](references/engineering__incident.md) |
| `sales/playbook` | 1 (PLAYBOOK×1) | [`references/sales__playbook.md`](references/sales__playbook.md) |
