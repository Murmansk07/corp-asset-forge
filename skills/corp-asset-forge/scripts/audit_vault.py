#!/usr/bin/env python3
"""Sprint 3: Enterprise Asset Vault Freshness, Conflict, Orphan & Skill-Readiness Auditor."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set

from common import ensure_utf8_stdio, load_yaml_file, parse_frontmatter
from lifecycle import LABELS, dependency_holds, lifecycle, publication_state

SKILL_ELIGIBLE_TYPES = {"SOP", "PITFALL", "PLAYBOOK", "FACT"}


def _parse_date(date_str: str) -> datetime:
    return datetime.strptime(date_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)


def audit_vault(workspace_dir: Path, as_of: str = "") -> Dict[str, Any]:
    ir_dir = workspace_dir / "assets" / "ir"
    val_dir = workspace_dir / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)

    ref_dt = _parse_date(as_of) if as_of else datetime.now(timezone.utc)
    ref_date_str = ref_dt.strftime("%Y-%m-%d")

    lock_path = workspace_dir / "asset_lock.yaml"
    lock_data = load_yaml_file(lock_path) if lock_path.exists() else {}
    company_name = str(lock_data.get("company_name") or lock_data.get("company_id") or "Enterprise")

    assets: List[Dict[str, Any]] = []
    incoming_refs: Counter = Counter()
    for p in sorted(ir_dir.glob("*.md")) if ir_dir.exists() else []:
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        meta["_body"] = body
        aid = str(meta.get("asset_id") or p.stem)
        meta["_asset_id"] = aid
        assets.append(meta)
        for field in ("related_assets", "supersedes", "conflicts_with"):
            for r in meta.get(field) or []:
                incoming_refs[str(r)] += 1

    stale_assets: List[Dict[str, Any]] = []
    inactive = []
    expiring = []
    conflicted_assets: List[Dict[str, Any]] = []
    orphan_assets: List[Dict[str, Any]] = []
    l3_assets: List[Dict[str, Any]] = []
    status_counts: Counter = Counter()
    domain_skill_candidates: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    holds = dependency_holds(assets, lock_data, ref_dt.date())
    for a in assets:
        aid = a["_asset_id"]
        st = str(a.get("status") or "active")
        atype = str(a.get("type") or "")
        dom = str(a.get("domain") or "general")
        conf = str(a.get("confidentiality") or "L2_INTERNAL")
        confidence = str(a.get("confidence") or "medium")
        valid_from = str(a.get("valid_from") or ref_date_str)
        status_counts[st] += 1

        if conf == "L3_CONFIDENTIAL" and st != "deprecated":
            l3_assets.append({"asset_id": aid, "domain": dom, "title": str(a.get("title") or "")})

        life = lifecycle(a, ref_dt.date())
        age_days = life["age_days"]
        review_cycle = life["review_cycle_days"]
        entry = {"asset_id": aid, "owner": str(a.get("owner") or "未指定"),
                 "title": str(a.get("title") or ""), **life}
        if aid in holds:
            inactive.append({**entry, "state": "dependency_hold", "blocked_by": holds[aid]})
        elif st == "active" and publication_state(a, lock_data, ref_dt.date()) != "current":
            inactive.append(entry)
        elif st == "active" and life["valid_until"]:
            remaining = (_parse_date(life["valid_until"]).date() - ref_dt.date()).days
            if 0 <= remaining <= 30:
                expiring.append({**entry, "days_remaining": remaining})

        if st == "conflicted":
            conflicted_assets.append(
                {
                    "asset_id": aid,
                    "domain": dom,
                    "title": str(a.get("title") or ""),
                    "conflicts_with": [str(x) for x in (a.get("conflicts_with") or [])],
                    "age_days": age_days,
                }
            )

        if st == "active":
            if life["state"] == "review_due":
                stale_assets.append(
                    {
                        "asset_id": aid,
                        "type": atype,
                        "domain": dom,
                        "title": str(a.get("title") or ""),
                        "valid_from": valid_from,
                        "age_days": age_days,
                        "review_cycle_days": review_cycle,
                        "overdue_days": life["overdue_days"],
                        "review_due": life["review_due"],
                        "owner": entry["owner"],
                    }
                )

            outgoing_cnt = len(a.get("related_assets") or []) + len(a.get("supersedes") or [])
            ev_cnt = len(a.get("evidence") or [])
            if outgoing_cnt == 0 and incoming_refs.get(aid, 0) == 0 and ev_cnt <= 1:
                orphan_assets.append(
                    {
                        "asset_id": aid,
                        "type": atype,
                        "domain": dom,
                        "title": str(a.get("title") or ""),
                    }
                )

            if (atype in SKILL_ELIGIBLE_TYPES and confidence == "high" and conf != "L3_CONFIDENTIAL"
                    and aid not in holds and publication_state(a, lock_data, ref_dt.date()) == "current"):
                domain_skill_candidates[dom].append(
                    {"asset_id": aid, "type": atype, "title": str(a.get("title") or "")}
                )

    skill_ready_domains: List[Dict[str, Any]] = []
    for dom, items in sorted(domain_skill_candidates.items()):
        types_present: Set[str] = {x["type"] for x in items}
        ready = len(items) >= 2 and bool(types_present & {"SOP", "PITFALL", "PLAYBOOK"})
        skill_ready_domains.append(
            {
                "domain": dom,
                "eligible_assets_count": len(items),
                "types_present": sorted(list(types_present)),
                "ready_for_business_skill": ready,
                "asset_ids": [x["asset_id"] for x in items],
            }
        )

    active_total = status_counts.get("active", 0)
    fresh_active = active_total - len({v["asset_id"] for v in inactive + stale_assets})
    freshness_pct = round(fresh_active / active_total * 100.0, 1) if active_total else 100.0

    report = {
        "schema": "vault-health-report/v1",
        "as_of_date": ref_date_str,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": {
            "total_assets": len(assets),
            "by_status": dict(status_counts),
            "freshness_rate_pct": freshness_pct,
            "held_count": len(inactive),
            "expiring_30_days_count": len(expiring),
            "stale_review_due_count": len(stale_assets),
            "unresolved_conflicts_count": len(conflicted_assets),
            "orphan_assets_count": len(orphan_assets),
            "l3_confidential_count": len(l3_assets),
            "skill_ready_domains_count": sum(1 for d in skill_ready_domains if d["ready_for_business_skill"]),
        },
        "held_assets": inactive,
        "dependency_holds": holds,
        "expiring_assets": expiring,
        "stale_assets": sorted(stale_assets, key=lambda x: x["overdue_days"], reverse=True),
        "conflicted_assets": conflicted_assets,
        "orphan_assets": orphan_assets,
        "l3_assets": l3_assets,
        "domain_skill_readiness": skill_ready_domains,
    }

    (val_dir / "vault_health_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    md_lines = [
        f"# {company_name} — 数据资产库保鲜与健康体检报告",
        "",
        f"- **体检基准日**：`{ref_date_str}` | **资产总数**：{len(assets)}（生效 {active_total} / 冲突 {len(conflicted_assets)} / 废止 {status_counts.get('deprecated', 0)}）",
        f"- **资产保鲜率**：`{freshness_pct}%` | **到期需复核**：{len(stale_assets)} 条 | **孤岛资产**：{len(orphan_assets)} 条 | **L3 机密资产**：{len(l3_assets)} 条",
        "",
        "## 1. 到期需复核清单（Stale / Review Due）",
    ]
    if stale_assets:
        md_lines += ["| 资产ID | 类型 | 业务域 | 生效日期 | 超期天数 | 负责人 | 标题 |", "|---|---|---|---|---|---|---|"]
        for s in report["stale_assets"]:
            md_lines.append(
                f"| `{s['asset_id']}` | `{s['type']}` | `{s['domain']}` | `{s['valid_from']}` | +{s['overdue_days']}d | {s['owner']} | {s['title']} |"
            )
    else:
        md_lines.append("当前所有生效资产均在保鲜周期内。")

    md_lines += ["", "## 2. 业务域可执行 Skill 成熟度评估（Business-Skill Readiness）"]
    if skill_ready_domains:
        md_lines += ["| 业务域 | 高置信非涉密资产数 | 涵盖原语 | 是否建议编译为业务 Skill |", "|---|---|---|---|"]
        for d in skill_ready_domains:
            flag = "✅ 推荐编译 (`--format business-skill`)" if d["ready_for_business_skill"] else "⏳ 待继续沉淀"
            md_lines.append(
                f"| `{d['domain']}` | {d['eligible_assets_count']} | `{', '.join(d['types_present'])}` | {flag} |"
            )
    else:
        md_lines.append("暂无满足条件的业务域。")

    if conflicted_assets:
        md_lines += ["", "## 3. 积压未裁决冲突提醒"]
        for c in conflicted_assets:
            md_lines.append(
                f"- `{c['asset_id']}` ↔ `{', '.join(c['conflicts_with'])}`（已挂起 {c['age_days']} 天）：{c['title']}"
            )

    if orphan_assets:
        md_lines += ["", "## 4. 孤岛资产（无关联边且仅单源佐证，建议补全关联或核查价值）"]
        for o in orphan_assets:
            md_lines.append(f"- `{o['asset_id']}` (`{o['type']}` / `{o['domain']}`): {o['title']}")

    md_lines += ["", "## 发布暂停与未来 30 天到期提醒", "",
                 f"暂停 {len(inactive)} 条，未来 30 天到期 {len(expiring)} 条。"]
    for item in inactive + expiring:
        reason = "即将到期" if "days_remaining" in item else LABELS[item["state"]]
        md_lines.append(f"- {item['asset_id']} · {reason} · {item['owner']} · 有效至 "
                        f"{item['valid_until'] or '未设置'} · {item['title']}")

    (val_dir / "vault_health_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Audit enterprise asset vault freshness, conflicts, orphans, and skill readiness.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--as-of", default="", help="Reference date YYYY-MM-DD (defaults to today UTC)")
    args = parser.parse_args()

    rep = audit_vault(Path(args.workspace), as_of=args.as_of)
    s = rep["summary"]
    print(
        f"[OK] Vault health audit ({rep['as_of_date']}) -> {Path(args.workspace) / 'validation' / 'vault_health_report.md'}\n"
        f"     Total={s['total_assets']} | Freshness={s['freshness_rate_pct']}% "
        f"| Stale={s['stale_review_due_count']} | Conflicts={s['unresolved_conflicts_count']} "
        f"| Orphans={s['orphan_assets_count']} | SkillReadyDomains={s['skill_ready_domains_count']}"
    )


if __name__ == "__main__":
    main()
