#!/usr/bin/env python3
"""Step 6: Zero-dependency Python stdlib Okapi BM25 + entity overlap + conflict heuristic scanner."""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from common import ensure_utf8_stdio, parse_frontmatter, tokenize_mixed

NUM_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|折|万|亿|元|天|小时|分钟|秒|次|个|工作日|ms|s|gb|tb|mb|kb|q[1-4])",
    re.IGNORECASE,
)


def load_ir_docs(ir_dir: Path) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    if not ir_dir.exists():
        return docs
    for path in sorted(ir_dir.glob("*.md")):
        meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        aid = str(meta.get("asset_id") or path.stem)
        title = str(meta.get("title") or "")
        summary = str(meta.get("summary") or "")
        tags = [str(x) for x in (meta.get("tags") or [])]
        entities = [str(x) for x in (meta.get("entities") or [])]
        # Weight title & summary higher for semantic matching
        weighted_text = f"{title} {title} {title} {summary} {summary} {' '.join(tags)} {' '.join(entities)} {body}"
        tokens = tokenize_mixed(weighted_text)
        nums = set(m.lower().replace(" ", "") for m in NUM_UNIT_RE.findall(f"{title} {summary} {body}"))
        docs.append(
            {
                "asset_id": aid,
                "path": path.name,
                "type": str(meta.get("type") or ""),
                "domain": str(meta.get("domain") or ""),
                "status": str(meta.get("status") or "active"),
                "title": title,
                "summary": summary,
                "valid_from": str(meta.get("valid_from") or ""),
                "entities": set(entities),
                "tags": set(tags),
                "numbers": nums,
                "tokens": tokens,
                "tf": Counter(tokens),
                "doc_len": len(tokens),
            }
        )
    return docs


class BM25Index:
    """Pure stdlib Okapi BM25 retriever."""

    def __init__(self, docs: List[Dict[str, Any]], k1: float = 1.5, b: float = 0.75) -> None:
        self.docs = docs
        self.k1 = k1
        self.b = b
        self.n = len(docs)
        self.avgdl = sum(d["doc_len"] for d in docs) / self.n if self.n else 1.0
        self.df: Counter = Counter()
        for d in docs:
            for tok in set(d["tokens"]):
                self.df[tok] += 1

    def idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1.0 + (self.n - df + 0.5) / (df + 0.5))

    def score_pair(self, query_tokens: List[str], doc: Dict[str, Any]) -> float:
        if not query_tokens or doc["doc_len"] == 0:
            return 0.0
        tf = doc["tf"]
        dl = doc["doc_len"]
        score = 0.0
        for tok in set(query_tokens):
            f = tf.get(tok, 0)
            if f == 0:
                continue
            idf = self.idf(tok)
            denom = f + self.k1 * (1.0 - self.b + self.b * dl / self.avgdl)
            score += idf * (f * (self.k1 + 1.0)) / denom
        # Normalize roughly by query length so threshold is portable across doc lengths
        return score / max(len(set(query_tokens)) * 0.5, 1.0)


def pair_analysis(a: Dict[str, Any], b: Dict[str, Any], bm25_sim: float) -> Dict[str, Any]:
    ent_a: Set[str] = a["entities"]
    ent_b: Set[str] = b["entities"]
    ent_union = ent_a | ent_b
    ent_jaccard = len(ent_a & ent_b) / len(ent_union) if ent_union else 0.0

    same_domain = a["domain"] == b["domain"] and bool(a["domain"])
    same_type = a["type"] == b["type"] and bool(a["type"])

    combined_score = bm25_sim + (0.25 if same_domain else 0.0) + 0.35 * ent_jaccard

    # Numeric divergence heuristic: same unit family (e.g., % vs %, 折 vs 折) with conflicting values
    # AND high topical overlap (same type or strong BM25 match)
    nums_a: Set[str] = a["numbers"]
    nums_b: Set[str] = b["numbers"]
    unit_re = re.compile(r"[^\d\.]+$")
    units_a = {unit_re.search(n).group(0) for n in nums_a if unit_re.search(n)}
    units_b = {unit_re.search(n).group(0) for n in nums_b if unit_re.search(n)}
    shared_units = units_a & units_b
    same_unit_diff = False
    for u in shared_units:
        va = {n for n in nums_a if n.endswith(u)}
        vb = {n for n in nums_b if n.endswith(u)}
        if va != vb:
            same_unit_diff = True
            break

    numeric_divergence = bool(
        same_unit_diff
        and (
            (same_type and (bm25_sim >= 0.35 or ent_jaccard >= 0.5))
            or bm25_sim >= 0.65
        )
    )

    hint = "REVIEW_SIMILAR"
    if numeric_divergence:
        hint = "SUSPECTED_CONFLICT_OR_SUPERSEDE"
    elif combined_score >= 1.1 and same_type:
        hint = "SUSPECTED_DUPLICATE_MERGE"

    return {
        "asset_a": a["asset_id"],
        "title_a": a["title"],
        "date_a": a["valid_from"],
        "asset_b": b["asset_id"],
        "title_b": b["title"],
        "date_b": b["valid_from"],
        "same_domain": same_domain,
        "same_type": same_type,
        "bm25_score": round(bm25_sim, 4),
        "entity_jaccard": round(ent_jaccard, 4),
        "combined_score": round(combined_score, 4),
        "numeric_divergence": numeric_divergence,
        "numbers_a": sorted(list(nums_a)),
        "numbers_b": sorted(list(nums_b)),
        "suggested_review": hint,
    }


def run_audit(workspace_dir: Path, mode: str, top_k: int, threshold: float) -> Dict[str, Any]:
    ir_dir = workspace_dir / "assets" / "ir"
    delta_dir = workspace_dir / "staging" / "delta_ir"
    staging_dir = workspace_dir / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    vault_docs = load_ir_docs(ir_dir)
    candidates: List[Dict[str, Any]] = []

    if mode == "self-audit":
        index = BM25Index(vault_docs)
        for i in range(len(vault_docs)):
            for j in range(i + 1, len(vault_docs)):
                a, b = vault_docs[i], vault_docs[j]
                s_ab = index.score_pair(a["tokens"], b)
                s_ba = index.score_pair(b["tokens"], a)
                sim = (s_ab + s_ba) / 2.0
                info = pair_analysis(a, b, sim)
                if info["combined_score"] >= threshold or info["numeric_divergence"]:
                    candidates.append(info)
    else:
        delta_docs = load_ir_docs(delta_dir)
        index = BM25Index(vault_docs + delta_docs)
        for d in delta_docs:
            scored: List[Tuple[float, Dict[str, Any]]] = []
            for v in vault_docs:
                sim = (index.score_pair(d["tokens"], v) + index.score_pair(v["tokens"], d)) / 2.0
                info = pair_analysis(d, v, sim)
                if info["combined_score"] >= threshold or info["numeric_divergence"]:
                    scored.append((info["combined_score"], info))
            scored.sort(key=lambda x: x[0], reverse=True)
            for _, info in scored[:top_k]:
                candidates.append(info)

    candidates.sort(key=lambda c: (c["numeric_divergence"], c["combined_score"]), reverse=True)
    report = {
        "schema": "reconcile-candidates/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": mode,
        "vault_asset_count": len(vault_docs),
        "flagged_pair_count": len(candidates),
        "candidates": candidates,
    }
    out_path = staging_dir / "reconcile_candidates.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Zero-dependency BM25 asset deduplication and conflict detector.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--mode", choices=("self-audit", "delta-vs-vault"), default="self-audit")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--threshold", type=float, default=0.85)
    args = parser.parse_args()

    report = run_audit(Path(args.workspace), args.mode, args.top_k, args.threshold)
    print(
        f"[OK] BM25 reconcile scan ({report['mode']}): "
        f"VaultAssets={report['vault_asset_count']} | FlaggedPairs={report['flagged_pair_count']}"
    )
    for c in report["candidates"][:10]:
        print(
            f"  - [{c['suggested_review']}] {c['asset_a']} <-> {c['asset_b']} "
            f"(score={c['combined_score']}, bm25={c['bm25_score']}, num_diff={c['numeric_divergence']})"
        )


if __name__ == "__main__":
    main()
