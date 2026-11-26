"""Command line: python -m lctool <command>   (or ./run.sh <command>)

  serve [--port N] [--no-browser]   start the web app in your browser (default command)
  desktop [--port N] open lctool in its own Mac window
  make-app           build ~/Applications/lctool.app (double-click launcher)
  check              validate the data files and print a summary
  set KEY VALUE      change a setting (VALUE is JSON, e.g. 2, "abc", [1,7])
"""
from __future__ import annotations

import json
import sys
from collections import Counter

from . import db, settings
from .catalog import DIFFICULTIES, load_catalog
from .plan import hard_pool, phase_problems, topic_order


def cmd_check() -> int:
    cat = load_catalog()
    print(f"Problems: {len(cat.problems)}  ({sum(p.custom for p in cat.problems.values())} custom)\n")

    print("Lists:")
    for lst in cat.lists.values():
        probs = cat.in_list(lst.id)
        c = Counter(p.difficulty for p in probs)
        mix = ", ".join(f"{c[d]} {d}" for d in DIFFICULTIES)
        print(f"  {lst.id:<14} {len(probs):>4}   ({mix})")

    for plan in cat.plans.values():
        print(f"\nPlan '{plan.id}': {plan.name}  [hards: {plan.hards}]")
        phase_lists = [phase_problems(plan, ph, cat) for ph in plan.phases]
        header = "  " + f"{'Topic':<24}" + "".join(f"{ph.id:>9}" for ph in plan.phases)
        if plan.hards == "defer":
            header += f"{'hards':>9}"
        print(header)
        pool = hard_pool(plan, cat, done_ids=())
        for t in topic_order(plan, cat):
            row = f"  {t:<24}" + "".join(f"{sum(p.topic == t for p in pl):>9}" for pl in phase_lists)
            if plan.hards == "defer":
                row += f"{sum(p.topic == t for p in pool):>9}"
            print(row)
        total = "  " + f"{'TOTAL':<24}" + "".join(f"{len(pl):>9}" for pl in phase_lists)
        if plan.hards == "defer":
            total += f"{len(pool):>9}"
        print(total)
        if plan.hards == "defer":
            print("  Hard pool order: " + ", ".join(p.title for p in pool[:6]) + ", ...")

    for w in cat.warnings:
        print(f"\nWARNING: {w}")
    if cat.errors:
        print(f"\n{len(cat.errors)} ERROR(S):")
        for e in cat.errors:
            print(f"  - {e}")
        return 1
    print("\nData OK.")
    return 0


def cmd_set(key: str, raw_value: str) -> int:
    try:
        value = json.loads(raw_value)
    except json.JSONDecodeError:
        value = raw_value  # allow bare strings: set focus_topic Trees
    conn = db.connect()
    try:
        settings.save(conn, key, value)
    except KeyError as e:
        print(e.args[0])
        return 1
    print(f"{key} = {json.dumps(value)}")
    return 0


def main(argv: list[str]) -> int:
    cmd, *args = argv or ["serve"]
    if cmd == "serve":
        from .app import serve
        port = int(args[args.index("--port") + 1]) if "--port" in args else 5050
        serve(port=port, open_browser="--no-browser" not in args)
        return 0
    if cmd == "desktop":
        from .desktop import PORT, run
        return run(int(args[args.index("--port") + 1]) if "--port" in args else PORT)
    if cmd == "make-app":
        import subprocess
        from pathlib import Path
        return subprocess.call([str(Path(__file__).resolve().parent.parent / "scripts" / "make-mac-app.sh")])
    if cmd == "check":
        return cmd_check()
    if cmd == "set" and len(args) == 2:
        return cmd_set(*args)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
