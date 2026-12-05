"""Write a program that the engine approves into a new wger routine.

The input is one JSON file with the program, the decision base, the PAR-Q+ screening result and
today's date, the same shapes validate_program takes. The script reads each exercise's equipment
and muscles from wger, runs validate_program and refuses to write anything if it reports a
violation; warnings are printed with their firmness but do not block.

The routine starts on the first Monday from today and holds seven days, Monday to Sunday, so each
training day falls on its weekday; weekdays without training become rest days. Each exercise gets
its sets, repetitions (and a maximum when the range is open), RIR, rest and load, and a declared
progression becomes a weight rule from week 2 on, gated on its requirements across all sets.

Nothing is written without --apply. Every run prints the account the file writes to as
USER@HOST, and --apply writes only when --target repeats it, so a wrong account file refuses
instead of writing. If a write fails halfway, the partial routine is deleted. Deloads are
scheduled afterwards with add_deload.py.

    uv run python scripts/write_program.py --program PROGRAM.json --env ACCOUNT.env
    uv run python scripts/write_program.py --program PROGRAM.json --env ACCOUNT.env \\
        --apply --target USER@HOST
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

from add_progression import read_env, request

from threepounds_training.program import (
    Base,
    Exercise,
    ExerciseFacts,
    Program,
    ScreeningResult,
    validate,
)
from threepounds_training.registry import REGISTRY

UNIT_IDS = {"kg": 1, "lb": 2}
REPETITIONS = 1
REST_DAY = "Descanso"


class Payload(NamedTuple):
    program: Program
    base: Base
    screening: ScreeningResult
    today: date


def parse(data: dict) -> Payload:
    return Payload(
        program=Program.model_validate(data["program"]),
        base=Base.model_validate(data["base"]),
        screening=ScreeningResult.model_validate(data["screening"]),
        today=date.fromisoformat(data["today"]),
    )


def next_monday(today: str | date) -> date:
    day = date.fromisoformat(today) if isinstance(today, str) else today
    return day + timedelta(days=(7 - day.weekday()) % 7)


def facts_from_info(info: dict) -> dict:
    def names(items):
        return [m.get("name_en") or m["name"] for m in items]

    return {
        "equipment": [e["name"] for e in info.get("equipment", [])],
        "muscles": names(info.get("muscles", [])),
        "muscles_secondary": names(info.get("muscles_secondary", [])),
    }


def _config(iteration, value, operation="r", step="na", repeat=False, requirements=None):
    return {
        "iteration": iteration,
        "value": value,
        "operation": operation,
        "step": step,
        "repeat": repeat,
        "requirements": requirements,
    }


def _configs(ex: Exercise) -> list[tuple[str, dict]]:
    configs = [
        ("sets-config/", _config(1, ex.sets)),
        ("repetitions-config/", _config(1, ex.rep_low)),
    ]
    if ex.rep_high > ex.rep_low:
        configs.append(("max-repetitions-config/", _config(1, ex.rep_high)))
    if ex.rir is not None:
        configs.append(("rir-config/", _config(1, ex.rir)))
    configs.append(("rest-config/", _config(1, ex.rest_s)))
    if ex.max_rest_s is not None:
        configs.append(("max-rest-config/", _config(1, ex.max_rest_s)))
    if ex.load is not None:
        configs.append(("weight-config/", _config(1, ex.load)))
    p = ex.progression
    if p is not None:
        rules = {"rules": p.requirements, "all_sets": True} if p.requirements else None
        step = "na" if p.operation == "r" else p.step
        configs.append(("weight-config/", _config(2, p.value, p.operation, step, True, rules)))
    return configs


def plan_routine(payload: Payload, start: date, weeks: int) -> dict:
    program = payload.program
    unit = UNIT_IDS[payload.base.unit]
    by_weekday = {d.weekday: d for d in program.days}
    days = []
    for weekday in range(1, 8):
        d = by_weekday.get(weekday)
        is_rest = d is None or d.is_rest
        body = {
            "order": weekday,
            "name": d.name if d else REST_DAY,
            "is_rest": is_rest,
            "type": "custom",
            "need_logs_to_advance": False,
        }
        slots = []
        if not is_rest:
            for order, block in enumerate(d.blocks, 1):
                entries = [
                    {
                        "body": {
                            "exercise": ex.exercise_id,
                            "order": n,
                            "weight_unit": unit,
                            "repetition_unit": REPETITIONS,
                        },
                        "configs": _configs(ex),
                    }
                    for n, ex in enumerate(block.exercises, 1)
                ]
                slots.append({"body": {"order": order}, "entries": entries})
        days.append({"body": body, "slots": slots})
    routine = {
        "name": program.name,
        "description": "",
        "start": start.isoformat(),
        "end": (start + timedelta(weeks=weeks)).isoformat(),
        "fit_in_week": False,
        "is_template": False,
        "is_public": False,
    }
    return {"routine": routine, "days": days}


def apply_plan(plan: dict, post, delete=None) -> int:
    routine_id = post("routine/", plan["routine"])["id"]
    try:
        _write_days(plan, post, routine_id)
    except Exception:
        if delete is not None:
            delete(f"routine/{routine_id}/")
        raise
    return routine_id


def _write_days(plan: dict, post, routine_id: int) -> None:
    for d in plan["days"]:
        day_id = post("day/", {**d["body"], "routine": routine_id})["id"]
        for s in d["slots"]:
            slot_id = post("slot/", {**s["body"], "day": day_id})["id"]
            for e in s["entries"]:
                entry_id = post("slot-entry/", {**e["body"], "slot": slot_id})["id"]
                for path, body in e["configs"]:
                    post(path, {**body, "slot_entry": entry_id})


def run(data: dict, facts: dict, post=None, weeks: int = 12, delete=None) -> tuple[int, dict]:
    payload = parse(data)
    known = {int(k): ExerciseFacts.model_validate(v) for k, v in facts.items()}
    check = validate(
        payload.program, payload.base, payload.screening, payload.today, known, REGISTRY
    )
    warnings = [w.model_dump(exclude_none=True) for w in check.warnings]
    if not check.ok:
        violations = [v.model_dump(exclude_none=True) for v in check.violations]
        return 1, {"violations": violations, "warnings": warnings}
    plan = plan_routine(payload, next_monday(payload.today), weeks)
    entries = sum(len(s["entries"]) for d in plan["days"] for s in d["slots"])
    report = {"routine": plan["routine"], "days": len(plan["days"]), "entries": entries}
    report["warnings"] = warnings
    if post is not None:
        report["routine_id"] = apply_plan(plan, post, delete)
    return 0, report


def exercise_ids(data: dict) -> set[int]:
    return {
        ex["exercise_id"]
        for d in data["program"]["days"]
        for b in d.get("blocks", [])
        for ex in b["exercises"]
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, required=True, help="program, base, screening")
    parser.add_argument("--env", type=Path, required=True, help="WGER_BASE_URL and WGER_API_KEY")
    parser.add_argument("--weeks", type=int, default=12, help="routine length")
    parser.add_argument("--apply", action="store_true", help="write the routine")
    parser.add_argument(
        "--target", help="USER@HOST the dry run printed; --apply writes only to that account"
    )
    args = parser.parse_args(argv)

    env = read_env(args.env)
    base, key = env["WGER_BASE_URL"], env["WGER_API_KEY"]
    username = request(base, key, "GET", "userprofile/")["username"]
    target = f"{username}@{urllib.parse.urlsplit(base).hostname}"
    print(f"Target: {target}")
    if args.apply and args.target != target:
        print(
            f"\nRefused: --target {args.target or '(missing)'} does not match the account this "
            f"file writes to. Confirm it with the user and pass --target {target}; "
            "nothing was written."
        )
        return 2
    data = json.loads(args.program.read_text(encoding="utf-8"))
    facts = {}
    for exercise_id in sorted(exercise_ids(data)):
        try:
            facts[exercise_id] = facts_from_info(
                request(base, key, "GET", f"exerciseinfo/{exercise_id}/")
            )
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise

    def post(path, body):
        return request(base, key, "POST", path, body)

    def delete(path):
        return request(base, key, "DELETE", path)

    code, report = run(data, facts, post if args.apply else None, args.weeks, delete)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if code:
        print("\nRefused: the engine reported violations; nothing was written.")
    elif not args.apply:
        print("\nNothing written. Run again with --apply to create the routine.")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
