"""Add double progression to every weighted exercise of a wger routine, using wger's own rules.

From the second week on, each exercise gets a repeating weight change gated on the previous
week's logs: the load moves by its increment only after the sets reach the top of the rep range
at the planned RiR, and holds otherwise. A negative increment takes assistance away.

wger 2.7 has no rule for the top of a range and checks a single set, so in mode 2.7 the planned
reps are set to the top of the range. In mode 2.8 the range stays and every set must reach it.
The plan is printed; nothing is written without --apply.

    uv run python scripts/add_progression.py --routine ID --increments FILE --env ACCOUNT.env
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

RULES = {"2.7": ["repetitions", "rir"], "2.8": ["max_repetitions", "rir"]}


def _is_gated(cfg: dict) -> bool:
    return cfg.get("iteration", 1) > 1 and bool(cfg.get("requirements"))


def plan_progression(entries, increments, mode):
    ops, report = [], {"no_increment": [], "no_weight": [], "already": [], "added": []}
    for entry in entries:
        exercise = entry["exercise"]
        step = increments.get(exercise)
        if not step:
            report["no_increment"].append(exercise)
            continue
        weights = entry["weight_configs"]
        if not weights:
            report["no_weight"].append(exercise)
            continue
        if any(_is_gated(cfg) for cfg in weights):
            report["already"].append(exercise)
            continue
        if mode == "2.7" and entry["max_repetitions_configs"]:
            top = entry["max_repetitions_configs"][0]
            ops.append(
                (
                    "PATCH",
                    f"repetitions-config/{entry['repetitions_configs'][0]['id']}/",
                    {"value": int(float(top["value"]))},
                )
            )
            ops.append(("DELETE", f"max-repetitions-config/{top['id']}/", None))
        ops.append(
            (
                "POST",
                "weight-config/",
                {
                    "slot_entry": entry["id"],
                    "iteration": 2,
                    "value": abs(step),
                    "operation": "+" if step > 0 else "-",
                    "step": "abs",
                    "repeat": True,
                    "requirements": {"rules": RULES[mode], "all_sets": True},
                },
            )
        )
        report["added"].append(exercise)
    return ops, report


def read_env(path: Path) -> dict:
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
    return {k.strip(): v.strip() for k, v in pairs}


def request(base: str, key: str, method: str, path: str, body=None):
    req = urllib.request.Request(
        f"{base.rstrip('/')}/api/v2/{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Authorization": f"Token {key}",
            "Content-Type": "application/json",
            "User-Agent": "three-pounds-progression",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        raw = response.read()
        return json.loads(raw) if raw else {}


def routine_entries(structure: dict) -> list[dict]:
    return [e for day in structure["days"] for slot in day["slots"] for e in slot["entries"]]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--routine", required=True)
    parser.add_argument(
        "--increments",
        type=Path,
        required=True,
        help="JSON object: wger exercise id -> load step (negative = assistance)",
    )
    parser.add_argument("--env", type=Path, required=True, help="WGER_BASE_URL and WGER_API_KEY")
    parser.add_argument("--mode", choices=sorted(RULES), default="2.7", help="wger server version")
    parser.add_argument("--apply", action="store_true", help="write the changes; otherwise report")
    args = parser.parse_args(argv)

    env = read_env(args.env)
    base, key = env["WGER_BASE_URL"], env["WGER_API_KEY"]
    increments = {int(k): v for k, v in json.loads(args.increments.read_text()).items()}
    structure = request(base, key, "GET", f"routine/{args.routine}/structure/")
    ops, report = plan_progression(routine_entries(structure), increments, args.mode)
    print(json.dumps(report, indent=2))
    if not args.apply:
        print(f"\n{len(ops)} changes would be written. Run again with --apply to write them.")
        return 0
    for method, path, body in ops:
        request(base, key, method, path, body)
    print(f"wrote {len(ops)} changes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
