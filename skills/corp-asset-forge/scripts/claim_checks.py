"""Conservative checks for measurable claims. Semantic review still belongs to the owner."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from typing import List, Tuple

_AMOUNT = re.compile(
    r"(?<![\d.])(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:个\s*)?"
    r"(工作日|自然日|日历日|天|小时|分钟|秒|年|月|周|万元|亿元|万|亿|元|折|%|并发|h\b|ms\b|GB\b|TB\b)",
    re.IGNORECASE,
)
_UNITS = {"万元": "万", "亿元": "亿", "日历日": "自然日", "h": "小时"}
_EXCLUSION = re.compile(r"不(?:包)?含|不包括|不涵盖|除外|另计|排除|excluding\b|except\b", re.I)
_SCOPE = re.compile(r"不(?:包)?含|不包括|不涵盖|除外|另计|排除|包含?|仅限|严禁|不得|禁止|必须|"
                    r"至少|至多|不超过|超过|低于|不少于|不低于|起算|验收后|[<>]=?|[≥≤]|excluding\b|except\b", re.I)


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace("*", "").replace("\x60", "")


def quantities(text: str) -> List[Tuple[Decimal, str]]:
    return [(Decimal(n.replace(",", "")), _UNITS.get(u.lower(), u.lower()))
            for n, u in _AMOUNT.findall(_plain(text))]


def needs_review(before: str, after: str) -> bool:
    """A ledger may rephrase text, but cannot silently change the underlying policy."""
    return (quantities(before) != quantities(after)
            or re.findall(r"\d+(?:\.\d+)?", _plain(before)) != re.findall(r"\d+(?:\.\d+)?", _plain(after))
            or _SCOPE.findall(_plain(before)) != _SCOPE.findall(_plain(after)))


def fact_errors(summary: str, body: str, quotes: List[str]) -> List[str]:
    supported = {q for quote in quotes for q in quantities(quote)}
    summary_values = set(quantities(summary))
    body_values = set(quantities(body))
    errors = []
    for value, unit in sorted((summary_values | body_values) - supported):
        errors.append(f"FACT value {value} {unit} not grounded in cited quotes")
    for value, unit in sorted(summary_values - body_values):
        if any(u == unit for _, u in body_values):
            errors.append(f"FACT summary {value} {unit} differs from body")
    if any(_EXCLUSION.search(q) for q in quotes) and not _EXCLUSION.search(summary):
        errors.append("FACT summary omits an exclusion in the cited evidence")
    return errors
