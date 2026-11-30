"""Import one person's strength sets from an amá export into wger, one log per set.

The plan is computed first and printed; nothing is written without --apply. Running it again
only sends the sets wger does not have yet, so exercises that were still waiting for a wger id
can be imported later. Quarantined exercises stay out unless --classify says what their weight
means: for an assisted exercise it is the help the machine gave, stored as a positive number
whatever sign the export used, and a bodyweight exercise is logged without weight.

    uv run python scripts/import_logs.py --export LOGS.json --map MAP.json --env ACCOUNT.env
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from collections import Counter
from pathlib import Path

QUARANTINE = {"weighted_pull_up", "weighted_dips"}
LB, KG, REPETITIONS = 2, 1, 1
USABLE = {"auto", "approved"}


def read_export(text: str) -> list[dict]:
    rows = []
    for block in json.loads(text):
        rows += block["results"]
    return rows


def _number(value):
    return None if value is None else float(value)


def _key(exercise, date: str, reps, weight) -> tuple:
    return (int(exercise), date[:10], _number(reps), _number(weight))


SKIPPED = ("quarantined", "not_strength", "waiting", "negative_weight")
LOADS = {"assisted", "bodyweight"}


def _classified_weight(load: str, weight):
    if load == "assisted":
        return None if weight is None else abs(weight)
    return None


def plan_import(rows, mapping, existing, quarantine, weight_unit, tz, classified=None):
    classified = classified or {}
    for key, entry in classified.items():
        if entry.get("load") not in LOADS or not entry.get("wger_id"):
            raise ValueError(f"{key}: a classification needs a wger_id and a load in {LOADS}")
    logs = []
    report = {"imported": 0, "already_in_wger": 0, "notes_not_imported": 0}
    report |= {name: Counter() for name in (*SKIPPED, "classified")}
    already = Counter(
        _key(e["exercise"], e["date"], e["repetitions"], e["weight"]) for e in existing
    )
    for row in rows:
        key = row["exercise_key"]
        if row.get("notes"):
            report["notes_not_imported"] += 1
        load = classified.get(key, {}).get("load")
        if key in quarantine and load is None:
            report["quarantined"][key] += 1
            continue
        if row["modality"] != "strength":
            report["not_strength"][key] += 1
            continue
        entry = classified.get(key) or mapping.get(key) or {}
        if load is None and (entry.get("status") not in USABLE or not entry.get("wger_id")):
            report["waiting"][key] += 1
            continue
        for item in json.loads(row["entries"]):
            weight = item.get("weight")
            if load is not None:
                weight = _classified_weight(load, weight)
            elif weight is not None and weight < 0:
                report["negative_weight"][key] += 1
                continue
            match = _key(entry["wger_id"], row["logged_on"], item.get("reps"), weight)
            if already[match]:
                already[match] -= 1
                report["already_in_wger"] += 1
                continue
            logs.append(
                {
                    "exercise": entry["wger_id"],
                    "date": f"{row['logged_on']}T12:00:00{tz}",
                    "repetitions": item.get("reps"),
                    "repetitions_unit": REPETITIONS,
                    "weight": weight,
                    "weight_unit": weight_unit,
                    "rir": item.get("rir"),
                }
            )
            report["imported"] += 1
            if load is not None:
                report["classified"][key] += 1
    for name in (*SKIPPED, "classified"):
        report[name] = dict(report[name])
    return logs, report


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
            "User-Agent": "three-pounds-import",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def existing_logs(base: str, key: str) -> list[dict]:
    out, path = [], "workoutlog/?limit=200"
    while path:
        page = request(base, key, "GET", path)
        out += page["results"]
        path = page["next"].split("/api/v2/", 1)[1] if page["next"] else None
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--env", type=Path, required=True, help="WGER_BASE_URL and WGER_API_KEY")
    parser.add_argument(
        "--classify",
        type=Path,
        help="JSON object: quarantined key -> {wger_id, load: assisted|bodyweight}",
    )
    parser.add_argument("--unit", choices=["lb", "kg"], default="lb")
    parser.add_argument("--tz", default="-06:00", help="UTC offset written on each log's date")
    parser.add_argument("--apply", action="store_true", help="send the logs; otherwise report")
    args = parser.parse_args(argv)

    env = read_env(args.env)
    base, key = env["WGER_BASE_URL"], env["WGER_API_KEY"]
    rows = read_export(args.export.read_text(encoding="utf-8"))
    mapping = json.loads(args.map.read_text(encoding="utf-8"))
    logs, report = plan_import(
        rows,
        mapping,
        existing_logs(base, key),
        QUARANTINE,
        LB if args.unit == "lb" else KG,
        args.tz,
        json.loads(args.classify.read_text(encoding="utf-8")) if args.classify else None,
    )
    print(json.dumps(report, indent=2))
    if not args.apply:
        print(f"\n{len(logs)} logs would be sent. Run again with --apply to send them.")
        return 0
    for number, log in enumerate(logs, 1):
        request(base, key, "POST", "workoutlog/", log)
        if number % 50 == 0:
            print(f"sent {number}/{len(logs)}")
    print(f"sent {len(logs)} logs")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
