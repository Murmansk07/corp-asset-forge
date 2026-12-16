#!/usr/bin/env python3
"""Zero-dependency local Okapi BM25 retriever bundled inside this auto-compiled company Skill."""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List


def tokenize(text: str) -> List[str]:
    text = text.lower()
    toks = re.findall(r"[a-z0-9][a-z0-9_\-\.]{1,}", text)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        toks.extend(list(run))
        toks.extend(run[i : i + 2] for i in range(len(run) - 1))
    return toks


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="Search compiled company experience assets offline via BM25.")
    parser.add_argument("--query", required=True, help="Search keywords / problem description")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--type", default="", help="Optional filter: FACT|DECISION|SOP|PITFALL|PLAYBOOK|ENTITY")
    args = parser.parse_args()

    idx_path = Path(__file__).resolve().parent.parent / "references" / "knowledge_index.json"
    pending = json.loads(idx_path.with_name("pending_topics.json").read_text(encoding="utf-8"))
    query = args.query.casefold()
    words = set(tokenize(query))
    if any(t in words if t.isascii() else t in query for t in pending):
        print("[PENDING] 该口径待裁决，请联系业务负责人在审核台确认，暂不可据此承诺。")
        return
    docs: List[Dict[str, Any]] = json.loads(idx_path.read_text(encoding="utf-8"))
    today = datetime.now(timezone.utc).date().isoformat()
    docs = [d for d in docs if d["valid_from"] <= today and
            (not d["publish_until"] or today <= d["publish_until"])]
    if args.type:
        docs = [d for d in docs if d.get("type", "").upper() == args.type.upper()]
    if not docs:
        print("[EMPTY] No matching company assets found.")
        return

    q_toks = words
    doc_toks = [tokenize(f"{d['title']} {d['title']} {d['summary']} {' '.join(d.get('tags', []))} {d['text']}") for d in docs]
    n = len(docs)
    avgdl = sum(len(t) for t in doc_toks) / max(n, 1)
    df: Counter = Counter()
    for t in doc_toks:
        for w in set(t):
            df[w] += 1

    scored = []
    for d, toks in zip(docs, doc_toks):
        tf = Counter(toks)
        if not any(len(w) >= 2 and w in tf for w in q_toks):
            continue
        dl = len(toks) or 1
        s = 0.0
        for w in q_toks:
            f = tf.get(w, 0)
            if f == 0:
                continue
            idf = math.log(1.0 + (n - df[w] + 0.5) / (df[w] + 0.5))
            s += idf * (f * 2.5) / (f + 1.5 * (0.25 + 0.75 * dl / avgdl))
        if s > 0:
            scored.append((s, d))

    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        print("[EMPTY] 未找到生效口径，请向业务负责人核实。")
    for score, d in scored[: args.top_k]:
        print(f"[{d['asset_id']} | {d['type']} | {d['domain']}] (score={score:.2f}) {d['title']}")
        print(f"  结论: {d['summary']}")
        print(f"  详情: references/{d['ref_file']}")


if __name__ == "__main__":
    main()
