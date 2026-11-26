"""Builds the daily "Today" queue, plus per-problem status for Browse.

These are pure functions: they take the catalog, the plan, the attempt history
and the settings, and return what to show. Nothing here touches the database.

Today:
  1. Due re-solves, oldest due date first, capped at `resolve_cap` per day.
     Re-solves already done today count against the cap; the rest roll over.
  2. New problems from the active phase, in plan order: the next unfinished
     topic, Easy then Medium. If that topic runs out, the next topic fills in.
     There are `daily_new_goal` per day, minus new problems already started
     today from anywhere, Browse included.
  3. In phases with offer_hards, one optional Hard from topics covered in
     earlier phases (hard_priority_topics first). At most one per day.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Mapping, Protocol, Sequence

from .catalog import Catalog, Plan, Problem
from .plan import (
    PhaseStatus, active_phase_index, covered_topics, hard_pool, next_topic,
    phase_problems, phase_statuses, remaining_in_phase, sort_key,
)
from .scheduler import ReviewState, is_due, replay


class AttemptLike(Protocol):
    practice_date: date
    outcome: str
    source: str


Attempts = Mapping[str, Sequence[AttemptLike]]  # problem id -> attempts, oldest first


@dataclass(frozen=True)
class QueueItem:
    problem: Problem
    kind: str  # "resolve" | "new" | "hard"
    state: ReviewState | None = None


@dataclass
class TodayQueue:
    today: date
    phase: PhaseStatus
    topic: str | None
    resolves: list[QueueItem] = field(default_factory=list)
    resolves_overflow: int = 0
    new: list[QueueItem] = field(default_factory=list)
    hard_offer: QueueItem | None = None
    done_today: list[tuple[Problem, AttemptLike]] = field(default_factory=list)
    resolves_done_today: int = 0
    new_done_today: int = 0
    plan_complete: bool = False


def _replay(atts: Sequence[AttemptLike], intervals) -> ReviewState | None:
    return replay(((a.practice_date, a.outcome) for a in atts), intervals)


def review_states(attempts: Attempts, intervals) -> dict[str, ReviewState | None]:
    return {pid: _replay(atts, intervals) for pid, atts in attempts.items()}


def build_today(
    catalog: Catalog,
    plan: Plan,
    attempts: Attempts,
    cfg: Mapping,
    today: date,
) -> TodayQueue:
    intervals = cfg["intervals_days"]
    known = {pid: atts for pid, atts in attempts.items() if pid in catalog.problems and atts}
    done_ids = set(known)
    states = review_states(known, intervals)

    # What was already done today?
    resolves_done = new_done = 0
    hard_done_today = False
    done_today: list[tuple[Problem, AttemptLike]] = []
    for pid, atts in known.items():
        todays = [a for a in atts if a.practice_date == today]
        if not todays:
            continue
        done_today += [(catalog.problems[pid], a) for a in todays]
        before = [a for a in atts if a.practice_date < today]
        if not before:
            if any(a.source == "hard" for a in todays):
                hard_done_today = True
            else:
                new_done += 1
        elif _replay(before, intervals) is not None:
            resolves_done += 1
    done_today.sort(key=lambda pa: getattr(pa[1], "id", 0) or 0)

    # 1. Re-solves
    key = sort_key(plan, catalog)
    due = sorted(
        (pid for pid, s in states.items() if is_due(s, today)),
        key=lambda pid: (states[pid].due, key(catalog.problems[pid])),
    )
    cap_left = max(0, int(cfg["resolve_cap"]) - resolves_done)
    resolves = [QueueItem(catalog.problems[pid], "resolve", states[pid]) for pid in due[:cap_left]]

    # 2. New problems from the active phase
    idx = active_phase_index(plan, catalog, done_ids, cfg.get("forced_phase"))
    statuses = phase_statuses(plan, catalog, done_ids)
    phase = plan.phases[idx]
    slots = max(0, int(cfg["daily_new_goal"]) - new_done)
    new = [QueueItem(p, "new") for p in remaining_in_phase(plan, phase, catalog, done_ids)[:slots]]

    # 3. Optional Hard
    hard_offer = None
    if phase.offer_hards and idx > 0 and not hard_done_today:
        earlier = [p for ph in plan.phases[:idx] for p in phase_problems(plan, ph, catalog)]
        pool = hard_pool(plan, catalog, done_ids, covered_topics(earlier, done_ids))
        if pool:
            hard_offer = QueueItem(pool[0], "hard")

    return TodayQueue(
        today=today,
        phase=statuses[idx],
        topic=next_topic(plan, phase, catalog, done_ids),
        resolves=resolves,
        resolves_overflow=len(due) - len(resolves),
        new=new,
        hard_offer=hard_offer,
        done_today=done_today,
        resolves_done_today=resolves_done,
        new_done_today=new_done,
        plan_complete=all(s.complete for s in statuses),
    )


# ---- status for Browse / problem page ------------------------------------

NEW, DUE, SCHEDULED, POOL, SOLVED = "new", "due", "scheduled", "pool", "solved"
STATUSES = (NEW, DUE, SCHEDULED, POOL, SOLVED)


def problem_status(state: ReviewState | None, attempted: bool, today: date) -> str:
    if not attempted:
        return NEW
    if state is None:
        return SOLVED
    if state.in_pool:
        return POOL
    return DUE if is_due(state, today) else SCHEDULED
