"""Explicit decisions for staged knowledge cards. No automatic conflict resolution."""
from __future__ import annotations

import json
from pathlib import Path

from claim_checks import quantities
from common import dump_yaml_frontmatter, parse_frontmatter
from lifecycle import today
from validate_assets import ASSET_ID_RE


def read_cards(folder: Path):
    cards = {}
    for path in sorted(folder.glob("*.md")):
        meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        if not ASSET_ID_RE.fullmatch(path.stem) or path.stem != meta.get("asset_id"):
            raise ValueError(f"Invalid asset ID in {path.name}")
        cards[path.stem] = (meta, body)
    return cards


def apply_actions(root: Path, delta: Path, actions: list):
    """Apply to a disposable build directory. Validate the whole result before publishing."""
    ir = root / "assets/ir"
    manifest = root / "staging/source_manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    sources = {s["source_id"]: s for s in data["sources"]}
    cards = read_cards(ir)
    pending = read_cards(delta)
    changed = set()
    withdrawn = set()
    if not isinstance(actions, list):
        raise ValueError("actions must be a JSON array")
    for action in actions:
        op = action["op"].upper()
        key = action["id"]
        if not str(action.get("reason") or "").strip():
            raise ValueError(f"{op} {key} requires a reason")
        if op == "WITHDRAW":
            if key not in sources or sources[key].get("withdrawn_at"):
                raise ValueError(f"Unknown or withdrawn source: {key}")
            sources[key]["withdrawn_at"] = today().isoformat()
            withdrawn.add(key)
            continue
        if op in ("REVIEW", "DEPRECATE"):
            if key not in cards or cards[key][0]["status"] != "active":
                raise ValueError(f"Expected active card: {key}")
            meta = cards[key][0]
            if op == "DEPRECATE":
                meta["status"] = "deprecated"
            else:
                if meta.get("withdrawn_sources"):
                    raise ValueError(f"Replace withdrawn evidence for {key} before review")
                meta["reviewed_on"] = today().isoformat()
                if "valid_until" in action:
                    if not action["valid_until"]:
                        raise ValueError("Provide a new explicit validity date")
                    meta["valid_until"] = action["valid_until"]
            changed.add(key)
            continue
        if op not in ("CREATE", "MERGE", "SUPERSEDE", "CONFLICT"):
            raise ValueError(f"Unknown operation: {op}")
        if key not in pending or key in cards:
            raise ValueError(f"Expected an unused candidate ID: {key}")
        new, body = pending.pop(key)
        if new.get("status") not in ("draft", "active"):
            raise ValueError(f"Invalid candidate status: {key}")
        if new.get("supersedes") or new.get("conflicts_with"):
            raise ValueError(f"Use the plan to declare replacements and conflicts: {key}")
        new["status"] = "active"
        if op != "CREATE":
            target = action["target"]
            if target not in cards or cards[target][0]["status"] != "active":
                raise ValueError(f"Expected active target: {target}")
            old, _ = cards[target]
            if op in ("MERGE", "SUPERSEDE") and (old["type"], old["domain"]) != (new["type"], new["domain"]):
                raise ValueError("Cannot merge or replace cards across types or domains")
            changed.add(target)
            if op == "MERGE":
                # Evidence-only merge keeps the established ID, policy and reviewed text.
                if old["type"] == "FACT" and set(quantities(old["summary"])) != set(quantities(new["summary"])):
                    raise ValueError("Different FACT values require SUPERSEDE or CONFLICT")
                if old.get("withdrawn_sources") or new["confidentiality"] > old["confidentiality"]:
                    raise ValueError("Use a reviewed replacement for withdrawn or higher-level evidence")
                for ev in new["evidence"]:
                    if ev not in old["evidence"]:
                        old["evidence"].append(ev)
                continue
            if op == "SUPERSEDE":
                old["status"] = "deprecated"
                new["supersedes"] = [target]
            else:
                for card, peer in ((new, target), (old, key)):
                    card["status"] = "conflicted"
                    card["conflicts_with"] = [peer]
                    card["conflict_note"] = action["reason"]
        cards[key] = new, body
        changed.add(key)

    if pending:
        raise ValueError(f"Candidates without decisions: {sorted(pending)}")
    if withdrawn:
        manifest.write_bytes(json.dumps(data, ensure_ascii=False, indent=2).encode())
        for aid, (card, _) in cards.items():
            cited = {ev["source_id"] for ev in card.get("evidence", [])}
            if cited & withdrawn:
                card["withdrawn_sources"] = sorted((cited & withdrawn) | set(card.get("withdrawn_sources", [])))
                changed.add(aid)
    for aid in changed:
        meta, body = cards[aid]
        (ir / (aid + ".md")).write_bytes((dump_yaml_frontmatter(meta) + "\n" + body.lstrip("\n")).encode())
