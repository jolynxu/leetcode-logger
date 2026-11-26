from dataclasses import dataclass
from datetime import date, timedelta

import pytest
from conftest import SMALL, default_plan, prob, write_data

from lctool.catalog import load_catalog_or_raise
from lctool.settings import DEFAULTS
from lctool.today import DUE, NEW, POOL, SCHEDULED, SOLVED, build_today, problem_status
from lctool.scheduler import ReviewState

D0 = date(2026, 3, 1)


def d(n):
    return D0 + timedelta(days=n)


@dataclass
class A:
    practice_date: date
    outcome: str
    source: str = "today"
    id: int = 0


def cfg(**over):
    return {**DEFAULTS, **over}


def ids(items):
    return [i.problem.id for i in items]


@pytest.fixture
def cat(small_catalog):
    return small_catalog


@pytest.fixture
def plan(cat):
    return cat.plans["p"]


def test_fresh_start_gives_first_problems_in_order(cat, plan):
    q = build_today(cat, plan, {}, cfg(daily_new_goal=2), D0)
    assert q.resolves == []
    assert ids(q.new) == ["t1-easy", "t1-med"]
    assert q.topic == "T1" and q.phase.index == 0


def test_new_spills_into_next_topic(cat, plan):
    q = build_today(cat, plan, {}, cfg(daily_new_goal=3), D0)
    assert ids(q.new) == ["t1-easy", "t1-med", "t2-easy"]


def test_due_resolves_come_first_oldest_due_first(cat, plan):
    atts = {
        "t1-med": [A(D0, "watched")],        # due d(2)
        "t1-easy": [A(d(-1), "hints")],      # due d(1)
    }
    q = build_today(cat, plan, atts, cfg(), d(3))
    assert ids(q.resolves) == ["t1-easy", "t1-med"]
    assert all(i.kind == "resolve" for i in q.resolves)


def test_not_yet_due_is_not_shown(cat, plan):
    q = build_today(cat, plan, {"t1-easy": [A(D0, "watched")]}, cfg(), d(1))
    assert q.resolves == []


def test_resolve_cap_and_rollover(cat, plan):
    atts = {pid: [A(D0, "watched")] for pid in ["t1-easy", "t1-med", "t2-easy", "t1-b-only"]}
    q = build_today(cat, plan, atts, cfg(resolve_cap=3), d(5))
    assert len(q.resolves) == 3 and q.resolves_overflow == 1


def test_resolves_done_today_count_against_cap(cat, plan):
    atts = {pid: [A(D0, "watched")] for pid in ["t1-easy", "t1-med", "t2-easy"]}
    atts["t1-easy"].append(A(d(5), "alone"))  # re-solved today
    q = build_today(cat, plan, atts, cfg(resolve_cap=2), d(5))
    assert q.resolves_done_today == 1
    assert len(q.resolves) == 1 and q.resolves_overflow == 1


def test_failed_resolve_today_is_not_shown_again_today(cat, plan):
    atts = {"t1-easy": [A(D0, "watched"), A(d(2), "hints")]}
    q = build_today(cat, plan, atts, cfg(), d(2))
    assert q.resolves == [] and q.resolves_done_today == 1


def test_new_done_today_reduces_new_slots(cat, plan):
    atts = {"t1-easy": [A(D0, "alone")]}
    q = build_today(cat, plan, atts, cfg(daily_new_goal=2), D0)
    assert q.new_done_today == 1
    assert ids(q.new) == ["t1-med"]


def test_new_problem_started_from_browse_counts_toward_goal(cat, plan):
    atts = {"t2-b-only": [A(D0, "alone", source="browse")]}
    q = build_today(cat, plan, atts, cfg(daily_new_goal=2), D0)
    assert q.new_done_today == 1 and len(q.new) == 1


def test_goal_met_shows_no_new(cat, plan):
    atts = {"t1-easy": [A(D0, "alone")], "t1-med": [A(D0, "hints")]}
    q = build_today(cat, plan, atts, cfg(daily_new_goal=2), D0)
    assert q.new == []
    assert len(q.done_today) == 2


def test_problem_done_via_other_list_is_skipped(cat, plan):
    # done earlier while studying list b only; phase 1 (list a) must not re-offer it
    atts = {"t1-easy": [A(d(-10), "alone", source="browse")]}
    q = build_today(cat, plan, atts, cfg(daily_new_goal=1), D0)
    assert ids(q.new) == ["t1-med"]


def test_phase_advances_and_offers_hard_from_covered_topics(cat, plan):
    atts = {pid: [A(d(-5), "alone")] for pid in ["t1-easy", "t1-med", "t2-easy"]}
    q = build_today(cat, plan, atts, cfg(daily_new_goal=3), D0)
    assert q.phase.index == 1
    assert ids(q.new) == ["t1-b-only", "t2-b-only"]
    # covered topics in phase 1 are T1 and T2; T3 has no phase-1 problems
    assert q.hard_offer.problem.id == "t1-hard"


def test_hard_offer_once_per_day(cat, plan):
    atts = {pid: [A(d(-5), "alone")] for pid in ["t1-easy", "t1-med", "t2-easy"]}
    atts["t1-hard"] = [A(D0, "watched", source="hard")]
    q = build_today(cat, plan, atts, cfg(), D0)
    assert q.hard_offer is None
    assert q.new_done_today == 0  # the Hard doesn't use up a new-problem slot


def test_no_hard_offer_in_phase_1(cat, plan):
    assert build_today(cat, plan, {}, cfg(), D0).hard_offer is None


def test_forced_phase(cat, plan):
    q = build_today(cat, plan, {}, cfg(forced_phase="ph2", daily_new_goal=1), D0)
    assert q.phase.index == 1 and ids(q.new) == ["t1-b-only"]


def test_plan_complete(cat, plan):
    atts = {pid: [A(d(-5), "alone")] for pid in cat.problems}
    q = build_today(cat, plan, atts, cfg(), D0)
    assert q.plan_complete and q.new == [] and q.hard_offer is None


def test_attempts_for_deleted_problems_are_ignored(cat, plan):
    q = build_today(cat, plan, {"gone": [A(D0, "watched")]}, cfg(), d(5))
    assert q.resolves == []


def test_custom_intervals_used(cat, plan):
    atts = {"t1-easy": [A(D0, "watched")]}
    assert build_today(cat, plan, atts, cfg(intervals_days=[1, 7]), d(1)).resolves
    assert not build_today(cat, plan, atts, cfg(intervals_days=[3, 7]), d(1)).resolves


def test_problem_status():
    t = D0
    assert problem_status(None, False, t) == NEW
    assert problem_status(None, True, t) == SOLVED
    assert problem_status(ReviewState(None, None), True, t) == POOL
    assert problem_status(ReviewState(0, t), True, t) == DUE
    assert problem_status(ReviewState(0, d(1)), True, t) == SCHEDULED


# ---- Phase 5: warm-ups, focus topic, weak-topic suggestions, mixed exclusions ----

def phase1_done(day=-5, outcomes=None):
    outcomes = outcomes or {}
    return {pid: [A(d(day), outcomes.get(pid, "alone"))] for pid in ["t1-easy", "t1-med", "t2-easy"]}


def test_warmups_offered_when_phase2_topic_starts(cat, plan):
    atts = phase1_done(outcomes={"t1-med": "watched"})
    atts["t1-med"].append(A(d(-3), "alone"))
    q = build_today(cat, plan, atts, cfg(daily_new_goal=1), D0)
    assert q.phase.index == 1 and q.topic == "T1"
    # T1 problems from list "a" that are done; the one you needed help on comes first
    assert ids(q.warmups) == ["t1-med", "t1-easy"]
    assert all(i.kind == "warmup" for i in q.warmups)


def test_warmups_stop_once_logged_or_topic_started(cat, plan):
    atts = phase1_done()
    atts["t1-easy"].append(A(D0, "alone", source="warmup"))
    q = build_today(cat, plan, atts, cfg(daily_new_goal=1), D0)
    assert ids(q.warmups) == ["t1-med"]           # one more needed
    atts["t1-med"].append(A(D0, "hints", source="warmup"))
    assert build_today(cat, plan, atts, cfg(daily_new_goal=1), D0).warmups == []
    # topic started in phase 2 -> no warm-ups even if none were done
    atts2 = phase1_done()
    atts2["t1-b-only"] = [A(d(-1), "alone")]
    q2 = build_today(cat, plan, atts2, cfg(daily_new_goal=1), D0)
    assert q2.topic == "T2"                        # T1 has nothing left in phase 2
    assert ids(q2.warmups) == ["t2-easy"]          # T2 hasn't started: warm up on it


def test_warmups_dont_use_resolve_cap_or_new_goal(cat, plan):
    atts = phase1_done(outcomes={"t1-easy": "watched"})          # t1-easy queued, due d(-3)
    atts["t1-easy"].append(A(D0, "alone", source="warmup"))
    q = build_today(cat, plan, atts, cfg(resolve_cap=1), D0)
    assert q.resolves_done_today == 0 and q.new_done_today == 0


def test_due_problem_not_repeated_as_warmup(cat, plan):
    atts = phase1_done(outcomes={"t1-easy": "watched"})          # due on d(-3)
    q = build_today(cat, plan, atts, cfg(), D0)
    assert ids(q.resolves) == ["t1-easy"] and "t1-easy" not in ids(q.warmups)


def test_no_warmups_in_phase_1(cat, plan):
    assert build_today(cat, plan, {}, cfg(), D0).warmups == []


def test_focus_topic_goes_first(cat, plan):
    atts = phase1_done()
    q = build_today(cat, plan, atts, cfg(focus_topic="T2", daily_new_goal=2), D0)
    assert q.focus_topic == "T2" and q.topic == "T2"
    assert ids(q.new) == ["t2-b-only", "t1-b-only"]


def test_finished_or_unknown_focus_is_ignored(cat, plan):
    atts = phase1_done()
    atts["t2-b-only"] = [A(d(-1), "alone")]
    q = build_today(cat, plan, atts, cfg(focus_topic="T2"), D0)
    assert q.focus_topic is None and q.topic == "T1"
    assert build_today(cat, plan, {}, cfg(focus_topic="Nope"), D0).focus_topic is None


def test_weak_topics_suggested_in_phase_2_only(tmp_path):
    from conftest import default_plan
    plan_json = default_plan()
    plan_json["phases"][1]["weak_topic_suggestions"] = True
    c = load_catalog_or_raise(write_data(tmp_path, SMALL, plans=[plan_json]))
    pl = c.plans["p"]
    atts = {"t1-easy": [A(d(-9), "alone")], "t1-med": [A(d(-8), "alone")],
            "t2-easy": [A(d(-7), "watched"), A(d(-5), "hints")]}
    q = build_today(c, pl, atts, cfg(), D0)
    assert [r.topic for r in q.weak_topics] == ["T2", "T1"]
    assert build_today(c, pl, {}, cfg(), D0).weak_topics == []   # phase 1


def test_mixed_first_attempt_not_counted_as_new(cat, plan):
    atts = {"t2-b-only": [A(D0, "watched", source="mixed")]}
    q = build_today(cat, plan, atts, cfg(daily_new_goal=2), D0)
    assert q.new_done_today == 0 and len(q.new) == 2


def test_spilled_topics_get_one_warmup_each(cat, plan):
    atts = phase1_done()
    # T1 has a single phase-2 problem, so 2 new problems spill into T2
    q = build_today(cat, plan, atts, cfg(daily_new_goal=2), D0)
    assert ids(q.new) == ["t1-b-only", "t2-b-only"]
    assert ids(q.warmups) == ["t1-easy", "t1-med", "t2-easy"]   # 2 for T1, 1 for T2
