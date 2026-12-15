#!/usr/bin/env python3
"""Generate a realistic messy multi-format enterprise inbox for Phase 1 MVP verification.

Creates:
- .docx (2-file version chain + 1 byte-exact duplicate)
- .xlsx (2 sheets with customer archive, pitfalls, and leaked PII/DB password)
- .pptx (built via pure stdlib OOXML ZIP with slides + speaker notes)
- .pdf  (built via PyMuPDF with embedded CJK text for postmortem incident)
- .json (Feishu-style chat export with mixed SOP + conflicting SLA + PII + chatter)
- .md   (Onboarding SOP + Sales Playbook)
- .txt  (100% pure social chatter noise)
- .png  (unsupported binary to verify transparent skipped_unsupported reporting)
"""
from __future__ import annotations

import base64
import json
import shutil
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import docx  # type: ignore
import fitz  # type: ignore
import openpyxl  # type: ignore


def build_minimal_pptx(out_path: Path, slides: list[tuple[str, list[str], str]]) -> None:
    """Create a valid minimal .pptx ZIP package using pure Python stdlib."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    content_types_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
    ]
    pres_rels = []
    sld_id_lst = []

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, (title, bullets, notes) in enumerate(slides, start=1):
            content_types_overrides.append(
                f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            )
            pres_rels.append(
                f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
            )
            sld_id_lst.append(f'<p:sldId id="{255+i}" r:id="rId{i}"/>')

            paras = [f"<a:p><a:r><a:t>{escape(title)}</a:t></a:r></a:p>"]
            for b in bullets:
                paras.append(f"<a:p><a:r><a:t>{escape(b)}</a:t></a:r></a:p>")
            slide_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
       xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr/>
    <p:sp>
      <p:nvSpPr><p:cNvPr id="2" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
      <p:spPr/>
      <p:txBody><a:bodyPr/><a:lstStyle/>{"".join(paras)}</p:txBody>
    </p:sp>
  </p:spTree></p:cSld>
</p:sld>"""
            zf.writestr(f"ppt/slides/slide{i}.xml", slide_xml.encode("utf-8"))

            if notes:
                content_types_overrides.append(
                    f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
                )
                notes_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
         xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree>
    <p:sp><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{escape(notes)}</a:t></a:r></a:p></p:txBody></p:sp>
  </p:spTree></p:cSld>
</p:notes>"""
                zf.writestr(f"ppt/notesSlides/notesSlide{i}.xml", notes_xml.encode("utf-8"))

        zf.writestr(
            "[Content_Types].xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                + "".join(content_types_overrides)
                + "</Types>"
            ).encode("utf-8"),
        )
        zf.writestr(
            "_rels/.rels",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
                "</Relationships>"
            ).encode("utf-8"),
        )
        zf.writestr(
            "ppt/presentation.xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:presentation xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                f"<p:sldIdLst>{''.join(sld_id_lst)}</p:sldIdLst>"
                "</p:presentation>"
            ).encode("utf-8"),
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(pres_rels)
                + "</Relationships>"
            ).encode("utf-8"),
        )


def build_cjk_pdf(out_path: Path, pages: list[str]) -> None:
    """Create a real searchable PDF containing Chinese text using PyMuPDF."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    font_candidates = [
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
        Path(r"C:\Windows\Fonts\simsun.ttc"),
    ]
    font_file = next((str(p) for p in font_candidates if p.exists()), None)
    for page_text in pages:
        page = doc.new_page(width=595, height=842)
        rect = fitz.Rect(48, 48, 547, 794)
        if font_file:
            page.insert_font(fontname="cjk", fontfile=font_file)
            page.insert_textbox(rect, page_text, fontsize=11, fontname="cjk")
        else:
            page.insert_textbox(rect, page_text, fontsize=11, fontname="china-ss")
    try:
        doc.subset_fonts()
    except Exception:
        pass
    doc.save(str(out_path), garbage=4, deflate=True)
    doc.close()


def main() -> None:
    base = Path(__file__).resolve().parent / "raw_inbox"
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)

    # 1. Word .docx Version Chain (v1_草稿 -> v2_最终版) + 1 Exact Duplicate
    prod_dir = base / "产品与报价"
    prod_dir.mkdir(parents=True, exist_ok=True)

    d1 = docx.Document()
    d1.add_heading("星云智数企业版 SLA 与报价说明（草稿 v1）", level=1)
    d1.add_paragraph("日期：2026-03-10 | 作者：产品部-林经理")
    d1.add_paragraph("1. 早期草案暂定企业版系统可用性 SLA 为 99.5%，标准交付周期预计 15 个工作日。")
    d1.add_paragraph("2. 本草稿待商务与技术对齐后更新。")
    d1.save(str(prod_dir / "企业版SLA与报价说明_v1_草稿.docx"))

    d2 = docx.Document()
    d2.add_heading("星云智数企业版 SLA 与报价说明（v2 最终版）", level=1)
    d2.add_paragraph("生效日期：2026-09-01 | 发布部门：产品与商务部（林经理）")
    d2.add_paragraph("一、核心服务等级（SLA）口径")
    d2.add_paragraph("星云智数企业版年度核心服务可用性 SLA 承诺为 99.9%，P0 级生产中断响应时间不超过 15 分钟。")
    d2.add_paragraph("二、企业版阶梯报价与折扣底价红线（内部机密）")
    d2.add_paragraph("标准年费 30 万元/年起（含 200 并发席位）；常规销售授权最低 8.5 折，年度框架大客底价为 7.2 折且必须经 CFO 与 VP 双审批。")
    d2.add_paragraph("三、标准私有化交付周期")
    d2.add_paragraph("完成环境前置验收后，标准私有化交付周期为 10 个工作日，不含客户自定义单点登录二次开发。")
    v2_path = prod_dir / "企业版SLA与报价说明_v2_最终版.docx"
    d2.save(str(v2_path))

    # Byte-exact duplicate in another messy folder
    tmp_dir = base / "临时转发"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(v2_path, tmp_dir / "企业版SLA与报价说明_v2_最终版(转发副本).docx")

    # 2. Excel .xlsx (Customer archive + Delivery pitfalls + leaked PII/DB URI)
    deliv_dir = base / "交付记录"
    deliv_dir.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "核心客户档案"
    ws1.append(["客户代号", "行业", "部署形态", "年合同额(万)", "关键技术约束", "对接人联系(含测试敏感项)"])
    ws1.append([
        "华东城商行",
        "金融银行",
        "全离线私有化(信创麒麟OS+达梦兼容层)",
        120,
        "禁止任何外网回传；日志保留至少 180 天；仅允许周六 02:00-05:00 变更窗口",
        "王主任 13812345678 / 身份证 310101199005121234",
    ])
    ws1.append([
        "海川高端制造",
        "离散制造",
        "混合云专有集群",
        68,
        "需与 SAP ERP 每 15 分钟同步 BOM 主数据；高峰期 QPS 峰值 3200",
        "李工(测试库连接 mysql://admin:SuperSecret99@10.20.30.40:3306/erp_sync)",
    ])

    ws2 = wb.create_sheet("交付踩坑登记")
    ws2.append(["日期", "客户", "踩坑现象", "根因", "解决与防复发措施"])
    ws2.append([
        "2026-07-12",
        "海川高端制造",
        "SAP BOM 同步任务每逢月初 1 号出现批量超时与重复写入",
        "月初财务结账锁表 8 分钟，我方同步脚本未做幂等键校验且超时阈值仅设 30 秒",
        "为同步接口强制引入 batch_id+sku 幂等唯一索引，并将月初窗口自动退避重试间隔调至 120 秒",
    ])
    wb.save(str(deliv_dir / "2026Q3大客户交付与排障台账.xlsx"))

    # 3. PowerPoint .pptx (Architecture Decision Record - Kafka vs RabbitMQ)
    tech_dir = base / "技术评审"
    tech_dir.mkdir(parents=True, exist_ok=True)
    build_minimal_pptx(
        tech_dir / "2026架构决策评审_消息队列选型.pptx",
        slides=[
            (
                "ADR-2026-04：审计日志与事件总线消息队列选型评审",
                [
                    "评审日期：2026-06-18 | 评审人：架构委员会（周总监）",
                    "背景：私有化客户审计日志峰值已达 8 万条/秒，需支持 7 天消息回溯重放。",
                ],
                "本次会议最终一致拍板，形成正式架构决策。",
            ),
            (
                "方案对比与否决项说明",
                [
                    "方案 A（选定）：Apache Kafka（KRaft 无 ZooKeeper 模式）— 顺序写吞吐高，天然支持 7 天以上按 offset 回溯，运维组件更少。",
                    "方案 B（否决）：RabbitMQ — 队列堆积超 500 万条后内存抖动严重，且消费即删模型无法低成本支持审计日志按时间点重放。",
                ],
                "注意：超轻量边缘节点（日消息量低于 50 万条）可豁免，继续沿用内嵌 SQLite 队列。",
            ),
            (
                "落地约束与代价",
                [
                    "代价：单集群最低内存基线从 4GB 上调至 12GB，需同步写入私有化硬件报价单。",
                    "强制规定：新接入审计事件 Topic 必须配置至少 3 分区且保留期 >= 168 小时。",
                ],
                "",
            ),
        ],
    )

    # 4. PDF .pdf (Production Incident Postmortem)
    build_cjk_pdf(
        tech_dir / "生产故障复盘_20260819_审计表锁表事故.pdf",
        pages=[
            (
                "生产事故复盘报告（INC-20260819-01）\n"
                "日期：2026-08-20 | 负责人：运维负责人-张工\n\n"
                "一、事故现象\n"
                "2026 年 8 月 19 日晚 21:10，华东城商行测试演练集群升级 v4.2 版本期间，升级脚本执行表结构变更后，"
                "全系统登录与审批写入接口持续超时 27 分钟，触发 P0 级告警。\n\n"
                "二、根本原因\n"
                "生产表 t_audit_log 达 4200 万行，升级包内置 SQL 直接执行 ADD INDEX 且未指定 ALGORITHM=INPLACE, LOCK=NONE，"
                "导致写入阻塞 27 分钟；同时发布前未强制检查目标表行数。\n\n"
                "三、根治与防复发红线\n"
                "1. 升级前必须先运行表行数巡检命令，凡单表超过 500 万行严禁直接执行同步 DDL，必须切换为 gh-ost 在线无锁变更。\n"
                "2. 已将大表行数检查纳入私有化上线标准 SOP 必选前置门禁。"
            )
        ],
    )

    # 5. Feishu-style Chat Export .json (Mixed conflict + leaked API key + noise!)
    chat_dir = base / "群聊导出"
    chat_dir.mkdir(parents=True, exist_ok=True)
    chat_payload = {
        "platform": "Feishu",
        "channel": "交付与技术应急群",
        "exported_at": "2026-09-12T10:30:00+08:00",
        "messages": [
            {"time": "2026-09-10 09:02", "sender": "小美", "content": "大家早安！今天天气不错，中午一起点轻食吗？"},
            {"time": "2026-09-10 09:04", "sender": "阿强", "content": "哈哈哈我今天带饭了，明天一起！"},
            {
                "time": "2026-09-10 10:15",
                "sender": "运维负责人-张工",
                "content": "紧急同步个口径冲突：刚看到商务 v2 最终版把企业版 SLA 写成了 99.9%，但我们技术部运维基线和双活容灾能力目前实际只支撑 99.5% SLA，跨机房自动切换还没上线，不能按 99.9% 签违约条款！",
            },
            {
                "time": "2026-09-10 10:18",
                "sender": "产品部-林经理",
                "content": "收到！这个 SLA 口径 99.9% 还是 99.5% 先挂起，下周管理层评审拍板再统一。",
            },
            {
                "time": "2026-09-10 14:22",
                "sender": "实施工程师-老陈",
                "content": "临时排查用了测试密钥 sk-live-acme9876543210abcdef，待会记得吊销；另外提醒一下，给银行客户升级时必须提前核对审计表行数，超 500 万行一定走 gh-ost。",
            },
            {"time": "2026-09-10 18:01", "sender": "小美", "content": "下班下班，大家周末愉快~"},
        ],
    }
    (chat_dir / "飞书_交付应急群_202609.json").write_text(
        json.dumps(chat_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 6. Markdown SOP & Sales Playbook
    (deliv_dir / "私有化上线标准SOP.md").write_text(
        "# 私有化版本升级与上线标准 SOP（v3.1）\n\n"
        "- 维护人：交付工程团队 | 更新日期：2026-09-05\n\n"
        "## 触发条件\n"
        "适用于所有私有化部署客户的大版本或含数据库变更的补丁升级。\n\n"
        "## 执行步骤\n"
        "1. **变更前 48 小时环境与容量巡检**：执行 `check_env.sh` 核对磁盘余量 >= 35%，并统计所有核心表行数；若存在超过 500 万行的大表，必须切换至 `gh-ost` 无锁变更方案。\n"
        "2. **备份与回滚演练**：升级前 2 小时完成全量数据库快照与配置文件打包，验证回滚脚本可执行。\n"
        "3. **灰度与健康校验**：先升级 1 个无状态应用节点，校验登录、核心查询、审计写入 3 条冒烟链路连续 10 分钟 0 报错后再滚动其余节点。\n"
        "4. **异常止血回退**：若核心接口错误率 > 1% 或 P99 延迟超 3 秒持续 2 分钟，立即执行回滚脚本，严禁在线上直接热修表结构。\n",
        encoding="utf-8",
    )

    sales_dir = base / "销售打法"
    sales_dir.mkdir(parents=True, exist_ok=True)
    (sales_dir / "大客户异议应对Playbook.md").write_text(
        "# 企业大客销售异议应对 Playbook\n\n"
        "- 总结人：大客销售总监-赵总 | 日期：2026-09-08\n\n"
        "## 场景一：客户质疑“你们报价高于竞品 30%”\n"
        "- **判断信号**：采购主导首次比价，尚未让技术团队参与 POC。\n"
        "- **推荐打法**：切忌直接降价到 8.5 折以下；立即把话题拉回“隐性交付与合规总成本（TCO）”，拿出信创离线部署能力与 10 个工作日标准交付周期案例，邀请客户架构师做 3 天定向 POC 对比审计日志回溯与高并发稳定性。\n"
        "- **反模式红线**：未完成 POC 价值锚定前，严禁口头承诺任何低于 8.5 折的特殊折扣。\n",
        encoding="utf-8",
    )

    # 7. Pure social noise .txt
    misc_dir = base / "日常杂项"
    misc_dir.mkdir(parents=True, exist_ok=True)
    (misc_dir / "群聊_周五羽毛球团建报名.txt").write_text(
        "[2026-09-04 11:00] 行政-小王: 本周五晚上 7 点羽毛球馆 3 号场地，想打球的同事接龙报名！\n"
        "[2026-09-04 11:02] 张三: 1. 张三\n"
        "[2026-09-04 11:03] 李四: 2. 李四（带两桶球）\n"
        "[2026-09-04 11:05] 王五: 3. 王五，打完去吃烤鱼吗哈哈\n"
        "[2026-09-04 11:09] 行政-小王: 可以可以，我来订位子！\n",
        encoding="utf-8",
    )

    # 8. Unsupported binary image (.png)
    tiny_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    (misc_dir / "活动合影.png").write_bytes(tiny_png)

    print(f"[OK] Messy enterprise sample dataset built at: {base}")


if __name__ == "__main__":
    main()
