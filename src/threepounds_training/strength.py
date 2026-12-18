from collections import defaultdict
from datetime import date
from math import sqrt
from typing import Literal

from pydantic import BaseModel

from threepounds_training.reevaluation import Citation
from threepounds_training.registry import REGISTRY

STRENGTH_TREND = "strength-trend-from-logs"
HOPKINS_2000 = "hopkins-2000-typical-error"
LESUER_1997 = "lesuer-1997-1rm-equations"
ZOURDOS_2016 = "zourdos-2016-rir-rpe"

MAX_REPS = 10
MIN_SESSIONS = 6
MIN_DAYS = 28
KG_PER_LB = 0.45359237

Verdict = Literal["up", "flat", "down", "insufficient"]


class LogSet(BaseModel):
    on: date
    exercise_id: int
    weight: float
    unit: Literal["kg", "lb"]
    reps: int
    rir: float | None = None
    deload: bool = False


class ExerciseTrend(BaseModel):
    exercise_id: int
    sessions: int
    change_pct: float | None = None
    typical_error_pct: float | None = None
    verdict: Verdict


class StrengthTrend(BaseModel):
    trend: Literal["up", "flat", "down"] | None
    exercises: list[ExerciseTrend]
    missing: list[str] = []
    evidence: list[Citation]


def e1rm(weight: float, reps: int, rir: float) -> float:
    return weight * (1 + (reps + rir) / 30)


def _usable(s: LogSet) -> bool:
    return (
        s.rir is not None
        and not s.deload
        and 1 <= s.reps <= MAX_REPS
        and s.weight > 0
        and s.rir >= 0
    )


def _points(sets: list[LogSet]) -> dict[int, dict[date, float]]:
    """Best e1RM (in kg) per exercise per session day."""
    best: dict[int, dict[date, float]] = defaultdict(dict)
    for s in sets:
        if not _usable(s):
            continue
        kg = s.weight * (KG_PER_LB if s.unit == "lb" else 1)
        value = e1rm(kg, s.reps, s.rir)
        day = best[s.exercise_id]
        day[s.on] = max(value, day.get(s.on, 0.0))
    return best


def _fit(points: dict[date, float]) -> tuple[float, float]:
    """Total change across the window and the residual SD, both in % of the mean e1RM."""
    days = sorted(points)
    xs = [(d - days[0]).days for d in days]
    ys = [points[d] for d in days]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sum(
        (x - mx) ** 2 for x in xs
    )
    intercept = my - slope * mx
    ss = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys, strict=True))
    typical_error = sqrt(ss / (n - 2))
    return slope * xs[-1] / my * 100, typical_error / my * 100


def _evidence() -> list[Citation]:
    ids = [STRENGTH_TREND, HOPKINS_2000, LESUER_1997, ZOURDOS_2016]
    return [Citation(source=i, firmness=REGISTRY[i].firmness) for i in ids]


def strength_trend_from_logs(sets: list[LogSet]) -> StrengthTrend:
    exercises: list[ExerciseTrend] = []
    missing: list[str] = []
    for exercise_id, points in sorted(_points(sets).items()):
        days = sorted(points)
        short = None
        if len(days) < MIN_SESSIONS:
            short = f"at least {MIN_SESSIONS} sessions"
        elif (days[-1] - days[0]).days < MIN_DAYS:
            short = f"at least {MIN_DAYS} days"
        if short:
            missing.append(f"exercise {exercise_id}: {short}")
            exercises.append(
                ExerciseTrend(exercise_id=exercise_id, sessions=len(days), verdict="insufficient")
            )
            continue
        change, error = _fit(points)
        verdict = "up" if change > error else "down" if change < -error else "flat"
        exercises.append(
            ExerciseTrend(
                exercise_id=exercise_id,
                sessions=len(days),
                change_pct=change,
                typical_error_pct=error,
                verdict=verdict,
            )
        )
    if not exercises:
        missing.append("sets")
    verdicts = [e.verdict for e in exercises if e.verdict != "insufficient"]
    trend = None
    if verdicts:
        ups, downs = verdicts.count("up"), verdicts.count("down")
        trend = "up" if ups > downs else "down" if downs > ups else "flat"
    return StrengthTrend(trend=trend, exercises=exercises, missing=missing, evidence=_evidence())
