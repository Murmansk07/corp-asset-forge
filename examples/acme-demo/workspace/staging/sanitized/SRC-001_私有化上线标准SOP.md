---
source_id: SRC-001
original_path: 交付记录/私有化上线标准SOP.md
source_sha256: a0964619b801ccdc763ca8212352bf19b1449e7c4fb98869ac4793e5669583f0
parser: plain_text(utf-8-sig)
version_role: standalone
superseded_by: null
needs_ocr: false
mtime_utc: '2026-12-16T02:04:54Z'
dlp_mode: redact
pii_redacted_count: 0
pii_audited_count: 0
pseudonymized_count: 0
l3_advisory_keywords: []
---

# 私有化版本升级与上线标准 SOP（v3.1）

- 维护人：交付工程团队 | 更新日期：2026-09-05

## 触发条件
适用于所有私有化部署客户的大版本或含数据库变更的补丁升级。

## 执行步骤
1. **变更前 48 小时环境与容量巡检**：执行 `check_env.sh` 核对磁盘余量 >= 35%，并统计所有核心表行数；若存在超过 500 万行的大表，必须切换至 `gh-ost` 无锁变更方案。
2. **备份与回滚演练**：升级前 2 小时完成全量数据库快照与配置文件打包，验证回滚脚本可执行。
3. **灰度与健康校验**：先升级 1 个无状态应用节点，校验登录、核心查询、审计写入 3 条冒烟链路连续 10 分钟 0 报错后再滚动其余节点。
4. **异常止血回退**：若核心接口错误率 > 1% 或 P99 延迟超 3 秒持续 2 分钟，立即执行回滚脚本，严禁在线上直接热修表结构。
