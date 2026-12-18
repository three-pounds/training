"""Run the reevaluation tree on the scans and workout logs in wger. Read-only.

Scans come from the wger measurements import_scans.py writes ("Body weight" and
"Masa libre de grasa"); strength comes from the workout logs. Only GET requests are ever
sent: a guard refuses every other method, and nothing is written to wger.

wger does not record the conditions of a scan, so you must say so: pass --standardized only
when every scan was taken under the same conditions (same time of day, fasted, hydration).
Without it the script reports the conditions as unconfirmed and the tree answers
rescan_standardized.

The script reports only when a scan is newer than the last one evaluated; the date is kept in a
small state file (a date, no health values). --force evaluates anyway. The state is written only
after a successful evaluation.

    uv run python scripts/reevaluate_from_wger.py --env ACCOUNT.env [--standardized]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

from add_progression import read_env, request

from threepounds_training.reevaluation import Scan, reevaluate
from threepounds_training.strength import KG_PER_LB, LogSet, strength_trend_from_logs

WEIGHT = "Body weight"
LEAN = "Masa libre de grasa"
# wger weight_unit ids, as used by scripts/import_logs.py (LB, KG)
UNITS = {1: "kg", 2: "lb"}
DEFAULT_STATE = Path("~/.local/state/three-pounds/last-reevaluation.json")


def get_only(send):
    """Wrap a request function so that any method but GET raises."""

    def guarded(base, key, method, path, body=None):
        if method != "GET" or body is not None:
            raise PermissionError(f"read-only script: refused {method} {path}")
        return send(base, key, "GET", path)

    return guarded


def build_scans(categories, measurements, standardized):
    ids = {c["name"]: c["id"] for c in categories}
    days: dict[str, dict] = {}
    for item in measurements:
        for name in (WEIGHT, LEAN):
            if ids.get(name) == item["category"]:
                days.setdefault(item["date"][:10], {})[name] = item
    scans, skipped = [], []
    for day in sorted(days):
        row = days[day]
        missing = [n for n in (WEIGHT, LEAN) if n not in row or row[n].get("value") is None]
        if missing:
            skipped.append({"day": day, "missing": missing})
            continue
        weight = float(row[WEIGHT]["value"])
        if ((row[WEIGHT].get("extra_data") or {}).get("unit") or "kg").lower() == "lb":
            weight *= KG_PER_LB
        scans.append(
            Scan(
                on=date.fromisoformat(day),
                weight_kg=weight,
                lean_kg=float(row[LEAN]["value"]),
                standardized=standardized,
            )
        )
    return scans, skipped


def logs_to_sets(logs):
    sets, skipped = [], 0
    for log in logs:
        unit = UNITS.get(log.get("weight_unit"))
        if unit is None or log.get("weight") is None or not log.get("repetitions"):
            skipped += 1
            continue
        rir = log.get("rir")
        sets.append(
            LogSet(
                on=date.fromisoformat(log["date"][:10]),
                exercise_id=log["exercise"],
                weight=float(log["weight"]),
                unit=unit,
                reps=int(float(log["repetitions"])),
                rir=None if rir is None else float(rir),
                deload=False,
            )
        )
    return sets, skipped


def read_state(path: Path) -> date | None:
    try:
        return date.fromisoformat(json.loads(path.read_text())["latest_scan"])
    except OSError, ValueError, KeyError, TypeError:
        return None


def write_state(path: Path, latest: date) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps({"latest_scan": latest.isoformat()}))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", type=Path, help="WGER_BASE_URL and WGER_API_KEY")
    parser.add_argument(
        "--standardized",
        action="store_true",
        help="confirm every scan was taken under the same conditions; "
        "without it the conditions are unconfirmed",
    )
    parser.add_argument("--lean-tolerance-kg", type=float)
    parser.add_argument("--protein-g-per-kg-ffm", type=float)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE.expanduser())
    parser.add_argument("--force", action="store_true", help="evaluate even without a new scan")
    return parser.parse_args(argv)


def run(argv, fetch, tree=reevaluate):
    args = parse(argv)
    categories = fetch("measurement-category/?limit=100")
    scans, skipped = build_scans(
        categories, fetch("measurement/?limit=200"), standardized=args.standardized
    )
    latest = max((s.on for s in scans), default=None)
    previous = read_state(args.state)
    if latest is None or (not args.force and previous is not None and latest <= previous):
        return {"new_scan": False, "latest_scan": latest and latest.isoformat()}
    sets, skipped_logs = logs_to_sets(fetch("workoutlog/?limit=200"))
    strength = strength_trend_from_logs(sets)
    verdict = tree(
        scans,
        lean_tolerance_kg=args.lean_tolerance_kg,
        protein_g_per_kg_ffm=args.protein_g_per_kg_ffm,
        strength_trend=strength.trend,
    )
    report = {
        "new_scan": True,
        "latest_scan": latest.isoformat(),
        "verdict": verdict.model_dump(mode="json"),
        "strength_trend": strength.model_dump(mode="json"),
        "scans_used": len(scans),
        "skipped_days": skipped,
        "skipped_logs": skipped_logs,
    }
    if not args.standardized:
        report["scan_conditions"] = "unconfirmed: pass --standardized if every scan matched"
    write_state(args.state, latest)
    return report


def _all(send, base, key, path):
    out = []
    while path:
        page = send(base, key, "GET", path)
        out += page["results"]
        path = page["next"].split("/api/v2/", 1)[1] if page["next"] else None
    return out


def main(argv: list[str]) -> int:
    args = parse(argv)
    if args.env is None:
        raise SystemExit("--env is required")
    env = read_env(args.env)
    base, key = env["WGER_BASE_URL"], env["WGER_API_KEY"]
    send = get_only(request)
    print(
        json.dumps(
            run(argv, lambda path: _all(send, base, key, path)), indent=2, ensure_ascii=False
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
