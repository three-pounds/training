import importlib.util
import sys
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("add_deload", SCRIPTS / "add_deload.py")
ad = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ad)

GATE = {"rules": ["repetitions", "rir"], "all_sets": True}
START = date(2026, 11, 27)
SEVEN_WEEKS = date(2027, 1, 14)
THIRTEEN_WEEKS = date(2027, 2, 25)


def config(id, value, iteration=1, operation="r", step="na", repeat=False, requirements=None):
    return {
        "id": id,
        "iteration": iteration,
        "value": value,
        "operation": operation,
        "step": step,
        "repeat": repeat,
        "requirements": requirements,
    }


def entry(id=7, exercise=538, weight="120.00", step=5, rir="2.0", extra_weight=()):
    weights = []
    if weight is not None:
        weights.append(config(72, weight))
    if step:
        weights.append(
            config(
                73,
                f"{abs(step)}.00",
                iteration=2,
                operation="+" if step > 0 else "-",
                step="abs",
                repeat=True,
                requirements=GATE,
            )
        )
    return {
        "id": id,
        "exercise": exercise,
        "weight_configs": weights + list(extra_weight),
        "rir_configs": [config(74, rir)] if rir is not None else [],
    }


def posted(ops, kind, iteration):
    return [
        body
        for method, path, body in ops
        if method == "POST" and path == f"{kind}/" and body["iteration"] == iteration
    ]


def test_the_sixth_week_lightens_the_load_and_raises_the_rir():
    ops, report = ad.plan_deload([entry()], START, SEVEN_WEEKS)
    [weight] = posted(ops, "weight-config", 6)
    assert (weight["operation"], weight["step"], weight["value"], weight["repeat"]) == (
        "-",
        "abs",
        15,
        False,
    )
    assert weight["slot_entry"] == 7
    [rir] = posted(ops, "rir-config", 6)
    assert (rir["operation"], rir["value"]) == ("r", 4)
    assert report["deloaded"] == [538]


def test_the_week_after_restores_the_load_and_the_rir_without_progressing():
    ops, _ = ad.plan_deload([entry()], START, SEVEN_WEEKS)
    [weight] = posted(ops, "weight-config", 7)
    assert (weight["operation"], weight["step"], weight["value"]) == ("+", "abs", 15)
    assert weight["requirements"] is None
    [rir] = posted(ops, "rir-config", 7)
    assert (rir["operation"], rir["value"]) == ("r", 2)


def test_progression_resumes_two_weeks_after_the_deload_with_the_same_rule():
    ops, _ = ad.plan_deload([entry()], START, THIRTEEN_WEEKS)
    [resumed] = posted(ops, "weight-config", 8)
    assert (resumed["operation"], resumed["step"], resumed["value"], resumed["repeat"]) == (
        "+",
        "abs",
        5,
        True,
    )
    assert resumed["requirements"] == GATE


def test_every_sixth_week_of_the_routine_is_a_deload_and_nothing_is_written_past_its_end():
    ops, _ = ad.plan_deload([entry()], START, THIRTEEN_WEEKS)
    weeks = sorted({body["iteration"] for _, _, body in ops})
    assert weeks == [6, 7, 8, 12, 13]


def test_an_assisted_exercise_deloads_by_adding_assistance():
    ops, _ = ad.plan_deload([entry(exercise=1929, weight="60.00", step=-5)], START, SEVEN_WEEKS)
    [deload] = posted(ops, "weight-config", 6)
    [restore] = posted(ops, "weight-config", 7)
    assert (deload["operation"], deload["value"]) == ("+", 5)
    assert (restore["operation"], restore["value"]) == ("-", 5)


def test_the_deload_is_twelve_percent_rounded_to_the_exercise_increment():
    ops, _ = ad.plan_deload([entry(exercise=1414, weight="190.00", step=10)], START, SEVEN_WEEKS)
    assert [b["value"] for b in posted(ops, "weight-config", 6)] == [20]


def test_a_weighted_exercise_without_progression_falls_back_to_a_percentage():
    ops, _ = ad.plan_deload([entry(step=0)], START, SEVEN_WEEKS)
    [deload] = posted(ops, "weight-config", 6)
    [restore] = posted(ops, "weight-config", 7)
    assert (deload["step"], deload["value"]) == ("percent", 12)
    assert (restore["step"], restore["value"]) == ("percent", 13.64)
    assert posted(ops, "weight-config", 8) == []


def test_a_bodyweight_exercise_only_gets_the_higher_rir():
    ops, report = ad.plan_deload([entry(exercise=283, weight=None, step=0)], START, SEVEN_WEEKS)
    assert posted(ops, "weight-config", 6) == []
    assert posted(ops, "weight-config", 7) == []
    assert [b["value"] for b in posted(ops, "rir-config", 6)] == [4]


def test_an_rir_already_at_four_is_left_as_is():
    ops, _ = ad.plan_deload([entry(rir="4.0")], START, SEVEN_WEEKS)
    assert posted(ops, "rir-config", 6) == []
    assert posted(ops, "rir-config", 7) == []


def test_an_entry_that_already_has_its_deload_is_not_touched_again():
    done = config(75, "12.00", iteration=6, operation="-", step="percent")
    ops, report = ad.plan_deload([entry(extra_weight=[done])], START, SEVEN_WEEKS)
    assert ops == []
    assert report["already"] == [538]
