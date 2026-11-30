"""Import one person's InBody scans from an amá body_scan_history export into wger measurements.

Each scan becomes one measurement per category: body weight in the official "Body weight"
category (kg), body fat %, fat-free mass, skeletal muscle mass and visceral fat level in the
categories named below, which must already exist in wger. Body composition stays metric.

The plan is computed first and printed; nothing is written without --apply. Running it again
only sends the measurements wger does not have yet (same category and day).

    uv run python scripts/import_scans.py --scans SCANS.json --env ACCOUNT.env
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from add_progression import read_env, request

WEIGHT = "Body weight"
FIELDS = {
    WEIGHT: lambda s: s.get("weight_kg"),
    "Grasa corporal": lambda s: s.get("body_fat_pct"),
    "Masa libre de grasa": lambda s: (
        (s.get("metrics") or {}).get("fat_free_mass_kg") or s.get("lean_mass_kg")
    ),
    "Masa muscular esquelética": lambda s: s.get("skeletal_muscle_kg"),
    "Grasa visceral": lambda s: s.get("visceral_fat_level"),
}


def read_scans(text: str) -> list[dict]:
    return json.loads(text)


def plan_import(scans, categories, existing, tz):
    missing_categories = [name for name in FIELDS if name not in categories]
    if missing_categories:
        raise ValueError(f"categories missing in wger: {', '.join(missing_categories)}")
    seen = {(m["category"], m["date"][:10]) for m in existing}
    report = {"imported": 0, "already_in_wger": 0, "missing": Counter()}
    entries = []
    for scan in scans:
        day = scan["scanned_on"]
        for name, read in FIELDS.items():
            value = read(scan)
            if value is None:
                report["missing"][name] += 1
                continue
            category = categories[name]
            if (category, day) in seen:
                report["already_in_wger"] += 1
                continue
            entry = {
                "category": category,
                "date": f"{day}T12:00:00{tz}",
                "value": value,
                "notes": f"InBody, amá #{scan['id']}",
            }
            if name == WEIGHT:
                entry["extra_data"] = {"unit": "kg"}
            entries.append(entry)
            report["imported"] += 1
    return entries, report


def _all(base: str, key: str, path: str) -> list[dict]:
    out = []
    while path:
        page = request(base, key, "GET", path)
        out += page["results"]
        path = page["next"].split("/api/v2/", 1)[1] if page["next"] else None
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scans", type=Path, required=True, help="body_scan_history JSON list")
    parser.add_argument("--env", type=Path, required=True, help="WGER_BASE_URL and WGER_API_KEY")
    parser.add_argument("--tz", default="-06:00", help="UTC offset written on each date")
    parser.add_argument("--apply", action="store_true", help="send the measurements")
    args = parser.parse_args(argv)

    env = read_env(args.env)
    base, key = env["WGER_BASE_URL"], env["WGER_API_KEY"]
    categories = {c["name"]: c["id"] for c in _all(base, key, "measurement-category/?limit=100")}
    entries, report = plan_import(
        read_scans(args.scans.read_text(encoding="utf-8")),
        categories,
        _all(base, key, "measurement/?limit=200"),
        args.tz,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not args.apply:
        print(f"\n{len(entries)} measurements would be sent. Run again with --apply to send them.")
        return 0
    for entry in entries:
        request(base, key, "POST", "measurement/", entry)
    print(f"sent {len(entries)} measurements")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
