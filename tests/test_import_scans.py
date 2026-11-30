import importlib.util
import sys
from pathlib import Path

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("import_scans", SCRIPTS / "import_scans.py")
isc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(isc)

CATEGORIES = {
    "Body weight": "c-weight",
    "Grasa corporal": "c-fat",
    "Masa libre de grasa": "c-ffm",
    "Masa muscular esquelética": "c-smm",
    "Grasa visceral": "c-visc",
}


def scan(on="2026-01-10", scan_id=7, **over):
    base = {
        "id": scan_id,
        "scanned_on": on,
        "weight_kg": 80.5,
        "body_fat_pct": 20.0,
        "skeletal_muscle_kg": 36.0,
        "visceral_fat_level": 8,
        "metrics": {"fat_free_mass_kg": 64.4},
        "lean_mass_kg": 64.39,
    }
    return {**base, **over}


def plan(scans, existing=()):
    return isc.plan_import(scans, CATEGORIES, list(existing), tz="-06:00")


def test_each_scan_becomes_one_measurement_per_category():
    entries, report = plan([scan()])
    assert sorted((e["category"], e["value"]) for e in entries) == [
        ("c-fat", 20.0),
        ("c-ffm", 64.4),
        ("c-smm", 36.0),
        ("c-visc", 8),
        ("c-weight", 80.5),
    ]
    assert {e["date"] for e in entries} == {"2026-01-10T12:00:00-06:00"}
    assert all(e["notes"] == "InBody, amá #7" for e in entries)
    assert report["imported"] == 5


def test_the_body_weight_entry_says_it_is_in_kg():
    entries, _ = plan([scan()])
    weight = next(e for e in entries if e["category"] == "c-weight")
    assert weight["extra_data"] == {"unit": "kg"}
    assert all("extra_data" not in e for e in entries if e["category"] != "c-weight")


def test_fat_free_mass_falls_back_to_the_derived_lean_mass():
    entries, _ = plan([scan(metrics={})])
    assert next(e["value"] for e in entries if e["category"] == "c-ffm") == 64.39


def test_a_missing_value_is_skipped_and_counted():
    entries, report = plan([scan(visceral_fat_level=None)])
    assert "c-visc" not in {e["category"] for e in entries}
    assert report["missing"] == {"Grasa visceral": 1}


def test_a_measurement_already_in_wger_is_not_sent_twice():
    existing = [{"category": "c-weight", "date": "2026-01-10T12:00:00-06:00", "value": "80.50"}]
    entries, report = plan([scan()], existing)
    assert "c-weight" not in {e["category"] for e in entries}
    assert report["already_in_wger"] == 1
    assert report["imported"] == 4


def test_a_missing_category_in_wger_is_refused():
    partial = {k: v for k, v in CATEGORIES.items() if k != "Grasa visceral"}
    try:
        isc.plan_import([scan()], partial, [], tz="-06:00")
    except ValueError as error:
        assert "Grasa visceral" in str(error)
    else:
        raise AssertionError("a missing category was accepted")


def test_reads_the_scans_of_a_body_scan_history_export():
    assert isc.read_scans('[{"id": 1, "scanned_on": "2026-01-10"}]') == [
        {"id": 1, "scanned_on": "2026-01-10"}
    ]
