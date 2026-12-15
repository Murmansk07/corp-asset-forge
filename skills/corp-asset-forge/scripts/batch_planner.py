#!/usr/bin/env python3
"""Scale Engine: Topic-aware Token-budgeted batch planner + SQLite idempotent resume tracker."""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from common import ensure_utf8_stdio

DEFAULT_MAX_BATCH_TOKENS = 15000
DEFAULT_MAX_BATCH_FILES = 8
REANCHOR_EVERY_N_BATCHES = 3


def estimate_tokens(char_count: int) -> int:
    # Conservative mixed CJK/ASCII estimate (~1.0 token per char upper-safe bound)
    return max(int(char_count * 0.85), 50)


def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS batches (
            batch_id TEXT PRIMARY KEY,
            batch_order INTEGER NOT NULL,
            topic_label TEXT NOT NULL,
            is_early_gate INTEGER NOT NULL DEFAULT 0,
            est_tokens INTEGER NOT NULL,
            file_count INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            updated_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS batch_sources (
            source_id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL,
            relative_path TEXT NOT NULL,
            sanitized_path TEXT NOT NULL,
            est_tokens INTEGER NOT NULL,
            version_role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            updated_at_utc TEXT NOT NULL,
            FOREIGN KEY (batch_id) REFERENCES batches(batch_id)
        )
        """
    )
    conn.commit()
    return conn


def _folder_topic(rel_path: str) -> str:
    clean = rel_path.split("!/")[0]
    parts = Path(clean).parts
    return parts[0] if len(parts) > 1 else "root"


def build_plan(
    workspace_dir: Path,
    max_tokens: int = DEFAULT_MAX_BATCH_TOKENS,
    max_files: int = DEFAULT_MAX_BATCH_FILES,
) -> Dict[str, Any]:
    staging_dir = workspace_dir / "staging"
    manifest_path = staging_dir / "source_manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"[ERROR] Missing {manifest_path}. Run Step 1 scripts first.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    db_path = staging_dir / "pipeline_state.sqlite"
    conn = init_db(db_path)

    # Preserve already-processed source statuses on re-plan / incremental update
    existing_src_status = {
        row["source_id"]: (row["batch_id"], row["status"])
        for row in conn.execute("SELECT source_id, batch_id, status FROM batch_sources").fetchall()
    }
    existing_batch_order = conn.execute("SELECT COALESCE(MAX(batch_order), 0) FROM batches").fetchone()[0]

    pending_sources = [
        s
        for s in manifest.get("sources", [])
        if s.get("status") == "active"
        and (s.get("sanitized_path") or s.get("normalized_path"))
        and s["source_id"] not in existing_src_status
    ]

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    created_batches: List[Dict[str, Any]] = []

    if pending_sources:
        # 1. If this is the first batch ever, select a diverse representative Batch-01 for Early Gate
        remaining = list(pending_sources)
        batch_buckets: List[Tuple[str, bool, List[Dict[str, Any]]]] = []

        if existing_batch_order == 0:
            # Pick 1 representative from distinct extensions (preferring non-superseded docs) up to min(5, max_files)
            by_ext: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for s in remaining:
                by_ext[s["extension"]].append(s)
            early_pick: List[Dict[str, Any]] = []
            early_tokens = 0
            early_cap = min(5, max_files)
            for ext in sorted(by_ext.keys()):
                if len(early_pick) >= early_cap:
                    break
                # Prefer standalone/latest over superseded_draft
                cands = sorted(
                    by_ext[ext],
                    key=lambda x: (x.get("version_role") == "superseded_draft", -x.get("char_count", 0)),
                )
                chosen = cands[0]
                t = estimate_tokens(chosen.get("char_count", 0))
                if early_pick and early_tokens + t > max_tokens:
                    continue
                early_pick.append(chosen)
                early_tokens += t
            picked_ids = {s["source_id"] for s in early_pick}
            remaining = [s for s in remaining if s["source_id"] not in picked_ids]
            if early_pick:
                batch_buckets.append(("early-gate-representative", True, early_pick))

        # 2. Cluster remaining sources by top-level folder topic, packing within Token & file limits
        by_topic: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for s in remaining:
            by_topic[_folder_topic(s["relative_path"])].append(s)

        for topic in sorted(by_topic.keys()):
            items = sorted(by_topic[topic], key=lambda s: s["source_id"])
            cur_group: List[Dict[str, Any]] = []
            cur_toks = 0
            for s in items:
                t = estimate_tokens(s.get("char_count", 0))
                if cur_group and (len(cur_group) >= max_files or cur_toks + t > max_tokens):
                    batch_buckets.append((topic, False, cur_group))
                    cur_group = []
                    cur_toks = 0
                cur_group.append(s)
                cur_toks += t
            if cur_group:
                batch_buckets.append((topic, False, cur_group))

        # 3. Persist into SQLite
        order = existing_batch_order
        for topic_label, is_early, members in batch_buckets:
            order += 1
            bid = f"BATCH-{order:02d}"
            tot_tok = sum(estimate_tokens(m.get("char_count", 0)) for m in members)
            conn.execute(
                """
                INSERT INTO batches (batch_id, batch_order, topic_label, is_early_gate, est_tokens, file_count, status, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (bid, order, topic_label, 1 if is_early else 0, tot_tok, len(members), now_utc),
            )
            for m in members:
                conn.execute(
                    """
                    INSERT INTO batch_sources (source_id, batch_id, relative_path, sanitized_path, est_tokens, version_role, status, updated_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    (
                        m["source_id"],
                        bid,
                        m["relative_path"],
                        m.get("sanitized_path") or m.get("normalized_path") or "",
                        estimate_tokens(m.get("char_count", 0)),
                        m.get("version_role", "standalone"),
                        now_utc,
                    ),
                )
            created_batches.append({"batch_id": bid, "topic": topic_label, "files": len(members), "est_tokens": tot_tok})
        conn.commit()

    # Read full plan state from SQLite
    all_batches = [dict(r) for r in conn.execute("SELECT * FROM batches ORDER BY batch_order ASC").fetchall()]
    for b in all_batches:
        b["sources"] = [
            dict(r)
            for r in conn.execute(
                "SELECT source_id, relative_path, sanitized_path, est_tokens, version_role, status "
                "FROM batch_sources WHERE batch_id = ? ORDER BY source_id ASC",
                (b["batch_id"],),
            ).fetchall()
        ]
    conn.close()

    plan_doc = {
        "schema": "batch-plan/v1",
        "generated_at_utc": now_utc,
        "max_batch_tokens": max_tokens,
        "max_batch_files": max_files,
        "total_batches": len(all_batches),
        "new_batches_created": len(created_batches),
        "batches": all_batches,
    }
    (staging_dir / "batch_plan.json").write_text(json.dumps(plan_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = [
        "# 分批提炼执行计划（Batch Plan）",
        "",
        f"- **总批次数**：{len(all_batches)}（单批上限 ≤ {max_files} 文件 / ≤ {max_tokens} 估算 Token）",
        "",
        "| 批次ID | 主题分组 | 早检批 | 文件数 | 估算Token | 状态 | 包含源文件 |",
        "|---|---|---|---|---|---|---|",
    ]
    for b in all_batches:
        sids = ", ".join(s["source_id"] for s in b["sources"])
        md_lines.append(
            f"| `{b['batch_id']}` | `{b['topic_label']}` | {'是' if b['is_early_gate'] else '否'} "
            f"| {b['file_count']} | {b['est_tokens']} | `{b['status']}` | {sids} |"
        )
    (staging_dir / "batch_plan.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return plan_doc


def get_next_batch(workspace_dir: Path) -> Dict[str, Any]:
    db_path = workspace_dir / "staging" / "pipeline_state.sqlite"
    if not db_path.exists():
        raise SystemExit(f"[ERROR] Missing {db_path}. Run batch_planner.py --plan first.")
    conn = init_db(db_path)
    total = conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0]
    done = conn.execute("SELECT COUNT(*) FROM batches WHERE status IN ('extracted', 'verified')").fetchone()[0]
    row = conn.execute(
        "SELECT * FROM batches WHERE status IN ('pending', 'in_progress') ORDER BY batch_order ASC LIMIT 1"
    ).fetchone()
    if row is None:
        conn.close()
        return {"all_done": True, "completed_batches": done, "total_batches": total, "next_batch": None}

    b = dict(row)
    b["sources"] = [
        dict(r)
        for r in conn.execute(
            "SELECT source_id, relative_path, sanitized_path, est_tokens, version_role, status "
            "FROM batch_sources WHERE batch_id = ? ORDER BY source_id ASC",
            (b["batch_id"],),
        ).fetchall()
    ]
    conn.close()
    should_reanchor = done > 0 and (done % REANCHOR_EVERY_N_BATCHES == 0)
    return {
        "all_done": False,
        "completed_batches": done,
        "total_batches": total,
        "progress_pct": round(done / total * 100.0, 1) if total else 100.0,
        "reanchor_lock_recommended": should_reanchor,
        "split_window_recommended": done > 0 and (done % 6 == 0),
        "next_batch": b,
    }


def mark_batch(workspace_dir: Path, batch_id: str, status: str) -> None:
    db_path = workspace_dir / "staging" / "pipeline_state.sqlite"
    if not db_path.exists():
        raise SystemExit(f"[ERROR] Missing {db_path}. Run batch_planner.py --plan first.")
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = init_db(db_path)
    cur = conn.execute(
        "UPDATE batches SET status = ?, updated_at_utc = ? WHERE batch_id = ?",
        (status, now_utc, batch_id),
    )
    if cur.rowcount == 0:
        conn.close()
        raise SystemExit(f"[ERROR] Batch '{batch_id}' not found in pipeline_state.sqlite")
    conn.execute(
        "UPDATE batch_sources SET status = ?, updated_at_utc = ? WHERE batch_id = ?",
        (status, now_utc, batch_id),
    )
    conn.commit()
    conn.close()


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Token-budgeted batch planner and SQLite resume tracker.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--plan", action="store_true", help="Build/update batch plan in pipeline_state.sqlite")
    parser.add_argument("--next-batch", action="store_true", help="Print next pending batch (for serial or Split resume)")
    parser.add_argument("--mark-batch", default=None, help="Batch ID to update (e.g. BATCH-01)")
    parser.add_argument(
        "--status",
        choices=("pending", "in_progress", "extracted", "verified", "failed"),
        default="extracted",
        help="Target status for --mark-batch",
    )
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_BATCH_TOKENS)
    parser.add_argument("--max-files", type=int, default=DEFAULT_MAX_BATCH_FILES)
    args = parser.parse_args()

    ws = Path(args.workspace)
    if args.plan:
        doc = build_plan(ws, max_tokens=args.max_tokens, max_files=args.max_files)
        print(
            f"[OK] Batch plan ready -> {ws / 'staging' / 'batch_plan.md'} "
            f"| TotalBatches={doc['total_batches']} (New={doc['new_batches_created']})"
        )
        return

    if args.mark_batch:
        mark_batch(ws, args.mark_batch, args.status)
        print(f"[OK] Marked {args.mark_batch} -> {args.status}")
        return

    if args.next_batch:
        info = get_next_batch(ws)
        if info["all_done"]:
            print(f"[DONE] All {info['total_batches']} batches completed! Ready for Step 6 BM25 reconcile & Step 7 final gate.")
        else:
            b = info["next_batch"]
            print(
                f"[NEXT] {b['batch_id']} ({b['topic_label']}) | Progress={info['completed_batches']}/{info['total_batches']} ({info['progress_pct']}%) "
                f"| EarlyGate={bool(b['is_early_gate'])} | EstTokens={b['est_tokens']}"
            )
            if info["reanchor_lock_recommended"]:
                print("  [REMINDER] Re-read asset_lock.yaml silently before starting this batch (anti-drift).")
            if info["split_window_recommended"]:
                print("  [REMINDER] Consider Split Resume in a fresh chat window if context is heavy.")
            for s in b["sources"]:
                print(f"  - {s['source_id']}: staging/{s['sanitized_path']} ({s['version_role']}, ~{s['est_tokens']} tok)")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
