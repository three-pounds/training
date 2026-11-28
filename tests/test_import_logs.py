import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "import_logs", Path(__file__).parents[1] / "scripts" / "import_logs.py"
)
il = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(il)

MAPPING = {
    "leg_press": {"wger_id": 371, "status": "auto"},
    "face_pull": {"wger_id": 222, "status": "approved"},
    "lat_pulldown": {"wger_id": None, "status": "to-create"},
}
QUARANTINE = {"weighted_pull_up"}


def row(key="leg_press", day="2026-10-23", entries=None, modality="strength", notes=None):
    entries = [{"weight": 450, "reps": 12, "rir": 2}] if entries is None else entries
    return {
        "exercise_key": key,
        "logged_on": day,
        "modality": modality,
        "entries": json.dumps(entries),
        "notes": notes,
    }


def plan(rows, existing=(), quarantine=QUARANTINE):
    return il.plan_import(rows, MAPPING, list(existing), quarantine, weight_unit=2, tz="-06:00")


def test_each_set_of_a_mapped_exercise_becomes_one_log():
    logs, report = plan([row(entries=[{"weight": 450, "reps": 12, "rir": 2}] * 2)])
    assert (
        logs
        == [
            {
                "exercise": 371,
                "date": "2026-10-23T12:00:00-06:00",
                "repetitions": 12,
                "repetitions_unit": 1,
                "weight": 450,
                "weight_unit": 2,
                "rir": 2,
            }
        ]
        * 2
    )
    assert report["imported"] == 2


def test_a_set_without_weight_is_logged_without_weight():
    logs, _ = plan([row(key="face_pull", entries=[{"reps": 15, "rir": 2}])])
    assert logs[0]["weight"] is None


def test_quarantined_exercises_are_not_imported():
    logs, report = plan([row(key="weighted_pull_up", entries=[{"weight": -135, "reps": 6}])])
    assert logs == []
    assert report["quarantined"] == {"weighted_pull_up": 1}


def test_sets_that_are_not_weights_are_not_imported():
    logs, report = plan([row(key="swim", modality="swim", entries=[{"meters": 800}])])
    assert logs == []
    assert report["not_strength"] == {"swim": 1}


def test_an_exercise_without_a_wger_id_waits():
    logs, report = plan([row(key="lat_pulldown"), row(key="unknown_key")])
    assert logs == []
    assert report["waiting"] == {"lat_pulldown": 1, "unknown_key": 1}


def test_a_negative_weight_is_never_imported():
    logs, report = plan([row(entries=[{"weight": -20, "reps": 8}, {"weight": 450, "reps": 12}])])
    assert [log["weight"] for log in logs] == [450]
    assert report["negative_weight"] == {"leg_press": 1}


def test_a_set_already_in_wger_is_not_imported_twice():
    existing = [
        {
            "exercise": 371,
            "date": "2026-10-23T18:00:00-06:00",
            "repetitions": "12.00",
            "weight": "450.00",
        }
    ]
    sets = [{"weight": 450, "reps": 12, "rir": 2}] * 3
    logs, report = plan([row(entries=sets)], existing=existing)
    assert len(logs) == 2
    assert report["already_in_wger"] == 1


def test_free_notes_are_counted_but_never_sent():
    logs, report = plan([row(notes="felt a twinge in the knee")])
    assert all("notes" not in log and "comment" not in log for log in logs)
    assert report["notes_not_imported"] == 1


def test_reads_the_rows_of_a_wrangler_json_export():
    export = [{"results": [row()], "success": True, "meta": {}}]
    assert il.read_export(json.dumps(export)) == [row()]


CLASSIFIED = {
    "weighted_pull_up": {"wger_id": 1929, "load": "assisted"},
    "weighted_dips": {"wger_id": 194, "load": "bodyweight"},
}


def plan_classified(rows, existing=()):
    quarantine = {"weighted_pull_up", "weighted_dips"}
    return il.plan_import(
        rows, MAPPING, list(existing), quarantine, 2, "-06:00", classified=CLASSIFIED
    )


def test_a_classified_assisted_set_is_logged_with_the_assistance_as_its_weight():
    sets = [{"weight": -135, "reps": 7, "rir": 0}, {"weight": 135, "reps": 10, "rir": 2}]
    logs, report = plan_classified([row(key="weighted_pull_up", entries=sets)])
    assert [(log["exercise"], log["weight"], log["repetitions"]) for log in logs] == [
        (1929, 135, 7),
        (1929, 135, 10),
    ]
    assert report["imported"] == 2
    assert report["quarantined"] == {}
    assert report["classified"] == {"weighted_pull_up": 2}


def test_a_classified_bodyweight_set_is_logged_without_weight():
    logs, _ = plan_classified([row(key="weighted_dips", entries=[{"weight": 0, "reps": 10}])])
    assert [(log["exercise"], log["weight"], log["repetitions"]) for log in logs] == [
        (194, None, 10)
    ]


def test_a_classified_set_already_in_wger_is_not_imported_twice():
    existing = [
        {
            "exercise": 1929,
            "date": "2026-10-23T12:00:00-06:00",
            "repetitions": "7.00",
            "weight": "135.00",
        }
    ]
    sets = [{"weight": -135, "reps": 7, "rir": 0}]
    logs, report = plan_classified([row(key="weighted_pull_up", entries=sets)], existing)
    assert logs == []
    assert report["already_in_wger"] == 1


def test_a_quarantined_key_without_a_classification_stays_out():
    only_pull_ups = {"weighted_pull_up": CLASSIFIED["weighted_pull_up"]}
    dips = row(key="weighted_dips", entries=[{"weight": 0, "reps": 10}])
    logs, report = il.plan_import(
        [dips],
        MAPPING,
        [],
        {"weighted_pull_up", "weighted_dips"},
        2,
        "-06:00",
        classified=only_pull_ups,
    )
    assert logs == []
    assert report["quarantined"] == {"weighted_dips": 1}


def test_an_unknown_load_in_the_classification_is_refused():
    bad = {"weighted_pull_up": {"wger_id": 1929, "load": "added"}}
    try:
        il.plan_import(
            [row(key="weighted_pull_up")], MAPPING, [], QUARANTINE, 2, "-06:00", classified=bad
        )
    except ValueError as error:
        assert "weighted_pull_up" in str(error)
    else:
        raise AssertionError("an unknown load was accepted")
