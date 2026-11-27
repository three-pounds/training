"""Plan amá's return after a break of two weeks or more in a wger routine, with its own configs.

A break is 14 days or more since the last logged set, with nothing logged today. The week that
contains today becomes the first week back: starting loads, two sets and RiR 3 to 4. The next
week keeps that load with the full sets and the planned RiR, and the routine's progression rule
starts again the week after. A scheduled deload that falls inside those three weeks is removed
together with its restore. The first week of a routine already starts from its starting loads,
so it is left as planned. The plan is printed; nothing is written without --apply.

    uv run python scripts/add_reentry.py --routine ID --env ACCOUNT.env [--today YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from add_deload import MAX_RIR, RIR_RISE, _config, _is_gated, deload_weeks
from add_progression import read_env, request, routine_entries

BREAK_DAYS = 14
RETURN_SETS = 2
MIN_RIR = 3
KINDS = (
    ("set_nr_configs", "sets-config"),
    ("weight_configs", "weight-config"),
    ("rir_configs", "rir-config"),
)


def _total_weeks(start: date, end: date) -> int:
    return (end - start).days // 7 + 1


def break_week(start, end, today, last_log, logged_today):
    if logged_today or last_log is None or (today - last_log).days < BREAK_DAYS:
        return None
    week = (today - start).days // 7 + 1
    return week if 2 <= week <= _total_weeks(start, end) else None


def _base(configs):
    return next((float(c["value"]) for c in configs if c["iteration"] == 1), None)


def plan_reentry(entries, start: date, end: date, week: int, every: int = 6):
    total = _total_weeks(start, end)
    window = set(range(week, min(week + 2, total) + 1))
    deloads, _ = deload_weeks(start, end, every)
    removed = window | {d + 1 for d in deloads if d in window}
    ops, report = [], {"reentry": [], "already": []}
    for entry in entries:
        if any(c["iteration"] == week for c in entry["set_nr_configs"]):
            report["already"].append(entry["exercise"])
            continue
        weights = entry["weight_configs"]
        gated = next((c for c in weights if _is_gated(c)), None)
        deletes, posts = [], []
        for key, kind in KINDS:
            for cfg in entry[key]:
                if cfg["iteration"] > 1 and cfg["iteration"] in removed:
                    deletes.append(("DELETE", f"{kind}/{cfg['id']}/", None))

        base_sets = _base(entry["set_nr_configs"])
        if base_sets is not None:
            posts.append(("sets-config", week, min(base_sets, RETURN_SETS), "r"))
            posts.append(("sets-config", week + 1, base_sets, "r"))
        base_weight = next(
            (float(c["value"]) for c in weights if c["iteration"] == 1 and c["operation"] == "r"),
            None,
        )
        if base_weight is not None:
            posts.append(("weight-config", week, base_weight, "r"))
        base_rir = _base(entry["rir_configs"])
        if base_rir is not None:
            return_rir = max(MIN_RIR, min(base_rir + RIR_RISE, MAX_RIR))
            if return_rir > base_rir:
                posts.append(("rir-config", week, return_rir, "r"))
                posts.append(("rir-config", week + 1, base_rir, "r"))

        ops.extend(deletes)
        for kind, iteration, value, operation in posts:
            if iteration <= total:
                ops.append(("POST", f"{kind}/", _config(entry["id"], iteration, value, operation)))
        if gated is not None and week + 2 <= total:
            resumed = _config(
                entry["id"],
                week + 2,
                float(gated["value"]),
                gated["operation"],
                gated["step"],
                True,
                gated["requirements"],
            )
            ops.append(("POST", "weight-config/", resumed))
        report["reentry"].append(entry["exercise"])
    return ops, report


def last_log_dates(base: str, key: str, today: date) -> tuple[date | None, bool]:
    logs = request(base, key, "GET", "workoutlog/?ordering=-date&limit=100")["results"]
    days = {date.fromisoformat(log["date"][:10]) for log in logs}
    before = [d for d in days if d < today]
    return (max(before) if before else None), today in days


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--routine", required=True)
    parser.add_argument("--env", type=Path, required=True, help="WGER_BASE_URL and WGER_API_KEY")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--every", type=int, default=6, help="deload every Nth week (default 6)")
    parser.add_argument("--apply", action="store_true", help="write the changes; otherwise report")
    args = parser.parse_args(argv)

    env = read_env(args.env)
    base, key = env["WGER_BASE_URL"], env["WGER_API_KEY"]
    routine = request(base, key, "GET", f"routine/{args.routine}/")
    start, end = date.fromisoformat(routine["start"]), date.fromisoformat(routine["end"])
    last_log, logged_today = last_log_dates(base, key, args.today)
    week = break_week(start, end, args.today, last_log, logged_today)
    summary = {
        "today": str(args.today),
        "last_log": str(last_log) if last_log else None,
        "logged_today": logged_today,
        "return_week": week,
    }
    if week is None:
        print(json.dumps(summary, indent=2))
        print("\nNo break to handle.")
        return 0
    structure = request(base, key, "GET", f"routine/{args.routine}/structure/")
    ops, report = plan_reentry(routine_entries(structure), start, end, week, args.every)
    print(json.dumps({**summary, **report}, indent=2))
    if not args.apply:
        print(f"\n{len(ops)} changes would be written. Run again with --apply to write them.")
        return 0
    for method, path, body in ops:
        request(base, key, method, path, body)
    print(f"wrote {len(ops)} changes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
