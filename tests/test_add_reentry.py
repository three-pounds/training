import importlib.util
import sys
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("add_reentry", SCRIPTS / "add_reentry.py")
ar = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ar)

GATE = {"rules": ["repetitions", "rir"], "all_sets": True}
START = date(2026, 11, 27)
END = date(2027, 2, 25)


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


def entry(weight="120.00", step=5, rir="2.0", sets="3", extra=()):
    weights = []
    if weight is not None:
        weights.append(config(72, weight))
    if step:
        weights.append(
            config(73, f"{step}.00", 2, "+", "abs", repeat=True, requirements=GATE),
        )
    entry = {
        "id": 7,
        "exercise": 538,
        "weight_configs": weights,
        "rir_configs": [config(74, rir)] if rir is not None else [],
        "set_nr_configs": [config(75, sets)],
    }
    for kind, cfg in extra:
        entry[kind].append(cfg)
    return entry


def posted(ops, kind, iteration):
    return [
        body
        for method, path, body in ops
        if method == "POST" and path == f"{kind}/" and body["iteration"] == iteration
    ]


def deleted(ops):
    return sorted(path for method, path, _ in ops if method == "DELETE")


def test_two_weeks_without_training_is_a_break_and_returns_the_current_week():
    today = date(2026, 12, 25)  # week 5
    assert ar.break_week(START, END, today, last_log=date(2026, 12, 11), logged_today=False) == 5


def test_less_than_two_weeks_is_not_a_break():
    today = date(2026, 12, 25)
    assert ar.break_week(START, END, today, last_log=date(2026, 12, 12), logged_today=False) is None


def test_a_session_already_logged_today_means_the_return_already_happened():
    today = date(2026, 12, 25)
    assert ar.break_week(START, END, today, last_log=date(2026, 11, 1), logged_today=True) is None


def test_the_first_week_of_a_routine_is_left_to_its_own_starting_plan():
    assert ar.break_week(START, END, START, last_log=date(2026, 11, 1), logged_today=False) is None


def test_week_one_after_a_break_uses_starting_loads_two_sets_and_rir_three_to_four():
    ops, report = ar.plan_reentry([entry()], START, END, week=4)
    [weight] = posted(ops, "weight-config", 4)
    assert (weight["operation"], weight["value"], weight["repeat"]) == ("r", 120.0, False)
    [sets] = posted(ops, "sets-config", 4)
    assert (sets["operation"], sets["value"]) == ("r", 2)
    [rir] = posted(ops, "rir-config", 4)
    assert (rir["operation"], rir["value"]) == ("r", 4)
    assert report["reentry"] == [538]


def test_week_two_restores_the_full_sets_and_rir_at_the_same_load():
    ops, _ = ar.plan_reentry([entry()], START, END, week=4)
    assert posted(ops, "weight-config", 5) == []
    [sets] = posted(ops, "sets-config", 5)
    assert sets["value"] == 3
    [rir] = posted(ops, "rir-config", 5)
    assert rir["value"] == 2


def test_double_progression_resumes_from_week_three():
    ops, _ = ar.plan_reentry([entry()], START, END, week=2)
    [resumed] = posted(ops, "weight-config", 4)
    assert (resumed["operation"], resumed["value"], resumed["repeat"]) == ("+", 5.0, True)
    assert resumed["requirements"] == GATE
    assert deleted(ops) == ["weight-config/73/"]


def test_a_deload_inside_the_return_window_is_removed_with_its_restore():
    deload = [
        ("weight_configs", config(80, "15.00", 6, "-", "abs")),
        ("weight_configs", config(81, "15.00", 7, "+", "abs")),
        ("weight_configs", config(82, "5.00", 8, "+", "abs", True, GATE)),
        ("rir_configs", config(83, "4.0", 6)),
        ("rir_configs", config(84, "2.0", 7)),
    ]
    ops, _ = ar.plan_reentry([entry(extra=deload)], START, END, week=4)
    assert deleted(ops) == [
        "rir-config/83/",
        "rir-config/84/",
        "weight-config/80/",
        "weight-config/81/",
    ]
    assert [m for m, _, _ in ops].index("POST") > [m for m, _, _ in ops].index("DELETE")


def test_a_bodyweight_exercise_gets_fewer_sets_and_more_rir_only():
    ops, _ = ar.plan_reentry([entry(weight=None, step=0)], START, END, week=4)
    assert posted(ops, "weight-config", 4) == []
    assert [b["value"] for b in posted(ops, "sets-config", 4)] == [2]
    assert [b["value"] for b in posted(ops, "rir-config", 4)] == [4]


def test_a_low_rir_rises_at_least_to_three():
    ops, _ = ar.plan_reentry([entry(rir="0.0")], START, END, week=4)
    assert [b["value"] for b in posted(ops, "rir-config", 4)] == [3]


def test_nothing_is_written_past_the_end_of_the_routine():
    ops, _ = ar.plan_reentry([entry()], START, END, week=13)
    assert sorted({b["iteration"] for _, _, b in ops if b}) == [13]


def test_an_entry_that_already_has_its_return_is_not_touched_again():
    done = ("set_nr_configs", config(90, "2", 4))
    ops, report = ar.plan_reentry([entry(extra=[done])], START, END, week=4)
    assert ops == []
    assert report["already"] == [538]
