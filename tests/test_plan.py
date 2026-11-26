from conftest import SMALL, default_plan, write_data

from lctool.catalog import load_catalog_or_raise
from lctool.plan import (
    active_phase_index, covered_topics, hard_pool, list_progress, next_topic,
    phase_problems, phase_statuses, plan_problems, topic_order,
)


def ids(problems):
    return [p.id for p in problems]


def test_phase1_is_list_a_in_topic_then_difficulty_order_without_hards(small_catalog):
    plan = small_catalog.plans["p"]
    assert ids(phase_problems(plan, plan.phases[0], small_catalog)) == ["t1-easy", "t1-med", "t2-easy"]


def test_phase2_excludes_phase1_list(small_catalog):
    plan = small_catalog.plans["p"]
    assert ids(phase_problems(plan, plan.phases[1], small_catalog)) == ["t1-b-only", "t2-b-only"]


def test_hards_included_after_mediums_when_plan_includes_them(tmp_path):
    cat = load_catalog_or_raise(write_data(tmp_path, SMALL, plans=[default_plan(hards="include")]))
    plan = cat.plans["p"]
    assert ids(phase_problems(plan, plan.phases[0], cat)) == ["t1-easy", "t1-med", "t1-hard", "t2-easy", "t3-hard"]
    assert hard_pool(plan, cat, done_ids=set()) == []


def test_hard_pool_has_all_plan_hards_priority_topic_first(small_catalog):
    plan = small_catalog.plans["p"]
    # T3 is the priority topic; then plan order T1, T2
    assert ids(hard_pool(plan, small_catalog, done_ids=set())) == ["t3-hard", "t1-hard", "t2-b-hard"]


def test_hard_pool_skips_done_and_filters_to_covered_topics(small_catalog):
    plan = small_catalog.plans["p"]
    pool = hard_pool(plan, small_catalog, done_ids={"t3-hard"}, covered_topics={"T1", "T3"})
    assert ids(pool) == ["t1-hard"]


def test_active_phase_advances_when_phase1_done(small_catalog):
    plan = small_catalog.plans["p"]
    assert active_phase_index(plan, small_catalog, set()) == 0
    assert active_phase_index(plan, small_catalog, {"t1-easy", "t1-med"}) == 0
    assert active_phase_index(plan, small_catalog, {"t1-easy", "t1-med", "t2-easy"}) == 1


def test_active_phase_last_when_everything_done(small_catalog):
    plan = small_catalog.plans["p"]
    assert active_phase_index(plan, small_catalog, {p for p in small_catalog.problems}) == 1


def test_forced_phase_overrides(small_catalog):
    plan = small_catalog.plans["p"]
    assert active_phase_index(plan, small_catalog, set(), forced_phase_id="ph2") == 1
    assert active_phase_index(plan, small_catalog, set(), forced_phase_id="nope") == 0


def test_next_topic(small_catalog):
    plan = small_catalog.plans["p"]
    ph1 = plan.phases[0]
    assert next_topic(plan, ph1, small_catalog, set()) == "T1"
    assert next_topic(plan, ph1, small_catalog, {"t1-easy", "t1-med"}) == "T2"
    assert next_topic(plan, ph1, small_catalog, {"t1-easy", "t1-med", "t2-easy"}) is None


def test_progress_belongs_to_problem_not_list(small_catalog):
    """Doing a problem while studying list b counts for list a too, and for both phases."""
    done = {"t1-easy"}
    assert list_progress(small_catalog, "a", done) == (1, 5)
    assert list_progress(small_catalog, "b", done) == (1, 8)
    st = phase_statuses(small_catalog.plans["p"], small_catalog, done)
    assert (st[0].done, st[0].total) == (1, 3)


def test_problem_in_new_list_keeps_progress(tmp_path):
    """Adding a new list that includes an already-done problem shows it as done."""
    lists = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"},
             {"id": "mine", "name": "Mine", "problems": ["t1-easy", "t2-b-only"]}]
    cat = load_catalog_or_raise(write_data(tmp_path, SMALL, lists=lists))
    assert list_progress(cat, "mine", {"t1-easy"}) == (1, 2)


def test_topics_not_in_order_come_last(tmp_path):
    probs = [*SMALL, {**SMALL[0], "id": "zz", "topic": "Unlisted"}]
    cat = load_catalog_or_raise(write_data(tmp_path, probs))
    assert topic_order(cat.plans["p"], cat)[-1] == "Unlisted"


def test_topic_order_is_configurable(tmp_path):
    cat = load_catalog_or_raise(write_data(tmp_path, SMALL, plans=[default_plan(topic_order=["T2", "T1", "T3"])]))
    plan = cat.plans["p"]
    assert ids(phase_problems(plan, plan.phases[0], cat)) == ["t2-easy", "t1-easy", "t1-med"]


def test_covered_topics(small_catalog):
    plan = small_catalog.plans["p"]
    ph1 = phase_problems(plan, plan.phases[0], small_catalog)
    assert covered_topics(ph1, {"t1-easy"}) == set()
    assert covered_topics(ph1, {"t1-easy", "t1-med"}) == {"T1"}


def test_plan_problems_is_union_of_phases(small_catalog):
    assert len(plan_problems(small_catalog.plans["p"], small_catalog)) == 8


# ---- the real seed data -------------------------------------------------

def test_real_default_plan_shape():
    cat = load_catalog_or_raise()
    plan = cat.plans["blind75-then-neetcode150"]
    p1, p2 = (phase_problems(plan, ph, cat) for ph in plan.phases)
    assert len(p1) == 68 and all("blind75" in p.lists for p in p1)
    assert len(p2) == 61 and not any("blind75" in p.lists for p in p2)
    pool = hard_pool(plan, cat, set())
    assert len(pool) == 21
    assert pool[0].topic == "Sliding Window"
    assert {p.id for p in p1} | {p.id for p in p2} | {p.id for p in pool} == {p.id for p in cat.in_list("neetcode150")}
    # Phase 1 starts with Arrays & Hashing easies
    assert [p.difficulty for p in p1[:3]] == ["Easy"] * 3
    assert p1[0].topic == "Arrays & Hashing"
