import pytest
from mcp.client.client import Client

from threepounds_training.server import build_server

TODAY = "2026-12-01"
BASE = {
    "experience": "intermediate",
    "equipment": ["Barbell", "Bench", "Cable machine"],
    "resistance_days_per_week": 2,
    "minutes_per_session": 60,
    "goal": "hypertrophy",
    "unit": "lb",
    "in_caloric_deficit": False,
    "last_session_date": "2026-11-28",
}
BASIS = [
    {"name": "experience", "value": "intermediate"},
    {"name": "resistance_days_per_week", "value": 2},
    {"name": "minutes_per_session", "value": 60, "tolerance": 10},
    {"name": "goal", "value": "hypertrophy"},
]
SCREENING = {"leaf": "cleared", "on": "2026-06-01", "health_changed_since": False}
FACTS = {
    "1": {"equipment": ["Barbell", "Bench"]},
    "2": {"equipment": ["Cable machine"]},
    "3": {"equipment": []},
}
PROGRESSION = {"operation": "+", "step": "abs", "value": 5, "requirements": ["repetitions"]}


def exercise(exercise_id=1, **over):
    base = {
        "exercise_id": exercise_id,
        "sets": 3,
        "rep_low": 8,
        "rep_high": 12,
        "rir": 2,
        "rest_s": 120,
        "load": 100,
        "unit": "lb",
        "progression": PROGRESSION,
    }
    return {**base, **over}


def day(name, weekday, blocks=None, is_rest=False):
    blocks = [] if is_rest else blocks or [[exercise(1)], [exercise(2), exercise(3)]]
    return {
        "name": name,
        "weekday": weekday,
        "is_rest": is_rest,
        "blocks": [{"exercises": b} for b in blocks],
    }


async def gate(basis=BASIS):
    async with Client(build_server()) as client:
        result = await client.call_tool("design_gate", {"basis": basis})
    return result.structured_content["token"]


async def program(**over):
    base = {
        "name": "Bloque 1",
        "basis": BASIS,
        "design_gate": await gate(),
        "days": [day("A", 1), day("Descanso", 2, is_rest=True), day("B", 4)],
        "citations": [],
        "periodization": None,
        "reentry_week1": False,
    }
    return {**base, **over}


async def validate(prog, base=BASE, screening=SCREENING, today=TODAY, facts=FACTS):
    async with Client(build_server()) as client:
        result = await client.call_tool(
            "validate_program",
            {
                "program": prog,
                "base": base,
                "screening": screening,
                "today": today,
                "exercise_facts": facts,
            },
        )
    return result.structured_content


def rules(out):
    return [v["rule"] for v in out["violations"]]


@pytest.mark.anyio
async def test_a_coherent_program_passes():
    out = await validate(await program())
    assert out["ok"] is True
    assert out["violations"] == []


@pytest.mark.anyio
async def test_h1_a_person_not_cleared_gets_their_screening_leaf_back():
    out = await validate(await program(), screening={**SCREENING, "leaf": "stop_see_a_doctor"})
    assert out["ok"] is False
    assert out["violations"][0]["rule"] == "H1"
    assert out["violations"][0]["leaf"] == "stop_see_a_doctor"


@pytest.mark.anyio
async def test_h2_a_screening_older_than_a_year_or_after_a_health_change_must_be_redone():
    old = await validate(await program(), screening={**SCREENING, "on": "2025-11-30"})
    changed = await validate(await program(), screening={**SCREENING, "health_changed_since": True})
    for out in (old, changed):
        assert rules(out) == ["H2"]
        assert out["violations"][0]["leaf"] == "rescreen"
    fresh = await validate(await program(), screening={**SCREENING, "on": "2025-12-01"})
    assert fresh["ok"] is True


@pytest.mark.anyio
async def test_h3_every_missing_base_field_is_named():
    base = {k: v for k, v in BASE.items() if k not in ("unit", "last_session_date")}
    out = await validate(await program(), base=base)
    h3 = [v for v in out["violations"] if v["rule"] == "H3"]
    assert [v["field"] for v in h3] == ["unit", "last_session_date"]


@pytest.mark.anyio
async def test_h3_no_previous_sessions_is_a_complete_answer():
    out = await validate(await program(), base={**BASE, "last_session_date": "none"})
    assert out["ok"] is True


@pytest.mark.anyio
async def test_h4_a_base_that_moved_beyond_tolerance_requires_a_redesign():
    out = await validate(await program(), base={**BASE, "minutes_per_session": 45})
    h4 = [v for v in out["violations"] if v["rule"] == "H4"]
    assert h4 and h4[0]["leaf"] == "redesign_required"
    assert h4[0]["field"] == "minutes_per_session"


@pytest.mark.anyio
async def test_h5_the_design_gate_token_must_match_the_programs_basis():
    other = await gate([{"name": "goal", "value": "strength"}])
    missing = await validate(await program(design_gate=None))
    forged = await validate(await program(design_gate=other))
    assert rules(missing) == ["H5"]
    assert rules(forged) == ["H5"]


@pytest.mark.anyio
async def test_h6_training_days_match_the_base_on_distinct_weekdays_and_rest_days_are_empty():
    three = await validate(await program(days=[day("A", 1), day("B", 3), day("C", 5)]))
    same_day = await validate(await program(days=[day("A", 1), day("B", 1)]))
    busy_rest = await program()
    busy_rest["days"][1]["blocks"] = [{"exercises": [exercise(1)]}]
    rest = await validate(busy_rest)
    assert rules(three) == ["H6"]
    assert rules(same_day) == ["H6"]
    assert rules(rest) == ["H6"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "over",
    [
        {"exercise_id": 99},
        {"sets": 0},
        {"sets": 51},
        {"rep_low": 0},
        {"rep_low": 12, "rep_high": 8},
        {"rir": 5},
        {"rir": 1.25},
        {"rest_s": 1801},
        {"max_rest_s": 601},
        {"load": 3000.5},
        {"load": 100.125},
    ],
)
async def test_h7_values_outside_wgers_domain_are_refused(over):
    prog = await program(days=[day("A", 1, [[{**exercise(1), **over}]]), day("B", 4)])
    assert "H7" in rules(await validate(prog))


@pytest.mark.anyio
async def test_h7_an_empty_rir_and_long_names_follow_wger():
    empty_rir = await program(days=[day("A", 1, [[exercise(1, rir=None)]]), day("B", 4)])
    assert (await validate(empty_rir))["ok"] is True
    long_routine = await validate(await program(name="x" * 26))
    long_day = await validate(await program(days=[day("y" * 21, 1), day("B", 4)]))
    assert rules(long_routine) == ["H7"]
    assert rules(long_day) == ["H7"]


@pytest.mark.anyio
async def test_h8_every_entry_uses_the_base_unit():
    prog = await program(days=[day("A", 1, [[exercise(1, unit="kg")]]), day("B", 4)])
    assert rules(await validate(prog)) == ["H8"]


@pytest.mark.anyio
async def test_h9_equipment_outside_the_base_is_refused_but_unknown_equipment_passes():
    base = {**BASE, "equipment": ["Barbell", "Bench"]}
    out = await validate(await program(), base=base)
    assert rules(out) == ["H9", "H9"]
    assert [v["exercise_id"] for v in out["violations"]] == [2, 2]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "progression",
    [
        {"operation": "*", "step": "abs", "value": 5},
        {"operation": "+", "step": "na", "value": 5},
        {"operation": "-", "step": "percent", "value": 0},
        {"operation": "+", "step": "abs", "value": 5, "requirements": ["mood"]},
    ],
)
async def test_h10_a_declared_progression_wger_cannot_express_is_refused(progression):
    prog = await program(days=[day("A", 1, [[exercise(1, progression=progression)]]), day("B", 4)])
    assert rules(await validate(prog)) == ["H10"]


@pytest.mark.anyio
async def test_h10_no_progression_and_a_replace_rule_both_pass():
    none = await program(days=[day("A", 1, [[exercise(1, progression=None)]]), day("B", 4)])
    replace = {"operation": "r", "step": "na", "value": 90}
    reset = await program(days=[day("A", 1, [[exercise(1, progression=replace)]]), day("B", 4)])
    assert (await validate(none))["ok"] is True
    assert (await validate(reset))["ok"] is True


@pytest.mark.anyio
async def test_h11_rests_alone_must_fit_in_the_session_counting_a_superset_once():
    # 3 blocks x (5 - 1) rounds x 300 s = 3600 s > 30 min.
    heavy = [[exercise(1, sets=5, rest_s=300)] for _ in range(3)]
    out = await validate(
        await program(days=[day("A", 1, heavy), day("B", 4)]),
        base={**BASE, "minutes_per_session": 30},
        facts=FACTS,
    )
    assert "H11" in rules(out)
    # A superset of two 4-set exercises with 600 s rests: 3 rounds x 600 s = 30 min, fits 30.
    superset = [[exercise(1, sets=4, rest_s=600), exercise(2, sets=4, rest_s=600)]]
    fits = await program(days=[day("A", 1, superset), day("B", 4, superset)])
    out = await validate(fits, base={**BASE, "minutes_per_session": 30})
    assert "H11" not in rules(out)


@pytest.mark.anyio
async def test_h12_citations_must_exist_with_their_firmness_and_periodization_must_cite():
    unknown = await validate(
        await program(citations=[{"source": "made-up-2030", "firmness": "position_stand"}])
    )
    wrong = await validate(
        await program(
            citations=[{"source": "professional-decision-order", "firmness": "position_stand"}]
        )
    )
    uncited = await validate(await program(periodization={"model": "block", "citation": None}))
    assert rules(unknown) == ["H12"]
    assert rules(wrong) == ["H12"]
    assert rules(uncited) == ["H12"]


@pytest.mark.anyio
async def test_h13_after_two_weeks_off_week_one_is_a_re_entry():
    base = {**BASE, "last_session_date": "2026-11-17"}
    assert rules(await validate(await program(), base=base)) == ["H13"]
    assert (await validate(await program(reentry_week1=True), base=base))["ok"] is True


@pytest.mark.anyio
async def test_h14_a_program_never_carries_nutrition():
    out = await validate(await program(nutrition={"protein_g": 180}))
    assert rules(out) == ["H14"]


@pytest.mark.anyio
async def test_all_violations_come_back_in_rule_order():
    prog = await program(name="x" * 26, nutrition={"kcal": 2000}, design_gate=None)
    out = await validate(prog, screening={**SCREENING, "leaf": "delay"})
    assert rules(out) == ["H1", "H5", "H7", "H14"]


MUSCLES = {
    "1": {
        "equipment": ["Barbell", "Bench"],
        "muscles": ["Chest"],
        "muscles_secondary": ["Triceps"],
    },
    "2": {"equipment": ["Cable machine"], "muscles": ["Lats"], "muscles_secondary": ["Biceps"]},
    "3": {"equipment": [], "muscles": ["Shoulders"], "muscles_secondary": []},
    "4": {"equipment": ["Pull-up bar"], "muscles": ["Lats"], "muscles_secondary": ["Biceps"]},
}


def warnings(out, rule=None):
    found = out["warnings"]
    return [w for w in found if w["rule"] == rule] if rule else [w["rule"] for w in found]


async def warn(prog, base=BASE):
    return await validate(prog, base=base, facts=MUSCLES)


async def program_for(goal, days, **over):
    basis = [{"name": "goal", "value": goal}]
    return await program(basis=basis, design_gate=await gate(basis), days=days, **over)


@pytest.mark.anyio
async def test_w1_hypertrophy_under_ten_weekly_sets_per_major_group_warns():
    out = await warn(await program())
    chest = [w for w in warnings(out, "W1") if w["muscle"] == "Chest"]
    assert chest and chest[0]["firmness"] == "inference"
    five = [[exercise(1, sets=5)], [exercise(2), exercise(3)]]
    out = await warn(await program(days=[day("A", 1, five), day("B", 4, five)]))
    assert "Chest" not in [w["muscle"] for w in warnings(out, "W1")]
    assert "Triceps" not in [w["muscle"] for w in warnings(out, "W2")]


@pytest.mark.anyio
async def test_w2_more_than_twenty_weekly_sets_for_a_group_warns():
    heavy = [[exercise(1, sets=6)] for _ in range(2)]
    out = await warn(await program(days=[day("A", 1, heavy), day("B", 4, heavy)]))
    assert [w["muscle"] for w in warnings(out, "W2")] == ["Chest"]


@pytest.mark.anyio
async def test_w3_fewer_than_two_sessions_or_a_major_group_without_sets_warns():
    one_day = await program(days=[day("A", 1)])
    out = await warn(one_day, base={**BASE, "resistance_days_per_week": 1})
    w3 = warnings(out, "W3")
    assert any(w["muscle"] is None for w in w3)
    assert "Quads" in [w["muscle"] for w in w3]
    assert w3[0]["firmness"] == "position_stand"


@pytest.mark.anyio
async def test_w4_a_strength_goal_without_a_heavy_multi_joint_lift_warns():
    light = await program_for("strength", [day("A", 1), day("B", 4)])
    assert warnings(await warn(light, base={**BASE, "goal": "strength"}), "W4")
    heavy_days = [day("A", 1, [[exercise(1, rep_low=4, rep_high=6)]]), day("B", 4)]
    heavy = await program_for("strength", heavy_days)
    assert not warnings(await warn(heavy, base={**BASE, "goal": "strength"}), "W4")


@pytest.mark.anyio
async def test_w5_a_single_set_exercise_warns():
    out = await warn(await program(days=[day("A", 1, [[exercise(1, sets=1)]]), day("B", 4)]))
    w5 = warnings(out, "W5")
    assert [w["exercise_id"] for w in w5] == [1]
    assert w5[0]["firmness"] == "position_stand"


@pytest.mark.anyio
async def test_w6_an_estimated_session_longer_than_the_minutes_warns():
    # Day A: 3 x 40 + 2 x 120 = 360 s, then a superset 3 x 80 + 2 x 120 = 480 s: 840 s > 600 s.
    out = await warn(await program(), base={**BASE, "minutes_per_session": 10})
    assert "H11" not in rules(out)
    assert [w["day"] for w in warnings(out, "W6")] == ["A", "B"]


@pytest.mark.anyio
async def test_w7_a_missing_deload_or_one_outside_four_to_eight_weeks_warns():
    assert warnings(await warn(await program()), "W7")
    rare = await program(deload={"every_weeks": 10, "type": "intensity"})
    assert warnings(await warn(rare), "W7")
    usual = await program(deload={"every_weeks": 6, "type": "intensity"})
    assert not warnings(await warn(usual), "W7")


@pytest.mark.anyio
async def test_w8_in_a_deficit_a_deload_that_is_not_of_intensity_warns():
    prog = await program(deload={"every_weeks": 6, "type": "volume"})
    assert warnings(await warn(prog, base={**BASE, "in_caloric_deficit": True}), "W8")
    assert not warnings(await warn(prog), "W8")


@pytest.mark.anyio
async def test_w9_an_increment_above_ten_percent_of_the_load_warns():
    big = {"operation": "+", "step": "abs", "value": 5, "requirements": ["repetitions"]}
    pct = {"operation": "+", "step": "percent", "value": 15}
    days = [day("A", 1, [[exercise(1, load=30, progression=big)], [exercise(2, progression=pct)]])]
    out = await warn(await program(days=days + [day("B", 4)]))
    assert [w["exercise_id"] for w in warnings(out, "W9")] == [1, 2]


@pytest.mark.anyio
async def test_w10_hypertrophy_rest_under_a_minute_on_a_multi_joint_lift_warns():
    days = [day("A", 1, [[exercise(1, rest_s=45)], [exercise(3, rest_s=45)]]), day("B", 4)]
    out = await warn(await program(days=days))
    assert [w["exercise_id"] for w in warnings(out, "W10")] == [1]


@pytest.mark.anyio
async def test_w11_an_exercise_without_equipment_in_wger_warns():
    out = await warn(await program())
    assert sorted({w["exercise_id"] for w in warnings(out, "W11")}) == [3]


@pytest.mark.anyio
async def test_w12_an_exercise_without_progression_warns_and_still_passes():
    days = [day("A", 1, [[exercise(1, progression=None)]]), day("B", 4)]
    out = await warn(await program(days=days))
    assert out["ok"] is True
    assert [w["exercise_id"] for w in warnings(out, "W12")] == [1]


@pytest.mark.anyio
async def test_w13_a_weight_progression_without_a_starting_load_warns():
    replace = {"operation": "r", "step": "abs", "value": 50, "requirements": []}
    blocks = [
        [exercise(1, load=None)],
        [exercise(2, load=None, progression=replace)],
        [exercise(3, load=None, progression=None)],
    ]
    out = await warn(await program(days=[day("A", 1, blocks), day("B", 4)]))
    assert out["ok"] is True
    assert [w["exercise_id"] for w in warnings(out, "W13")] == [1]


@pytest.mark.anyio
async def test_w14_a_weight_progression_on_a_bodyweight_exercise_without_added_load_warns():
    blocks = [[exercise(4, load=None)], [exercise(4, load=25)]]
    base = {**BASE, "equipment": BASE["equipment"] + ["Pull-up bar"]}
    out = await warn(await program(days=[day("A", 1, blocks), day("B", 4)]), base=base)
    assert out["ok"] is True
    assert [w["exercise_id"] for w in warnings(out, "W14")] == [4]
    assert warnings(out, "W13") == []


DESIGN_SOURCES = [
    ("acsm-2026-resistance-training", "position_stand"),
    ("parq-plus-12-month-validity", "position_stand"),
    ("plotkin-2022-load-vs-reps", "single_study"),
    ("coleman-2024-training-break", "single_study"),
    ("rogerson-2024-deload-practice", "single_study"),
]


@pytest.mark.anyio
async def test_the_design_sources_are_in_the_registry_with_their_firmness():
    cited = [{"source": s, "firmness": f} for s, f in DESIGN_SOURCES]
    out = await validate(await program(citations=cited))
    assert "H12" not in rules(out)


@pytest.mark.anyio
async def test_h6_a_rest_day_cannot_share_a_weekday_with_a_training_day():
    days = [day("A", 1), day("B", 4), day("Descanso", 1, is_rest=True)]
    assert rules(await validate(await program(days=days))) == ["H6"]
