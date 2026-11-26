"""Weekly mixed sessions: unsolved problems from topics you've already covered,
in random order, with the topic hidden until you've logged the attempt.

Rules:
  * Offered from week `mixed_start_week` (default 3). Week 1 starts on the day
    of your first logged attempt.
  * At most one session per calendar week (Monday to Sunday).
  * A session that isn't finished is offered to continue, never replaced. You
    can skip its remaining problems to close it.
  * "Covered" topic: every problem the plan has queued so far in that topic
    (the non-deferred problems of the phases up to the current one) is done.
  * Candidates: unattempted problems from the active plan in covered topics,
    Easy and Medium first. Hards only fill in when there aren't enough.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from typing import Collection, Mapping, Sequence

from .catalog import Catalog, Plan, Problem
from .plan import covered_topics as _covered, phase_problems, plan_problems, sort_key

NOT_STARTED, NOT_YET, DUE, IN_PROGRESS, DONE_THIS_WEEK, NO_CANDIDATES = (
    "not_started", "not_yet", "due", "in_progress", "done_this_week", "no_candidates")


def practice_week(first_day: date | None, today: date) -> int | None:
    """1 for the first 7 days after your first attempt, 2 for the next 7, ..."""
    if first_day is None:
        return None
    return (today - first_day).days // 7 + 1


def same_week(a: date, b: date) -> bool:
    return a.isocalendar()[:2] == b.isocalendar()[:2]


def covered_topics(plan: Plan, catalog: Catalog, done_ids: Collection[str], phase_index: int) -> set[str]:
    queued = [p for ph in plan.phases[: phase_index + 1] for p in phase_problems(plan, ph, catalog)]
    return _covered(queued, done_ids)


def candidates(plan: Plan, catalog: Catalog, done_ids: Collection[str], covered: Collection[str]) -> list[Problem]:
    """Unattempted plan problems in covered topics, non-Hards first (each group in study order)."""
    key = sort_key(plan, catalog)
    pool = [p for p in plan_problems(plan, catalog) if p.topic in covered and p.id not in done_ids]
    return sorted(pool, key=lambda p: (p.difficulty == "Hard", key(p)))


def pick(cands: Sequence[Problem], count: int, rng: random.Random) -> list[Problem]:
    """Choose `count` problems, preferring non-Hards and spreading across topics, then shuffle."""
    easier = [p for p in cands if p.difficulty != "Hard"]
    hards = [p for p in cands if p.difficulty == "Hard"]
    chosen: list[Problem] = []
    for group in (easier, hards):
        group = list(group)
        rng.shuffle(group)
        # one per topic first, so a session mixes patterns where it can
        seen = {p.topic for p in chosen}
        for p in group:
            if len(chosen) < count and p.topic not in seen:
                chosen.append(p)
                seen.add(p.topic)
        for p in group:
            if len(chosen) < count and p not in chosen:
                chosen.append(p)
    rng.shuffle(chosen)
    return chosen


def session_done_ids(session, attempts: Mapping[str, Sequence]) -> set[str]:
    """Problems of this session that have an attempt logged in it."""
    return {pid for pid in session.problem_ids
            if any(getattr(a, "mixed_session_id", None) == session.id for a in attempts.get(pid, []))}


def is_complete(session, attempts: Mapping[str, Sequence]) -> bool:
    return session.closed or session_done_ids(session, attempts) >= set(session.problem_ids)


@dataclass(frozen=True)
class MixedStatus:
    state: str
    week: int | None
    start_week: int
    session: object | None = None   # the unfinished session, for IN_PROGRESS


def status(
    sessions: Sequence,
    attempts: Mapping[str, Sequence],
    today: date,
    start_week: int,
    n_candidates: int,
) -> MixedStatus:
    days = [a.practice_date for atts in attempts.values() for a in atts]
    week = practice_week(min(days) if days else None, today)
    for s in sessions:
        if not is_complete(s, attempts):
            return MixedStatus(IN_PROGRESS, week, start_week, s)
    if week is None:
        return MixedStatus(NOT_STARTED, None, start_week)
    if week < start_week:
        return MixedStatus(NOT_YET, week, start_week)
    if any(same_week(s.created_on, today) for s in sessions):
        return MixedStatus(DONE_THIS_WEEK, week, start_week)
    if n_candidates == 0:
        return MixedStatus(NO_CANDIDATES, week, start_week)
    return MixedStatus(DUE, week, start_week)
