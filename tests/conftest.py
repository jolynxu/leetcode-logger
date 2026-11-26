import json
from pathlib import Path

import pytest

from lctool.catalog import load_catalog_or_raise


def write_data(tmp: Path, problems, lists=None, plans=None, custom=None) -> Path:
    lists = lists or [{"id": "a", "name": "List A"}, {"id": "b", "name": "List B"}]
    plans = plans or [default_plan()]
    (tmp / "problems.json").write_text(json.dumps({"problems": problems}))
    (tmp / "lists.json").write_text(json.dumps({"lists": lists}))
    (tmp / "plans.json").write_text(json.dumps({"plans": plans}))
    if custom is not None:
        (tmp / "problems.custom.json").write_text(json.dumps({"problems": custom}))
    return tmp


def prob(pid, topic, diff="Easy", lists=("a", "b")):
    return {
        "id": pid, "title": pid.title(), "topic": topic, "difficulty": diff,
        "leetcode_url": f"https://leetcode.com/problems/{pid}/", "lists": list(lists),
    }


def default_plan(**over):
    plan = {
        "id": "p",
        "name": "Plan",
        "topic_order": ["T1", "T2", "T3"],
        "hards": "defer",
        "hard_priority_topics": ["T3"],
        "phases": [
            {"id": "ph1", "name": "Phase 1", "include_lists": ["a"]},
            {"id": "ph2", "name": "Phase 2", "include_lists": ["b"], "exclude_lists": ["a"],
             "warmups_per_topic": 2, "warmup_lists": ["a"], "offer_hards": True},
        ],
    }
    plan.update(over)
    return plan


# A small plan: list "a" is like the Blind 75, list "b" like the NeetCode 150 (a superset).
SMALL = [
    prob("t2-easy", "T2", "Easy"),
    prob("t1-med", "T1", "Medium"),
    prob("t1-easy", "T1", "Easy"),
    prob("t1-hard", "T1", "Hard"),
    prob("t3-hard", "T3", "Hard"),
    prob("t1-b-only", "T1", "Medium", lists=("b",)),
    prob("t2-b-only", "T2", "Easy", lists=("b",)),
    prob("t2-b-hard", "T2", "Hard", lists=("b",)),
]


@pytest.fixture
def small_catalog(tmp_path):
    return load_catalog_or_raise(write_data(tmp_path, SMALL))
