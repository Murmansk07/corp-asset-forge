"""v1.2 revision and lifecycle regressions on independent temporary vaults."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/corp-asset-forge/scripts"
sys.path.insert(0, str(SCRIPTS))

import audit_vault
import common
import compile_assets
import lifecycle
import validate_assets
import vault_update as update

OLD = "FACT-2026-0004"
NEW = "FACT-2026-0005"


class VaultTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ws = shutil.copytree(ROOT / "examples/acme-demo/workspace", Path(temp.name) / "ws")
        self.draft = self.ws / ".vault/pending"
        self.input = Path(temp.name) / "inbox"
        self.input.mkdir()
        self.fact = self.ws / "assets/ir" / (OLD + ".md")

    def execute(self, cmd, **kwargs):
        return update.run(self.ws, cmd, **kwargs)

    def plan(self, *actions):
        update.write(self.draft / "plan.json", {"actions": [
            {"reason": "交付负责人确认", **a} for a in actions
        ]})

    def publish(self, fmt="all"):
        report = self.execute("preview", fmt=fmt)
        self.assertEqual(report, self.execute("commit", fmt=fmt))
        compile_assets.verify_sha256_gate(self.ws)
        return report

    def rag(self):
        return {r["doc_id"]: r for r in common.load_jsonl(next((self.ws / "output").glob("*.jsonl")))}

    def candidate(self, days=12, key=NEW):
        quote = f"标准交付周期为 {days} 个工作日，以环境验收合格为起点。"
        (self.input / "工期.md").write_text(quote, encoding="utf-8")
        batch = self.execute("begin", inbox=self.input)
        self.assertEqual(batch["intake"]["new_batch_sources"], 1)
        staging = self.draft / "staging"
        source = update.read(staging / "source_manifest.json")["sources"][-1]
        self.assertEqual(source["dlp_mode"], "redact")
        rel = source["sanitized_path"]
        lines = (staging / rel).read_text("utf-8").splitlines()
        line = lines.index(quote) + 1
        meta, _ = common.parse_frontmatter(self.fact.read_text("utf-8"))
        meta.update(asset_id=key, summary=quote, status="draft", related_assets=[],
                    evidence=[dict(source_id=source["source_id"], source_sha256=source["source_sha256"],
                                   location=f"{rel}#L{line}-L{line}", quote=quote)])
        (staging / "delta_ir" / (key + ".md")).write_text(
            common.dump_yaml_frontmatter(meta) + "\n## 核心内容\n" + quote, encoding="utf-8")

    def test_replacement_replay_revision_and_rollback(self):
        self.candidate()
        self.plan({"op": "SUPERSEDE", "id": NEW, "target": OLD})
        before = update.current_stamp(self.ws)
        preview = self.execute("preview", fmt="all")
        self.assertEqual(before, update.current_stamp(self.ws))
        self.assertIn("PLAYBOOK-2026-0001", preview["impacted"])
        self.assertEqual(preview["dependency_holds"]["PLAYBOOK-2026-0001"], [OLD])
        self.assertEqual(preview["added_sources"], ["SRC-010"])
        self.execute("commit", fmt="all")
        self.assertNotIn(OLD, self.rag())
        self.assertIn(NEW, self.rag())
        self.assertNotIn("PLAYBOOK-2026-0001", self.rag())
        self.assertNotIn("10 个工作日", next((self.ws / "output").glob("*.jsonl")).read_text("utf-8"))
        self.assertEqual(update.read(self.ws / "validation/change_report.json"), preview)
        self.assertTrue((self.ws / "validation/change_report.md").is_file())

        intake = self.execute("begin", inbox=self.input)
        self.assertEqual(intake["intake"]["already_ingested_skipped"], 1)
        self.assertTrue(self.publish()["unchanged"])
        self.assertEqual(len(self.execute("history")), 2)
        self.candidate(15, "FACT-2026-0006")
        self.plan({"op": "SUPERSEDE", "id": "FACT-2026-0006", "target": NEW})
        self.assertEqual(self.publish()["revised_sources"], {"SRC-011": "SRC-010"})
        self.execute("begin", revision="000001")
        self.assertEqual(self.publish()["restore_from"], "000001")
        self.assertIn(OLD, self.rag())
        self.assertIn("PLAYBOOK-2026-0001", self.rag())
        self.assertNotIn(NEW, self.rag())
        self.assertEqual(len(self.execute("history")), 4)

    def test_merge_keeps_evidence_and_id(self):
        self.candidate(10)
        self.plan({"op": "MERGE", "id": NEW, "target": OLD})
        self.publish("rag-jsonl")
        self.assertEqual(self.rag()[OLD]["metadata"]["evidence_sources"], ["SRC-008", "SRC-010"])
        self.assertNotIn(NEW, self.rag())

    def test_create_report_and_version_detail(self):
        self.candidate()
        self.plan({"op": "CREATE", "id": NEW})
        report = self.publish("rag-jsonl")
        self.assertEqual(report["counts"]["added"], 1)
        self.assertIn(NEW, self.rag())
        self.assertEqual(report, self.execute("history", revision="000002"))
        self.assertEqual(len(list((self.ws / ".vault/objects").glob(common.sha256_file(self.fact)))), 1)

    def test_contradictory_merge_blocked(self):
        self.candidate()
        self.plan({"op": "MERGE", "id": NEW, "target": OLD})
        with self.assertRaisesRegex(ValueError, "SUPERSEDE"):
            self.execute("preview")

    def test_cli_review_and_history(self):
        def cli(*args):
            return subprocess.check_output([sys.executable, str(SCRIPTS / "vault_update.py"),
                                            "--workspace", str(self.ws), *args], encoding="utf-8")
        self.assertEqual(json.loads(cli("begin"))["base"], "000001")
        self.plan({"op": "DEPRECATE", "id": OLD})
        self.assertIn("000002", cli("preview", "--format", "rag-jsonl"))
        cli("commit", "--format", "rag-jsonl")
        self.assertEqual(json.loads(cli("history"))[-1]["version"], "000002")
        self.assertNotIn(OLD, self.rag())

    def test_locked_dlp_cannot_be_weakened(self):
        (self.input / "new.md").write_text("test", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "redaction"):
            self.execute("begin", inbox=self.input, dlp_mode="off")
        self.assertFalse(self.draft.exists())

    def test_restore_follows_current_policy(self):
        self.execute("begin")
        self.plan({"op": "DEPRECATE", "id": OLD})
        self.publish("rag-jsonl")
        lock = self.ws / "asset_lock.yaml"
        lock.write_text(lock.read_text("utf-8").replace('publish: "A"', 'publish: "S"'), encoding="utf-8")
        self.execute("begin", revision="000001")
        self.publish("rag-jsonl")
        self.assertNotIn(OLD, self.rag())
        self.assertEqual(common.parse_frontmatter(self.fact.read_text("utf-8"))[0]["status"], "active")
        self.assertEqual(common.load_yaml_file(lock)["value_gate"]["min_tier_to_publish"], "S")

    def test_conflict_held_both_sides(self):
        self.candidate()
        self.plan({"op": "CONFLICT", "id": NEW, "target": OLD})
        self.publish()
        self.assertTrue({OLD, NEW}.isdisjoint(self.rag()))
        meta, _ = common.parse_frontmatter(self.fact.read_text("utf-8"))
        self.assertEqual(meta["conflicts_with"], [NEW])

    def test_candidate_requires_decision_and_valid_evidence(self):
        self.candidate()
        before = update.current_stamp(self.ws)
        with self.assertRaisesRegex(ValueError, "without decisions"):
            self.execute("preview")
        self.plan({"op": "CREATE", "id": NEW})
        candidate = self.draft / "staging/delta_ir" / (NEW + ".md")
        candidate.write_text(candidate.read_text("utf-8").replace("12 个", "33 个", 1), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "CLAIM_REVIEW_REQUIRED"):
            self.execute("preview")
        self.assertEqual(update.current_stamp(self.ws), before)

    def test_withdrawal_preserves_history(self):
        self.execute("begin")
        self.plan({"op": "WITHDRAW", "id": "SRC-008"})
        report = self.publish()
        self.assertIn("SRC-008", report["withdrawn_sources"])
        self.assertNotIn(OLD, self.rag())
        self.assertTrue(self.fact.exists())
        self.assertTrue((self.ws / "staging/source_manifest.json").is_file())
        self.assertGreaterEqual(report["held_count"], 1)

    def test_changed_plan_and_concurrent_changes(self):
        self.execute("begin")
        with self.assertRaisesRegex(ValueError, "Open draft"):
            self.execute("begin")
        self.execute("preview")
        self.plan({"op": "DEPRECATE", "id": OLD})
        with self.assertRaisesRegex(ValueError, "preview"):
            self.execute("commit")
        self.execute("preview")
        with self.fact.open("a", encoding="utf-8") as f:
            f.write("现场修订")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.execute("commit")
        self.execute("cancel")
        self.assertIn("现场修订", self.fact.read_text("utf-8"))

    def test_io_failure_unwinds_and_retry(self):
        self.execute("begin")
        self.plan({"op": "DEPRECATE", "id": OLD})
        self.execute("preview", fmt="rag-jsonl")
        stamp = update.current_stamp(self.ws)
        real_rename = Path.rename
        # Match run()'s resolved workspace even when Windows TEMP uses an 8.3 alias.
        output = self.ws.resolve() / "output"

        def rename(src, dest):
            if dest == output and src.parent.name == "build":
                raise PermissionError("locked")
            return real_rename(src, dest)

        with patch.object(Path, "rename", rename), self.assertRaises(PermissionError):
            self.execute("commit", fmt="rag-jsonl")
        self.assertEqual(update.current_stamp(self.ws), stamp)
        self.assertEqual(len(self.execute("history")), 1)
        self.execute("commit", fmt="rag-jsonl")
        self.assertNotIn(OLD, self.rag())

    def test_invalid_or_damaged_revision(self):
        self.execute("begin")
        self.execute("cancel")
        with self.assertRaises(ValueError):
            self.execute("begin", revision="../000001")
        obj = self.ws / ".vault/objects" / common.sha256_file(self.fact)
        obj.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "Damaged snapshot"):
            self.execute("begin", revision="000001")
        self.assertFalse(self.draft.exists())

    def edit_fact(self, **fields):
        meta, body = common.parse_frontmatter(self.fact.read_text("utf-8"))
        meta.update(fields)
        self.fact.write_bytes((common.dump_yaml_frontmatter(meta) + body).encode())

    def test_review_cycle_and_policy(self):
        day = lifecycle.today()
        self.edit_fact(valid_from=str(day - timedelta(days=20)), review_cycle_days=10, owner="交付负责人")
        lock = self.ws / "asset_lock.yaml"
        lock.write_text(lock.read_text("utf-8").replace("value_gate:", "value_gate:\n  block_overdue: true"), encoding="utf-8")
        report = audit_vault.audit_vault(self.ws)
        self.assertIn(OLD, {a["asset_id"] for a in report["held_assets"]})
        self.execute("begin")
        self.plan({"op": "REVIEW", "id": OLD})
        self.publish("rag-jsonl")
        self.assertEqual(self.rag()[OLD]["metadata"]["valid_from"], str(day - timedelta(days=20)))
        self.assertEqual(self.rag()[OLD]["metadata"]["publish_until"], str(day + timedelta(days=10)))

    def test_expiry_and_installed_skill(self):
        day = lifecycle.today()
        self.edit_fact(valid_from=str(day - timedelta(days=1)), valid_until=str(day))
        gate = validate_assets.validate_workspace(self.ws, "final")
        self.assertEqual(gate["status"], "passed")
        self.assertEqual(audit_vault.audit_vault(self.ws)["summary"]["expiring_30_days_count"], 1)
        compile_assets.compile_workspace(self.ws, "business-skill")
        root = next((self.ws / "output/business_skills").iterdir())
        index = root / "references/knowledge_index.json"
        records = update.read(index)
        card = next(r for r in records if r["asset_id"] == OLD)
        self.assertEqual(card["publish_until"], str(day))
        card["publish_until"] = str(day - timedelta(days=1))
        update.write(index, records)
        hits = subprocess.check_output([sys.executable, str(root / "scripts/search_knowledge.py"),
                                        "--query", "私有化交付周期"], encoding="utf-8")
        self.assertNotIn(OLD, hits)
        self.edit_fact(valid_until=str(day - timedelta(days=1)))
        validate_assets.validate_workspace(self.ws, "final")
        compile_assets.compile_workspace(self.ws, "rag-jsonl")
        self.assertNotIn(OLD, self.rag())

    def test_invalid_dates_and_future(self):
        for fields in ({"valid_until": "2026-02-30"}, {"review_cycle_days": -1},
                       {"valid_until": "2025-01-01"}, {"valid_from": "2026-15-03"}):
            with self.subTest(fields=fields):
                shutil.copyfile(ROOT / "examples/acme-demo/workspace/assets/ir" / self.fact.name, self.fact)
                self.edit_fact(**fields)
                gate = validate_assets.validate_workspace(self.ws, "final")
                self.assertEqual(gate["status"], "failed")
        self.edit_fact(valid_from=str(lifecycle.today() + timedelta(days=1)))
        validate_assets.validate_workspace(self.ws, "final")
        compile_assets.compile_workspace(self.ws, "rag-jsonl")
        self.assertNotIn(OLD, self.rag())
