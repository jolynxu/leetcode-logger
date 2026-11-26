"""Builds the daily "Today" queue, plus per-problem status for Browse.

These are pure functions: they take the catalog, the plan, the attempt history
and the settings, and return what to show. Nothing here touches the database.

Today:
  1. Due re-solves, oldest due date first, capped at `resolve_cap` per day.
     Re-solves already done today count against the cap; the rest roll over.
  2. Warm-ups (phases with warmups_per_topic): for each topic that hasn't been
     started in this phase and has new problems today, already-done problems
     from warmup_lists in that topic. The ones you needed help on most come
     first. The current topic gets warmups_per_topic of them; other topics that
     today's new problems spill into get 1, so every topic still starts with a
     warm-up.
  3. New problems from the active phase, in plan order: the next unfinished
     topic, Easy then Medium. If that topic runs out, the next topic fills in.
     A focus topic you picked from "weakest topics" goes first. There are
     `daily_new_goal` per day, minus new problems already started today from
     anywhere, Browse included. Hards and mixed-session problems don't count.
  4. In phases with offer_hards, one optional Hard from topics covered in
     earlier phases (hard_priority_topics first). At most one per day.
  5. In phases with weak_topic_suggestions, your weakest topics that still have
     problems left (by help rate), to pick a focus topic from.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Mapping, Protocol, Sequence

from .catalog import Catalog, Plan, Problem
from .plan import (
    PhaseStatus, active_phase_index, covered_topics, hard_pool, phase_problems,
    phase_statuses, plan_problems, remaining_in_phase, sort_key, topic_order,
)
from .scheduler import ALONE, ReviewState, is_due, replay
from .stats import TopicRow, topic_rows, weakest_topics


class AttemptLike(Protocol):
    practice_date: date
    outcome: str
    source: str


Attempts = Mapping[str, Sequence[AttemptLike]]  # problem id -> attempts, oldest first


@dataclass(frozen=True)
class QueueItem:
    problem: Problem
    kind: str  # "resolve" | "warmup" | "new" | "hard"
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
    warmups: list[QueueItem] = field(default_factory=list)
    focus_topic: str | None = None
    weak_topics: list[TopicRow] = field(default_factory=list)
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
            elif not all(a.source == "mixed" for a in todays):
                new_done += 1
        elif _replay(before, intervals) is not None and not all(a.source == "warmup" for a in todays):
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
    remaining = remaining_in_phase(plan, phase, catalog, done_ids)
    focus = cfg.get("focus_topic")
    if focus and any(p.topic == focus for p in remaining):
        remaining = [p for p in remaining if p.topic == focus] + [p for p in remaining if p.topic != focus]
    else:
        focus = None
    new = [QueueItem(p, "new") for p in remaining[:slots]]
    topic = remaining[0].topic if remaining else None

    warmups = []
    if phase.warmups_per_topic and topic:
        topics_today = list(dict.fromkeys([topic, *(i.problem.topic for i in new)]))
        for i, t in enumerate(topics_today):
            limit = phase.warmups_per_topic if i == 0 else 1
            warmups += [QueueItem(p, "warmup", states.get(p.id)) for p in pick_warmups(
                plan, phase, catalog, known, t, set(due), limit)]

    weak = []
    if phase.weak_topic_suggestions:
        left = {p.topic for p in remaining}
        rows = topic_rows(plan_problems(plan, catalog), topic_order(plan, catalog), known, states, today)
        weak = [r for r in weakest_topics(rows) if r.topic in left][:3]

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
        topic=topic,
        resolves=resolves,
        resolves_overflow=len(due) - len(resolves),
        new=new,
        hard_offer=hard_offer,
        done_today=done_today,
        resolves_done_today=resolves_done,
        new_done_today=new_done,
        plan_complete=all(s.complete for s in statuses),
        warmups=warmups,
        focus_topic=focus,
        weak_topics=weak,
    )


def pick_warmups(plan: Plan, phase, catalog: Catalog, attempts: Attempts, topic: str,
                 exclude: set[str], limit: int | None = None) -> list[Problem]:
    """Warm-up re-solves for `topic` at the start of a phase's topic.

    None once the topic has started in this phase (any of its phase problems
    done) or once enough warm-ups for it have been logged.
    """
    in_phase = [p for p in phase_problems(plan, phase, catalog) if p.topic == topic]
    if any(attempts.get(p.id) for p in in_phase):
        return []
    lists = set(phase.warmup_lists)
    pool = [p for p in catalog.problems.values()
            if p.topic == topic and p.lists & lists and attempts.get(p.id)]
    warmed = {p.id for p in pool if any(a.source == "warmup" for a in attempts[p.id])}
    needed = phase.warmups_per_topic - len(warmed)
    if limit is not None:
        needed = min(needed, limit)
    if needed <= 0:
        return []
    key = sort_key(plan, catalog)

    def rank(p):
        atts = attempts[p.id]
        helped = sum(a.outcome != ALONE for a in atts)
        return (-helped, atts[-1].practice_date, key(p))

    return sorted((p for p in pool if p.id not in warmed and p.id not in exclude), key=rank)[:needed]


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
