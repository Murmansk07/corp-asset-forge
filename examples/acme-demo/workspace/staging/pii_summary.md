# 前置 DLP 敏感扫描摘要（PII Summary）

- **当前 DLP 模式**：`redact` — 严格脱敏（已自动掩码替换敏感项）
- **检出敏感项**：4 处 | **实际脱敏替换**：4 处
- **命中类型**：`API_SECRET`×1, `CN_ID_CARD`×1, `CN_MOBILE`×1, `DB_URI`×1
- **可逆实体假名化替换**：0 处（映射表隔离存放于 `.secrets/entity_vault_map.json`）
- **疑似 L3 机密关键词提醒文件数**：1 份

## 命中文件明细
- `SRC-004` (`群聊导出/飞书_交付应急群_202609.json`): 检出 1 处 ['API_SECRET'] / 假名化 0 处
- `SRC-005` (`交付记录/2026Q3大客户交付与排障台账.xlsx`): 检出 3 处 ['CN_ID_CARD', 'CN_MOBILE', 'DB_URI'] / 假名化 0 处

## 疑似高密内容提醒（提炼时请核对密级是否标为 `L3_CONFIDENTIAL`）
- `SRC-008` (`产品与报价/企业版SLA与报价说明_v2_最终版.docx`): 命中关键词 ['底价']
