#!/usr/bin/env python3
"""Comprehensive automated unit & integration tests for corp-asset-forge deterministic scripts.

Run with:
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import csv
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from email.message import EmailMessage
from pathlib import Path
from xml.sax.saxutils import escape

ROOT_DIR = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT_DIR / "skills" / "corp-asset-forge"
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR / "review_ui"))
sys.path.insert(0, str(ROOT_DIR / "evals"))
sys.path.insert(0, str(ROOT_DIR / "evals" / "golden_packs"))

import asset_bm25_index  # noqa: E402
import audit_vault  # noqa: E402
import batch_planner  # noqa: E402
import build_golden_packs  # noqa: E402
import common  # noqa: E402
import compile_assets  # noqa: E402
import extract_pdf_pages  # noqa: E402
import intake_profiler  # noqa: E402
import normalize_sources  # noqa: E402
import pii_scanner  # noqa: E402
import prompt_audit  # noqa: E402
import score_eval  # noqa: E402
import server as review_ui_server  # noqa: E402
import sync_from_xlsx  # noqa: E402
import validate_assets  # noqa: E402

common.ensure_utf8_stdio()


def _make_minimal_pptx(out_path: Path, title: str, body: str, notes: str) -> None:
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "ppt/slides/slide1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:sp><p:txBody>"
                f"<a:p><a:r><a:t>{escape(title)}</a:t></a:r></a:p>"
                f"<a:p><a:r><a:t>{escape(body)}</a:t></a:r></a:p>"
                "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
            ).encode("utf-8"),
        )
        zf.writestr(
            "ppt/notesSlides/notesSlide1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:sp><p:txBody>"
                f"<a:p><a:r><a:t>{escape(notes)}</a:t></a:r></a:p>"
                "</p:txBody></p:sp></p:spTree></p:cSld></p:notes>"
            ).encode("utf-8"),
        )


class TestCorpAssetForgePipeline(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.inbox = self.base / "raw_inbox"
        self.ws = self.base / "workspace"
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.ws.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # 1. Exact SHA-256 dedup canonical selection
    def test_01_intake_dedup_prefers_canonical_over_copy(self) -> None:
        (self.inbox / "临时转发").mkdir()
        (self.inbox / "正式文档").mkdir()
        content = "# 正式制度\n核心条款内容 A"
        (self.inbox / "临时转发" / "制度(转发副本).md").write_text(content, encoding="utf-8")
        (self.inbox / "正式文档" / "制度.md").write_text(content, encoding="utf-8")

        manifest = intake_profiler.profile_inbox(self.inbox, self.ws)
        self.assertEqual(manifest["stats"]["active_unique_sources"], 1)
        self.assertEqual(manifest["stats"]["exact_duplicates_skipped"], 1)
        self.assertEqual(manifest["sources"][0]["relative_path"], "正式文档/制度.md")

    # 2. Cross-folder version chain detection
    def test_02_intake_version_chain_cross_folder(self) -> None:
        (self.inbox / "历史草稿").mkdir()
        (self.inbox / "定稿").mkdir()
        (self.inbox / "历史草稿" / "报销规范_v1_草稿.md").write_text("旧版上限 300 元", encoding="utf-8")
        (self.inbox / "定稿" / "报销规范_v2_最终版.md").write_text("新版上限 500 元", encoding="utf-8")

        manifest = intake_profiler.profile_inbox(self.inbox, self.ws)
        self.assertEqual(manifest["stats"]["version_chains_detected"], 1)
        by_path = {s["relative_path"]: s for s in manifest["sources"]}
        self.assertEqual(by_path["定稿/报销规范_v2_最终版.md"]["version_role"], "latest")
        self.assertEqual(by_path["历史草稿/报销规范_v1_草稿.md"]["version_role"], "superseded_draft")
        self.assertEqual(
            by_path["历史草稿/报销规范_v1_草稿.md"]["superseded_by"],
            by_path["定稿/报销规范_v2_最终版.md"]["source_id"],
        )

    # 3. Safe ZIP unpacking + Zip Slip traversal block
    def test_03_intake_safe_zip_unpack_blocks_zip_slip(self) -> None:
        zpath = self.inbox / "历史归档.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("复盘/内层经验.md", "线上扩容前必须预热缓存。")
            zf.writestr("../../escaped_evil.txt", "MALICIOUS")

        manifest = intake_profiler.profile_inbox(self.inbox, self.ws, unpack_archives=True)
        self.assertEqual(manifest["stats"]["unpacked_archives_count"], 1)
        self.assertEqual(manifest["stats"]["active_unique_sources"], 1)
        self.assertIn("历史归档.zip!/复盘/内层经验.md", manifest["sources"][0]["relative_path"])
        self.assertTrue(any("ZIP_SLIP_BLOCKED" in w["warning"] for w in manifest["archive_warnings"]))
        self.assertFalse((self.ws / "staging" / "escaped_evil.txt").exists())
        self.assertFalse((self.ws / "escaped_evil.txt").exists())

    # 4. Incremental intake skips already-ingested SHA-256
    def test_04_intake_incremental_skips_already_ingested(self) -> None:
        (self.inbox / "doc1.md").write_text("内容一", encoding="utf-8")
        m1 = intake_profiler.profile_inbox(self.inbox, self.ws, incremental=False)
        self.assertEqual(m1["stats"]["active_unique_sources"], 1)

        inbox2 = self.base / "inbox2"
        inbox2.mkdir()
        (inbox2 / "doc1_copy.md").write_text("内容一", encoding="utf-8")
        (inbox2 / "doc2_new.md").write_text("内容二（新增）", encoding="utf-8")
        m2 = intake_profiler.profile_inbox(inbox2, self.ws, incremental=True)
        self.assertEqual(m2["stats"]["active_unique_sources"], 2)
        self.assertEqual(m2["stats"]["new_batch_sources"], 1)
        self.assertEqual(m2["stats"]["already_ingested_skipped"], 1)

    # 5. Large CSV/Excel statistical profiling (>120 rows)
    def test_05_normalize_large_csv_statistical_profiling(self) -> None:
        csv_path = self.inbox / "工单流水_260行.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["工单ID", "故障分类", "处理耗时分钟"])
            for i in range(1, 261):
                cat = "超时" if i % 2 == 0 else ("权限" if i % 3 == 0 else "配置错误")
                w.writerow([f"TK-{i:04d}", cat, 10 + (i % 50)])

        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        norm_files = list((self.ws / "staging" / "normalized").glob("*.md"))
        self.assertEqual(len(norm_files), 1)
        text = norm_files[0].read_text(encoding="utf-8")
        self.assertIn("表级统计画像（全量 260 行 × 3 列）", text)
        self.assertIn("超时(130/50.0%)", text)
        self.assertIn("p95=", text)
        self.assertIn("代表性抽样明细（从全量 260 行分层抽取 50 行）", text)

    # 6. .eml email parsing strips quoted reply chain
    def test_06_normalize_eml_strips_reply_chain(self) -> None:
        msg = EmailMessage()
        msg["Subject"] = "关于 Q4 架构冻结窗口的通知"
        msg["From"] = "cto@example.com"
        msg["To"] = "rd@example.com"
        msg["Date"] = "Tue, 15 Sep 2026 10:00:00 +0800"
        msg.set_content(
            "各位同事，Q4 封网期定为 11 月 1 日至 11 月 15 日，期间严禁非 P0 变更。\n\n"
            "-----Original Message-----\n"
            "From: old@example.com\n"
            "> 这是应该被剥离的历史重复引用内容，绝不应保留在正文中。\n"
        )
        (self.inbox / "封网通知.eml").write_bytes(msg.as_bytes())

        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        text = list((self.ws / "staging" / "normalized").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("Q4 封网期定为 11 月 1 日至 11 月 15 日", text)
        self.assertNotIn("应该被剥离的历史重复引用内容", text)
        self.assertIn("已自动剥离邮件历史引用回复链", text)

    # 7. WeChat multi-line .txt chat export + media burst collapsing
    def test_07_normalize_wechat_txt_collapses_media(self) -> None:
        chat = (
            "2026-09-10 09:00:01 张工:\n"
            "生产网关内存占用超 85% 必须触发扩容\n"
            "切记不要只重启不抓 dump\n"
            "2026-09-10 09:01:02 李工:\n"
            "[图片]\n"
            "2026-09-10 09:01:05 李工:\n"
            "[表情]\n"
            "2026-09-10 09:01:09 王工:\n"
            "收到，已记入排障 SOP\n"
        )
        (self.inbox / "微信_运维群.txt").write_text(chat, encoding="utf-8")
        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        text = list((self.ws / "staging" / "normalized").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("wechat_chat_txt", text)
        self.assertIn("生产网关内存占用超 85% 必须触发扩容 / 切记不要只重启不抓 dump", text)
        self.assertIn("已折叠 2 条纯图片/表情/语音占位消息", text)

    # 8. HTML export cleanup (strips script/style, preserves headings & table)
    def test_08_normalize_html_strips_scripts_keeps_tables(self) -> None:
        html = (
            "<html><head><style>body{color:red}</style><script>alert(1)</script></head>"
            "<body><h1>飞书导出评审</h1><p>结论：统一采用 OAuth2。</p>"
            "<table><tr><th>模块</th><th>负责人</th></tr><tr><td>网关</td><td>赵工</td></tr></table>"
            "</body></html>"
        )
        (self.inbox / "飞书评审.html").write_text(html, encoding="utf-8")
        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        text = list((self.ws / "staging" / "normalized").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("# 飞书导出评审", text)
        self.assertIn("| 网关 | 赵工 |", text)
        self.assertNotIn("alert(1)", text)
        self.assertNotIn("color:red", text)

    # 9. Stdlib OOXML .pptx parser extracts slide text and speaker notes
    def test_09_normalize_pptx_stdlib_extracts_notes(self) -> None:
        _make_minimal_pptx(
            self.inbox / "评审.pptx",
            title="架构评审标题",
            body="核心方案选型说明",
            notes="隐藏演讲备注：边缘节点豁免",
        )
        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        text = list((self.ws / "staging" / "normalized").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("架构评审标题", text)
        self.assertIn("隐藏演讲备注：边缘节点豁免", text)

    # 10. Scanned/blank PDF flagged with needs_ocr=True
    def test_10_normalize_scanned_pdf_flags_needs_ocr(self) -> None:
        fitz = common.load_pymupdf()

        pdf_path = self.inbox / "扫描合同.pdf"
        doc = fitz.open()
        doc.new_page(width=400, height=400)  # blank page simulating image-only scan
        doc.save(str(pdf_path))
        doc.close()

        intake_profiler.profile_inbox(self.inbox, self.ws)
        rep = normalize_sources.normalize_workspace(self.ws)
        self.assertEqual(rep["ocr_needed_count"], 1)
        text = list((self.ws / "staging" / "normalized").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("[NEEDS_OCR]", text)

    # 11. PII scanner preserves exact line numbers
    def test_11_pii_redaction_preserves_line_numbers(self) -> None:
        body = (
            "第一行正常说明\n"
            "联系手机 13812345678 与身份证 310101199005121234\n"
            "测试密钥 sk-prod-1234567890abcdef 和库 mysql://root:pass1234@10.0.0.1:3306/db\n"
            "银行卡 6222021234567890123\n"
            "第五行结尾\n"
        )
        redacted, hits, _ = pii_scanner.redact_body_preserve_lines(body)
        self.assertEqual(len(body.splitlines()), len(redacted.splitlines()))
        hit_types = {h["type"] for h in hits}
        self.assertEqual(hit_types, {"CN_MOBILE", "CN_ID_CARD", "API_SECRET", "DB_URI", "BANK_CARD"})
        self.assertNotIn("13812345678", redacted)
        self.assertNotIn("pass1234", redacted)

    # 12. Profile whitelist & custom PII regex honored in BOTH pii_scanner and validate_assets
    def test_12_pii_profile_whitelist_and_custom_regex(self) -> None:
        (self.ws / "company_profile.yaml").write_text(
            "dlp_policy:\n"
            "  whitelist_patterns:\n"
            "    - 'ORD-\\d{11}'\n"
            "  custom_pii_patterns:\n"
            "    - name: 'ACME_TOKEN'\n"
            "      regex: 'ACME-SEC-[A-Z0-9]{10}'\n"
            "      replacement: '[ACME_TOKEN_REDACTED]'\n",
            encoding="utf-8",
        )
        (self.inbox / "order.md").write_text(
            "工单编号 ORD-13812345678 为合法单号，但密钥 ACME-SEC-998877AABB 必须脱敏。\n",
            encoding="utf-8",
        )
        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        rep = pii_scanner.scan_workspace(self.ws)
        self.assertEqual(rep["total_pii_redacted"], 1)
        self.assertEqual(rep["by_type"], {"ACME_TOKEN": 1})

        san_text = list((self.ws / "staging" / "sanitized").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("ORD-13812345678", san_text)
        self.assertIn("[ACME_TOKEN_REDACTED]", san_text)
        self.assertNotIn("ACME-SEC-998877AABB", san_text)

    # 13. Reversible entity pseudonymization + .secrets isolation + restore
    def test_13_pii_reversible_pseudonymization_and_restore(self) -> None:
        (self.ws / "company_profile.yaml").write_text(
            "dlp_policy:\n"
            "  mask_customer_names: true\n"
            "  pseudonymize_entities:\n"
            "    CLIENT:\n"
            "      - '华东城商行'\n"
            "    PROJECT:\n"
            "      - '天穹核心升级'\n",
            encoding="utf-8",
        )
        (self.inbox / "case.md").write_text(
            "华东城商行在天穹核心升级中采用了全离线方案，华东城商行验收通过。\n",
            encoding="utf-8",
        )
        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        rep = pii_scanner.scan_workspace(self.ws)
        self.assertEqual(rep["total_pseudonymized_mentions"], 3)
        self.assertTrue((self.ws / ".secrets" / "entity_vault_map.json").exists())
        self.assertTrue((self.ws / ".secrets" / ".gitignore").exists())

        san_file = list((self.ws / "staging" / "sanitized").glob("*.md"))[0]
        san_text = san_file.read_text(encoding="utf-8")
        self.assertIn("[CLIENT_01]", san_text)
        self.assertIn("[PROJECT_01]", san_text)
        self.assertNotIn("华东城商行", san_text)

        restored_path = self.base / "restored.md"
        cnt = pii_scanner.restore_pseudonyms_in_file(self.ws, san_file, restored_path)
        self.assertEqual(cnt, 3)
        self.assertIn("华东城商行在天穹核心升级中采用了全离线方案", restored_path.read_text(encoding="utf-8"))

    # 14. Batch planner SQLite persistence, diverse Early Gate batch, and anti-drift reminder
    def test_14_batch_planner_sqlite_resume_and_reanchor(self) -> None:
        for d in ("产品", "研发", "交付", "销售"):
            (self.inbox / d).mkdir()
        for i in range(1, 5):
            (self.inbox / "产品" / f"p{i}.md").write_text(f"产品文档内容 {i} " * 40, encoding="utf-8")
            (self.inbox / "研发" / f"r{i}.txt").write_text(f"研发笔记内容 {i} " * 40, encoding="utf-8")
            (self.inbox / "交付" / f"d{i}.csv").write_text(f"col1,col2\nval{i},ok{i}\n", encoding="utf-8")

        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        pii_scanner.scan_workspace(self.ws)

        plan = batch_planner.build_plan(self.ws, max_tokens=15000, max_files=3)
        self.assertGreaterEqual(plan["total_batches"], 4)
        b1 = plan["batches"][0]
        self.assertEqual(b1["batch_id"], "BATCH-01")
        self.assertEqual(b1["is_early_gate"], 1)
        # Early gate batch must pick across multiple file extensions
        b1_exts = {Path(s["relative_path"]).suffix for s in b1["sources"]}
        self.assertGreaterEqual(len(b1_exts), 2)

        # Simulate Split Resume across batches 1..3 -> batch 4 triggers reanchor reminder
        for idx in range(1, 4):
            nxt = batch_planner.get_next_batch(self.ws)
            self.assertFalse(nxt["all_done"])
            self.assertEqual(nxt["next_batch"]["batch_id"], f"BATCH-{idx:02d}")
            batch_planner.mark_batch(self.ws, f"BATCH-{idx:02d}", "extracted")

        nxt4 = batch_planner.get_next_batch(self.ws)
        self.assertTrue(nxt4["reanchor_lock_recommended"])
        while not nxt4["all_done"]:
            batch_planner.mark_batch(self.ws, nxt4["next_batch"]["batch_id"], "extracted")
            nxt4 = batch_planner.get_next_batch(self.ws)
        self.assertTrue(nxt4["all_done"])

    # 15. BM25 numeric divergence flags cross-doc conflict
    def test_15_bm25_detects_numeric_conflict(self) -> None:
        ir_dir = self.ws / "assets" / "ir"
        ir_dir.mkdir(parents=True, exist_ok=True)
        (ir_dir / "FACT-2026-0001.md").write_text(
            "---\nasset_id: FACT-2026-0001\ntype: FACT\ndomain: product/specs\n"
            "title: '企业版 SLA 口径 A'\nsummary: '企业版年度可用性 SLA 承诺 99.9%'\n"
            "entities: ['product:core']\ntags: ['SLA']\n---\n## 核心内容\n承诺 99.9% SLA。\n",
            encoding="utf-8",
        )
        (ir_dir / "FACT-2026-0002.md").write_text(
            "---\nasset_id: FACT-2026-0002\ntype: FACT\ndomain: product/specs\n"
            "title: '企业版 SLA 基线 B'\nsummary: '技术部容灾基线仅支撑 99.5% SLA'\n"
            "entities: ['product:core']\ntags: ['SLA']\n---\n## 核心内容\n实际仅支撑 99.5% SLA。\n",
            encoding="utf-8",
        )
        rep = asset_bm25_index.run_audit(self.ws, mode="self-audit", top_k=5, threshold=0.85)
        self.assertEqual(rep["flagged_pair_count"], 1)
        pair = rep["candidates"][0]
        self.assertTrue(pair["numeric_divergence"])
        self.assertEqual(pair["suggested_review"], "SUSPECTED_CONFLICT_OR_SUPERSEDE")

    # 16 & 17. End-to-end Validator (BOM + Hallucination + DLP + Accounting) & SHA-256 Tamper-Proof Compiler
    def test_16_validator_and_tamper_proof_compiler(self) -> None:
        (self.inbox / "sop.md").write_text(
            "# 上线规范\n单表超过 500 万行严禁直接执行同步 DDL，必须改用 gh-ost。\n",
            encoding="utf-8",
        )
        (self.inbox / "noise.txt").write_text("周五羽毛球接龙报名哈哈\n", encoding="utf-8")

        manifest = intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        pii_scanner.scan_workspace(self.ws)
        manifest = json.loads((self.ws / "staging" / "source_manifest.json").read_text(encoding="utf-8"))
        by_name = {s["filename"]: s for s in manifest["sources"]}
        sop_src = by_name["sop.md"]
        noise_src = by_name["noise.txt"]

        (self.ws / "asset_lock.yaml").write_text(
            "lock_schema: asset-lock/v1\nrun_id: TEST-01\ncompany_id: test-corp\n"
            "company_name: 测试公司\ndelivery_format: both\ndomains_allowed:\n  - delivery/onboarding\n",
            encoding="utf-8",
        )
        (self.ws / "staging" / "discard_ledger.jsonl").write_text(
            json.dumps(
                {
                    "source_id": noise_src["source_id"],
                    "original_path": noise_src["relative_path"],
                    "category": "social_chatter",
                    "reason": "纯团建闲聊",
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

        ir_dir = self.ws / "assets" / "ir"
        ir_dir.mkdir(parents=True, exist_ok=True)
        san_path = sop_src["sanitized_path"]
        # Locate exact line of quote in sanitized file
        san_lines = (self.ws / "staging" / san_path).read_text(encoding="utf-8").splitlines()
        q_line = next(i for i, l in enumerate(san_lines, start=1) if "500 万行" in l)

        good_ir = (
            "\ufeff---\n"  # Intentionally include UTF-8 BOM to verify Windows resilience!
            "asset_schema: asset-ir/v1\n"
            "asset_id: SOP-2026-0001\n"
            "company_id: test-corp\n"
            "type: SOP\n"
            "domain: delivery/onboarding\n"
            "title: '大表变更必须使用 gh-ost'\n"
            "summary: '单表超 500 万行严禁同步 DDL，必须改用 gh-ost。'\n"
            "status: active\n"
            "confidentiality: L2_INTERNAL\n"
            "confidence: high\n"
            "value_tier: S\n"
            "valid_from: '2026-09-05'\n"
            "tags: ['DDL']\n"
            "entities: ['db:mysql']\n"
            "supersedes: []\n"
            "conflicts_with: []\n"
            "conflict_note: ''\n"
            "related_assets: []\n"
            "evidence:\n"
            f"  - source_id: '{sop_src['source_id']}'\n"
            f"    source_sha256: '{sop_src['source_sha256']}'\n"
            f"    location: '{san_path}#L{q_line}-L{q_line}'\n"
            "    quote: '单表超过 500 万行严禁直接执行同步 DDL，必须改用 gh-ost。'\n"
            "    author_or_speaker: '运维'\n"
            "    date: '2026-09-05'\n"
            "---\n\n"
            "## 核心内容\n单表超过 500 万行必须使用 gh-ost 无锁工具执行表结构变更。\n\n"
            "## 适用边界与注意事项\n发布前 48 小时必须实测行数。\n"
        )
        sop_ir_file = ir_dir / "SOP-2026-0001.md"
        sop_ir_file.write_text(good_ir, encoding="utf-8")

        # 1) Clean pass with UTF-8 BOM
        rep_ok = validate_assets.validate_workspace(self.ws, stage="final")
        self.assertEqual(rep_ok["status"], "passed")
        self.assertEqual(rep_ok["metrics"]["evidence_grounding_rate_pct"], 100.0)

        # 2) Post-validation 1-byte tamper must be BLOCKED by compile_assets.verify_sha256_gate
        sop_ir_file.write_text(good_ir + " ", encoding="utf-8")
        with self.assertRaises(SystemExit) as ctx:
            compile_assets.verify_sha256_gate(self.ws)
        self.assertIn("SHA-256 fingerprint mismatch", str(ctx.exception))

        # 3) Restore, re-validate, compile BOTH xlsx and markdown
        sop_ir_file.write_text(good_ir, encoding="utf-8")
        rep_ok2 = validate_assets.validate_workspace(self.ws, stage="final")
        self.assertEqual(rep_ok2["status"], "passed")
        gate = compile_assets.verify_sha256_gate(self.ws)
        assets = compile_assets.load_all_assets(self.ws)
        discards = validate_assets.load_jsonl(self.ws / "staging" / "discard_ledger.jsonl")
        lock_data = validate_assets.load_yaml_file(self.ws / "asset_lock.yaml")

        xlsx_out = compile_assets.compile_xlsx(self.ws, assets, manifest, discards, gate, lock_data)
        md_out = compile_assets.compile_markdown(self.ws, assets, manifest, discards, gate, lock_data)
        self.assertTrue(xlsx_out.exists())
        self.assertTrue((md_out / "README.md").exists())
        self.assertTrue((md_out / "assets" / "delivery__onboarding" / "SOP-2026-0001.md").exists())

        # 4) Hallucinated quote + PII leak must FAIL validation
        bad_ir = good_ir.replace(
            "单表超过 500 万行严禁直接执行同步 DDL，必须改用 gh-ost。",
            "这是完全捏造的原文摘录 13988887777",
        )
        sop_ir_file.write_text(bad_ir, encoding="utf-8")
        rep_bad = validate_assets.validate_workspace(self.ws, stage="final")
        self.assertEqual(rep_bad["status"], "failed")
        err_blob = " ".join(e["error"] for e in rep_bad["blocking_issues"])
        self.assertIn("HALLUCINATION_BLOCK", err_blob)
        self.assertIn("DLP_LEAK_BLOCK", err_blob)

    # 17. Prompt Ops CI passes cleanly
    def test_17_prompt_audit_ci_passes(self) -> None:
        rc = prompt_audit.audit_skill(SKILL_DIR)
        self.assertEqual(rc, 0)

    def _clone_demo_workspace(self) -> Path:
        src_ws = ROOT_DIR / "examples" / "acme-demo" / "workspace"
        dst_ws = self.base / "demo_clone"
        shutil.copytree(src_ws, dst_ws)
        return dst_ws

    # 18. Excel roundtrip sync: conflict resolution + ledger edits + read-only evidence guard + re-validate/re-compile
    def test_18_sync_from_xlsx_conflict_resolution_and_ledger_edits(self) -> None:
        import openpyxl  # type: ignore

        ws = self._clone_demo_workspace()
        xlsx_path = ws / "output" / "xingyun-saas_data_assets.xlsx"
        wb = openpyxl.load_workbook(str(xlsx_path))

        # 1) Manager resolves conflict in `冲突待裁决表`: accepts FACT-2026-0002 (99.5% SLA)
        ws_conf = wb["冲突待裁决表"]
        for r in range(2, ws_conf.max_row + 1):
            if ws_conf.cell(r, 1).value == "FACT-2026-0002":
                ws_conf.cell(r, 8).value = "采信：管理层评审确认先按 99.5% 签正式合同，跨机房上线后再升级"

        # 2) Manager tweaks FACT-2026-0004 value tier (A -> S) and appends tag
        ws_ledger = wb["数据资产台账"]
        for r in range(2, ws_ledger.max_row + 1):
            if ws_ledger.cell(r, 1).value == "FACT-2026-0004":
                ws_ledger.cell(r, 5).value = "Tier S"
                ws_ledger.cell(r, 14).value = "私有化交付, 交付周期, 商务对齐"

        # 3) Attempt unauthorized edit inside read-only `证据溯源明细`
        ws_ev = wb["证据溯源明细"]
        ws_ev.cell(2, 7).value = "手工在Excel里篡改的虚假原文摘录"
        wb.save(str(xlsx_path))
        wb.close()

        res = sync_from_xlsx.sync_from_xlsx(ws, xlsx_path=xlsx_path, dry_run=False)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["resolutions_count"], 1)
        self.assertTrue(any("READ-ONLY IGNORED" in w for w in res["warnings"]))
        self.assertTrue((ws / "staging" / "human_resolutions.json").exists())
        self.assertTrue((ws / "staging" / "sync_diff_report.md").exists())

        # Verify IR updates
        m1, _ = common.parse_frontmatter((ws / "assets" / "ir" / "FACT-2026-0001.md").read_text(encoding="utf-8"))
        m2, _ = common.parse_frontmatter((ws / "assets" / "ir" / "FACT-2026-0002.md").read_text(encoding="utf-8"))
        m4, _ = common.parse_frontmatter((ws / "assets" / "ir" / "FACT-2026-0004.md").read_text(encoding="utf-8"))
        self.assertEqual(m1["status"], "deprecated")
        self.assertEqual(m2["status"], "active")
        self.assertIn("FACT-2026-0001", m2["supersedes"])
        self.assertEqual(m4["value_tier"], "S")
        self.assertIn("商务对齐", m4["tags"])

        # Re-run final validation (including Gate 6 receipt check & 100% grounding) and re-compile
        vrep = validate_assets.validate_workspace(ws, stage="final")
        self.assertEqual(vrep["status"], "passed")
        self.assertEqual(vrep["metrics"]["evidence_grounding_rate_pct"], 100.0)
        self.assertIsNotNone(vrep["human_resolutions_sha256"])

        gate = compile_assets.verify_sha256_gate(ws)
        assets = compile_assets.load_all_assets(ws)
        self.assertEqual(sum(1 for a in assets if a["status"] == "conflicted"), 0)
        self.assertIsNotNone(gate)

    # 19. Excel sync rejects contradictory decisions (both conflict sides marked "采信")
    def test_19_sync_from_xlsx_rejects_contradictory_both_accept(self) -> None:
        import openpyxl  # type: ignore

        ws = self._clone_demo_workspace()
        xlsx_path = ws / "output" / "xingyun-saas_data_assets.xlsx"
        wb = openpyxl.load_workbook(str(xlsx_path))
        ws_conf = wb["冲突待裁决表"]
        for r in range(2, ws_conf.max_row + 1):
            if ws_conf.cell(r, 1).value in ("FACT-2026-0001", "FACT-2026-0002"):
                ws_conf.cell(r, 8).value = "采信"
        wb.save(str(xlsx_path))
        wb.close()

        res = sync_from_xlsx.sync_from_xlsx(ws, xlsx_path=xlsx_path, dry_run=False)
        self.assertEqual(res["status"], "error")
        self.assertTrue(any("相互矛盾" in e for e in res["errors"]))

    # 20. Real HTTP Review UI Server: GET /, GET /api/state, POST /api/approve-plan & /api/resolve-conflicts
    def test_20_review_ui_http_plan_and_conflict_resolution(self) -> None:
        ws = self._clone_demo_workspace()
        srv, _ = review_ui_server.create_server(ws, host="127.0.0.1", port=0, default_mode="auto")
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # GET / HTML console
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
                self.assertIn("企业数据资产审核与冲突裁决台", html)

            # GET /api/state
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as resp:
                state = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(state["conflicts"]), 1)
                self.assertEqual(state["active_tab"], "conflicts")

            # POST /api/approve-plan
            plan_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/approve-plan",
                data=json.dumps(
                    {
                        "run_id": "RUN-WEB-01",
                        "company_id": "xingyun-saas",
                        "company_name": "星云智数科技有限公司",
                        "delivery_format": "xlsx",
                        "domains_allowed": [
                            "product/specs",
                            "engineering/architecture",
                            "engineering/incident",
                            "delivery/onboarding",
                            "sales/playbook",
                        ],
                        "min_tier_to_publish": "A",
                        "mask_customer_names": False,
                        "approver_note": "Web控制台确认通过",
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(plan_req, timeout=5) as resp:
                approval = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(approval["written_by"], "review_ui_server")
                self.assertEqual(len(approval["approval_sha256"]), 64)

            lock = common.load_yaml_file(ws / "asset_lock.yaml")
            self.assertEqual(lock["delivery_format"], "xlsx")
            self.assertEqual(lock["approval_sha256"], approval["approval_sha256"])

            # POST /api/resolve-conflicts (right_wins -> FACT-2026-0002 wins)
            conf_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/resolve-conflicts",
                data=json.dumps(
                    {
                        "decisions": [
                            {
                                "left_id": "FACT-2026-0001",
                                "right_id": "FACT-2026-0002",
                                "choice": "right_wins",
                                "rationale": "以技术运维实测容灾基线 99.5% 为准",
                            }
                        ]
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(conf_req, timeout=5) as resp:
                cres = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(cres["applied_count"], 1)
                self.assertEqual(cres["receipt"]["written_by"], "review_ui_server")

            # Full Gate 6 validation passes with BOTH human_approval_sha256 and human_resolutions_sha256 verified
            vrep = validate_assets.validate_workspace(ws, stage="final")
            self.assertEqual(vrep["status"], "passed")
            self.assertEqual(vrep["human_approval_sha256"], approval["approval_sha256"])
            self.assertEqual(vrep["human_resolutions_sha256"], cres["receipt"]["resolution_sha256"])
        finally:
            srv.shutdown()
            srv.server_close()

    # 21. Validator blocks tampered human_approval.json receipt
    def test_21_validator_blocks_tampered_human_approval_receipt(self) -> None:
        ws = self._clone_demo_workspace()
        review_ui_server.apply_plan_approval(
            ws,
            {
                "run_id": "RUN-TAMPER-01",
                "company_id": "xingyun-saas",
                "company_name": "星云智数科技有限公司",
                "delivery_format": "both",
                "domains_allowed": [
                    "product/specs",
                    "engineering/architecture",
                    "engineering/incident",
                    "delivery/onboarding",
                    "sales/playbook",
                ],
                "min_tier_to_publish": "A",
            },
        )
        # Tamper with human_approval.json after signing
        ap_path = ws / "staging" / "human_approval.json"
        ap = json.loads(ap_path.read_text(encoding="utf-8"))
        ap["delivery_format"] = "markdown"
        ap_path.write_text(json.dumps(ap, ensure_ascii=False, indent=2), encoding="utf-8")

        vrep = validate_assets.validate_workspace(ws, stage="final")
        self.assertEqual(vrep["status"], "failed")
        err_blob = " ".join(e["error"] for e in vrep["blocking_issues"])
        self.assertIn("RECEIPT_TAMPER_BLOCK", err_blob)

    # 22. All 5 industry seed profiles are valid YAML with valid regexes
    def test_22_all_five_industry_seeds_valid(self) -> None:
        seeds_dir = SKILL_DIR / "templates" / "industry-seeds"
        seed_files = sorted(seeds_dir.glob("*.yaml"))
        self.assertEqual(len(seed_files), 5)
        for sf in seed_files:
            data = common.load_yaml_file(sf)
            self.assertEqual(data.get("profile_schema"), "company-profile/v1", msg=sf.name)
            self.assertTrue(data.get("domains"), msg=f"{sf.name} missing domains")
            self.assertTrue(data.get("glossary"), msg=f"{sf.name} missing glossary")
            self.assertTrue(data.get("value_priorities"), msg=f"{sf.name} missing value_priorities")
            # Ensure all regex patterns inside each seed compile cleanly
            patterns, whitelists, l3_kws = pii_scanner._load_profile_dlp(data)
            self.assertGreaterEqual(len(patterns), 5)
            self.assertGreaterEqual(len(l3_kws), 5)
            self.assertIsInstance(whitelists, list)

    # 23. Vault freshness audit: stale detection, conflicts, and business-skill readiness
    def test_23_audit_vault_freshness_and_skill_readiness(self) -> None:
        ws = self._clone_demo_workspace()
        rep = audit_vault.audit_vault(ws, as_of="2027-06-01")
        self.assertGreaterEqual(rep["summary"]["stale_review_due_count"], 3)
        self.assertEqual(rep["summary"]["unresolved_conflicts_count"], 2)
        self.assertGreaterEqual(rep["summary"]["skill_ready_domains_count"], 1)
        ready_doms = [d["domain"] for d in rep["domain_skill_readiness"] if d["ready_for_business_skill"]]
        self.assertIn("delivery/onboarding", ready_doms)
        self.assertTrue((ws / "validation" / "vault_health_report.md").exists())

    # 24. RAG JSONL compiler excludes conflicted, deprecated, and over-confidentiality L3 items
    def test_24_compile_rag_jsonl_filters_conflicted_and_l3(self) -> None:
        ws = self._clone_demo_workspace()
        gate = compile_assets.verify_sha256_gate(ws)
        assets = compile_assets.load_all_assets(ws)
        manifest = json.loads((ws / "staging" / "source_manifest.json").read_text(encoding="utf-8"))
        lock_data = common.load_yaml_file(ws / "asset_lock.yaml")

        rag_path, cnt, skipped = compile_assets.compile_rag_jsonl(
            ws, assets, manifest, gate, lock_data, max_confidentiality="L2_INTERNAL"
        )
        self.assertEqual(cnt, 8)  # 11 total - 2 conflicted - 1 L3_CONFIDENTIAL
        self.assertEqual(skipped["conflicted"], 2)
        self.assertEqual(skipped["over_confidentiality"], 1)
        rows = [json.loads(line) for line in rag_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(rows), 8)
        ids = {r["doc_id"] for r in rows}
        self.assertNotIn("FACT-2026-0003", ids)  # L3 pricing floor safely excluded
        self.assertNotIn("FACT-2026-0001", ids)  # conflicted safely excluded
        self.assertIn("SOP-2026-0001", ids)

    # 25. Auto-compiled executable business-skill + bundled offline BM25 search_knowledge.py
    def test_25_compile_business_skill_and_run_bundled_search(self) -> None:
        ws = self._clone_demo_workspace()
        gate = compile_assets.verify_sha256_gate(ws)
        assets = compile_assets.load_all_assets(ws)
        manifest = json.loads((ws / "staging" / "source_manifest.json").read_text(encoding="utf-8"))
        lock_data = common.load_yaml_file(ws / "asset_lock.yaml")

        sk_dir, cnt, skipped = compile_assets.compile_business_skill(
            ws, assets, manifest, gate, lock_data, max_confidentiality="L2_INTERNAL"
        )
        self.assertEqual(cnt, 8)
        self.assertEqual(skipped["over_confidentiality"], 1)
        skill_md = (sk_dir / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("xingyun-saas-playbook-skill", skill_md)
        self.assertIn("PITFALL-2026-0001", skill_md)
        self.assertNotIn("7.2 折", skill_md)  # L3 pricing floor never leaks into team skill

        # Execute the auto-generated standalone search_knowledge.py script offline!
        search_py = sk_dir / "scripts" / "search_knowledge.py"
        sub_env = dict(os.environ)
        sub_env["PYTHONUTF8"] = "1"
        sub_env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, str(search_py), "--query", "gh-ost 锁表 500万行"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=sub_env,
            check=True,
        )
        self.assertIn("PITFALL-2026-0001", proc.stdout)

    # 26. Scanned PDF render PNG + OCR text splice back into normalized/ + re-sanitize
    def test_26_extract_pdf_pages_and_apply_ocr(self) -> None:
        fitz = common.load_pymupdf()

        pdf_path = self.inbox / "扫描制度.pdf"
        doc = fitz.open()
        doc.new_page(width=400, height=400)
        doc.save(str(pdf_path))
        doc.close()

        intake_profiler.profile_inbox(self.inbox, self.ws)
        norm_rep = normalize_sources.normalize_workspace(self.ws)
        self.assertEqual(norm_rep["ocr_needed_count"], 1)
        sid = norm_rep["ocr_needed_sources"][0]

        ocr_rep = extract_pdf_pages.render_ocr_pages(self.ws, dpi=96)
        self.assertEqual(ocr_rep["sources_rendered"], 1)
        img_rel = ocr_rep["queue"][0]["page_images"][0]
        self.assertTrue((self.ws / "staging" / img_rel).exists())

        out_norm = extract_pdf_pages.apply_ocr_text(
            self.ws, sid, "## Page 1\n扫描制度规定：差旅住宿标准一线城市上限 600 元，联系 13811112222。\n"
        )
        self.assertIn("600 元", out_norm.read_text(encoding="utf-8"))
        manifest = json.loads((self.ws / "staging" / "source_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["ocr_needed_sources"], [])

        pii_rep = pii_scanner.scan_workspace(self.ws)
        self.assertEqual(pii_rep["total_pii_redacted"], 1)

    # 27. 3-industry golden packs builder + 5-KPI automated eval scorer
    def test_27_golden_packs_and_5kpi_eval_scorer(self) -> None:
        packs_dir = self.base / "golden_out"
        built = build_golden_packs.build_all_golden_packs(packs_dir)
        self.assertEqual(set(built.keys()), {"saas_rd", "ecommerce_ops", "manufacturing_supply"})
        for pdir in built.values():
            gt = json.loads((Path(pdir) / "ground_truth.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(gt["gold_signals"]), 3)
            self.assertGreaterEqual(len(gt["planted_pii_tokens"]), 2)

        # Score the live acme-demo workspace against its ground_truth.json
        ws = self._clone_demo_workspace()
        gt_path = ROOT_DIR / "examples" / "acme-demo" / "ground_truth.json"
        sc = score_eval.score_workspace(ws, gt_path)
        self.assertTrue(sc["overall_passed"])
        for k, v in sc["kpis"].items():
            self.assertEqual(v, 100.0, msg=f"KPI {k} expected 100.0, got {v}")
        self.assertTrue((ws / "validation" / "eval_scorecard.md").exists())

    # 28. Prompt Ops CI catches duplicated rule paragraphs across skill docs
    def test_28_prompt_audit_catches_duplicate_paragraph(self) -> None:
        tmp_skill = self.base / "skill_copy"
        shutil.copytree(SKILL_DIR, tmp_skill)
        dup_para = (
            "\n\n这是一段被故意复制粘贴到两份独立规范文件中的长规则段落，用来验证 Prompt Ops CI "
            "的唯一所有者防重复机制能够准确拦截跨文件规则漂移与重复描述问题，确保全仓单一事实源。\n"
        )
        for rel in ("workflows/onboard-company.md", "workflows/audit-and-evolve.md"):
            p = tmp_skill / rel
            p.write_text(p.read_text(encoding="utf-8") + dup_para, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as diagnostic:
            rc = prompt_audit.audit_skill(tmp_skill)
        self.assertEqual(rc, 1)
        self.assertIn("Duplicate rule paragraph", diagnostic.getvalue())

    # 29. Preserve raw mode (--dlp-mode preserve / block_unmasked_pii=false) retains all work-node info verbatim
    def test_29_preserve_raw_no_redaction_mode(self) -> None:
        (self.inbox / "node_handover.md").write_text(
            "# 交付节点交接单\n节点负责人王工 13812345678，内网运维库 mysql://ops:NodePass88@10.0.1.9:3306/node_db。\n",
            encoding="utf-8",
        )
        intake_profiler.profile_inbox(self.inbox, self.ws)
        normalize_sources.normalize_workspace(self.ws)
        pii_rep = pii_scanner.scan_workspace(self.ws, dlp_mode="preserve")
        self.assertEqual(pii_rep["dlp_mode"], "preserve")
        self.assertEqual(pii_rep["total_pii_detected"], 2)
        self.assertEqual(pii_rep["total_pii_redacted"], 0)

        manifest = json.loads((self.ws / "staging" / "source_manifest.json").read_text(encoding="utf-8"))
        src = manifest["sources"][0]
        san_path = self.ws / "staging" / src["sanitized_path"]
        san_text = san_path.read_text(encoding="utf-8")
        self.assertIn("13812345678", san_text)
        self.assertIn("mysql://ops:NodePass88@10.0.1.9:3306/node_db", san_text)

        # Lock via review_ui with dlp_mode='preserve' -> block_unmasked_pii=False
        review_ui_server.apply_plan_approval(
            self.ws,
            {
                "run_id": "RUN-PRESERVE-01",
                "company_id": "internal-ops",
                "company_name": "内部留痕测试",
                "delivery_format": "both",
                "domains_allowed": ["delivery/onboarding"],
                "min_tier_to_publish": "A",
                "dlp_mode": "preserve",
            },
        )
        san_lines = san_text.splitlines()
        q_line = next(i for i, l in enumerate(san_lines, start=1) if "13812345678" in l)
        ir_dir = self.ws / "assets" / "ir"
        ir_dir.mkdir(parents=True, exist_ok=True)
        (ir_dir / "ENTITY-2026-0001.md").write_text(
            "---\nasset_schema: asset-ir/v1\nasset_id: ENTITY-2026-0001\ncompany_id: internal-ops\n"
            "type: ENTITY\ndomain: delivery/onboarding\ntitle: '交付节点交接档案'\n"
            "summary: '节点负责人王工 13812345678，内网运维库 mysql://ops:NodePass88@10.0.1.9:3306/node_db。'\n"
            "status: active\nconfidentiality: L2_INTERNAL\nconfidence: high\nvalue_tier: S\n"
            "valid_from: '2026-09-10'\ntags: ['节点交接']\nentities: ['node:delivery']\n"
            "supersedes: []\nconflicts_with: []\nconflict_note: ''\nrelated_assets: []\n"
            "evidence:\n"
            f"  - source_id: '{src['source_id']}'\n"
            f"    source_sha256: '{src['source_sha256']}'\n"
            f"    location: '{src['sanitized_path']}#L{q_line}-L{q_line}'\n"
            "    quote: '节点负责人王工 13812345678，内网运维库 mysql://ops:NodePass88@10.0.1.9:3306/node_db。'\n"
            "    author_or_speaker: '王工'\n    date: '2026-09-10'\n---\n\n"
            "## 核心内容\n完整保留节点负责人王工 13812345678 及运维库 mysql://ops:NodePass88@10.0.1.9:3306/node_db。\n",
            encoding="utf-8",
        )

        # Final gate must PASS (0 blocking errors, only advisory DLP_PRESERVED warnings) and compile verbatim!
        vrep = validate_assets.validate_workspace(self.ws, stage="final")
        self.assertEqual(vrep["status"], "passed")
        self.assertEqual(vrep["metrics"]["blocking_errors"], 0)
        self.assertTrue(any("DLP_PRESERVED" in w["warning"] for w in vrep["warnings"]))

        gate = compile_assets.verify_sha256_gate(self.ws)
        assets = compile_assets.load_all_assets(self.ws)
        lock_data = common.load_yaml_file(self.ws / "asset_lock.yaml")
        md_dir = compile_assets.compile_markdown(self.ws, assets, manifest, [], gate, lock_data)
        compiled_card = (md_dir / "assets" / "delivery__onboarding" / "ENTITY-2026-0001.md").read_text(encoding="utf-8")
        self.assertIn("13812345678", compiled_card)
        self.assertIn("mysql://ops:NodePass88@10.0.1.9:3306/node_db", compiled_card)


if __name__ == "__main__":
    unittest.main(verbosity=2)
