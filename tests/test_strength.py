from datetime import date, timedelta

import pytest
from mcp.client.client import Client

from threepounds_training.registry import REGISTRY
from threepounds_training.server import build_server
from threepounds_training.strength import LogSet, e1rm, strength_trend_from_logs

START = date(2026, 1, 5)
LB = 0.45359237


def one(day, weight, exercise=1, reps=5, rir=2, unit="kg", deload=False):
    return LogSet(
        on=START + timedelta(days=day),
        exercise_id=exercise,
        weight=weight,
        unit=unit,
        reps=reps,
        rir=rir,
        deload=deload,
    )


def series(weights, exercise=1, step=7, **kw):
    return [one(i * step, w, exercise, **kw) for i, w in enumerate(weights)]


def detail(out, exercise=1):
    return next(d for d in out.exercises if d.exercise_id == exercise)


# Seven weekly sessions at 5 reps, 2 RIR: e1RM = weight * (1 + 7/30).
UP = [100, 103, 106, 109, 112, 115, 118]
FLAT = [100, 102, 99, 101, 100, 102, 99]
DOWN = [118, 115, 112, 109, 106, 103, 100]


def test_e1rm_is_load_times_one_plus_reps_plus_rir_over_30():
    assert e1rm(100, 5, 2) == pytest.approx(100 * (1 + 7 / 30))


def test_sets_above_ten_reps_are_excluded():
    sets = series(UP) + [one(i * 7, 500, reps=11) for i in range(7)]
    assert strength_trend_from_logs(sets) == strength_trend_from_logs(series(UP))
    assert strength_trend_from_logs(series(UP, reps=11)).trend is None


def test_sets_without_rir_are_excluded():
    sets = series(UP) + [one(i * 7, 500, rir=None) for i in range(7)]
    assert strength_trend_from_logs(sets) == strength_trend_from_logs(series(UP))
    assert strength_trend_from_logs(series(UP, rir=None)).trend is None


def test_deload_sets_are_excluded():
    sets = series(UP) + [one(i * 7, 500, deload=True) for i in range(7)]
    assert strength_trend_from_logs(sets) == strength_trend_from_logs(series(UP))
    assert strength_trend_from_logs(series(UP, deload=True)).trend is None


def test_one_point_per_session_is_the_best_e1rm():
    sets = series(UP) + [one(i * 7, 50) for i in range(7)]
    assert strength_trend_from_logs(sets) == strength_trend_from_logs(series(UP))
    assert detail(strength_trend_from_logs(sets)).sessions == 7


def test_fewer_than_six_sessions_is_insufficient_with_missing():
    out = strength_trend_from_logs(series(UP[:5], step=14))
    assert out.trend is None
    assert out.missing == ["exercise 1: at least 6 sessions"]
    assert detail(out).verdict == "insufficient"


def test_a_window_shorter_than_four_weeks_is_insufficient():
    out = strength_trend_from_logs(series(UP, step=4))  # 24 days
    assert out.trend is None
    assert out.missing == ["exercise 1: at least 28 days"]
    assert strength_trend_from_logs(series(UP[:6], step=6)).trend == "up"  # 30 days


def test_a_rise_beyond_typical_error_is_up():
    out = strength_trend_from_logs(series(UP))
    assert out.trend == "up"
    assert detail(out).change_pct == pytest.approx(100 * 18 / 109, rel=1e-6)
    assert detail(out).typical_error_pct == pytest.approx(0.0, abs=1e-6)


def test_a_fall_beyond_typical_error_is_down():
    assert strength_trend_from_logs(series(DOWN)).trend == "down"


def test_change_inside_typical_error_is_flat():
    out = strength_trend_from_logs(series(FLAT))
    d = detail(out)
    assert out.trend == "flat" and d.verdict == "flat"
    assert abs(d.change_pct) <= d.typical_error_pct


def test_a_noisy_rise_inside_its_own_typical_error_is_flat():
    assert strength_trend_from_logs(series([100, 112, 95, 110, 98, 114, 104])).trend == "flat"


def test_exercises_are_never_pooled_a_tie_is_flat():
    out = strength_trend_from_logs(series(UP, exercise=1) + series(DOWN, exercise=2))
    assert (detail(out, 1).verdict, detail(out, 2).verdict) == ("up", "down")
    assert out.trend == "flat"


def test_majority_by_sign_decides_and_insufficient_exercises_are_listed():
    sets = series(UP, 1) + series(UP, 2) + series(DOWN, 3) + series(UP[:3], 4)
    out = strength_trend_from_logs(sets)
    assert out.trend == "up"
    assert out.missing == ["exercise 4: at least 6 sessions"]


def test_pounds_are_converted_to_kg_within_an_exercise():
    pounds = series([w / LB for w in UP], unit="lb")
    assert detail(strength_trend_from_logs(pounds)).change_pct == pytest.approx(
        detail(strength_trend_from_logs(series(UP))).change_pct
    )


def test_a_kg_to_lb_switch_is_not_read_as_a_change_in_strength():
    mixed = [
        one(i * 7, 100 if i % 2 == 0 else 100 / LB, unit="kg" if i % 2 == 0 else "lb")
        for i in range(7)
    ]
    out = strength_trend_from_logs(mixed)
    assert detail(out).change_pct == pytest.approx(0.0, abs=1e-6)
    assert out.trend == "flat"


def test_every_citation_exists_in_the_registry_with_its_firmness():
    out = strength_trend_from_logs(series(UP))
    assert {c.source for c in out.evidence} == {
        "strength-trend-from-logs",
        "hopkins-2000-typical-error",
        "lesuer-1997-1rm-equations",
        "zourdos-2016-rir-rpe",
    }
    for c in out.evidence:
        assert c.firmness == REGISTRY[c.source].firmness
    assert REGISTRY["strength-trend-from-logs"].firmness == "inference"


def test_no_sets_is_insufficient():
    out = strength_trend_from_logs([])
    assert out.trend is None and out.missing == ["sets"]


def payload(sets):
    return [{**s.model_dump(), "on": s.on.isoformat()} for s in sets]


@pytest.mark.anyio
async def test_the_mcp_tool_returns_the_trend_the_reevaluation_accepts():
    async with Client(build_server()) as client:
        res = await client.call_tool("strength_trend_from_logs", {"sets": payload(series(UP))})
        out = res.structured_content
        assert out["trend"] == "up"
        assert out["exercises"][0]["verdict"] == "up"
        assert "strength-trend-from-logs" in {e["source"] for e in out["evidence"]}
        short = await client.call_tool(
            "strength_trend_from_logs", {"sets": payload(series(UP[:3]))}
        )
        assert short.structured_content["trend"] is None
        assert short.structured_content["missing"]
