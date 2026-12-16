#!/usr/bin/env python3
"""Shared utilities for corp-asset-forge deterministic pipeline scripts (Python 3.9+)."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None


def load_pymupdf():
    """Keep PDF support optional and allow older installations using the fitz name."""
    try:
        import pymupdf
    except ModuleNotFoundError as exc:
        if exc.name != "pymupdf":
            raise
        import fitz as pymupdf
    return pymupdf


def ensure_utf8_stdio() -> None:
    """Prevent Windows GBK console encoding crashes on Chinese/UTF-8 output."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_text_auto(path: Path) -> Tuple[str, str]:
    """Read text file trying UTF-8-sig, UTF-8, GB18030, GBK, Latin-1."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def load_yaml_text(text: str) -> Dict[str, Any]:
    """Parse YAML using PyYAML if installed, else raise clear hint."""
    if yaml is not None:
        data = yaml.safe_load(text)
        return data if isinstance(data, dict) else {}
    # Fallback: try JSON (YAML is a superset of JSON)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        raise RuntimeError(
            "PyYAML is required to parse YAML frontmatter/configs. Install with: pip install pyyaml"
        ) from exc


def load_yaml_file(path: Path) -> Dict[str, Any]:
    text, _ = read_text_auto(path)
    return load_yaml_text(text)


def dump_yaml_frontmatter(meta: Dict[str, Any]) -> str:
    if yaml is not None:
        dumped = yaml.safe_dump(
            meta,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        ).strip()
        return f"---\n{dumped}\n---\n"
    # Minimal stdlib YAML-compatible serializer (JSON values are valid YAML 1.2)
    lines = ["---"]
    for k, v in meta.items():
        lines.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    lines.append("---\n")
    return "\n".join(lines)


def parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Split YAML frontmatter and Markdown body. Returns ({}, full_text) if absent."""
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return {}, normalized
    end_idx = normalized.find("\n---\n", 4)
    if end_idx == -1:
        if normalized.endswith("\n---"):
            end_idx = len(normalized) - 4
            fm_text = normalized[4:end_idx]
            return load_yaml_text(fm_text), ""
        return {}, normalized
    fm_text = normalized[4:end_idx]
    body = normalized[end_idx + 5 :]
    return load_yaml_text(fm_text), body


def normalize_for_match(text: str) -> str:
    """Normalize whitespace and full/half-width quotes slightly for robust verbatim matching."""
    t = text.replace("\r\n", "\n").replace("\u3000", " ").replace("\xa0", " ")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def tokenize_mixed(text: str) -> List[str]:
    """Tokenize mixed Chinese + English text into English words and Chinese unigrams/bigrams."""
    text = text.lower()
    tokens: List[str] = []
    # English/number words
    for word in re.findall(r"[a-z0-9][a-z0-9_\-\.]{1,}", text):
        tokens.append(word)
    # Chinese character runs -> unigrams + bigrams
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            tokens.append(run)
        else:
            for ch in run:
                tokens.append(ch)
            for i in range(len(run) - 1):
                tokens.append(run[i : i + 2])
    return tokens


def simhash64(text: str) -> int:
    """Compute a deterministic 64-bit SimHash using MD5 token hashes (pure stdlib)."""
    tokens = tokenize_mixed(text)
    if not tokens:
        return 0
    weights = [0] * 64
    for tok in tokens:
        digest = hashlib.md5(tok.encode("utf-8")).digest()
        h = int.from_bytes(digest[:8], "big")
        for i in range(64):
            if (h >> i) & 1:
                weights[i] += 1
            else:
                weights[i] -= 1
    result = 0
    for i in range(64):
        if weights[i] > 0:
            result |= 1 << i
    return result


def hamming_distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


VERSION_SUFFIX_RE = re.compile(
    r"(?:[\s_\-\(\[（【]*(?:"
    r"v\d+(?:\.\d+)*|"
    r"ver\d+(?:\.\d+)*|"
    r"rev\d+|"
    r"final(?:_\d+)?|"
    r"draft(?:_\d+)?|"
    r"copy(?:\s*\d+)?|"
    r"转发副本\d*|"
    r"副本\d*|"
    r"草稿\d*|"
    r"初稿\d*|"
    r"修改版\d*|"
    r"修订版\d*|"
    r"改\d*|"
    r"最终版\d*|"
    r"真最终版\d*|"
    r"终版\d*|"
    r"定稿\d*|"
    r"20\d{2}[-_.]?(?:0[1-9]|1[0-2])[-_.]?(?:0[1-9]|[12]\d|3[01])|"
    r"\(\d+\)"
    r")[\)\]）】]*)+$",
    re.IGNORECASE,
)


def strip_version_suffix(stem: str) -> str:
    """Normalize versioned filenames like '报价方案_v2_最终版' -> '报价方案'."""
    cleaned = VERSION_SUFFIX_RE.sub("", stem).strip(" _-.")
    return cleaned if cleaned else stem


def version_rank_score(stem: str) -> Tuple[int, float]:
    """Heuristic rank for version chain ordering: higher score = newer revision."""
    lower = stem.lower()
    score = 0
    if "真最终" in lower or "定稿" in lower:
        score += 500
    elif "最终" in lower or "终版" in lower or "final" in lower:
        score += 400
    elif "修订" in lower or "修改" in lower or "_改" in lower:
        score += 200
    elif "草稿" in lower or "初稿" in lower or "draft" in lower:
        score -= 100

    v_matches = re.findall(r"v(\d+(?:\.\d+)?)", lower)
    v_num = float(v_matches[-1]) if v_matches else 0.0
    if v_num > 0:
        score += int(v_num * 50)

    date_matches = re.findall(r"(20\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])", lower)
    if date_matches:
        y, m, d = date_matches[-1]
        score += int(f"{y}{m}{d}") // 1000  # small tie-breaker boost for newer date in name
    return score, v_num


def safe_filename(text: str, max_len: int = 48) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", text).strip(" ._")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" ._")
    return cleaned or "unnamed"


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    items: List[Dict[str, Any]] = []
    text, _ = read_text_auto(path)
    for idx, line in enumerate(text.splitlines(), start=1):
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                obj["_line"] = idx
                items.append(obj)
        except json.JSONDecodeError:
            items.append({"_line": idx, "_parse_error": True, "_raw": s})
    return items
