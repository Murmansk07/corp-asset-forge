<div align="center">

# Corp Asset Forge

**工业级跨平台企业数据沉淀与经验积累 Agent Skill 套件**  
将杂乱无章的多格式企业资料，转化为**100% 可溯源、零隐私泄露、可双向协同、可自动编译为企业专属 AI 技能**的结构化数据资产。

[![Agent Skills](https://img.shields.io/badge/Agent_Skills-v1_Standard-1b365d?style=flat-square)](skills/corp-asset-forge/SKILL.md)
[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](requirements.txt)
[![Tests](https://img.shields.io/badge/Tests-28%2F28_Passing-15803d?style=flat-square)](tests/test_pipeline_scripts.py)
[![Prompt CI](https://img.shields.io/badge/Prompt_Ops_CI-0_Failures-0f766e?style=flat-square)](skills/corp-asset-forge/scripts/prompt_audit.py)
[![Offline First](https://img.shields.io/badge/Privacy-Offline_First_%26_Zero_Cloud_DB-475569?style=flat-square)](#安全隐私与物理门禁设计)
[![Compatible](https://img.shields.io/badge/Hosts-Claude_Code_%7C_Cursor_%7C_Antigravity_%7C_Codex-2563eb?style=flat-square)](#快速安装与跨平台挂载)

</div>

---

## 功能介绍

`corp-asset-forge` 是一套面向各类公司的**本地杂乱数据沉淀与经验资产化 Agent Skill**。你只需要把散落在电脑里的历史文档、聊天记录、会议纪要和表格丢给它，它就会像一支“数据清洗 + 知识工程 + 合规审计”专业团队一样，自动完成从**杂乱原始资料**到**可信企业数据资产**的全流程转化：

- **多源杂乱数据一键接入**：直接解析本地 Word（`.docx`）、PDF（含扫描件 OCR 挂载）、Excel/CSV（超大表自动统计画像）、PPT（含演讲备注）、Markdown/TXT、微信与飞书聊天导出、`.eml` 邮件、`.html` 及 `.zip` 压缩包，自动完成去重与多版本整理。
- **自动去噪与经验提炼**：剔除寒暄、闲聊、过期草稿等过程噪音（留痕进弃置账本），将真正有复用价值的信息结构化沉淀为 **事实口径（`FACT`）、关键决策（`DECISION`）、标准流程（`SOP`）、踩坑复盘（`PITFALL`）、专家打法（`PLAYBOOK`）、实体档案（`ENTITY`）** 六类原子资产。
- **防幻觉、防冲突、防泄密**：进入大模型前自动脱敏手机号/身份证/密钥/库密码（支持可逆客户假名化）；每条资产必须绑定原始文件哈希、行号与原文摘录供脚本机械验真；自动捕捉跨文档口径矛盾并交由人工拍板。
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
| **业务方难协同、隐私怕泄露** | 老板不会改 Markdown；手机号、身份证、库密码直接进知识库 | **前置 DLP 脱敏 + 可逆客户假名化** + **本地 Web 审核台（防代签）** + **Excel 双向往返同步** |
| **千企千面 & 经验变死文档** | 换家公司重写 Prompt；沉淀完放进 Wiki 吃灰没人翻 | **5 大垂直行业种子画像** + **SHA-256 验签四端编译**（Excel / Markdown / RAG JSONL / **公司专属可执行 `SKILL.md`**） |

---

## 端到端工业级架构

采用**编译器思维（Asset IR 中间语言）+ 单主权互斥路由 + 六道物理门禁**，把大模型的概率理解力牢牢锁在确定性工程轨道内：

```mermaid
flowchart LR
    A["多源本地杂乱数据<br/>Word / PDF / Excel / PPT<br/>微信飞书聊天 / EML / HTML / ZIP"] --> B["物理预处理引擎<br/>安全解压 · 去重 · 版本链<br/>大表统计画像 · OCR渲染"]
    B --> C["前置 DLP 净化<br/>敏感脱敏 · 白名单<br/>可逆客户假名化"]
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

### 跨行业通用的六大资产原语（Asset Taxonomy）

所有真正值得沉淀的企业经验，统一抽象为 6 种原子资产卡片（`Asset IR`）：

- **`FACT`**（事实口径）：SLA 承诺、阶梯报价、指标定义、交付周期等易混淆权威口径
- **`DECISION`**（关键决策）：技术架构选型（ADR）、产品/商务拍板结论、背景约束及**被否决的备选方案**
- **`SOP`**（标准流程）：包含触发条件、前置巡检、操作步骤与回滚阈值的可执行标准
- **`PITFALL`**（踩坑复盘）：线上事故根因、交付/大促/质量 8D 教训及防复发红线
- **`PLAYBOOK`**（专家打法）：老员工隐性启发式、大客谈判异议处理、排障决策树
- **`ENTITY`**（实体档案）：核心客户、关键系统、核心供应商的耐久约束与关联边

---

## 核心特性一览

### 1. 脏格式深水区与安全前置处理
- **全本地多格式支持**：`.docx`、`.pdf`（`pypdf` + `pymupdf` 双兜底）、`.pptx`（内置纯标准库 OOXML 解析，连**演讲备注**一并提取）、`.xlsx`/`.csv`/`.tsv`、`.md`/`.txt`、`.html`/`.htm`、`.eml`、IM 聊天导出 `.json`/`.jsonl` 及 `.zip` 压缩包。
- **超大表格统计画像**：Excel/CSV 超过 120 行时不再盲目截断，自动生成**全量表级统计画像**（非空率、枚举 Top-5 分布、数值 `min/avg/p95/max`）+ 分层代表性抽样。
- **真实办公噪音清洗**：`.eml` 邮件自动剥离多层历史引用回复链；微信多行 `.txt` 自动合并跨行消息并折叠连续 `[图片]/[表情]/[语音]`；`.zip` 安全沙箱解压内置 **Zip Slip 路径穿越** 与 **Zip Bomb 膨胀上限**防护。
- **扫描件 PDF 多模态挂载**：自动识别无文本层扫描件（`needs_ocr: true`），通过 `extract_pdf_pages.py` 渲染 PNG 交由视觉/OCR 转写后无损回写归一化文件。
- **精确去重 + 版本演进链**：SHA-256 字节去重自动优选正式目录（剔除 `副本/临时转发`），自动识别跨目录版本链（如 `报价说明_v1_草稿.docx` → `报价说明_v2_最终版.docx`）。

### 2. 规模化编排与长程防漂移
- **SQLite 幂等分批引擎（`batch_planner.py`）**：按目录主题 + Token/文件上限自动切批，跨格式优选 `BATCH-01` 做首件早检（Early Gate）。
- **抗遗忘与换窗续跑**：进度持久化于 `staging/pipeline_state.sqlite`，支持 `--next-batch` 随时开启新对话窗口无缝续跑（Split Resume），每 3 批自动触发重读极简执行锁 `asset_lock.yaml`。

### 3. 人机双向协同闭环（非技术业务方也能用）
- **Excel 双向往返同步（`sync_from_xlsx.py`）**：业务负责人在生成的 `.xlsx` 中直接填写冲突裁决意见（如“采信 / 废止 / 双方均保留”）或调整状态/密级/摘要/标签，一键安全 Diff 回流 `Asset IR`（物理忽略只读证据篡改，拦截自相矛盾输入），重走验签编译。
- **零依赖本地 Web 审核与冲突裁决台（`scripts/review_ui/server.py`）**：纯 Python 标准库实现、100% 离线免构建，可视化选择交付格式与业务域、左右分栏对比冲突原文裁决，服务端独立签发防代签 SHA-256 回执。

### 4. 四端无损编译 & 跨公司 3 分钟冷启动
- **用户按需选择交付格式**：
  - `--format xlsx`：5 工作表企业级格式化 Excel 台账（`总览看板` / `数据资产台账` / `证据溯源明细` / `冲突待裁决表` / `弃置噪音账本`）
  - `--format markdown`：Git / Obsidian 友好双向链接知识库（总览 / 分域索引 / 分型索引 / 冲突清单 / 弃置账本 / 独立资产卡片）
  - `--format rag-jsonl`：带密级/生效/实体元数据过滤标签的 RAG 切片，默认隔离 `L3_CONFIDENTIAL` 与冲突/废止条目
  - `--format business-skill`：**自动编译为该公司专属可执行 `SKILL.md` 套件**（含必守红线、分域手册及内置零依赖离线 BM25 `search_knowledge.py`），让沉淀经验直接武装团队 AI 员工！
  - 支持 `--format both`（Excel + Markdown）与 `--format all`（四端全出）
- **5 套垂直行业种子画像**（[industry-seeds/README.md](skills/corp-asset-forge/templates/industry-seeds/README.md)）：开箱覆盖 **B2B SaaS 研发交付**、**电商跨境运营**、**制造业供应链**、**B2B 大客销售咨询**、**客服运维运营**。
- **资产保鲜治理主线（`audit_vault.py` + `audit-and-evolve.md`）**：定期巡检资产超期复核项、积压冲突、孤岛条目与业务域 Skill 编译成熟度。

---

## 快速安装与跨平台挂载

### 1. 克隆仓库并安装轻量依赖（Python 3.9+）

```bash
git clone https://github.com/<your-username>/corp-asset-forge.git
cd corp-asset-forge
pip install -r requirements.txt
```

> 核心检索（Okapi BM25）、SimHash、SHA-256 门禁、Web 审核台、Markdown/Skill 编译及 `.pptx`/`.docx`/`.xlsx` 兜底解析均基于 **Python 标准库**；仅导出 `.xlsx` 需要 `openpyxl`，解析 PDF 推荐 `pypdf`/`pymupdf`。

### 2. 挂载到你的 AI Agent 工具

将 `skills/corp-asset-forge` 目录复制到对应宿主工具的 Skills 目录即可自动发现：

| 宿主工具 | 项目级挂载路径 | 全局挂载路径 |
| :--- | :--- | :--- |
| **Claude Code** | `.claude/skills/corp-asset-forge/` | `~/.claude/skills/corp-asset-forge/` |
| **Cursor / Codex** | `.agents/skills/corp-asset-forge/` 或 `.cursor/skills/corp-asset-forge/` | `~/.agents/skills/corp-asset-forge/` |
| **Antigravity** | `.agents/skills/corp-asset-forge/` | 全局技能目录 |

---

## 日常使用示例（自然语言自动路由）

挂载 Skill 后，直接用自然语言发指令，唯一路由裁判 [`routing.md`](skills/corp-asset-forge/workflows/routing.md) 会自动激活对应互斥路线：

- **全量沉淀（冷启动建库）**
  
  > “帮我把 `D:\公司资料\历史项目资料` 里的杂乱文档整理沉淀成公司数据资产，先做体检和脱敏，最终输出 **Excel 台账和 Markdown**。”
- **快速探查价值（自动命中 `fast-explore`）**
  
  > “先快速扫一下 `D:\待整理目录` 看看里面有哪些高价值经验值得沉淀。”
- **日常增量沉淀与冲突排查（自动命中 `incremental-ingest`）**
  
  > “我把 Q4 新的会议纪要和排障记录放进 `D:\inbox_q4` 了，增量更新到现有资产库 `D:\acme_vault`，重点排查新旧口径冲突。”
- **新公司建档建标（自动命中 `onboard-company`）**
  
  > “我们是一家离散制造与供应链公司，先帮我们基于行业种子搭一套业务域、术语表和脱敏红线配置。”
- **保鲜体检 & 一键编译企业专属 Skill（自动命中 `audit-and-evolve`）**
  
  > “给 `D:\acme_vault` 做一次保鲜体检，然后把成熟的非涉密 SOP 和踩坑经验编译成我们公司专属的可执行 `SKILL.md`。”

---

## 实测效果与内置演示（`examples/acme-demo`）

仓库内置一套完整的模拟企业脏数据包（11 份多格式文件，涵盖 `.docx` 版本链与字节重复、`.xlsx` 含手机号/身份证/库密码、`.pptx` 含演讲备注、`.pdf` 锁表事故复盘、飞书群聊 `.json` 含跨文档 SLA 冲突与 API Key、`.md` SOP/Playbook、纯团建噪音 `.txt` 及不支持 `.png`），已完整跑通并保留了全部可预览成品：

| 评测维度（`evals/score_eval.py`） | 实测结果 | 目标底线 | 状态 |
| :--- | :---: | :---: | :---: |
| 高价值信号召回率（Signal Recall） | **100.0%** | ≥ 85% | ✅ PASS |
| 纯噪音精准剔除率（Noise Rejection） | **100.0%** | ≥ 90% | ✅ PASS |
| 原文溯源机检验真率（Evidence Grounding） | **100.0%**（13/13） | **100%** | ✅ PASS |
| 跨文档冲突检出率（Conflict Detection） | **100.0%**（SLA 99.9% vs 99.5%） | ≥ 85% | ✅ PASS |
| 敏感信息零泄露率（PII Zero-Leak） | **100.0%**（4/4 拦截脱敏） | **100%** | ✅ PASS |

**直接浏览仓库内实测成品**：
- Excel 五表数据资产台账：[xingyun-saas_data_assets.xlsx](examples/acme-demo/workspace/output/xingyun-saas_data_assets.xlsx)
- Markdown 知识库总览：[markdown_vault/README.md](examples/acme-demo/workspace/output/markdown_vault/README.md)
- RAG 过滤切片数据：[xingyun-saas_rag_chunks.jsonl](examples/acme-demo/workspace/output/xingyun-saas_rag_chunks.jsonl)
- 自动编译的公司专属业务 Skill：[xingyun-saas-playbook-skill/SKILL.md](examples/acme-demo/workspace/output/business_skills/xingyun-saas-playbook-skill/SKILL.md)
- 资产保鲜体检 & 5-KPI 评分卡：[vault_health_report.md](examples/acme-demo/workspace/validation/vault_health_report.md) · [eval_scorecard.md](examples/acme-demo/workspace/validation/eval_scorecard.md)

---

## 安全、隐私与物理门禁设计

`corp-asset-forge` 面向真实企业敏感数据设计了 **6 道不可绕过的确定性防线**：

1. **离线优先、零云端数据库依赖**：全部解析、脱敏、BM25 查重、Web 审核台与编译均在本地运行。
2. **前置 DLP 脱敏 + Profile 白名单 + 可逆假名化**：文本在进入模型前即完成手机号/身份证/银行卡/API Key/数据库 URI 脱敏，支持 `company_profile.yaml` 配置防误杀白名单（如 11 位工单号）与可逆客户假名化（映射表隔离存放于 `.secrets/entity_vault_map.json` 并自动生成 `.secrets/.gitignore`）。
3. **原文溯源防幻觉回查**：`validate_assets.py` 逐条回查归一化源文件的 SHA-256、行号区间与原文摘录，捏造结论触发 `HALLUCINATION_BLOCK`。
4. **人类回执物理防代签**：Web 审核台与 Excel 同步器独立签发带 SHA-256 校验码的 `human_approval.json` / `human_resolutions.json`，篡改触发 `RECEIPT_TAMPER_BLOCK`。
5. **只读证据保护**：Excel 往返同步严禁手工改写 `证据溯源明细` 表，防止绕过溯源校验。
6. **SHA-256 指纹锁死编译**：`compile_assets.py` 编译前重算磁盘上全部 IR 文件哈希，终检通过后哪怕改动 1 个字节未重检即硬拒编译；RAG 与业务 Skill 默认按 `L2_INTERNAL` 截断，防止 `L3_CONFIDENTIAL` 涉密底线外泄。

---

## 仓库目录结构

```text
corp-asset-forge/
├── README.md
├── requirements.txt
├── skills/corp-asset-forge/                # 可直接分发挂载的标准 Agent Skill 包
│   ├── SKILL.md                            # 【L1 入口层】路径锚定 SKILL_DIR、纪律、词汇表、路由表
│   ├── workflows/                          # 【L2 路由与流程层】
│   │   ├── routing.md                      #   唯一单主权路由裁判
│   │   ├── bootstrap-vault.md              #   主线 1：冷启动全量杂乱数据沉淀（Step 1~7）
│   │   ├── incremental-ingest.md           #   主线 2：日常增量沉淀与 BM25 存量归并
│   │   ├── onboard-company.md              #   主线 3：新公司建档建标
│   │   ├── audit-and-evolve.md             #   主线 4：资产保鲜体检与业务 Skill 演进编译
│   │   ├── profiles/fast-explore.md        #   极速探查运行态（互斥于 Default）
│   │   ├── stages/parse-multimodal.md      #   按需挂载：扫描件 PDF 视觉/OCR 转写阶段
│   │   └── governance/failure-recovery.md  #   分级容错与最小归属层修补手册
│   ├── references/                         # 【L3 角色心法与契约层】Strategist / Extractor / Reconciler / Asset IR
│   ├── templates/                          # 【L4 企业画像与双契约层】
│   │   ├── company-profile.template.yaml   #   通用企业画像契约
│   │   ├── curation-spec.template.md       #   《数据沉淀蓝图》模板
│   │   ├── asset-lock.template.yaml        #   《执行锁》模板
│   │   └── industry-seeds/                 #   5 套垂直行业种子画像（SaaS/电商/制造/B2B销售/客服运营）
│   └── scripts/                            # 【L5 确定性 Python 工具层（12 脚本，Python 3.9+）】
│       ├── intake_profiler.py              #   体检、安全解压 .zip、SHA-256 去重与版本链
│       ├── normalize_sources.py            #   多格式解析、大表统计画像、邮件/微信/HTML 清洗
│       ├── extract_pdf_pages.py            #   扫描件 PDF 渲染 PNG 与 OCR 回写
│       ├── pii_scanner.py                  #   Profile 定制 DLP 脱敏与可逆假名化
│       ├── batch_planner.py                #   主题+Token 智能分批与 SQLite 断点续传
│       ├── asset_bm25_index.py             #   零依赖 Okapi BM25 查重与数值冲突探测
│       ├── validate_assets.py              #   六道物理硬质检门禁 + SHA-256 指纹签发
│       ├── compile_assets.py               #   SHA-256 验签四端编译器（xlsx / md / rag-jsonl / business-skill）
│       ├── sync_from_xlsx.py               #   Excel 双向往返 Diff 同步（冲突裁决与台账回流）
│       ├── audit_vault.py                  #   资产库保鲜度、孤岛与 Skill 成熟度体检
│       ├── review_ui/server.py             #   零依赖本地 Web 方案确认与冲突裁决台
│       └── prompt_audit.py                 #   Prompt Ops CI（Token 预算 + 死链 + 规则唯一性审计）
├── evals/                                  # 自动化评测体系
│   ├── golden_packs/build_golden_packs.py  #   一键生成 3 行业（SaaS/电商/制造）黄金脏数据评测包
│   └── score_eval.py                       #   5 大核心 KPI 自动化打分器
└── examples/acme-demo/                     # 端到端多格式脏数据实测演示工作区
```

---

## 常用开发与自检命令

```bash
# 1. 运行全量 28 项自动化单元与集成测试（纯离线，~3.6s）
python -m unittest discover -s tests -v

# 2. 运行 Prompt Ops CI（单文件/路由 Token 预算 + 相对链接 + 跨文件重复规则检测）
python skills/corp-asset-forge/scripts/prompt_audit.py

# 3. 对示例工作区执行保鲜体检、四端全量编译与 5-KPI 评分
python skills/corp-asset-forge/scripts/audit_vault.py --workspace examples/acme-demo/workspace
python skills/corp-asset-forge/scripts/compile_assets.py --workspace examples/acme-demo/workspace --format all
python evals/score_eval.py --workspace examples/acme-demo/workspace --ground-truth examples/acme-demo/ground_truth.json

# 4. 启动本地 Web 方案确认与冲突裁决台
python skills/corp-asset-forge/scripts/review_ui/server.py --workspace examples/acme-demo/workspace --port 8765

# 5. 将人工编辑后的 Excel 裁决/台账修改安全回流到 Asset IR（建议先 --dry-run 预演）
python skills/corp-asset-forge/scripts/sync_from_xlsx.py --workspace examples/acme-demo/workspace --dry-run

# 6. 测试自动编译产出的公司专属业务 Skill 离线检索
python examples/acme-demo/workspace/output/business_skills/xingyun-saas-playbook-skill/scripts/search_knowledge.py --query "私有化 锁表 升级"
```

---

## 参与贡献（Contributing）

欢迎提交 PR 共同丰富跨行业企业数据沉淀生态：
- **新增垂直行业种子画像**：在 `skills/corp-asset-forge/templates/industry-seeds/` 贡献医疗、律所、财务审计、游戏研发等行业 Profile；
- **新增本地/平台数据源解析器**：如 `.doc`/`.xls`、企业微信/飞书原生导出适配或 MCP 接入层；
- **提交规则或代码前**，请确保 `python -m unittest discover -s tests -v` 与 `python skills/corp-asset-forge/scripts/prompt_audit.py` 均为 `0 Failures`。
