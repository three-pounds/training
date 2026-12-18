from datetime import date
from typing import Literal

from mcp.server.mcpserver import MCPServer

from threepounds_training import profile
from threepounds_training.adherence import OffProgram, off_program
from threepounds_training.basis import Assessment, BasisEntry, Value, assess
from threepounds_training.profile import Profile
from threepounds_training.program import (
    Base,
    DesignGate,
    ExerciseFacts,
    Program,
    ProgramCheck,
    ScreeningResult,
    design_gate,
    validate,
)
from threepounds_training.prompts import new_program, weekly_review
from threepounds_training.reevaluation import Scan, Verdict, reevaluate
from threepounds_training.registry import REGISTRY, Check, Registry, check_citations
from threepounds_training.screening import DelayReason, Question, Readiness, screen
from threepounds_training.strength import LogSet, StrengthTrend, strength_trend_from_logs

MEDICAL_NOTICE = (
    "This is not medical advice. It is a training method, not a substitute for a physician. "
    "If you have a medical condition or symptoms, see a doctor before training."
)

INSTRUCTIONS = (
    f"{MEDICAL_NOTICE}\n\n"
    "Call read_profile before asking the user about their equipment, schedule, preferences or "
    "health conditions. Whenever you report how a date's training went or log sets for a date "
    "with the wger tools, call off_program_exercises with the exercise ids of that date's "
    "routine day and of its logs, even when you can compare them yourself, and tell the user "
    "about any exercise outside the program."
)


def build_server(registry: Registry | None = None) -> MCPServer:
    registry = REGISTRY if registry is None else registry
    server = MCPServer("threepounds-training", instructions=INSTRUCTIONS)

    @server.tool()
    def assess_decision_basis(basis: list[BasisEntry], current: dict[str, Value]) -> Assessment:
        """Check whether the variables that justified a program's methodology still hold.

        If any variable moved beyond its tolerance (or is missing), the methodology is
        invalidated: only a full redesign is allowed, never a patch of the previous program.
        """
        return assess(basis, current)

    @server.tool()
    def reevaluate_body_composition(
        scans: list[Scan],
        lean_tolerance_kg: float | None = None,
        protein_g_per_kg_ffm: float | None = None,
        strength_trend: Literal["up", "flat", "down"] | None = None,
    ) -> Verdict:
        """Decide the next step after body-composition scans, in a fixed professional order.

        Verify scan conditions, then the loss rate, then protein, then strength; the training
        methodology is reviewed last. Nutrition findings are handed off, never prescribed.
        """
        return reevaluate(scans, lean_tolerance_kg, protein_g_per_kg_ffm, strength_trend)

    @server.tool(name="strength_trend_from_logs")
    def strength_trend_tool(sets: list[LogSet]) -> StrengthTrend:
        """Turn workout log sets into a strength trend, or say the data is insufficient.

        Each set has date, exercise id, weight, unit (kg or lb), reps, optional rir and a
        deload flag. Sets without rir, above 10 reps or in a deload are skipped; each exercise
        needs at least 6 sessions over at least 4 weeks and is compared only with itself. The
        flat band is the person's own typical error (Hopkins 2000). The thresholds are labeled
        inference in the registry. `trend` feeds reevaluate_body_composition's strength_trend;
        when it is null, read `missing` and do not guess.
        """
        return strength_trend_from_logs(sets)

    @server.tool()
    def check_decision_citations(citations: list[str], person_tags: list[str]) -> Check:
        """Validate the evidence a decision cites against the evidence registry.

        Rejects a decision with no citation or with a citation that is not in the registry,
        and flags citations that conflict with each other or do not apply to the person.
        """
        return check_citations(citations, person_tags, registry)

    @server.tool()
    def screen_readiness(
        yes_to_general: list[Question],
        yes_to_followup: bool | None = None,
        delay_reasons: list[DelayReason] | None = None,
    ) -> Readiness:
        """Apply the official PAR-Q+ outcome to the answers the person reports.

        Takes only the question numbers answered yes on the official form, which the person
        completes at the official site; the question text is never reproduced here. A yes to
        question 2 or 7 stops the design and recommends a physician.
        """
        return screen(yes_to_general, yes_to_followup, delay_reasons)

    @server.tool(name="design_gate")
    def design_gate_tool(basis: list[BasisEntry]) -> DesignGate:
        """Issue the design-gate token once the person approved the one-screen design.

        The token binds a program to the decision basis it was approved for, and
        validate_program refuses a program whose basis has no matching token. It does not prove
        the approval by itself: ask the person before calling it.
        """
        return design_gate(basis)

    @server.tool()
    def validate_program(
        program: Program,
        base: Base,
        screening: ScreeningResult,
        today: date,
        exercise_facts: dict[int, ExerciseFacts],
    ) -> ProgramCheck:
        """Decide whether a program may be written to wger, listing every violation.

        Blocks only on safety (PAR-Q+ cleared and current), a complete and still valid
        decision basis with its design-gate token, wger's own limits, and coherence (training
        days, unit, equipment, a wger-expressible progression, rests that fit the session,
        verified citations, re-entry after 14+ days off, no nutrition). exercise_facts holds
        the wger equipment of each exercise id the program uses.
        """
        return validate(program, base, screening, today, exercise_facts, registry)

    @server.tool()
    def off_program_exercises(
        planned_exercise_ids: list[int], logged_exercise_ids: list[int]
    ) -> OffProgram:
        """List the exercises logged on a date that the program's day for that date does not plan.

        planned_exercise_ids are the exercise ids of the routine day wger gives for the date
        (empty on a rest day); logged_exercise_ids are the exercise ids of that date's logs.
        Returns each off-program exercise once, in log order, so you can tell the user.
        """
        return off_program(planned_exercise_ids, logged_exercise_ids)

    @server.tool()
    def read_profile() -> Profile:
        """Read the user's training profile so you do not ask again what it already says.

        The profile is a private Markdown file on this machine (THREEPOUNDS_PROFILE, default
        ~/.config/three-pounds/profile.md): free text for preferences, schedule and health
        conditions, plus a "## Equipment" section whose "- " items are wger equipment names.
        equipment lists those items; use them as the base's equipment. exists is false when
        there is no profile yet.
        """
        return profile.read(profile.profile_path())

    @server.tool()
    def save_profile(text: str) -> Profile:
        """Replace the user's training profile with text and return it as read back.

        Save only with the user's consent, sending the whole profile: what it already said
        plus what changed. Keep equipment as "- " items under "## Equipment", using the exact
        wger equipment names. The file is written atomically and readable only by the user.
        """
        return profile.save(profile.profile_path(), text)

    @server.prompt(name="nuevo-programa", description="Start a new training program safely.")
    def nuevo_programa() -> str:
        return new_program(MEDICAL_NOTICE)

    @server.prompt(name="revisar-semana", description="Review the week and reevaluate.")
    def revisar_semana() -> str:
        return weekly_review(MEDICAL_NOTICE)

    return server
