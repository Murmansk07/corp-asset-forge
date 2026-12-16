"""Shared UTC calendar rules for validation, reporting and publication."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from claim_checks import quantities

DEFAULT_REVIEW_CYCLES = {
    "FACT": 180, "SOP": 180, "PLAYBOOK": 180, "ENTITY": 180,
    "DECISION": 365, "PITFALL": 730,
}
LABELS = {
    "dependency_hold": "关联口径待复核",
    "current": "有效", "future": "未生效", "expired": "已失效", "withdrawn": "来源已撤回",
    "review_due": "待复核", "deprecated": "已废止", "conflicted": "待裁决", "draft": "草稿",
}


def today():
    return datetime.now(timezone.utc).date()


def parse_day(value, field):
    try:
        day = date.fromisoformat(str(value))
        if day.isoformat() == str(value):
            return day
    except ValueError:
        pass
    raise ValueError(f"Invalid {field}: expected YYYY-MM-DD")


def lifecycle(asset, as_of=None):
    """The end date is inclusive. Review status is separate from expiry."""
    now = as_of or today()
    start = parse_day(asset.get("valid_from"), "valid_from")
    end = parse_day(asset["valid_until"], "valid_until") if asset.get("valid_until") else None
    if end and end < start:
        raise ValueError("valid_until precedes valid_from")
    reviewed = parse_day(asset["reviewed_on"], "reviewed_on") if asset.get("reviewed_on") else None
    if reviewed and (reviewed < start or reviewed > today()):
        raise ValueError("reviewed_on must be between valid_from and today")
    cycle = asset.get("review_cycle_days", DEFAULT_REVIEW_CYCLES.get(asset.get("type"), 180))
    if type(cycle) is not int or cycle <= 0:
        raise ValueError("review_cycle_days must be a positive integer")
    try:
        due = (reviewed or start) + timedelta(days=cycle)
    except OverflowError as exc:
        raise ValueError("Review date exceeds supported range") from exc
    state = asset.get("status", "active")
    if state == "active":
        if asset.get("withdrawn_sources"):
            state = "withdrawn"
        elif now < start:
            state = "future"
        elif end and now > end:
            state = "expired"
        elif now > due:
            state = "review_due"
        else:
            state = "current"
    return {
        "state": state, "review_due": due.isoformat(), "valid_until": end.isoformat() if end else "",
        "age_days": max(0, (now - start).days), "overdue_days": max(0, (now - due).days),
        "review_cycle_days": cycle,
    }


def publication_state(asset, lock, as_of=None):
    state = lifecycle(asset, as_of)["state"]
    if state == "review_due" and not (lock.get("value_gate") or {}).get("block_overdue", False):
        return "current"
    return state


def dependency_holds(assets, lock, as_of=None):
    """Only flag direct references that reuse a suspended FACT's measured value."""
    inactive = {
        a["asset_id"]: set(quantities(str(a["summary"])))
        for a in assets if a["type"] == "FACT" and publication_state(a, lock, as_of) != "current"
    }
    holds = {}
    for asset in assets:
        refs = inactive.keys() & set(asset.get("related_assets") or [])
        if not refs or publication_state(asset, lock, as_of) != "current":
            continue
        values = set(quantities(f"{asset['summary']} {asset.get('_body', '')}"))
        matches = sorted(ref for ref in refs if values & inactive[ref])
        if matches:
            holds[asset["asset_id"]] = matches
    return holds
