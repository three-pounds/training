import hashlib
import json
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from threepounds_training.basis import BasisEntry, assess
from threepounds_training.registry import Registry

SCREENING_VALID_DAYS = 365
REENTRY_AFTER_DAYS = 14
ROUTINE_NAME_MAX = 25
DAY_NAME_MAX = 20
SETS_RANGE = (1, 50)
REST_MAX_S = 1800
MAX_REST_MAX_S = 600
LOAD_MAX = 3000
PROGRESSION_OPERATIONS = {"+", "-", "r"}
PROGRESSION_STEPS = {"abs", "percent"}
REQUIREMENT_RULES = {"weight", "repetitions", "rir", "rest", "max_weight", "max_repetitions"}
NUTRITION_KEYS = {"nutrition", "diet", "calories", "kcal", "protein", "macros", "meals"}
BASE_FIELDS = (
    "experience",
    "equipment",
    "resistance_days_per_week",
    "minutes_per_session",
    "goal",
    "unit",
    "in_caloric_deficit",
    "last_session_date",
)


class Base(BaseModel):
    experience: str | None = None
    equipment: list[str] | None = None
    resistance_days_per_week: int | None = None
    minutes_per_session: int | None = None
    goal: str | None = None
    unit: Literal["kg", "lb"] | None = None
    in_caloric_deficit: bool | None = None
    last_session_date: date | Literal["none"] | None = None


class ScreeningResult(BaseModel):
    leaf: str
    on: date
    health_changed_since: bool = False


class ExerciseFacts(BaseModel):
    equipment: list[str] = []


class Progression(BaseModel):
    operation: str
    step: str
    value: float
    requirements: list[str] = []


class Exercise(BaseModel):
    exercise_id: int
    sets: int
    rep_low: int
    rep_high: int
    rir: float | None = None
    rest_s: int
    max_rest_s: int | None = None
    load: float | None = None
    unit: str
    progression: Progression | None = None


class Block(BaseModel):
    exercises: list[Exercise]


class Day(BaseModel):
    name: str
    weekday: int = Field(ge=1, le=7)
    is_rest: bool = False
    blocks: list[Block] = []


class Citation(BaseModel):
    source: str
    firmness: str


class Periodization(BaseModel):
    model: str
    citation: str | None = None


class Program(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    basis: list[BasisEntry]
    design_gate: str | None = None
    days: list[Day]
    citations: list[Citation] = []
    periodization: Periodization | None = None
    reentry_week1: bool = False


class Violation(BaseModel):
    rule: str
    detail: str
    leaf: str | None = None
    field: str | None = None
    day: str | None = None
    exercise_id: int | None = None


class ProgramCheck(BaseModel):
    ok: bool
    violations: list[Violation]


class DesignGate(BaseModel):
    token: str


def design_gate(basis: list[BasisEntry]) -> DesignGate:
    canonical = json.dumps([e.model_dump() for e in basis], sort_keys=True)
    return DesignGate(token=hashlib.sha256(canonical.encode()).hexdigest()[:16])


def _entries(program: Program):
    for d in program.days:
        for block in d.blocks:
            for ex in block.exercises:
                yield d, ex


def _two_decimals(value: float) -> bool:
    return Decimal(str(value)).as_tuple().exponent >= -2


def _domain(ex: Exercise, facts: dict[int, ExerciseFacts]) -> list[str]:
    problems = []
    if ex.exercise_id not in facts:
        problems.append(f"exercise {ex.exercise_id} is not in wger")
    if not SETS_RANGE[0] <= ex.sets <= SETS_RANGE[1]:
        problems.append(f"sets {ex.sets} outside {SETS_RANGE[0]}-{SETS_RANGE[1]}")
    if not 1 <= ex.rep_low <= ex.rep_high:
        problems.append(f"rep range {ex.rep_low}-{ex.rep_high} is not 1 <= low <= high")
    if ex.rir is not None and not (0 <= ex.rir <= 4.5 and (ex.rir * 2).is_integer()):
        problems.append(f"RIR {ex.rir} is not one of 0, 0.5, ... 4.5")
    if not 0 <= ex.rest_s <= REST_MAX_S:
        problems.append(f"rest {ex.rest_s} s outside 0-{REST_MAX_S}")
    if ex.max_rest_s is not None and not 0 <= ex.max_rest_s <= MAX_REST_MAX_S:
        problems.append(f"max rest {ex.max_rest_s} s outside 0-{MAX_REST_MAX_S}")
    if ex.load is not None and not (0 <= ex.load <= LOAD_MAX and _two_decimals(ex.load)):
        problems.append(f"load {ex.load} outside 0-{LOAD_MAX} with 2 decimals")
    return problems


def _progression(p: Progression) -> list[str]:
    problems = []
    if p.operation not in PROGRESSION_OPERATIONS:
        problems.append(f"operation {p.operation!r} is not +, - or r")
    elif p.operation in {"+", "-"}:
        if p.step not in PROGRESSION_STEPS:
            problems.append(f"step {p.step!r} is not abs or percent")
        if p.value <= 0:
            problems.append("a + or - step must be greater than 0")
    unknown = sorted(set(p.requirements) - REQUIREMENT_RULES)
    if unknown:
        problems.append(f"requirements {unknown} are not wger rules")
    return problems


def _current(base: Base) -> dict:
    current = {}
    for name in BASE_FIELDS:
        value = getattr(base, name)
        if isinstance(value, list):
            value = ",".join(sorted(value))
        elif isinstance(value, date):
            value = value.isoformat()
        if value is not None:
            current[name] = value
    return current


def validate(
    program: Program,
    base: Base,
    screening: ScreeningResult,
    today: date,
    facts: dict[int, ExerciseFacts],
    registry: Registry,
) -> ProgramCheck:
    out: list[Violation] = []

    def add(rule, detail, **where):
        out.append(Violation(rule=rule, detail=detail, **where))

    if screening.leaf != "cleared":
        add("H1", "The person is not cleared by the official PAR-Q+.", leaf=screening.leaf)

    if (today - screening.on).days > SCREENING_VALID_DAYS or screening.health_changed_since:
        add(
            "H2",
            "The PAR-Q+ is older than 12 months or health changed since: repeat it.",
            leaf="rescreen",
        )

    for name in BASE_FIELDS:
        if getattr(base, name) is None:
            add("H3", f"The decision base is missing {name}.", field=name)

    for change in assess(program.basis, _current(base)).changed:
        add(
            "H4",
            f"{change.name} changed from {change.was} to {change.now}: redesign the program.",
            leaf="redesign_required",
            field=change.name,
        )

    if program.design_gate != design_gate(program.basis).token:
        add("H5", "The program has no design-gate approval for its basis.")

    training = [d for d in program.days if not d.is_rest]
    if base.resistance_days_per_week is not None and (
        len(training) != base.resistance_days_per_week
    ):
        add(
            "H6",
            f"{len(training)} training days, but the base says "
            f"{base.resistance_days_per_week} per week.",
        )
    weekdays = [d.weekday for d in training]
    if len(weekdays) != len(set(weekdays)):
        add("H6", "Two training days fall on the same weekday.")
    for d in program.days:
        if d.is_rest and any(b.exercises for b in d.blocks):
            add("H6", "A rest day carries exercises.", day=d.name)

    if len(program.name) > ROUTINE_NAME_MAX:
        add("H7", f"Routine name is longer than {ROUTINE_NAME_MAX} characters.")
    for d in program.days:
        if len(d.name) > DAY_NAME_MAX:
            add("H7", f"Day name is longer than {DAY_NAME_MAX} characters.", day=d.name)
    for d, ex in _entries(program):
        for problem in _domain(ex, facts):
            add("H7", problem, day=d.name, exercise_id=ex.exercise_id)

    if base.unit is not None:
        for d, ex in _entries(program):
            if ex.unit != base.unit:
                add(
                    "H8",
                    f"Entry in {ex.unit}, base in {base.unit}.",
                    day=d.name,
                    exercise_id=ex.exercise_id,
                )

    if base.equipment is not None:
        owned = set(base.equipment)
        for d, ex in _entries(program):
            needed = set(facts[ex.exercise_id].equipment) if ex.exercise_id in facts else set()
            missing = sorted(needed - owned)
            if missing:
                add(
                    "H9",
                    f"Needs equipment the base does not have: {', '.join(missing)}.",
                    day=d.name,
                    exercise_id=ex.exercise_id,
                )

    for d, ex in _entries(program):
        if ex.progression is not None:
            for problem in _progression(ex.progression):
                add("H10", problem, day=d.name, exercise_id=ex.exercise_id)

    if base.minutes_per_session is not None:
        budget = base.minutes_per_session * 60
        for d in training:
            rests = sum(
                (max(e.sets for e in b.exercises) - 1) * max(e.rest_s for e in b.exercises)
                for b in d.blocks
                if b.exercises
            )
            if rests > budget:
                add(
                    "H11",
                    f"Rests alone take {rests} s, more than the {budget} s session.",
                    day=d.name,
                )

    for c in program.citations:
        entry = registry.get(c.source)
        if entry is None:
            add("H12", f"Citation {c.source} is not in the registry.")
        elif entry.firmness != c.firmness:
            add(
                "H12",
                f"Citation {c.source} is {entry.firmness}, not {c.firmness}.",
            )
    if program.periodization is not None:
        cited = program.periodization.citation
        if cited is None or cited not in registry:
            add("H12", f"Periodization {program.periodization.model} cites no registry entry.")

    if isinstance(base.last_session_date, date) and not program.reentry_week1:
        if (today - base.last_session_date).days >= REENTRY_AFTER_DAYS:
            add("H13", "After 14 or more days off, week 1 must be a re-entry week.")

    extra = sorted(NUTRITION_KEYS & set(program.model_extra or {}))
    if extra:
        add("H14", f"The program carries nutrition fields: {', '.join(extra)}.")

    return ProgramCheck(ok=not out, violations=out)
