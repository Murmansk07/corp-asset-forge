# 前置 DLP 敏感扫描摘要（PII Summary）

- **累计自动脱敏敏感项**：4 处（已生成安全副本至 `staging/sanitized/`）
- **命中类型**：`API_SECRET`×1, `CN_ID_CARD`×1, `CN_MOBILE`×1, `DB_URI`×1
- **疑似 L3 机密关键词提醒文件数**：1 份

## 已脱敏文件
- `SRC-004` (`群聊导出/飞书_交付应急群_202609.json`): 1 处 ['API_SECRET']
- `SRC-005` (`交付记录/2026Q3大客户交付与排障台账.xlsx`): 3 处 ['CN_ID_CARD', 'CN_MOBILE', 'DB_URI']

## 疑似高密内容提醒（提炼时请核对密级是否标为 `L3_CONFIDENTIAL`）
- `SRC-008` (`产品与报价/企业版SLA与报价说明_v2_最终版.docx`): 命中关键词 ['底价']
