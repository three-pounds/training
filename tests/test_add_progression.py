import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "add_progression", Path(__file__).parents[1] / "scripts" / "add_progression.py"
)
ap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ap)


def config(id, value, iteration=1, operation="r", requirements=None):
    return {
        "id": id,
        "iteration": iteration,
        "value": value,
        "operation": operation,
        "requirements": requirements,
    }


def entry(id=7, exercise=538, reps=5, max_reps=7, weight=120, extra_weight=()):
    return {
        "id": id,
        "exercise": exercise,
        "repetitions_configs": [config(70, f"{reps}.00")],
        "max_repetitions_configs": [config(71, f"{max_reps}.00")] if max_reps else [],
        "weight_configs": ([config(72, f"{weight}.00")] if weight is not None else [])
        + list(extra_weight),
    }


def test_wger_27_progresses_when_the_top_of_the_range_is_reached():
    ops, _ = ap.plan_progression([entry()], {538: 5}, mode="2.7")
    assert ("PATCH", "repetitions-config/70/", {"value": 7}) in ops
    assert ("DELETE", "max-repetitions-config/71/", None) in ops
    assert (
        "POST",
        "weight-config/",
        {
            "slot_entry": 7,
            "iteration": 2,
            "value": 5,
            "operation": "+",
            "step": "abs",
            "repeat": True,
            "requirements": {"rules": ["repetitions", "rir"], "all_sets": True},
        },
    ) in ops


def test_wger_28_keeps_the_range_and_gates_on_every_set_at_the_top():
    ops, _ = ap.plan_progression([entry()], {538: 5}, mode="2.8")
    assert not [op for op in ops if op[1].startswith(("repetitions-config", "max-repetitions"))]
    posted = [body for method, path, body in ops if method == "POST"]
    assert posted[0]["requirements"] == {"rules": ["max_repetitions", "rir"], "all_sets": True}


def test_an_assisted_exercise_progresses_by_taking_assistance_away():
    ops, _ = ap.plan_progression([entry(exercise=1929)], {1929: -5}, mode="2.7")
    posted = [body for method, path, body in ops if method == "POST"]
    assert (posted[0]["operation"], posted[0]["value"]) == ("-", 5)


def test_an_exercise_without_an_increment_is_left_alone():
    ops, report = ap.plan_progression([entry(exercise=283)], {}, mode="2.7")
    assert ops == []
    assert report["no_increment"] == [283]


def test_an_entry_without_a_starting_weight_is_left_alone():
    ops, report = ap.plan_progression([entry(weight=None)], {538: 5}, mode="2.7")
    assert ops == []
    assert report["no_weight"] == [538]


def test_an_entry_that_already_progresses_is_not_touched_again():
    gated = config(
        73,
        "5.00",
        iteration=2,
        operation="+",
        requirements={"rules": ["repetitions", "rir"], "all_sets": True},
    )
    ops, report = ap.plan_progression([entry(extra_weight=[gated])], {538: 5}, mode="2.7")
    assert ops == []
    assert report["already"] == [538]
