"""Schedule intensity deloads in a wger routine, using wger's own per-week configs.

Every Nth week of the routine (default 6, as amá counts: week % N == 0) the planned load drops
by about 12% of its starting value, rounded to the exercise's increment, and the planned RiR
rises by two, up to 4. The week after, both return to their
previous values without progressing, and from the week after that the routine's progression rule
applies again. wger 2.7 stops a repeating rule at the first later config of the same kind, so the
rule is written again after each deload. Assisted exercises deload by adding assistance.
The plan is printed; nothing is written without --apply.

    uv run python scripts/add_deload.py --routine ID --env ACCOUNT.env
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from add_progression import read_env, request, routine_entries

MAX_RIR = 4
RIR_RISE = 2


def _is_gated(cfg: dict) -> bool:
    return cfg.get("iteration", 1) > 1 and bool(cfg.get("requirements"))


def deload_weeks(start: date, end: date, every: int) -> tuple[list[int], int]:
    total = (end - start).days // 7 + 1
    return list(range(every, total + 1, every)), total


def _config(entry_id, iteration, value, operation, step="na", repeat=False, requirements=None):
    return {
        "slot_entry": entry_id,
        "iteration": iteration,
        "value": value,
        "operation": operation,
        "step": step,
        "repeat": repeat,
        "requirements": requirements,
    }


def _load_drop(weights, gated, percent, assisted):
    """(drop, restore, step): a fixed amount when the exercise has an increment, since wger keeps
    two decimals and no percentage between 10 and 15 is undone exactly with two."""
    base = next(
        (float(c["value"]) for c in weights if c["iteration"] == 1 and c["operation"] == "r"),
        None,
    )
    if gated is not None and gated["step"] == "abs" and base:
        step = float(gated["value"])
        amount = max(1, round(base * percent / 100 / step)) * step
        return amount, amount, "abs"
    restore = percent / (100 + percent if assisted else 100 - percent) * 100
    return percent, round(restore, 2), "percent"


def plan_deload(entries, start: date, end: date, every: int = 6, percent: float = 12):
    weeks, total = deload_weeks(start, end, every)
    ops, report = [], {"deloaded": [], "already": []}
    if not weeks:
        return ops, report
    for entry in entries:
        weights, rirs = entry["weight_configs"], entry["rir_configs"]
        if any(cfg["iteration"] in weeks for cfg in weights + rirs):
            report["already"].append(entry["exercise"])
            continue
        gated = next((cfg for cfg in weights if _is_gated(cfg)), None)
        assisted = gated is not None and gated["operation"] == "-"
        base_rir = next((float(c["value"]) for c in rirs if c["iteration"] == 1), None)
        deload_rir = None if base_rir is None else min(base_rir + RIR_RISE, MAX_RIR)
        drop, restore, unit = _load_drop(weights, gated, percent, assisted)
        for week in weeks:
            if weights:
                down, back = ("+", "-") if assisted else ("-", "+")
                ops.append(("POST", "weight-config/", _config(entry["id"], week, drop, down, unit)))
                if week + 1 <= total:
                    ops.append(
                        (
                            "POST",
                            "weight-config/",
                            _config(entry["id"], week + 1, restore, back, unit),
                        )
                    )
                if gated is not None and week + 2 <= total:
                    ops.append(
                        (
                            "POST",
                            "weight-config/",
                            _config(
                                entry["id"],
                                week + 2,
                                float(gated["value"]),
                                gated["operation"],
                                gated["step"],
                                True,
                                gated["requirements"],
                            ),
                        )
                    )
            if deload_rir is not None and deload_rir > base_rir:
                ops.append(("POST", "rir-config/", _config(entry["id"], week, deload_rir, "r")))
                if week + 1 <= total:
                    ops.append(
                        ("POST", "rir-config/", _config(entry["id"], week + 1, base_rir, "r"))
                    )
        report["deloaded"].append(entry["exercise"])
    return ops, report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--routine", required=True)
    parser.add_argument("--env", type=Path, required=True, help="WGER_BASE_URL and WGER_API_KEY")
    parser.add_argument("--every", type=int, default=6, help="deload every Nth week (default 6)")
    parser.add_argument("--percent", type=float, default=12, help="load reduction (default 12)")
    parser.add_argument("--apply", action="store_true", help="write the changes; otherwise report")
    args = parser.parse_args(argv)

    env = read_env(args.env)
    base, key = env["WGER_BASE_URL"], env["WGER_API_KEY"]
    routine = request(base, key, "GET", f"routine/{args.routine}/")
    structure = request(base, key, "GET", f"routine/{args.routine}/structure/")
    start, end = date.fromisoformat(routine["start"]), date.fromisoformat(routine["end"])
    ops, report = plan_deload(routine_entries(structure), start, end, args.every, args.percent)
    weeks, _ = deload_weeks(start, end, args.every)
    print(json.dumps({"deload_weeks": weeks, **report}, indent=2))
    if not args.apply:
        print(f"\n{len(ops)} changes would be written. Run again with --apply to write them.")
        return 0
    for method, path, body in ops:
        request(base, key, method, path, body)
    print(f"wrote {len(ops)} changes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
