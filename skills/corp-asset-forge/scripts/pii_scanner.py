#!/usr/bin/env python3
"""Step 1c (v2): Pre-LLM DLP / PII scanner with Profile whitelists, custom regexes, and reversible pseudonymization."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Pattern, Tuple

from common import (
    dump_yaml_frontmatter,
    ensure_utf8_stdio,
    load_yaml_file,
    parse_frontmatter,
    sha256_file,
)

DEFAULT_PII_PATTERNS: List[Tuple[str, Pattern[str], str]] = [
    (
        "DB_URI",
        re.compile(r"\b(?:mysql|postgres|postgresql|mongodb|redis)://[^\s:@\"']+:[^\s@\"']+@[^\s\"']+"),
        "[DB_URI_REDACTED]",
    ),
    (
        "API_SECRET",
        re.compile(
            r"(?:"
            r"\bsk-[A-Za-z0-9_\-]{16,}\b|"
            r"\bAKIA[0-9A-Z]{16}\b|"
            r"\bghp_[A-Za-z0-9]{20,}\b|"
            r"\bLTAI[A-Za-z0-9]{12,}\b|"
            r"(?i:(?:api[_-]?key|access[_-]?secret|db[_-]?password|passwd|secret[_-]?token))\s*[:=]\s*['\"]?[A-Za-z0-9_\-@#!$%^&*]{8,}['\"]?"
            r")"
        ),
        "[SECRET_REDACTED]",
    ),
    (
        "CN_ID_CARD",
        re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"),
        "[ID_CARD_REDACTED]",
    ),
    (
        "CN_MOBILE",
        re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
        "[MOBILE_REDACTED]",
    ),
    (
        "BANK_CARD",
        re.compile(r"(?<!\d)(?:62\d{14,17})(?!\d)"),
        "[BANK_CARD_REDACTED]",
    ),
]

DEFAULT_L3_KEYWORDS = ("底价", "薪资", "工资单", "股权激励", "毛利率", "核心密钥", "身份证号")


def _load_profile_dlp(profile_data: Optional[Dict[str, Any]]) -> Tuple[List[Tuple[str, Pattern[str], str]], List[Pattern[str]], Tuple[str, ...]]:
    patterns = list(DEFAULT_PII_PATTERNS)
    whitelists: List[Pattern[str]] = []
    l3_kws = list(DEFAULT_L3_KEYWORDS)

    if not profile_data:
        return patterns, whitelists, tuple(l3_kws)

    dlp = profile_data.get("dlp_policy") or {}
    for item in dlp.get("custom_pii_patterns") or []:
        if isinstance(item, dict) and item.get("name") and item.get("regex"):
            patterns.append(
                (
                    str(item["name"]),
                    re.compile(str(item["regex"])),
                    str(item.get("replacement") or f"[{item['name']}_REDACTED]"),
                )
            )
    for wl in dlp.get("whitelist_patterns") or []:
        if wl:
            whitelists.append(re.compile(str(wl)))
    for kw in dlp.get("l3_keywords") or []:
        if kw and kw not in l3_kws:
            l3_kws.append(str(kw))

    return patterns, whitelists, tuple(l3_kws)


def _is_whitelisted_span(line: str, start: int, end: int, whitelists: List[Pattern[str]]) -> bool:
    for wp in whitelists:
        for wm in wp.finditer(line):
            if wm.start() <= start and wm.end() >= end:
                return True
    return False


def scan_text_for_pii(text: str, profile_data: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Return all blocking PII/secret hits with 1-indexed line numbers, honoring profile whitelists."""
    patterns, whitelists, _ = _load_profile_dlp(profile_data)
    hits: List[Dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for ptype, pat, _ in patterns:
            for m in pat.finditer(line):
                if _is_whitelisted_span(line, m.start(), m.end(), whitelists):
                    continue
                raw_val = m.group(0)
                preview = raw_val[:4] + "***" + raw_val[-2:] if len(raw_val) > 8 else "***"
                hits.append({"type": ptype, "line": line_no, "masked_preview": preview})
    return hits


def _build_pseudonym_map(
    workspace_dir: Path,
    profile_data: Optional[Dict[str, Any]],
    enable_pseudonymize: bool,
) -> Dict[str, str]:
    """Load or create deterministic entity -> [CLIENT_01] reversible map isolated under .secrets/."""
    if not enable_pseudonymize:
        return {}
    dlp = (profile_data or {}).get("dlp_policy") or {}
    raw_entities = dlp.get("pseudonymize_entities") or {}
    if not raw_entities:
        return {}

    secrets_dir = workspace_dir / ".secrets"
    secrets_dir.mkdir(parents=True, exist_ok=True)
    gitignore = secrets_dir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("*\n", encoding="utf-8")

    map_path = secrets_dir / "entity_vault_map.json"
    existing: Dict[str, str] = {}
    if map_path.exists():
        existing = json.loads(map_path.read_text(encoding="utf-8")).get("forward", {})

    # Support either dict {category: [names...]} or list [names...]
    counter_by_prefix: Counter = Counter()
    for alias in existing.values():
        m = re.match(r"^\[([A-Z]+)_(\d+)\]$", alias)
        if m:
            counter_by_prefix[m.group(1)] = max(counter_by_prefix[m.group(1)], int(m.group(2)))

    if isinstance(raw_entities, list):
        raw_entities = {"CLIENT": raw_entities}
    if isinstance(raw_entities, dict):
        for category, names in raw_entities.items():
            prefix = re.sub(r"[^A-Z0-9]", "", str(category).upper()) or "ENTITY"
            for name in names or []:
                s_name = str(name).strip()
                if s_name and s_name not in existing:
                    counter_by_prefix[prefix] += 1
                    existing[s_name] = f"[{prefix}_{counter_by_prefix[prefix]:02d}]"

    reverse_map = {v: k for k, v in existing.items()}
    map_path.write_text(
        json.dumps(
            {
                "schema": "entity-vault-map/v1",
                "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "forward": existing,
                "reverse": reverse_map,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return existing


def redact_body_preserve_lines(
    body: str,
    profile_data: Optional[Dict[str, Any]] = None,
    pseudonym_map: Optional[Dict[str, str]] = None,
) -> Tuple[str, List[Dict[str, Any]], int]:
    """Redact sensitive tokens and optionally pseudonymize entities in-place without shifting line numbers."""
    patterns, whitelists, _ = _load_profile_dlp(profile_data)
    redacted_lines: List[str] = []
    hits: List[Dict[str, Any]] = []
    pseudo_hits = 0

    # Longest names first to avoid partial substring corruption
    sorted_pseudo = sorted((pseudonym_map or {}).items(), key=lambda kv: len(kv[0]), reverse=True)

    for line_no, line in enumerate(body.splitlines(), start=1):
        new_line = line
        for ptype, pat, token in patterns:
            matches = [m for m in pat.finditer(new_line) if not _is_whitelisted_span(new_line, m.start(), m.end(), whitelists)]
            if matches:
                # Replace from right to left to preserve span indexes cleanly
                for m in reversed(matches):
                    val = m.group(0)
                    preview = val[:4] + "***" + val[-2:] if len(val) > 8 else "***"
                    hits.append({"type": ptype, "line": line_no, "masked_preview": preview})
                    new_line = new_line[: m.start()] + token + new_line[m.end() :]
        for real_name, alias in sorted_pseudo:
            if real_name in new_line:
                pseudo_hits += new_line.count(real_name)
                new_line = new_line.replace(real_name, alias)
        redacted_lines.append(new_line)
    return "\n".join(redacted_lines) + ("\n" if body.endswith("\n") else ""), hits, pseudo_hits


def restore_pseudonyms_in_file(workspace_dir: Path, target_file: Path, out_file: Path) -> int:
    """Authorized internal restore: replace [CLIENT_01] aliases back to real names using .secrets/entity_vault_map.json."""
    map_path = workspace_dir / ".secrets" / "entity_vault_map.json"
    if not map_path.exists():
        raise SystemExit(f"[ERROR] Pseudonym map not found at {map_path}")
    rev: Dict[str, str] = json.loads(map_path.read_text(encoding="utf-8")).get("reverse", {})
    text = target_file.read_text(encoding="utf-8")
    replaced = 0
    for alias, real_name in sorted(rev.items(), key=lambda kv: len(kv[0]), reverse=True):
        if alias in text:
            replaced += text.count(alias)
            text = text.replace(alias, real_name)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(text, encoding="utf-8")
    return replaced


def scan_workspace(
    workspace_dir: Path,
    incremental: bool = False,
    profile_path: Optional[Path] = None,
    pseudonymize: Optional[bool] = None,
    dlp_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Scan/sanitize normalized sources.

    dlp_mode:
      - 'redact'   : Mask PII/secrets in staging/sanitized/ (for shared/external publishing)
      - 'preserve' : Keep 100% verbatim text (retain all work-node details) while still auditing hits
      - 'off'      : Skip PII scanning and pass through 100% verbatim text directly
    """
    staging_dir = workspace_dir / "staging"
    san_dir = staging_dir / "sanitized"
    san_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = staging_dir / "source_manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"[ERROR] Missing {manifest_path}. Run intake_profiler.py and normalize_sources.py first.")

    prof_file = profile_path or (workspace_dir / "company_profile.yaml")
    profile_data = load_yaml_file(prof_file) if prof_file.exists() else {}
    lock_file = workspace_dir / "asset_lock.yaml"
    lock_data = load_yaml_file(lock_file) if lock_file.exists() else {}
    _, _, l3_keywords = _load_profile_dlp(profile_data)

    # Resolve effective DLP mode: CLI flag > asset_lock.yaml > company_profile.yaml > default 'redact'
    effective_mode = dlp_mode
    if not effective_mode:
        lock_dlp = lock_data.get("dlp_hard_rules") or {}
        prof_dlp = profile_data.get("dlp_policy") or {}
        if lock_dlp.get("dlp_mode"):
            effective_mode = str(lock_dlp["dlp_mode"]).lower()
        elif "block_unmasked_pii" in lock_dlp and not bool(lock_dlp["block_unmasked_pii"]):
            effective_mode = "preserve"
        elif "redact_pii_before_llm" in prof_dlp and not bool(prof_dlp["redact_pii_before_llm"]):
            effective_mode = "preserve"
        else:
            effective_mode = "redact"

    enable_pseudo = (
        pseudonymize
        if pseudonymize is not None
        else (effective_mode == "redact" and bool((profile_data.get("dlp_policy") or {}).get("mask_customer_names", False)))
    )
    pseudo_map = _build_pseudonym_map(workspace_dir, profile_data, enable_pseudo) if effective_mode == "redact" else {}

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    total_hits: Counter = Counter()
    total_pseudo_hits = 0
    file_reports: List[Dict[str, Any]] = []
    l3_advisory_files: List[Dict[str, Any]] = []

    for src in manifest.get("sources", []):
        norm_rel = src.get("normalized_path")
        if not norm_rel:
            continue
        if incremental and not src.get("is_new_batch", True) and src.get("sanitized_path"):
            continue

        norm_path = staging_dir / norm_rel
        if not norm_path.exists():
            continue

        raw_text = norm_path.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(raw_text)

        if effective_mode == "off":
            out_body, hits, p_hits = body, [], 0
        elif effective_mode == "preserve":
            hits = scan_text_for_pii(body, profile_data)
            out_body, p_hits = body, 0
        else:
            out_body, hits, p_hits = redact_body_preserve_lines(body, profile_data, pseudo_map)
        total_pseudo_hits += p_hits

        l3_hits = [kw for kw in l3_keywords if kw in body] if effective_mode != "off" else []
        if l3_hits:
            l3_advisory_files.append(
                {
                    "source_id": src["source_id"],
                    "original_path": src["relative_path"],
                    "keywords": l3_hits,
                }
            )

        out_name = Path(norm_rel).name
        san_path = san_dir / out_name
        meta["dlp_mode"] = effective_mode
        meta["pii_redacted_count"] = len(hits) if effective_mode == "redact" else 0
        meta["pii_audited_count"] = len(hits)
        meta["pseudonymized_count"] = p_hits
        meta["l3_advisory_keywords"] = l3_hits
        full_san = dump_yaml_frontmatter(meta) + out_body
        san_path.write_text(full_san, encoding="utf-8")

        src["sanitized_path"] = f"sanitized/{out_name}"
        src["sanitized_sha256"] = sha256_file(san_path)
        src["dlp_mode"] = effective_mode
        src["pii_hits_count"] = len(hits)
        src["pseudonymized_count"] = p_hits

        if hits or p_hits:
            for h in hits:
                total_hits[h["type"]] += 1
            file_reports.append(
                {
                    "source_id": src["source_id"],
                    "original_path": src["relative_path"],
                    "hit_count": len(hits),
                    "hit_types": sorted(list({h["type"] for h in hits})),
                    "pseudonymized_count": p_hits,
                }
            )

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    redacted_total = sum(total_hits.values()) if effective_mode == "redact" else 0
    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dlp_mode": effective_mode,
        "profile_used": str(prof_file) if prof_file.exists() else None,
        "pseudonymization_enabled": bool(pseudo_map),
        "total_pii_detected": sum(total_hits.values()),
        "total_pii_redacted": redacted_total,
        "total_pseudonymized_mentions": total_pseudo_hits,
        "by_type": dict(sorted(total_hits.items())),
        "affected_files": file_reports,
        "l3_advisory_files": l3_advisory_files,
    }
    (staging_dir / "pii_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    mode_desc = {
        "redact": "严格脱敏（已自动掩码替换敏感项）",
        "preserve": "原文保留模式（不脱敏，保留全部工作节点信息，仅做审计统计）",
        "off": "已关闭（完全跳过敏感扫描与脱敏，原文透传）",
    }.get(effective_mode, effective_mode)

    lines = [
        "# 前置 DLP 敏感扫描摘要（PII Summary）",
        "",
        f"- **当前 DLP 模式**：`{effective_mode}` — {mode_desc}",
        f"- **检出敏感项**：{report['total_pii_detected']} 处 | **实际脱敏替换**：{redacted_total} 处",
        f"- **命中类型**：" + (", ".join(f"`{k}`×{v}" for k, v in sorted(total_hits.items())) or "无"),
        f"- **可逆实体假名化替换**：{total_pseudo_hits} 处（映射表隔离存放于 `.secrets/entity_vault_map.json`）",
        f"- **疑似 L3 机密关键词提醒文件数**：{len(l3_advisory_files)} 份",
    ]
    if file_reports:
        lines += ["", "## 命中文件明细"]
        for fr in file_reports:
            lines.append(
                f"- `{fr['source_id']}` (`{fr['original_path']}`): "
                f"检出 {fr['hit_count']} 处 {fr['hit_types']} / 假名化 {fr['pseudonymized_count']} 处"
            )
    if l3_advisory_files:
        lines += ["", "## 疑似高密内容提醒（提炼时请核对密级是否标为 `L3_CONFIDENTIAL`）"]
        for lf in l3_advisory_files:
            lines.append(f"- `{lf['source_id']}` (`{lf['original_path']}`): 命中关键词 {lf['keywords']}")
    (staging_dir / "pii_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Scan normalized sources for PII/secrets with configurable DLP mode.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--incremental", action="store_true", help="Only process new batch sources")
    parser.add_argument("--profile", default=None, help="Optional explicit company_profile.yaml path")
    parser.add_argument(
        "--dlp-mode",
        choices=("redact", "preserve", "off"),
        default=None,
        help="redact=自动脱敏 | preserve=保留原文不脱敏(仅审计) | off=完全关闭扫描",
    )
    parser.add_argument("--pseudonymize", action="store_true", help="Force-enable reversible entity pseudonymization")
    parser.add_argument("--restore-file", default=None, help="Restore pseudonyms in a specific file")
    parser.add_argument("--restore-out", default=None, help="Output path for --restore-file")
    args = parser.parse_args()

    ws = Path(args.workspace)
    if args.restore_file:
        out_p = Path(args.restore_out) if args.restore_out else Path(args.restore_file + ".restored")
        n = restore_pseudonyms_in_file(ws, Path(args.restore_file), out_p)
        print(f"[OK] Restored {n} pseudonymized mentions -> {out_p}")
        return

    report = scan_workspace(
        ws,
        incremental=args.incremental,
        profile_path=Path(args.profile) if args.profile else None,
        pseudonymize=True if args.pseudonymize else None,
        dlp_mode=args.dlp_mode,
    )
    print(
        f"[OK] PII/DLP scan complete (mode={report['dlp_mode']}) -> {ws / 'staging' / 'pii_summary.md'}\n"
        f"     Detected={report['total_pii_detected']} | Redacted={report['total_pii_redacted']} {report['by_type']} "
        f"| Pseudonymized={report['total_pseudonymized_mentions']} "
        f"| L3AdvisoryFiles={len(report['l3_advisory_files'])}"
    )


if __name__ == "__main__":
    main()
