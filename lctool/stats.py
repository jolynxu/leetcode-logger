"""Progress numbers and the notes review sheet. Pure functions over catalog + attempts.

Definitions:
  done            : the problem has at least one attempt (from any list or entry point)
  alone first try : the first attempt's outcome was "alone"
  needed help     : the first attempt was "hints" or "watched"
  help rate       : share of ALL attempts in a topic that were not solved alone
                    (re-solves included). This is the "how often I needed help" measure.
  re-solve attempt: an attempt made while the problem was already in the re-solve
                    schedule or the interview pool. It succeeds if solved alone.
  streak          : consecutive days with at least one logged attempt. Today
                    not being logged yet doesn't break it until the day is over.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Mapping, Sequence

from .catalog import Catalog, Plan, Problem
from .plan import phase_problems, plan_problems, sort_key, topic_order
from .scheduler import ALONE, ReviewState, is_due, next_state


def _pct(n: int, d: int) -> float | None:
    return None if d == 0 else n / d


# ---- per topic --------------------------------------------------------------

@dataclass
class TopicRow:
    topic: str
    total: int = 0
    done: int = 0
    alone_first: int = 0
    helped_first: int = 0
    attempts: int = 0
    help_attempts: int = 0
    due: int = 0

    @property
    def help_rate(self) -> float | None:
        return _pct(self.help_attempts, self.attempts)


def topic_rows(
    problems: Iterable[Problem],
    order: Sequence[str],
    attempts: Mapping[str, Sequence],
    states: Mapping[str, ReviewState | None],
    today: date,
) -> list[TopicRow]:
    rows = {t: TopicRow(t) for t in order}
    for p in problems:
        r = rows.setdefault(p.topic, TopicRow(p.topic))
        r.total += 1
        atts = attempts.get(p.id) or []
        if not atts:
            continue
        r.done += 1
        if atts[0].outcome == ALONE:
            r.alone_first += 1
        else:
            r.helped_first += 1
        r.attempts += len(atts)
        r.help_attempts += sum(a.outcome != ALONE for a in atts)
        if is_due(states.get(p.id), today):
            r.due += 1
    return [r for r in rows.values() if r.total]


def weakest_topics(rows: Iterable[TopicRow], min_attempts: int = 2) -> list[TopicRow]:
    """Topics ranked by help rate (highest first). Topics with too few attempts to judge are left out."""
    judged = [r for r in rows if r.attempts >= min_attempts]
    return sorted(judged, key=lambda r: (-(r.help_rate or 0), -r.help_attempts, r.topic))


# ---- per list / per phase ---------------------------------------------------

@dataclass
class Meter:
    label: str
    done: int
    total: int
    note: str = ""

    @property
    def ratio(self) -> float:
        return 0.0 if self.total == 0 else self.done / self.total


def list_meters(catalog: Catalog, done_ids: set[str]) -> list[Meter]:
    out = []
    for lst in catalog.lists.values():
        probs = catalog.in_list(lst.id)
        out.append(Meter(lst.name, sum(p.id in done_ids for p in probs), len(probs)))
    return out


def phase_meters(plan: Plan, catalog: Catalog, done_ids: set[str]) -> list[Meter]:
    out = []
    for ph in plan.phases:
        probs = phase_problems(plan, ph, catalog)
        out.append(Meter(ph.name, sum(p.id in done_ids for p in probs), len(probs)))
    if plan.hards == "defer":
        hards = [p for p in plan_problems(plan, catalog) if p.difficulty == "Hard"]
        out.append(Meter("Hard pool", sum(p.id in done_ids for p in hards), len(hards), "optional"))
    return out


# ---- re-solves --------------------------------------------------------------

@dataclass
class ResolveStats:
    due: int = 0
    scheduled: int = 0
    pool: int = 0
    attempts: int = 0
    successes: int = 0
    by_step: dict[str, list[int]] = field(default_factory=dict)  # label -> [successes, attempts]

    @property
    def success_rate(self) -> float | None:
        return _pct(self.successes, self.attempts)


def _step_label(state: ReviewState, intervals: Sequence[int]) -> str:
    if state.in_pool:
        return "Interview pool"
    return f"Re-solve {state.step + 1} ({intervals[state.step]}-day)"


def resolve_stats(attempts: Mapping[str, Sequence], intervals: Sequence[int], today: date) -> ResolveStats:
    st = ResolveStats()
    for atts in attempts.values():
        state = None
        for a in atts:
            if state is not None:
                st.attempts += 1
                ok = a.outcome == ALONE
                st.successes += ok
                bucket = st.by_step.setdefault(_step_label(state, intervals), [0, 0])
                bucket[0] += ok
                bucket[1] += 1
            state = next_state(state, a.outcome, a.practice_date, intervals)
        if state is None:
            continue
        if state.in_pool:
            st.pool += 1
        elif is_due(state, today):
            st.due += 1
        else:
            st.scheduled += 1
    return st


# ---- pattern recognition (mixed sessions) -----------------------------------

@dataclass
class PatternStats:
    guesses: int = 0
    correct: int = 0

    @property
    def accuracy(self) -> float | None:
        return _pct(self.correct, self.guesses)


def pattern_stats(attempts: Mapping[str, Sequence]) -> PatternStats:
    ps = PatternStats()
    for atts in attempts.values():
        for a in atts:
            if getattr(a, "pattern_correct", None) is not None:
                ps.guesses += 1
                ps.correct += bool(a.pattern_correct)
    return ps


# ---- headline numbers -------------------------------------------------------

@dataclass
class Headline:
    done: int
    total: int
    alone_first: int
    practice_days: int


def headline(problems: Iterable[Problem], attempts: Mapping[str, Sequence]) -> Headline:
    probs = list(problems)
    done = [p for p in probs if attempts.get(p.id)]
    days = {a.practice_date for atts in attempts.values() for a in atts}
    return Headline(
        done=len(done), total=len(probs),
        alone_first=sum(attempts[p.id][0].outcome == ALONE for p in done),
        practice_days=len(days),
    )


# ---- streak -------------------------------------------------------------------

@dataclass(frozen=True)
class Streak:
    current: int          # days in a row, ending today (or yesterday if today isn't logged yet)
    longest: int
    today_done: bool
    days: int             # distinct days practiced, ever


def streak(days: Iterable[date], today: date) -> Streak:
    """Practice streak from the dates you logged attempts on. Dates after `today` are ignored."""
    ds = sorted({d for d in days if d <= today})
    longest = run = 0
    prev = None
    for d in ds:
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    today_done = bool(ds) and ds[-1] == today
    alive = bool(ds) and (today - ds[-1]).days <= 1
    return Streak(current=run if alive else 0, longest=longest, today_done=today_done, days=len(ds))


def attempt_days(attempts: Mapping[str, Sequence]) -> list[date]:
    return [a.practice_date for atts in attempts.values() for a in atts]


# ---- notes review sheet -----------------------------------------------------

@dataclass
class NoteEntry:
    problem: Problem
    note: str                 # latest non-empty note
    older: list[str]          # earlier distinct notes, newest first
    first_outcome: str
    last_outcome: str
    time_complexity: str
    space_complexity: str
    last_date: date
    attempts: int


def notes_by_topic(catalog: Catalog, plan: Plan, attempts: Mapping[str, Sequence]) -> list[tuple[str, list[NoteEntry]]]:
    """One entry per attempted problem, grouped by topic in plan order, problems in study order."""
    key = sort_key(plan, catalog)
    groups: dict[str, list[NoteEntry]] = {t: [] for t in topic_order(plan, catalog)}
    for pid, atts in attempts.items():
        p = catalog.problems.get(pid)
        if p is None or not atts:
            continue
        notes = [a.note for a in reversed(atts) if a.note]
        distinct = list(dict.fromkeys(notes))
        latest_cx = next((a for a in reversed(atts) if a.time_complexity or a.space_complexity), None)
        groups.setdefault(p.topic, []).append(NoteEntry(
            problem=p,
            note=distinct[0] if distinct else "",
            older=distinct[1:],
            first_outcome=atts[0].outcome,
            last_outcome=atts[-1].outcome,
            time_complexity=latest_cx.time_complexity if latest_cx else "",
            space_complexity=latest_cx.space_complexity if latest_cx else "",
            last_date=atts[-1].practice_date,
            attempts=len(atts),
        ))
    return [(t, sorted(es, key=lambda e: key(e.problem))) for t, es in groups.items() if es]
