#!/usr/bin/env python3
"""Prompt Ops CI: Audit token budgets, route load-sets, and relative Markdown links."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from common import ensure_utf8_stdio

LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)")


_TOKENIZER_CACHE = None


def _resolve_tokenizer():
    global _TOKENIZER_CACHE
    if _TOKENIZER_CACHE is not None:
        return _TOKENIZER_CACHE
    try:
        import tiktoken  # type: ignore

        for enc_name in ("o200k_base", "cl100k_base"):
            try:
                enc = tiktoken.get_encoding(enc_name)
                _TOKENIZER_CACHE = (enc, f"tiktoken:{enc_name}")
                return _TOKENIZER_CACHE
            except Exception:
                continue
    except Exception:
        pass
    _TOKENIZER_CACHE = (None, "offline-heuristic")
    return _TOKENIZER_CACHE


def count_tokens(text: str) -> Tuple[int, str]:
    enc, name = _resolve_tokenizer()
    if enc is not None:
        return len(enc.encode(text)), name
    # Deterministic offline approximation
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    other = len(text) - cjk
    return int(cjk * 1.2 + other / 3.8), name


def audit_skill(skill_dir: Path) -> int:
    ensure_utf8_stdio()
    manifest_path = skill_dir / "scripts" / "prompt_audit_manifest.json"
    if not manifest_path.exists():
        print(f"[ERROR] Missing {manifest_path}")
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures: List[str] = []
    token_cache: Dict[str, int] = {}
    tokenizer_name = ""

    # 1. Per-file token budget check
    for rel_path, budget in manifest.get("file_budgets", {}).items():
        fpath = skill_dir / rel_path
        if not fpath.exists():
            failures.append(f"Missing budgeted file: {rel_path}")
            continue
        toks, tokenizer_name = count_tokens(fpath.read_text(encoding="utf-8"))
        token_cache[rel_path] = toks
        if toks > budget:
            failures.append(f"Token budget exceeded: {rel_path} = {toks} > {budget}")

    # 2. Cumulative route load-set budget check
    for route_name, cfg in manifest.get("load_sets", {}).items():
        total = 0
        for rel_path in cfg.get("files", []):
            if rel_path not in token_cache:
                fpath = skill_dir / rel_path
                if not fpath.exists():
                    failures.append(f"Load-set '{route_name}' references missing file: {rel_path}")
                    continue
                toks, tokenizer_name = count_tokens(fpath.read_text(encoding="utf-8"))
                token_cache[rel_path] = toks
            total += token_cache[rel_path]
        if total > cfg["max_tokens"]:
            failures.append(
                f"Load-set budget exceeded: '{route_name}' = {total} > {cfg['max_tokens']}"
            )
        else:
            print(f"  [LOAD-SET OK] {route_name}: {total} / {cfg['max_tokens']} tokens")

    # 3. Relative Markdown dead-link audit (excluding scripts/docs and examples)
    checked_links = 0
    for md_file in sorted(skill_dir.rglob("*.md")):
        rel_md = md_file.relative_to(skill_dir).as_posix()
        text = md_file.read_text(encoding="utf-8")
        # Strip fenced code blocks before scanning links
        cleaned = re.sub(r"```[\s\S]*?```", "", text)
        for m in LINK_RE.finditer(cleaned):
            href = m.group(1).strip()
            if not href or href.startswith(("http://", "https://", "mailto:", "file://", "${")):
                continue
            checked_links += 1
            resolved = (md_file.parent / href).resolve()
            if not resolved.exists():
                failures.append(f"Dead link in {rel_md}: '{href}'")

    # 4. Rule-Ownership Duplicate Paragraph Audit (prevents copy-paste rule drift across docs)
    para_owners: Dict[str, str] = {}
    dup_checks = 0
    for md_file in sorted(skill_dir.rglob("*.md")):
        rel_md = md_file.relative_to(skill_dir).as_posix()
        if rel_md.startswith(("scripts/docs/", "templates/")):
            continue
        raw = md_file.read_text(encoding="utf-8")
        cleaned = re.sub(r"```[\s\S]*?```", "", raw)
        for block in re.split(r"\n\s*\n", cleaned):
            norm = re.sub(r"\s+", " ", block).strip()
            cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", norm))
            eff_len = cjk_cnt * 2 + (len(norm) - cjk_cnt)
            if eff_len < 120 or norm.startswith(("#", "|", "---")):
                continue
            dup_checks += 1
            if norm in para_owners and para_owners[norm] != rel_md:
                failures.append(
                    f"Duplicate rule paragraph across '{para_owners[norm]}' and '{rel_md}': '{norm[:60]}...'"
                )
            else:
                para_owners[norm] = rel_md

    print(
        f"[AUDIT] Tokenizer={tokenizer_name} | FilesChecked={len(token_cache)} "
        f"| LinksChecked={checked_links} | ParagraphsChecked={dup_checks} | Failures={len(failures)}"
    )
    for f in failures:
        print(f"  [FAIL] {f}")
    return 0 if not failures else 1


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Audit skill prompt token budgets and link integrity.")
    parser.add_argument(
        "--skill-dir",
        default=str(Path(__file__).resolve().parent.parent),
        help="Root directory of corp-asset-forge skill",
    )
    args = parser.parse_args()
    sys.exit(audit_skill(Path(args.skill_dir)))


if __name__ == "__main__":
    main()
