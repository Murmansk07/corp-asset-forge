<div align="center">

# Corp Asset Forge

**工业级跨平台企业数据沉淀与经验积累 Agent Skill 套件**  
将杂乱无章的多格式企业资料，转化为**可核查引文、策略可配、可双向协同、可自动编译为企业专属 AI 技能**的结构化数据资产。

[English](README.md) | [简体中文](README_CN.md)

[![CI](https://github.com/Murmansk07/corp-asset-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/Murmansk07/corp-asset-forge/actions/workflows/ci.yml)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-v1_Standard-1b365d?style=flat-square)](skills/corp-asset-forge/SKILL.md)
[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](requirements.txt)
[![Tests](https://img.shields.io/badge/Tests-60%2F60_Passing-15803d?style=flat-square)](tests/)
[![License](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)
[![Compatible](https://img.shields.io/badge/Hosts-Claude_Code_%7C_Cursor_%7C_Antigravity_%7C_Codex-2563eb?style=flat-square)](#快速安装与跨平台挂载)

```bash
# 一行命令即装即用（支持 Claude Code / Cursor / Codex / Antigravity）
npx skills add Murmansk07/corp-asset-forge
```

</div>

---

## 效果一览

**20 秒看懂如何将杂乱企业资料变成可复用的 AI 技能**

![Corp Asset Forge 全流程动态演示](docs/assets/demo-workflow.gif)

<details>
<summary>查看高清截图与真实门禁输出</summary>

### 1. 杂乱文件夹 &rarr; 5-Sheet 企业 Excel 资产台账 + 自动编译公司专属 `SKILL.md`
![前后效果对比展示](docs/assets/01-before-after-showcase.png)

### 2. 内置零依赖本地 Web 冲突裁决台（左右分栏对比原文，物理防代签）
![本地 Web 冲突裁决台实拍截图](docs/assets/02-web-conflict-console.png)

### 3. 六道物理门禁实测：防幻觉拦截 + 改 1 个字节即拒编译（SHA-256 指纹验签）
![防幻觉与 SHA-256 门禁实测输出](docs/assets/03-anti-hallucination-sha256-gate.png)

</details>

---

## 功能介绍

`corp-asset-forge` 是一套面向各类公司的**本地杂乱数据沉淀与经验资产化 Agent Skill**。你只需要把散落在电脑里的历史文档、聊天记录、会议纪要和表格丢给它，它就会像一支“数据清洗 + 知识工程 + 合规审计”专业团队一样，自动完成从**杂乱原始资料**到**可信企业数据资产**的全流程转化：

- **多源杂乱数据一键接入**：直接解析本地 Word（`.docx`）、PDF（含扫描件 OCR 挂载）、Excel/CSV（超大表自动统计画像）、PPT（含演讲备注）、Markdown/TXT、微信与飞书聊天导出、`.eml` 邮件、`.html` 及 `.zip` 压缩包，自动完成去重与多版本整理。
- **自动去噪与经验提炼**：剔除寒暄、闲聊、过期草稿等过程噪音（留痕进弃置账本），将真正有复用价值的信息结构化沉淀为 **事实口径（`FACT`）、关键决策（`DECISION`）、标准流程（`SOP`）、踩坑复盘（`PITFALL`）、专家打法（`PLAYBOOK`）、实体档案（`ENTITY`）** 六类原子资产。
- **主动询问选型，绝不替用户静默做主**：先无损体检，再主动请用户选择**脱敏策略**（`preserve` 不脱敏保留每个工作节点原始信息 / `redact` 自动脱敏+可选假名化 / `off` 关闭扫描）、**目标输出格式**以及**提炼/视觉 OCR 所用模型**；每条资产必须绑定原始文件哈希、行号与原文摘录供脚本机械验真；自动捕捉跨文档口径矛盾并交由人工拍板。
- **多目标交付与双向协同**：经 SHA-256 门禁验签后，按你的选择无损编译输出：
  1. **Excel 数据资产台账（`.xlsx`）** — 5 工作表开箱即用，且支持业务方直接在 Excel 填报裁决/修订后**安全回流同步**；
  2. **Markdown 知识库（`.md`）** — Git / Obsidian 友好，支持双向链接与分域/分型索引；
  3. **RAG 结构化切片（`.jsonl`）** — 自带密级、时效与实体元数据过滤标签；
  4. **公司专属业务 `SKILL.md`** — 将沉淀出的 SOP 与踩坑红线直接编译为团队 AI 员工可调用的执行技能包（内置离线 BM25 检索）。
- **持续演进与跨公司复用**：内置 5 套垂直行业种子画像（SaaS、电商、制造、B2B 销售、客服运营），配套**本地 Web 审核与冲突裁决台**、**日常增量入库**及**资产保鲜体检**，让企业经验持续保鲜、越用越值钱。

---

## 为什么做 `corp-asset-forge`？

每家公司都散落着大量高价值隐性经验：群聊里的故障复盘、会议纪要里的架构决策、不断迭代的 `报价方案_v2_最终版.docx`、动辄上千行的客户排障 Excel、PPT 里的演讲备注……

但直接把整个文件夹丢给大模型做“摘要”或“入向量库”，往往会撞上 **6 道真实落地的墙**：

| 常见痛点 | 普通 AI 摘要 / 知识库脚本 | `corp-asset-forge` 工业级解法 |
| :--- | :--- | :--- |
| **垃圾进、伪资产出** | 把寒暄、团建接龙、过期草稿也机械总结，稀释高价值干货 | **三级价值漏斗 + 弃置账本**：高价值经验拆为 6 大原语，噪音写入 `discard_ledger.jsonl` 可审计留痕 |
| **幻觉与证据断裂** | 编造数字、张冠李戴，找不到出处与原话，团队没人敢信 | **Evidence-First 受约束中间层（Asset IR）**：每条资产绑定 `source_sha256 + 行号 + 原文摘录`，校验脚本机械回查原文验真 |
| **新旧冲突与重复堆砌** | 商务说 SLA 99.9%，技术说 99.5%，AI 瞎猜或同时堆积 | **零依赖本地 BM25 + 数值分歧探测**：走 `MERGE / SUPERSEDE / CONFLICT` 状态机，矛盾强制挂起交业务负责人裁决 |
| **大文件夹撑爆上下文** | 几百份文件丢进对话，中途遗忘规则、静默漏文件 | **SQLite 智能分批 + 首件早检（Early Gate）+ Split 换窗断点续传** + 覆盖率 100% 硬核算 |
| **业务方难协同、节点信息取舍难** | 老板不会改 Markdown；盲目脱敏丢节点细节、不脱敏又怕外泄 | **三档可配 DLP（先询问再执行）** + **本地 Web 审核台（防代签）** + **Excel 双向往返同步** |
| **千企千面 & 经验变死文档** | 换家公司重写 Prompt；沉淀完放进 Wiki 吃灰没人翻 | **5 大垂直行业种子画像** + **SHA-256 验签四端编译**（Excel / Markdown / RAG JSONL / **公司专属可执行 `SKILL.md`**） |

---

## 端到端工业级架构

[![本地资料经预处理、隐私确认、分批与人工审核后形成资产，通过校验后输出 Excel、Markdown、RAG 和业务技能，Excel 修订回流复检](docs/assets/architecture-cn.svg)](docs/assets/architecture-cn.svg)

<details>
<summary>展开查看 Mermaid 流程图</summary>

```mermaid
flowchart LR
    A["多源本地杂乱数据<br/>Word / PDF / Excel / PPT<br/>微信飞书聊天 / EML / HTML / ZIP"] --> B["物理预处理引擎<br/>安全解压 · 去重 · 版本链<br/>大表统计画像 · OCR渲染"]
    B --> C["可配 DLP 策略<br/>不脱敏保留节点 / 脱敏假名化<br/>主动询问用户拍板"]
    C --> D["SQLite 智能分批<br/>首件早检 Early Gate<br/>Split 换窗断点续传"]
    D --> E["BM25 查重与冲突审计<br/>Web 审核台 / 人工拍板"]
    E --> F["受约束中间层<br/>Asset IR 六大原语"]
    F --> G{"六道物理门禁<br/>原文回查 · DLP · 回执验签<br/>签发 SHA-256 指纹"}
    G -->|"验签通过"| H1["Excel 资产台账<br/>5 Sheet (.xlsx)"]
    G -->|"验签通过"| H2["Markdown 知识库<br/>双链目录 (.md)"]
    G -->|"验签通过"| H3["RAG 切片数据<br/>带密级过滤 (.jsonl)"]
    G -->|"验签通过"| H4["企业专属业务 Skill<br/>SKILL.md + 离线BM25"]
    H1 -.->|"业务方填裁决/修订回流"| Sync["sync_from_xlsx.py<br/>只读证据保护 Diff"]
    Sync -.-> G
```

</details>

---

## 快速安装与跨平台挂载

### 方式一：一行命令安装（推荐）

```bash
npx skills add Murmansk07/corp-asset-forge
pip install -r requirements.txt
```

### 方式二：Claude Code 插件市场安装

```bash
/plugin marketplace add Murmansk07/corp-asset-forge
/plugin install corp-asset-forge@corp-asset-forge
```

### 方式三：克隆仓库手动挂载（通用宿主）

```bash
git clone https://github.com/Murmansk07/corp-asset-forge.git
cd corp-asset-forge
pip install -r requirements.txt
```

将 `skills/corp-asset-forge` 目录复制或软链接到对应宿主工具的 Skills 目录即可自动发现：

| 宿主工具 | 项目级挂载路径 | 全局挂载路径 |
| :--- | :--- | :--- |
| **Claude Code** | `.claude/skills/corp-asset-forge/` | `~/.claude/skills/corp-asset-forge/` |
| **Cursor / Codex** | `.agents/skills/corp-asset-forge/` 或 `.cursor/skills/corp-asset-forge/` | `~/.agents/skills/corp-asset-forge/` |
| **Antigravity** | `.agents/skills/corp-asset-forge/` | 全局技能目录 |

---

## 日常使用示例（自然语言自动路由）

挂载 Skill 后，直接用自然语言发指令，唯一路由裁判 [`routing.md`](skills/corp-asset-forge/workflows/routing.md) 会自动激活对应互斥路线，并在关键决策点主动向你确认选项：

- **全量沉淀（冷启动建库）**
  > “帮我把 `D:\公司资料\历史项目资料` 里的杂乱文档整理沉淀成公司数据资产，先做体检，再让我确认是否脱敏和输出格式。”
- **快速探查价值（自动命中 `fast-explore`）**
  > “先快速扫一下 `D:\待整理目录` 看看里面有哪些高价值经验值得沉淀。”
- **日常增量沉淀与冲突排查（自动命中 `incremental-ingest`）**
  > “我把 Q4 新的会议纪要和排障记录放进 `D:\inbox_q4` 了，增量更新到现有资产库 `D:\acme_vault`，重点排查新旧口径冲突。”
- **新公司建档建标（自动命中 `onboard-company`）**
  > “我们是一家离散制造与供应链公司，先帮我们基于行业种子搭一套业务域、术语表和脱敏配置。”
- **保鲜体检 & 一键编译企业专属 Skill（自动命中 `audit-and-evolve`）**
  > “给 `D:\acme_vault` 做一次保鲜体检，然后把成熟的非涉密 SOP 和踩坑经验编译成我们公司专属的可执行 `SKILL.md`。”

---

## 实测效果与内置演示（`examples/acme-demo`）

| 评测维度（`evals/score_eval.py`） | 实测结果 | 目标底线 | 状态 |
| :--- | :---: | :---: | :---: |
| 高价值信号召回率（Signal Recall） | **100.0%** | &ge; 85% | ✅ PASS |
| 纯噪音精准剔除率（Noise Rejection） | **100.0%** | &ge; 90% | ✅ PASS |
| 原文溯源机检验真率（Evidence Grounding） | **100.0%**（13/13） | **100%** | ✅ PASS |
| 跨文档冲突检出率（Conflict Detection） | **100.0%**（SLA 99.9% vs 99.5%） | &ge; 85% | ✅ PASS |
| 敏感信息零泄露率（`redact` 模式） | **100.0%**（4/4 拦截脱敏） | **100%** | ✅ PASS |

**直接浏览仓库内实测成品**：
- Excel 五表数据资产台账：[xingyun-saas_data_assets.xlsx](examples/acme-demo/workspace/output/xingyun-saas_data_assets.xlsx)
- Markdown 知识库总览：[markdown_vault/README.md](examples/acme-demo/workspace/output/markdown_vault/README.md)
- RAG 过滤切片数据：[xingyun-saas_rag_chunks.jsonl](examples/acme-demo/workspace/output/xingyun-saas_rag_chunks.jsonl)
- 自动编译的公司专属业务 Skill：[xingyun-saas-playbook-skill/SKILL.md](examples/acme-demo/workspace/output/business_skills/xingyun-saas-playbook-skill/SKILL.md)
- 资产保鲜体检 & 5-KPI 评分卡：[vault_health_report.md](examples/acme-demo/workspace/validation/vault_health_report.md) &middot; [eval_scorecard.md](examples/acme-demo/workspace/validation/eval_scorecard.md)

---

## v1.2 增量更新与版本管理

将新资料放入独立草稿，对比新旧口径，再由负责人确认变更。提交后保留版本历史、关联影响和审核理由。历史版本可恢复为新版本，按当前策略重新编译。

- 试试这条指令：“把这批资料增量更新到现有知识库，先列出哪些口径会失效、影响哪些手册，等我确认后再发布。”
- 时效管理支持负责人、复核日期、有效截止日和未来 30 天到期提醒。明确过期和撤回的内容会暂停发布。
- 查看 [增量更新流程](skills/corp-asset-forge/workflows/incremental-ingest.md) 和 [回归测试](tests/test_vault_update.py)。历史和草稿在私有目录 `.vault/` 中，旧库首次使用时自动创建基线版本。

## v1.1 发布与升级

- **升级已有工作区**　先用 `validate_assets.py --workspace <工作区> --stage final` 重新终检，再编译。旧报告缺少来源清单和证据文件指纹。解析失败或待 OCR 的文件需要补处理，人工批准跳过时在弃置账本记录 `source_id`、`category: manual_exclusion` 和原因 `reason`。
- **维护事实**　事实卡的常见数值、单位和例外条件须有引文支持。Excel 修改关键数字或条件会要求复核，整次回流暂停，保留原卡。复核后同时更新证据、正文和结论。规则检查不能替代业务语义审核。
- **选择交付物**　RAG 和业务 Skill 执行最低价值等级、业务域和密级限制，命令行与锁文件取更严格的密级。Excel 和 Markdown 是完整内部台账。只分发本次指定产物。旧 Skill 保存在工作区 `staging/previous_packages/`，沿用原密级管理。
- **增量与检索**　增量扫描同时检查新旧资料和同批新资料。给冲突卡填写有区分度的主题标签。检索匹配待裁决标签返回 `[PENDING]`，无有效匹配返回 `[EMPTY]`，两种情况都应交由业务人员确认。
- **理解示例评分**　上表只评估已有示例工作区。13/13 表示引文匹配。冲突检出统计包括已记录裁决的配对。敏感信息指标检查预置样本在资产卡、文本产物及 Excel 单元格中是否出现。终检失败会使综合评分失败。

## 安全、隐私与六道物理门禁

1. **离线优先、零云端数据库依赖**：全部解析、DLP、BM25 查重、Web 审核台与编译均在本地运行。
2. **三档可配 DLP（先询问再执行）**：支持 `preserve`（**不脱敏，100% 保留每个工作节点原始联系与配置信息**，仅作审计提醒）、`redact`（自动脱敏 + Profile 白名单 + `.secrets/entity_vault_map.json` 可逆客户假名化）与 `off` 三档切换。
3. **原文溯源防幻觉回查**：`validate_assets.py` 逐条回查归一化源文件的 SHA-256、行号区间与原文摘录，原文摘录无法匹配时触发 `HALLUCINATION_BLOCK`。
4. **人类回执物理防代签**：Web 审核台与 Excel 同步器独立签发带 SHA-256 校验码的 `human_approval.json` / `human_resolutions.json`，篡改触发 `RECEIPT_TAMPER_BLOCK`。
5. **只读证据保护**：Excel 往返同步严禁手工改写 `证据溯源明细` 表，防止绕过溯源校验。
6. **SHA-256 指纹锁死编译**：`compile_assets.py` 编译前重算磁盘上全部 IR 文件哈希，终检通过后哪怕改动 1 个字节未重检即硬拒编译；RAG 与业务 Skill 默认按 `L2_INTERNAL` 截断，防止 `L3_CONFIDENTIAL` 涉密底线外泄。

---

## 常用开发与自检命令

```bash
# 1. 运行全量 60 项自动化单元与集成测试（纯离线）
python -m unittest discover -s tests -v

# 2. 运行 Prompt Ops CI（Token 预算 + 相对链接 + 跨文件重复规则检测）
python skills/corp-asset-forge/scripts/prompt_audit.py

# 3. 对示例工作区执行保鲜体检、四端全量编译与 5-KPI 评分
python skills/corp-asset-forge/scripts/audit_vault.py --workspace examples/acme-demo/workspace
python skills/corp-asset-forge/scripts/compile_assets.py --workspace examples/acme-demo/workspace --format all
python evals/score_eval.py --workspace examples/acme-demo/workspace --ground-truth examples/acme-demo/ground_truth.json

# 4. 启动本地 Web 方案确认与冲突裁决台
python skills/corp-asset-forge/scripts/review_ui/server.py --workspace examples/acme-demo/workspace --port 8765

# 5. 将人工编辑后的 Excel 裁决/台账修改安全回流到 Asset IR（先 --dry-run 预演）
python skills/corp-asset-forge/scripts/sync_from_xlsx.py --workspace examples/acme-demo/workspace --dry-run
```

---

## 参与贡献（Contributing）

欢迎提交 PR 共同丰富跨行业企业数据沉淀生态：
- 在 [industry-seeds](skills/corp-asset-forge/templates/industry-seeds/README.md) 贡献医疗、律所、财务审计、游戏研发等新行业种子画像；
- 扩展更多企业办公/IM 导出解析器；
- 提交前请确保 `python -m unittest discover -s tests -v` 与 `python skills/corp-asset-forge/scripts/prompt_audit.py` 均为 `0 Failures`。
