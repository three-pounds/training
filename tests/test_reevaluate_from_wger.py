import importlib.util
import json
import stat
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location(
    "reevaluate_from_wger", SCRIPTS / "reevaluate_from_wger.py"
)
rw = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rw)

CATEGORIES = [
    {"id": 1, "name": "Body weight"},
    {"id": 2, "name": "Masa libre de grasa"},
    {"id": 3, "name": "Grasa corporal"},
]


def m(category, day, value, **extra):
    return {"category": category, "date": f"{day}T12:00:00-06:00", "value": value, **extra}


MEASUREMENTS = [
    m(1, "2026-01-10", "80.5", extra_data={"unit": "kg"}),
    m(2, "2026-01-10", "64.4"),
    m(3, "2026-01-10", "20.0"),
    m(1, "2026-03-10", "78.0", extra_data={"unit": "kg"}),
    m(2, "2026-03-10", "64.0"),
    m(1, "2026-04-10", "77.0", extra_data={"unit": "kg"}),  # no lean mass
]


def test_scans_from_measurements_skip_incomplete_day():
    scans, skipped = rw.build_scans(CATEGORIES, MEASUREMENTS, standardized=True)
    assert [s.on for s in scans] == [date(2026, 1, 10), date(2026, 3, 10)]
    assert scans[0].weight_kg == 80.5 and scans[0].lean_kg == 64.4
    assert all(s.standardized for s in scans)
    assert skipped == [{"day": "2026-04-10", "missing": ["Masa libre de grasa"]}]


def test_body_weight_in_pounds_is_converted():
    ms = [
        m(1, "2026-01-10", "180", extra_data={"unit": "lb"}),
        m(2, "2026-01-10", "140"),
    ]
    scans, _ = rw.build_scans(CATEGORIES, ms, standardized=False)
    assert scans[0].weight_kg == pytest.approx(81.6466, abs=1e-3)
    assert not scans[0].standardized


def log(day, weight, unit, reps=5, rir=2, exercise=9):
    return {
        "exercise": exercise,
        "date": f"{day}T12:00:00-06:00",
        "repetitions": reps,
        "weight": weight,
        "weight_unit": unit,
        "rir": rir,
    }


def test_logs_map_units_and_skip_unusable():
    logs = [
        log("2026-01-10", "100.00", 1),
        log("2026-01-11", "225", 2),
        log("2026-01-12", "50", 99),  # unknown unit
        log("2026-01-13", None, 1),  # no weight
        log("2026-01-14", "60", 1, reps=None),
    ]
    sets, skipped = rw.logs_to_sets(logs)
    assert [(s.on, s.weight, s.unit, s.rir, s.deload) for s in sets] == [
        (date(2026, 1, 10), 100.0, "kg", 2.0, False),
        (date(2026, 1, 11), 225.0, "lb", 2.0, False),
    ]
    assert skipped == 3


def test_guard_refuses_anything_but_get():
    calls = []
    guarded = rw.get_only(lambda *a, **k: calls.append(a) or {})
    guarded("b", "k", "GET", "x/")
    with pytest.raises(PermissionError):
        guarded("b", "k", "POST", "x/", {"a": 1})
    assert len(calls) == 1


def fake_fetch(measurements=MEASUREMENTS, logs=()):
    def fetch(path):
        if path.startswith("measurement-category"):
            return CATEGORIES
        if path.startswith("measurement/"):
            return measurements
        if path.startswith("workoutlog"):
            return list(logs)
        raise AssertionError(path)

    return fetch


def run(tmp_path, *flags, fetch=None, tree=None):
    state = tmp_path / "state" / "last.json"
    out = rw.run(["--state", str(state), *flags], fetch or fake_fetch(), tree=tree or rw.reevaluate)
    return out, state


def test_not_standardized_flows_to_tree(tmp_path):
    out, _ = run(tmp_path)
    assert out["verdict"]["leaf"] == "rescan_standardized"
    assert out["scans_used"] == 2
    assert out["latest_scan"] == "2026-03-10"
    assert out["skipped_days"] == [{"day": "2026-04-10", "missing": ["Masa libre de grasa"]}]
    assert out["strength_trend"]["trend"] is None


def test_standardized_flag_and_options_reach_tree(tmp_path):
    seen = {}

    def tree(scans, **kw):
        seen["scans"], seen["kw"] = scans, kw
        return rw.reevaluate(scans, **kw)

    run(
        tmp_path,
        "--standardized",
        "--lean-tolerance-kg",
        "0.5",
        "--protein-g-per-kg-ffm",
        "2.0",
        tree=tree,
    )
    assert all(s.standardized for s in seen["scans"])
    assert seen["kw"]["lean_tolerance_kg"] == 0.5
    assert seen["kw"]["protein_g_per_kg_ffm"] == 2.0
    assert seen["kw"]["strength_trend"] is None


def test_state_written_on_success_with_mode_0600(tmp_path):
    out, state = run(tmp_path)
    assert json.loads(state.read_text()) == {"latest_scan": "2026-03-10"}
    assert stat.S_IMODE(state.stat().st_mode) == 0o600
    assert not list(state.parent.glob("*.tmp"))


def test_no_new_scan_skips_tree(tmp_path):
    _, state = run(tmp_path)

    def boom(*a, **k):
        raise AssertionError("tree must not run")

    out, _ = run(tmp_path, tree=boom)
    assert out == {"new_scan": False, "latest_scan": "2026-03-10"}


def test_newer_scan_is_evaluated_and_state_updated(tmp_path):
    _, state = run(tmp_path)
    more = [*MEASUREMENTS, m(2, "2026-04-10", "63.5")]
    out, _ = run(tmp_path, fetch=fake_fetch(more))
    assert out["latest_scan"] == "2026-04-10"
    assert out["verdict"]["leaf"] == "rescan_standardized"
    assert json.loads(state.read_text()) == {"latest_scan": "2026-04-10"}


def test_force_evaluates_anyway(tmp_path):
    run(tmp_path)
    out, _ = run(tmp_path, "--force")
    assert out["verdict"]["leaf"] == "rescan_standardized"


def test_state_not_written_when_tree_fails(tmp_path):
    def boom(*a, **k):
        raise RuntimeError("x")

    state = tmp_path / "state" / "last.json"
    with pytest.raises(RuntimeError):
        run(tmp_path, tree=boom)
    assert not state.exists()


def test_no_scans_reports_without_state(tmp_path):
    out, state = run(tmp_path, fetch=fake_fetch([]))
    assert out["new_scan"] is False and out["latest_scan"] is None
    assert not state.exists()
