"""Load and validate the problem, list and plan data files.

The data files are the single source of truth for *what* problems exist and
how they are grouped. User progress (attempts, notes) lives in SQLite and is
keyed by problem id only, so editing these files never loses progress.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

DIFFICULTIES = ("Easy", "Medium", "Hard")
DIFFICULTY_RANK = {d: i for i, d in enumerate(DIFFICULTIES)}

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CUSTOM_PROBLEMS_FILE = "problems.custom.json"


@dataclass(frozen=True)
class Problem:
    id: str
    title: str
    topic: str
    difficulty: str
    leetcode_url: str
    neetcode_url: str = ""
    video_url: str = ""
    lists: frozenset[str] = frozenset()
    custom: bool = False
    seq: int = 0  # position in the data files; stable tie-breaker for ordering


@dataclass(frozen=True)
class ProblemList:
    id: str
    name: str
    description: str = ""


@dataclass(frozen=True)
class Phase:
    id: str
    name: str
    include_lists: tuple[str, ...]
    exclude_lists: tuple[str, ...] = ()
    warmups_per_topic: int = 0
    warmup_lists: tuple[str, ...] = ()
    offer_hards: bool = False
    weak_topic_suggestions: bool = False


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    topic_order: tuple[str, ...]
    phases: tuple[Phase, ...]
    hards: str = "defer"  # "defer" | "include"
    hard_priority_topics: tuple[str, ...] = ()


@dataclass
class Catalog:
    problems: dict[str, Problem] = field(default_factory=dict)
    lists: dict[str, ProblemList] = field(default_factory=dict)
    plans: dict[str, Plan] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def in_list(self, list_id: str) -> list[Problem]:
        return [p for p in self.problems.values() if list_id in p.lists]

    def topics(self) -> list[str]:
        """All topics, in first-seen order."""
        return list(dict.fromkeys(p.topic for p in self.problems.values()))


class CatalogError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("Problem data has errors:\n  " + "\n  ".join(errors))
        self.errors = errors


def _read_json(path: Path, errors: list[str]) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"{path.name}: file not found ({path})")
    except json.JSONDecodeError as e:
        errors.append(f"{path.name}: invalid JSON at line {e.lineno} col {e.colno}: {e.msg}")
    return {}


def _parse_problem(raw: dict, where: str, seq: int, custom: bool, errors: list[str]) -> Problem | None:
    if not isinstance(raw, dict):
        errors.append(f"{where}: expected an object, got {type(raw).__name__}")
        return None
    missing = [k for k in ("id", "title", "topic", "difficulty", "leetcode_url") if not raw.get(k)]
    if missing:
        errors.append(f"{where} ({raw.get('id') or raw.get('title') or '?'}): missing {', '.join(missing)}")
        return None
    pid = raw["id"]
    if raw["difficulty"] not in DIFFICULTIES:
        errors.append(f"{where} ({pid}): difficulty must be one of {DIFFICULTIES}, got {raw['difficulty']!r}")
        return None
    lists = raw.get("lists", [])
    if not isinstance(lists, list) or not all(isinstance(x, str) for x in lists):
        errors.append(f"{where} ({pid}): 'lists' must be a list of list ids")
        return None
    for key in ("leetcode_url", "neetcode_url", "video_url"):
        url = raw.get(key) or ""
        if url and not url.startswith(("http://", "https://")):
            errors.append(f"{where} ({pid}): {key} must start with http(s)://")
    return Problem(
        id=pid,
        title=raw["title"],
        topic=raw["topic"],
        difficulty=raw["difficulty"],
        leetcode_url=raw["leetcode_url"],
        neetcode_url=raw.get("neetcode_url") or "",
        video_url=raw.get("video_url") or "",
        lists=frozenset(lists),
        custom=custom,
        seq=seq,
    )


def _parse_plan(raw: dict, where: str, errors: list[str]) -> Plan | None:
    for key in ("id", "name", "topic_order", "phases"):
        if not raw.get(key):
            errors.append(f"{where}: missing {key}")
            return None
    hards = raw.get("hards", "defer")
    if hards not in ("defer", "include"):
        errors.append(f"{where} ({raw['id']}): hards must be 'defer' or 'include'")
    order = tuple(raw["topic_order"])
    if len(set(order)) != len(order):
        errors.append(f"{where} ({raw['id']}): topic_order has duplicates")
    phases = []
    for j, ph in enumerate(raw["phases"]):
        pw = f"{where} phase[{j}]"
        if not ph.get("id") or not ph.get("name") or not ph.get("include_lists"):
            errors.append(f"{pw}: needs id, name and include_lists")
            continue
        phases.append(Phase(
            id=ph["id"],
            name=ph["name"],
            include_lists=tuple(ph["include_lists"]),
            exclude_lists=tuple(ph.get("exclude_lists", [])),
            warmups_per_topic=int(ph.get("warmups_per_topic", 0)),
            warmup_lists=tuple(ph.get("warmup_lists", [])),
            offer_hards=bool(ph.get("offer_hards", False)),
            weak_topic_suggestions=bool(ph.get("weak_topic_suggestions", False)),
        ))
    if len({p.id for p in phases}) != len(phases):
        errors.append(f"{where} ({raw['id']}): phase ids must be unique")
    return Plan(
        id=raw["id"],
        name=raw["name"],
        topic_order=order,
        phases=tuple(phases),
        hards=hards,
        hard_priority_topics=tuple(raw.get("hard_priority_topics", [])),
    )


def load_catalog(data_dir: Path | str = DEFAULT_DATA_DIR) -> Catalog:
    """Load all data files. Never raises on bad data: problems go in .errors."""
    data_dir = Path(data_dir)
    cat = Catalog()
    errors, warnings = cat.errors, cat.warnings

    # Lists
    list_extra_members: dict[str, list[str]] = {}
    for i, raw in enumerate(_read_json(data_dir / "lists.json", errors).get("lists", [])):
        if not raw.get("id") or not raw.get("name"):
            errors.append(f"lists.json lists[{i}]: needs id and name")
            continue
        if raw["id"] in cat.lists:
            errors.append(f"lists.json: duplicate list id {raw['id']!r}")
        cat.lists[raw["id"]] = ProblemList(raw["id"], raw["name"], raw.get("description", ""))
        list_extra_members[raw["id"]] = raw.get("problems", [])

    # Problems: seed file, then optional custom file
    sources = [("problems.json", False)]
    if (data_dir / CUSTOM_PROBLEMS_FILE).exists():
        sources.append((CUSTOM_PROBLEMS_FILE, True))
    seq = 0
    for fname, custom in sources:
        for i, raw in enumerate(_read_json(data_dir / fname, errors).get("problems", [])):
            p = _parse_problem(raw, f"{fname} problems[{i}]", seq, custom, errors)
            seq += 1
            if p is None:
                continue
            if p.id in cat.problems:
                errors.append(f"{fname}: duplicate problem id {p.id!r}")
                continue
            cat.problems[p.id] = p

    # Membership declared on the list side ("problems": [...] in lists.json)
    for list_id, members in list_extra_members.items():
        for pid in members:
            if pid not in cat.problems:
                errors.append(f"lists.json ({list_id}): unknown problem id {pid!r}")
                continue
            p = cat.problems[pid]
            cat.problems[pid] = replace(p, lists=p.lists | {list_id})

    for p in cat.problems.values():
        for list_id in p.lists - cat.lists.keys():
            errors.append(f"problem {p.id}: unknown list {list_id!r} (add it to lists.json)")

    # Plans
    for i, raw in enumerate(_read_json(data_dir / "plans.json", errors).get("plans", [])):
        plan = _parse_plan(raw, f"plans.json plans[{i}]", errors)
        if plan is None:
            continue
        if plan.id in cat.plans:
            errors.append(f"plans.json: duplicate plan id {plan.id!r}")
        cat.plans[plan.id] = plan
        for ph in plan.phases:
            for list_id in (*ph.include_lists, *ph.exclude_lists, *ph.warmup_lists):
                if list_id not in cat.lists:
                    errors.append(f"plan {plan.id} / {ph.id}: unknown list {list_id!r}")
        for t in (*plan.topic_order, *plan.hard_priority_topics):
            if t not in {p.topic for p in cat.problems.values()}:
                warnings.append(f"plan {plan.id}: topic {t!r} has no problems")
        unordered = [t for t in cat.topics() if t not in plan.topic_order]
        if unordered:
            warnings.append(
                f"plan {plan.id}: topics not in topic_order (they will come last): {', '.join(unordered)}"
            )
    if not cat.plans:
        errors.append("plans.json: no study plans defined")
    return cat


def load_catalog_or_raise(data_dir: Path | str = DEFAULT_DATA_DIR) -> Catalog:
    cat = load_catalog(data_dir)
    if cat.errors:
        raise CatalogError(cat.errors)
    return cat


def slug_from_leetcode_url(url: str) -> str:
    """'https://leetcode.com/problems/two-sum/description/' -> 'two-sum' ('' if not found)."""
    parts = [p for p in url.split("/") if p]
    if "problems" in parts:
        i = parts.index("problems")
        if i + 1 < len(parts):
            return parts[i + 1].lower()
    return ""


def add_custom_problem(data_dir: Path | str, raw: dict) -> list[str]:
    """Append a problem to problems.custom.json. Returns errors; writes nothing if there are any."""
    data_dir = Path(data_dir)
    path = data_dir / CUSTOM_PROBLEMS_FILE
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"problems": []}
    candidate = {**existing, "problems": [*existing.get("problems", []), raw]}

    errors: list[str] = []
    if _parse_problem(raw, "new problem", 0, True, errors) is None or errors:
        return errors
    current = load_catalog(data_dir)
    if raw["id"] in current.problems:
        return [f"A problem with id {raw['id']!r} already exists ({current.problems[raw['id']].title})."]
    unknown = set(raw.get("lists", [])) - current.lists.keys()
    if unknown:
        return [f"Unknown list(s): {', '.join(sorted(unknown))}"]

    lines = ",\n".join("    " + json.dumps(p, ensure_ascii=False) for p in candidate["problems"])
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text('{\n  "problems": [\n' + lines + "\n  ]\n}\n", encoding="utf-8")
    tmp.replace(path)
    return []
