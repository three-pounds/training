import hashlib
import json
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from threepounds_training.basis import BasisEntry, assess
from threepounds_training.registry import Firmness, Registry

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
WORK_S_PER_SET = 40
MAJOR_GROUPS = ("Chest", "Lats", "Shoulders", "Quads", "Hamstrings", "Glutes")
SECONDARY_WEIGHT = 0.5
HYPERTROPHY_MIN_WEEKLY_SETS = 10
MAX_WEEKLY_SETS = 20
MIN_SESSIONS = 2
STRENGTH_REP_CEILING = 8
MIN_SETS = 2
DELOAD_WEEKS = (4, 8)
MAX_INCREMENT = 0.10
MIN_REST_MULTI_JOINT_S = 60
NO_LOAD_EQUIPMENT = {"none (bodyweight exercise)", "Pull-up bar", "Gym mat", "Swiss Ball"}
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
    muscles: list[str] = []
    muscles_secondary: list[str] = []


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


class Deload(BaseModel):
    every_weeks: int
    type: str


class Program(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    basis: list[BasisEntry]
    design_gate: str | None = None
    days: list[Day]
    citations: list[Citation] = []
    periodization: Periodization | None = None
    reentry_week1: bool = False
    deload: Deload | None = None


class Violation(BaseModel):
    rule: str
    detail: str
    leaf: str | None = None
    field: str | None = None
    day: str | None = None
    exercise_id: int | None = None


class ProgramWarning(BaseModel):
    rule: str
    detail: str
    firmness: Firmness
    day: str | None = None
    exercise_id: int | None = None
    muscle: str | None = None


class ProgramCheck(BaseModel):
    ok: bool
    violations: list[Violation]
    warnings: list[ProgramWarning] = []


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
    weekdays = [d.weekday for d in program.days]
    if len(weekdays) != len(set(weekdays)):
        add("H6", "Two days fall on the same weekday.")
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

    return ProgramCheck(ok=not out, violations=out, warnings=_warnings(program, base, facts))


def _multi_joint(f: ExerciseFacts | None) -> bool:
    return f is not None and len(f.muscles) + len(f.muscles_secondary) >= 2


def _weekly_sets(program: Program, facts: dict[int, ExerciseFacts]) -> dict[str, float]:
    sets: dict[str, float] = {}
    for d, ex in _entries(program):
        if d.is_rest or ex.exercise_id not in facts:
            continue
        f = facts[ex.exercise_id]
        for muscle in f.muscles:
            sets[muscle] = sets.get(muscle, 0) + ex.sets
        for muscle in f.muscles_secondary:
            sets[muscle] = sets.get(muscle, 0) + ex.sets * SECONDARY_WEIGHT
    return sets


def _increment(ex: Exercise) -> float | None:
    p = ex.progression
    if p is None or p.operation != "+":
        return None
    if p.step == "percent":
        return p.value / 100
    if p.step == "abs" and ex.load:
        return p.value / ex.load
    return None


def _bodyweight(f: ExerciseFacts | None) -> bool:
    return f is not None and bool(f.equipment) and set(f.equipment) <= NO_LOAD_EQUIPMENT


def _warnings(
    program: Program, base: Base, facts: dict[int, ExerciseFacts]
) -> list[ProgramWarning]:
    out: list[ProgramWarning] = []

    def add(rule, detail, firmness, **where):
        out.append(ProgramWarning(rule=rule, detail=detail, firmness=firmness, **where))

    training = [d for d in program.days if not d.is_rest]
    weekly = _weekly_sets(program, facts)

    if base.goal == "hypertrophy":
        for muscle in MAJOR_GROUPS:
            if 0 < weekly.get(muscle, 0) < HYPERTROPHY_MIN_WEEKLY_SETS:
                add(
                    "W1",
                    f"{muscle}: {weekly[muscle]:g} weekly sets; hypertrophy responds to 10 or more "
                    "(ACSM 2026; counting secondary muscles as half is an inference).",
                    "inference",
                    muscle=muscle,
                )
    for muscle, count in sorted(weekly.items()):
        if count > MAX_WEEKLY_SETS:
            add(
                "W2",
                f"{muscle}: {count:g} weekly sets; returns flatten around 18-20.",
                "inference",
                muscle=muscle,
            )

    if len(training) < MIN_SESSIONS:
        add("W3", "Fewer than 2 sessions per week (ACSM 2026).", "position_stand")
    for muscle in MAJOR_GROUPS:
        if weekly.get(muscle, 0) == 0:
            add("W3", f"{muscle} gets no sets in the week.", "position_stand", muscle=muscle)

    if base.goal == "strength":
        heavy = any(
            _multi_joint(facts.get(ex.exercise_id)) and ex.rep_high <= STRENGTH_REP_CEILING
            for _, ex in _entries(program)
        )
        if not heavy:
            add(
                "W4",
                "No multi-joint lift tops out at 8 reps or fewer, a proxy for loads of at least "
                "80% of 1RM (ACSM 2026; the rep proxy is an inference).",
                "inference",
            )

    for d, ex in _entries(program):
        if ex.sets < MIN_SETS:
            add(
                "W5",
                "Fewer than 2 sets (ACSM 2026).",
                "position_stand",
                day=d.name,
                exercise_id=ex.exercise_id,
            )

    if base.minutes_per_session is not None:
        budget = base.minutes_per_session * 60
        for d in training:
            estimate = 0
            for b in d.blocks:
                if not b.exercises:
                    continue
                rounds = max(e.sets for e in b.exercises)
                rest = max(e.rest_s for e in b.exercises)
                estimate += rounds * len(b.exercises) * WORK_S_PER_SET + (rounds - 1) * rest
            if estimate > budget:
                add(
                    "W6",
                    f"Estimated {estimate} s with {WORK_S_PER_SET} s per set, more than the "
                    f"{budget} s session.",
                    "inference",
                    day=d.name,
                )

    lo, hi = DELOAD_WEEKS
    if program.deload is None:
        add("W7", "No deload declared; common practice is every 4-8 weeks.", "inference")
    elif not lo <= program.deload.every_weeks <= hi:
        add(
            "W7",
            f"Deload every {program.deload.every_weeks} weeks; common practice is 4-8.",
            "inference",
        )

    if base.in_caloric_deficit and program.deload and program.deload.type != "intensity":
        add("W8", "In a deficit the method prefers an intensity deload.", "inference")

    for d, ex in _entries(program):
        increment = _increment(ex)
        if increment is not None and increment > MAX_INCREMENT:
            add(
                "W9",
                f"Increment of {increment:.0%} of the load, above 10%.",
                "inference",
                day=d.name,
                exercise_id=ex.exercise_id,
            )

    if base.goal == "hypertrophy":
        for d, ex in _entries(program):
            if _multi_joint(facts.get(ex.exercise_id)) and ex.rest_s < MIN_REST_MULTI_JOINT_S:
                add(
                    "W10",
                    "Rest under 60 s on a multi-joint lift.",
                    "inference",
                    day=d.name,
                    exercise_id=ex.exercise_id,
                )

    for d, ex in _entries(program):
        f = facts.get(ex.exercise_id)
        if f is not None and not f.equipment:
            add(
                "W11",
                "wger lists no equipment for this exercise: check it is available.",
                "inference",
                day=d.name,
                exercise_id=ex.exercise_id,
            )

    for d, ex in _entries(program):
        if ex.progression is None:
            add(
                "W12",
                "No progression declared; long-term progress likely needs one (ACSM 2026).",
                "inference",
                day=d.name,
                exercise_id=ex.exercise_id,
            )

    for d, ex in _entries(program):
        if ex.progression is None or ex.load is not None:
            continue
        if _bodyweight(facts.get(ex.exercise_id)):
            add(
                "W14",
                "Weight progression on a bodyweight exercise with no added load: progress by "
                "repetitions, or declare the added weight as the load.",
                "inference",
                day=d.name,
                exercise_id=ex.exercise_id,
            )
        elif ex.progression.operation != "r":
            add(
                "W13",
                "Weight progression with no starting load: there is nothing to add it to.",
                "inference",
                day=d.name,
                exercise_id=ex.exercise_id,
            )

    return out
