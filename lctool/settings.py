"""Settings: defaults in code, overrides saved in SQLite (the settings table).

Change them on the Settings page, or from the terminal:
    ./run.sh set daily_new_goal 2
A setting that equals its default isn't stored, so it follows future default changes.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Mapping

from . import db
from .scheduler import DEFAULT_INTERVALS, validate_intervals

DEFAULTS: dict[str, Any] = {
    "active_plan": "blind75-then-neetcode150",
    "forced_phase": None,          # phase id to stay in, or None to advance automatically
    "focus_topic": None,           # topic picked from "weakest topics", or None
    "daily_new_goal": 3,           # new problems per day
    "resolve_cap": 3,              # max re-solves shown per day; the rest roll over
    "intervals_days": list(DEFAULT_INTERVALS),
    "timer_minutes": {"understand": 5, "attempt": 25, "recode": 15},
    "mixed_start_week": 3,         # weekly mixed sessions start from this week
    "mixed_problem_count": 3,
    "topic_order": None,           # list of topics, or None to use the plan's order
    "hards": None,                 # "defer" | "include" | "off", or None to use the plan's value
}

TIMER_STEPS = ("understand", "attempt", "recode")

# name: (low, high) for whole-number settings
RANGES = {
    "daily_new_goal": (1, 20),
    "resolve_cap": (1, 50),
    "mixed_start_week": (1, 52),
    "mixed_problem_count": (1, 6),
}
TIMER_RANGE = (1, 120)
MAX_INTERVAL_DAYS = 365


def load(conn: sqlite3.Connection) -> dict[str, Any]:
    out = json.loads(json.dumps(DEFAULTS))  # deep copy
    for row in conn.execute("SELECT key FROM settings"):
        if row["key"] in DEFAULTS:
            out[row["key"]] = db.get_setting(conn, row["key"])
    return out


def save(conn: sqlite3.Connection, key: str, value: Any) -> None:
    if key not in DEFAULTS:
        raise KeyError(f"unknown setting {key!r}; known: {', '.join(DEFAULTS)}")
    if value == DEFAULTS[key]:
        db.delete_setting(conn, key)
    else:
        db.set_setting(conn, key, value)


def reset(conn: sqlite3.Connection, keep: tuple[str, ...] = ("focus_topic",)) -> None:
    """Back to the defaults, except the keys in `keep`."""
    for key in DEFAULTS:
        if key not in keep:
            db.delete_setting(conn, key)


def _whole(raw: str, label: str, lo: int, hi: int, errors: list[str]) -> int | None:
    try:
        v = int(str(raw).strip())
    except ValueError:
        errors.append(f"{label} must be a whole number.")
        return None
    if not lo <= v <= hi:
        errors.append(f"{label} must be between {lo} and {hi}.")
        return None
    return v


LABELS = {
    "daily_new_goal": "New problems per day",
    "resolve_cap": "Re-solves per day",
    "mixed_start_week": "Mixed sessions start in week",
    "mixed_problem_count": "Problems per mixed session",
}


def from_form(form: Mapping[str, str], plans: Mapping, topics: list[str]) -> tuple[dict[str, Any], list[str]]:
    """Parse and check the Settings form. Returns (values, errors).

    `plans` maps plan id -> Plan; `topics` is every topic in the data.
    Nothing is saved when there are errors.
    """
    errors: list[str] = []
    out: dict[str, Any] = {}

    for key, (lo, hi) in RANGES.items():
        if key in form:
            v = _whole(form[key], LABELS[key], lo, hi, errors)
            if v is not None:
                out[key] = v

    if "intervals_days" in form:
        parts = [x for x in str(form["intervals_days"]).replace(",", " ").split() if x]
        try:
            ivs = list(validate_intervals([int(x) for x in parts]))
            if max(ivs) > MAX_INTERVAL_DAYS or len(ivs) > 8:
                raise ValueError
            out["intervals_days"] = ivs
        except ValueError:
            errors.append(f"Re-solve intervals must be 1 to 8 whole numbers of days (1–{MAX_INTERVAL_DAYS}), like \"2, 7\".")

    if any(f"timer_{s}" in form for s in TIMER_STEPS):
        mins = {}
        for s in TIMER_STEPS:
            v = _whole(form.get(f"timer_{s}", ""), f"{s.title()} minutes", *TIMER_RANGE, errors)
            if v is not None:
                mins[s] = v
        if len(mins) == len(TIMER_STEPS):
            out["timer_minutes"] = mins

    plan = None
    if "active_plan" in form:
        plan = plans.get(form["active_plan"])
        if plan is None:
            errors.append("Unknown study plan.")
        else:
            out["active_plan"] = plan.id

    if "forced_phase" in form and plan is not None:
        fp = form["forced_phase"] or None
        if fp is not None and fp not in {ph.id for ph in plan.phases}:
            fp = None  # a phase of another plan: go back to automatic
        out["forced_phase"] = fp

    if "hards" in form:
        h = form["hards"] or None
        if h not in (None, "defer", "include", "off"):
            errors.append("Unknown Hards setting.")
        else:
            out["hards"] = h

    if form.get("topic_order_reset"):
        out["topic_order"] = None
    elif form.get("topic_order"):
        try:
            order = json.loads(form["topic_order"])
            if not isinstance(order, list) or not all(isinstance(t, str) for t in order):
                raise ValueError
        except ValueError:
            errors.append("Topic order didn't come through. Reload the page and try again.")
        else:
            known = [t for t in dict.fromkeys(order) if t in topics]
            if plan is not None:
                # the order you'd get with no override: the plan's, then other topics
                base = [t for t in plan.topic_order if t in topics]
                base += [t for t in topics if t not in base]
                known += [t for t in topics if t not in known]
                out["topic_order"] = None if known == base else known
            else:
                out["topic_order"] = known

    return out, errors
