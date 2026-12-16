"""Regression tests for the publishing and review paths, using disposable demo copies."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/acme-demo"
SCRIPTS = ROOT / "skills/corp-asset-forge/scripts"
sys.path[:0] = [str(SCRIPTS), str(ROOT / "evals")]

import asset_bm25_index
import common
import compile_assets
import intake_profiler
import normalize_sources
import pii_scanner
import score_eval
import sync_from_xlsx
import validate_assets
from review_ui import server


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = shutil.copytree(DEMO / "workspace", Path(tmp.name) / "ws")
        self.ir = self.ws / "assets/ir"
        self.fact = self.ir / "FACT-2026-0004.md"
        self.staging = self.ws / "staging"
        self.lock = self.ws / "asset_lock.yaml"
        self.xlsx = next((self.ws / "output").glob("*.xlsx"))

    def validate(self):
        return validate_assets.validate_workspace(self.ws, "final")

    def score(self):
        return score_eval.score_workspace(self.ws, DEMO / "ground_truth.json")

    def publish(self, level="L2_INTERNAL", *, rag=False):
        gate = self.validate()
        self.assertEqual(gate["status"], "passed", gate["blocking_issues"])
        fn = compile_assets.compile_rag_jsonl if rag else compile_assets.compile_business_skill
        return fn(self.ws, compile_assets.load_all_assets(self.ws),
                  json.loads((self.staging / "source_manifest.json").read_text("utf-8")),
                  gate, common.load_yaml_file(self.lock), max_confidentiality=level)

    def search(self, root, query):
        return subprocess.check_output(
            [sys.executable, str(root / "scripts/search_knowledge.py"), "--query", query],
            encoding="utf-8")

    def test_fact_claims_and_exceptions(self):
        raw = self.fact.read_text("utf-8")
        for old, new in [("10 个工作日", "5 个工作日"), ("工作日", "自然日"),
                         ("（不含定制单点登录二开）", ""), ("不含", "包含"),
                         ("**10 个工作日**", "**15 个工作日**")]:
            with self.subTest(new=new):
                self.fact.write_text(raw.replace(old, new, 1), encoding="utf-8")
                self.assertEqual(self.validate()["status"], "failed")

    def test_excel_review_keeps_original(self):
        original = self.fact.read_bytes()
        wb = openpyxl.load_workbook(self.xlsx)
        tab = wb["数据资产台账"]
        col = [c.value for c in tab[1]].index("一句话核心结论")
        cell = next(r[col] for r in tab.rows if r[0].value == self.fact.stem)
        cell.value = cell.value.replace("10 个工作日", "5 个工作日")
        wb.save(self.xlsx)
        wb.close()
        for preview in (True, False):
            result = sync_from_xlsx.sync_from_xlsx(self.ws, xlsx_path=self.xlsx, dry_run=preview)
            self.assertEqual(result["status"], "error")
            self.assertIn(self.fact.stem, str(result["errors"]))
            self.assertEqual(self.fact.read_bytes(), original)

    def test_source_file_matches_manifest(self):
        self.validate()
        path = next((self.staging / "sanitized").glob("SRC-008*.md"))
        path.write_text(path.read_text("utf-8") + "changed", encoding="utf-8")
        with self.assertRaises(SystemExit):
            compile_assets.verify_sha256_gate(self.ws)
        self.assertEqual(self.validate()["status"], "failed")

    def test_new_batch_invalidates_previous_gate(self):
        self.validate()
        self.ingest("new.md", "本次新增资料")
        with self.assertRaises(SystemExit):
            compile_assets.verify_sha256_gate(self.ws)

    def test_republish_removes_old_files(self):
        root, n, _ = self.publish()
        self.assertEqual(n, 8)
        self.assertTrue(list((root / "references").glob("*.md")))
        new, n, _ = self.publish("L1_PUBLIC")
        self.assertEqual(root, new)
        self.assertEqual(n, 0)
        self.assertFalse(list((root / "references").glob("*.md")))
        self.assertNotIn("待裁决", self.search(root, "SLA"))
        self.assertNotIn("FACT-2026-", "".join(p.read_text("utf-8") for p in root.rglob("*") if p.is_file()))

    def test_failed_build_keeps_previous_package(self):
        root, _, _ = self.publish()
        def snapshot():
            return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        before = snapshot()
        real_write = Path.write_text
        def write(path, *args, **kwargs):
            if path.name == "SKILL.md":
                raise OSError("simulated interrupted build")
            return real_write(path, *args, **kwargs)
        with patch.object(Path, "write_text", write), self.assertRaises(OSError):
            self.publish("L1_PUBLIC")
        self.assertEqual(before, snapshot())

    def test_lock_tier_and_ceiling_apply_to_both_targets(self):
        self.lock.write_text(self.lock.read_text("utf-8").replace('publish: "A"', 'publish: "S"'), encoding="utf-8")
        for rag in (False, True):
            dest, n, _ = self.publish("L3_CONFIDENTIAL", rag=rag)
            self.assertEqual(n, 5)
            data = dest if rag else dest / "references/knowledge_index.json"
            self.assertNotIn(self.fact.stem, data.read_text("utf-8"))
            self.assertNotIn("7.2 折", data.read_text("utf-8"))

    def ingest(self, filename, text):
        inbox = self.ws.parent / "new"
        inbox.mkdir()
        (inbox / filename).write_text(text, encoding="utf-8")
        intake_profiler.profile_inbox(inbox, self.ws, incremental=True)
        return normalize_sources.normalize_workspace(self.ws, incremental=True)

    def test_failed_parse_requires_explicit_discard(self):
        self.assertEqual(self.ingest("bad.docx", "")["failed_count"], 1)
        self.assertEqual(self.validate()["status"], "failed")
        with (self.staging / "discard_ledger.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"source_id": "SRC-010", "category": "manual_exclusion",
                                "reason": "Owner confirmed empty file"}) + "\n")
        self.assertEqual(self.validate()["status"], "passed")

    def test_ocr_pending_blocks_final(self):
        manifest = self.staging / "source_manifest.json"
        data = json.loads(manifest.read_text("utf-8"))
        data["sources"][0]["needs_ocr"] = True
        manifest.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.validate()["status"], "failed")

    def test_score_cannot_pass_failed_gate(self):
        self.ingest("new.md", "未完成提炼的记录")
        sc = self.score()
        self.assertEqual(sc["details"]["validator_status"], "failed")
        self.assertFalse(sc["overall_passed"])

    def test_score_checks_excel_and_skill_files(self):
        token = json.loads((DEMO / "ground_truth.json").read_text("utf-8"))["planted_pii_tokens"][0]
        extra = next((self.ws / "output/business_skills").glob("*")) / "notes.md"
        extra.write_text(token, encoding="utf-8")
        self.assertFalse(self.score()["overall_passed"])
        extra.unlink()
        wb = openpyxl.load_workbook(self.xlsx)
        wb.active["A1"] = token
        wb.save(self.xlsx)
        wb.close()
        self.assertFalse(self.score()["overall_passed"])

    def test_same_batch_sla_conflict(self):
        delta = self.staging / "delta_ir"
        delta.mkdir()
        ids = {"FACT-2026-0001", "FACT-2026-0002"}
        for aid in ids:
            (self.ir / (aid + ".md")).rename(delta / (aid + ".md"))
        report = asset_bm25_index.run_audit(self.ws, "delta-vs-vault", 5, 0.85)
        pairs = [{c["asset_a"], c["asset_b"]} for c in report["candidates"]]
        self.assertEqual(pairs.count(ids), 1)

    def test_search_and_score_before_after_resolution(self):
        query = "企业版 SLA 可以承诺 99.9% 吗"
        root, _, _ = self.publish()
        for q in (query, "SLA"):
            hits = self.search(root, q)
            self.assertIn("待裁决", hits)
            self.assertNotIn("99.9%", hits)
            self.assertNotIn("交付周期", hits)
        self.assertIn("[EMPTY]", self.search(root, "火星移民签证流程"))
        self.assertIn(self.fact.stem, self.search(root, "私有化交付需要多少个工作日").splitlines()[0])
        server.apply_conflict_resolutions(self.ws, {"decisions": [
            {"left_id": "FACT-2026-0001", "right_id": "FACT-2026-0002", "choice": "right_wins"}
        ]})
        root, _, _ = self.publish()
        self.assertIn("FACT-2026-0002", self.search(root, query).splitlines()[0])
        self.assertTrue(self.score()["overall_passed"])

    def test_full_pptx(self):
        path = next((DEMO / "raw_inbox").rglob("*.pptx"))
        text, backend = normalize_sources.parse_pptx(path)
        self.assertIn("Kafka", text)
        self.assertIn("演讲备注", text)
        self.assertIn(backend, {"python-pptx", "stdlib_ooxml_pptx"})
        try:
            from pptx import Presentation
        except ImportError:
            return
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        slide.shapes.title.text = "业务评审"
        slide.notes_slide.notes_text_frame.text = "完整演讲备注"
        path = self.ws / "real.pptx"
        deck.save(str(path))
        text, backend = normalize_sources.parse_pptx(path)
        self.assertEqual(backend, "python-pptx")
        self.assertIn("完整演讲备注", text)

    def test_fresh_inbox_to_all_outputs(self):
        # Replay the curated cards against freshly parsed sources, with no cached staging or output.
        fresh = self.ws.parent / "fresh"
        intake_profiler.profile_inbox(DEMO / "raw_inbox", fresh)
        shutil.copyfile(self.lock, fresh / self.lock.name)
        result = normalize_sources.normalize_workspace(fresh)
        self.assertEqual(result["processed_count"], 9, result["failed_sources"])
        pii = pii_scanner.scan_workspace(fresh, dlp_mode="redact")
        self.assertEqual(pii["total_pii_redacted"], 4)
        shutil.copytree(self.ir, fresh / "assets/ir")
        shutil.copyfile(self.staging / "discard_ledger.jsonl", fresh / "staging/discard_ledger.jsonl")
        gate = validate_assets.validate_workspace(fresh, "final")
        self.assertEqual(gate["status"], "passed", gate["blocking_issues"])
        self.assertEqual(gate["metrics"]["grounded_evidence_items"], 13)
        subprocess.run([sys.executable, str(SCRIPTS / "compile_assets.py"), "--workspace",
                        str(fresh), "--format", "all"], stdout=subprocess.PIPE, check=True)
        output = fresh / "output"
        self.assertTrue((output / "markdown_vault/README.md").is_file())
        self.assertEqual(len(list(output.glob("business_skills/*/SKILL.md"))), 1)
        self.assertEqual(len(common.load_jsonl(next(output.glob("*_rag_chunks.jsonl")))), 8)
        sync = sync_from_xlsx.sync_from_xlsx(fresh, dry_run=True)
        self.assertEqual((sync["status"], sync["changes"]), ("ok", []))
        score = score_eval.score_workspace(fresh, DEMO / "ground_truth.json")
        self.assertTrue(score["overall_passed"], score["details"])
