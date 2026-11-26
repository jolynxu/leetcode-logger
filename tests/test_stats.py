from dataclasses import dataclass
from datetime import date, timedelta

from lctool.stats import (
    headline, list_meters, notes_by_topic, pattern_stats, phase_meters, resolve_stats,
    topic_rows, weakest_topics,
)
from lctool.today import review_states

D0 = date(2026, 4, 1)
IV = [2, 7]


def d(n):
    return D0 + timedelta(days=n)


@dataclass
class A:
    practice_date: date
    outcome: str
    note: str = ""
    time_complexity: str = ""
    space_complexity: str = ""
    source: str = "today"
    pattern_correct: bool | None = None


def test_topic_rows_split_first_try_and_help_rate(small_catalog):
    plan = small_catalog.plans["p"]
    from lctool.plan import plan_problems, topic_order
    atts = {
        "t1-easy": [A(D0, "alone")],
        "t1-med": [A(D0, "watched"), A(d(2), "alone")],       # help first, then cold
        "t2-easy": [A(D0, "hints")],
    }
    rows = topic_rows(plan_problems(plan, small_catalog), topic_order(plan, small_catalog),
                      atts, review_states(atts, IV), d(2))
    t1 = next(r for r in rows if r.topic == "T1")
    assert (t1.total, t1.done, t1.alone_first, t1.helped_first) == (4, 2, 1, 1)
    assert (t1.attempts, t1.help_attempts) == (3, 1)
    assert round(t1.help_rate, 3) == 0.333
    t2 = next(r for r in rows if r.topic == "T2")
    assert t2.due == 1 and t2.help_rate == 1.0
    assert [r.topic for r in rows] == ["T1", "T2", "T3"]


def test_weakest_topics_ranked_by_help_rate_and_need_enough_attempts(small_catalog):
    plan = small_catalog.plans["p"]
    from lctool.plan import plan_problems, topic_order
    atts = {
        "t1-easy": [A(D0, "alone")], "t1-med": [A(D0, "hints")],          # T1: 50%
        "t2-easy": [A(D0, "watched")], "t2-b-only": [A(D0, "hints")],     # T2: 100%
        "t3-hard": [A(D0, "watched")],                                   # T3: 1 attempt, not judged
    }
    rows = topic_rows(plan_problems(plan, small_catalog), topic_order(plan, small_catalog), atts, {}, D0)
    assert [r.topic for r in weakest_topics(rows)] == ["T2", "T1"]


def test_list_and_phase_meters_share_progress(small_catalog):
    done = {"t1-easy", "t1-b-only", "t1-hard"}
    lists = {m.label: (m.done, m.total) for m in list_meters(small_catalog, done)}
    assert lists == {"List A": (2, 5), "List B": (3, 8)}
    phases = phase_meters(small_catalog.plans["p"], small_catalog, done)
    assert [(m.label, m.done, m.total) for m in phases] == [
        ("Phase 1", 1, 3), ("Phase 2", 1, 2), ("Hard pool", 1, 3)]


def test_resolve_stats():
    atts = {
        "a": [A(D0, "watched"), A(d(2), "alone"), A(d(9), "alone")],   # 2 re-solves, both ok -> pool
        "b": [A(D0, "hints"), A(d(2), "watched")],                     # 1 re-solve, failed -> due d(4)
        "c": [A(D0, "alone")],                                         # never queued
        "e": [A(d(3), "hints")],                                       # scheduled d(5)
    }
    st = resolve_stats(atts, IV, d(4))
    assert (st.attempts, st.successes) == (3, 2)
    assert round(st.success_rate, 3) == 0.667
    assert (st.due, st.scheduled, st.pool) == (1, 1, 1)
    assert st.by_step == {"Re-solve 1 (2-day)": [1, 2], "Re-solve 2 (7-day)": [1, 1]}


def test_resolve_stats_empty():
    st = resolve_stats({}, IV, D0)
    assert st.success_rate is None and st.attempts == 0


def test_pattern_stats():
    atts = {"a": [A(D0, "alone", pattern_correct=True)], "b": [A(D0, "hints", pattern_correct=False), A(d(1), "alone")]}
    ps = pattern_stats(atts)
    assert (ps.guesses, ps.correct, ps.accuracy) == (2, 1, 0.5)
    assert pattern_stats({}).accuracy is None


def test_headline():
    atts = {"x": [A(D0, "alone"), A(d(1), "hints")], "y": [A(D0, "watched")]}

    class P:
        def __init__(self, id): self.id = id
    h = headline([P("x"), P("y"), P("z")], atts)
    assert (h.done, h.total, h.alone_first, h.practice_days) == (2, 3, 1, 2)


def test_notes_grouped_latest_first_and_deduped(small_catalog):
    plan = small_catalog.plans["p"]
    atts = {
        "t1-med": [A(D0, "watched", note="old idea"), A(d(2), "alone", note="better idea", time_complexity="O(n)"),
                   A(d(9), "alone", note="better idea")],
        "t1-easy": [A(D0, "alone", note="hashmap")],
        "t2-easy": [A(D0, "hints", note="two pointers", space_complexity="O(1)")],
        "deleted": [A(D0, "alone", note="ignored")],
    }
    groups = notes_by_topic(small_catalog, plan, atts)
    assert [t for t, _ in groups] == ["T1", "T2"]
    t1 = groups[0][1]
    assert [e.problem.id for e in t1] == ["t1-easy", "t1-med"]  # study order
    med = t1[1]
    assert med.note == "better idea" and med.older == ["old idea"]
    assert (med.first_outcome, med.last_outcome, med.attempts) == ("watched", "alone", 3)
    assert med.time_complexity == "O(n)"
    assert groups[1][1][0].space_complexity == "O(1)"
