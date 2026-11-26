import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from conftest import SMALL, default_plan, prob, write_data

from lctool.catalog import load_catalog_or_raise
from lctool.mixed import (
    DONE_THIS_WEEK, DUE, IN_PROGRESS, NO_CANDIDATES, NOT_STARTED, NOT_YET,
    candidates, covered_topics, is_complete, pick, practice_week, status,
)

D0 = date(2026, 3, 2)  # a Monday


def d(n):
    return D0 + timedelta(days=n)


@dataclass
class A:
    practice_date: date
    outcome: str = "alone"
    source: str = "today"
    mixed_session_id: int | None = None


@dataclass
class S:
    id: int
    created_on: date
    problem_ids: tuple
    closed: bool = False


def test_practice_week():
    assert practice_week(None, D0) is None
    assert practice_week(D0, D0) == 1
    assert practice_week(D0, d(6)) == 1
    assert practice_week(D0, d(7)) == 2
    assert practice_week(D0, d(14)) == 3


def test_status_progression():
    atts = {"x": [A(D0)]}
    assert status([], {}, D0, 3, 5).state == NOT_STARTED
    assert status([], atts, d(13), 3, 5).state == NOT_YET
    st = status([], atts, d(14), 3, 5)
    assert st.state == DUE and st.week == 3
    assert status([], atts, d(14), 3, 0).state == NO_CANDIDATES
    assert status([], atts, d(14), 1, 5).state == DUE  # configurable start week


def test_one_session_per_calendar_week():
    atts = {"x": [A(D0)], "y": [A(d(14), mixed_session_id=1)]}
    done = S(1, d(14), ("y",))               # Monday of week 3
    assert status([done], atts, d(18), 3, 5).state == DONE_THIS_WEEK   # Friday same week
    assert status([done], atts, d(21), 3, 5).state == DUE              # next Monday


def test_unfinished_session_is_in_progress_until_done_or_closed():
    atts = {"x": [A(D0)], "y": [A(d(14), mixed_session_id=1)]}
    s = S(1, d(14), ("y", "z"))
    st = status([s], atts, d(30), 3, 5)
    assert st.state == IN_PROGRESS and st.session is s
    assert not is_complete(s, atts)
    # an attempt of z outside the session doesn't count for it
    atts["z"] = [A(d(15))]
    assert not is_complete(s, atts)
    atts["z"].append(A(d(16), mixed_session_id=1))
    assert is_complete(s, atts)
    assert is_complete(S(2, d(14), ("q",), closed=True), {})


def test_covered_topics_and_candidates(small_catalog):
    plan = small_catalog.plans["p"]
    done = {"t1-easy", "t1-med"}                        # T1 finished in phase 1
    cov = covered_topics(plan, small_catalog, done, 0)
    assert cov == {"T1"}
    # unattempted plan problems in T1, non-Hard first
    assert [p.id for p in candidates(plan, small_catalog, done, cov)] == ["t1-b-only", "t1-hard"]


def test_pick_prefers_non_hards_spreads_topics_and_is_random(tmp_path):
    probs = [prob("a1", "T1", "Medium"), prob("a2", "T1", "Medium"), prob("b1", "T2", "Easy"),
             prob("c1", "T3", "Hard"), prob("c2", "T3", "Medium")]
    cat = load_catalog_or_raise(write_data(tmp_path, probs))
    cands = list(cat.problems.values())
    chosen = pick(cands, 3, random.Random(1))
    assert len(chosen) == 3
    assert {p.topic for p in chosen} == {"T1", "T2", "T3"}       # one per topic
    assert all(p.difficulty != "Hard" for p in chosen)            # c2, not c1
    orders = {tuple(p.id for p in pick(cands, 3, random.Random(seed))) for seed in range(10)}
    assert len(orders) > 1                                        # order is shuffled
    assert len(pick(cands[:1], 3, random.Random(0))) == 1         # fewer than asked is fine


def test_pick_uses_hards_only_to_fill():
    class P:
        def __init__(self, id, topic, difficulty):
            self.id, self.topic, self.difficulty = id, topic, difficulty
    cands = [P("e", "T1", "Easy"), P("h1", "T2", "Hard"), P("h2", "T3", "Hard")]
    chosen = pick(cands, 2, random.Random(0))
    assert "e" in {p.id for p in chosen} and len(chosen) == 2
