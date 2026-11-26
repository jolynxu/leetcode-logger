"""Study plan / phase logic: which problems a phase contains, in what order,
which phase is active, and the Hard pool.

These are pure functions. "Done" means the problem has at least one logged
attempt, from any list or entry point. Progress belongs to the problem, so a
problem done under one list counts as done in every list and phase that
includes it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Collection, Iterable

from .catalog import DIFFICULTY_RANK, Catalog, Phase, Plan, Problem


HARDS_MODES = ("defer", "include", "off")


def with_overrides(plan: Plan, topic_order: Iterable[str] | None = None, hards: str | None = None) -> Plan:
    """The plan with your Settings applied on top of data/plans.json.

    topic_order: replaces the plan's order (topics left out still come last).
    hards: "defer" (separate pool, offered in phases with offer_hards),
           "include" (queued after each topic's Mediums), or
           "off" (deferred and never offered). None keeps the plan's value.
    """
    if topic_order is not None:
        plan = replace(plan, topic_order=tuple(dict.fromkeys(topic_order)))
    if hards == "off":
        plan = replace(plan, hards="defer",
                       phases=tuple(replace(ph, offer_hards=False) for ph in plan.phases))
    elif hards in ("defer", "include"):
        plan = replace(plan, hards=hards)
    return plan


def topic_order(plan: Plan, catalog: Catalog) -> list[str]:
    """The plan's topic order, then any other topics in the data, in first-seen order."""
    extra = [t for t in catalog.topics() if t not in plan.topic_order]
    return [*plan.topic_order, *extra]


def sort_key(plan: Plan, catalog: Catalog):
    """Order: topic (plan order), then Easy < Medium < Hard, then data-file order."""
    rank = {t: i for i, t in enumerate(topic_order(plan, catalog))}
    return lambda p: (rank.get(p.topic, len(rank)), DIFFICULTY_RANK[p.difficulty], p.seq)


def _in_lists(p: Problem, include: Iterable[str], exclude: Iterable[str]) -> bool:
    return bool(p.lists & set(include)) and not (p.lists & set(exclude))


def phase_problems(plan: Plan, phase: Phase, catalog: Catalog) -> list[Problem]:
    """The problems a phase puts in the daily queue, in study order.

    With hards="defer", Hards are left out here and go to `hard_pool` instead.
    """
    probs = [
        p for p in catalog.problems.values()
        if _in_lists(p, phase.include_lists, phase.exclude_lists)
        and (plan.hards == "include" or p.difficulty != "Hard")
    ]
    return sorted(probs, key=sort_key(plan, catalog))


@dataclass(frozen=True)
class PhaseStatus:
    index: int
    phase: Phase
    done: int
    total: int

    @property
    def complete(self) -> bool:
        return self.done >= self.total


def phase_statuses(plan: Plan, catalog: Catalog, done_ids: Collection[str]) -> list[PhaseStatus]:
    out = []
    for i, ph in enumerate(plan.phases):
        probs = phase_problems(plan, ph, catalog)
        out.append(PhaseStatus(i, ph, sum(p.id in done_ids for p in probs), len(probs)))
    return out


def active_phase_index(
    plan: Plan,
    catalog: Catalog,
    done_ids: Collection[str],
    forced_phase_id: str | None = None,
) -> int:
    """The first phase with unfinished problems, unless a phase was picked by hand.

    If every phase is complete, this returns the last phase.
    """
    if forced_phase_id:
        for i, ph in enumerate(plan.phases):
            if ph.id == forced_phase_id:
                return i
    for st in phase_statuses(plan, catalog, done_ids):
        if not st.complete:
            return st.index
    return len(plan.phases) - 1


def remaining_in_phase(plan: Plan, phase: Phase, catalog: Catalog, done_ids: Collection[str]) -> list[Problem]:
    return [p for p in phase_problems(plan, phase, catalog) if p.id not in done_ids]


def next_topic(plan: Plan, phase: Phase, catalog: Catalog, done_ids: Collection[str]) -> str | None:
    """The first topic (in plan order) that still has unfinished problems in this phase."""
    remaining = remaining_in_phase(plan, phase, catalog, done_ids)
    return remaining[0].topic if remaining else None


def plan_problems(plan: Plan, catalog: Catalog) -> list[Problem]:
    """Every problem any phase of the plan touches, Hards included."""
    seen: dict[str, Problem] = {}
    for ph in plan.phases:
        for p in catalog.problems.values():
            if _in_lists(p, ph.include_lists, ph.exclude_lists):
                seen.setdefault(p.id, p)
    return sorted(seen.values(), key=sort_key(plan, catalog))


def hard_pool(
    plan: Plan,
    catalog: Catalog,
    done_ids: Collection[str],
    covered_topics: Collection[str] | None = None,
) -> list[Problem]:
    """Unfinished Hards from the whole plan (Blind 75 Hards included).

    Ordered with hard_priority_topics first (in the order given there), then
    the rest by topic order. If `covered_topics` is given, only Hards from
    those topics are returned.
    """
    if plan.hards == "include":
        return []
    base = sort_key(plan, catalog)
    prio = {t: i for i, t in enumerate(plan.hard_priority_topics)}
    hards = [
        p for p in plan_problems(plan, catalog)
        if p.difficulty == "Hard" and p.id not in done_ids
        and (covered_topics is None or p.topic in covered_topics)
    ]
    return sorted(hards, key=lambda p: (prio.get(p.topic, len(prio)), base(p)))


def covered_topics(problems: Iterable[Problem], done_ids: Collection[str]) -> set[str]:
    """Topics where every one of the given problems is done (topics with none are left out)."""
    by_topic: dict[str, bool] = {}
    for p in problems:
        by_topic[p.topic] = by_topic.get(p.topic, True) and p.id in done_ids
    return {t for t, all_done in by_topic.items() if all_done}


def list_progress(catalog: Catalog, list_id: str, done_ids: Collection[str]) -> tuple[int, int]:
    probs = catalog.in_list(list_id)
    return sum(p.id in done_ids for p in probs), len(probs)
