from typing import Literal

from pydantic import BaseModel

Firmness = Literal["position_stand", "single_study", "inference"]


class Entry(BaseModel):
    id: str
    claim: str
    firmness: Firmness
    requires_tags: list[str] = []
    conflicts_with: list[str] = []


class Problem(BaseModel):
    kind: Literal["no_citation", "unknown_citation", "incompatible", "not_applicable"]
    citation: str | None = None
    other: str | None = None


class Check(BaseModel):
    ok: bool
    problems: list[Problem]


Registry = dict[str, Entry]

REGISTRY: Registry = {
    e.id: e
    for e in [
        Entry(
            id="issn-2017-diets-and-body-composition",
            claim=(
                "Weekly loss of 0.5-1.0% of body weight (contest prep); 2.3-3.1 g/kg of "
                "fat-free mass of protein for lean, resistance-trained people in a deficit."
            ),
            firmness="position_stand",
            requires_tags=["resistance_trained"],
        ),
        Entry(
            id="inbody-770-reliability-2024",
            claim=(
                "Very repeatable between scans, but about 2-3 kg off versus DXA for fat and "
                "fat-free mass; no minimal detectable change reported."
            ),
            firmness="single_study",
        ),
        Entry(
            id="fat-stall-no-deficit",
            claim=(
                "If fat mass does not fall across scans, the energy deficit is not real; the "
                "lever is nutrition, not more training volume or load. A practice rule, not a "
                "published guideline."
            ),
            firmness="inference",
        ),
        Entry(
            id="acsm-2026-resistance-training",
            claim=(
                "ACSM position stand (Currier et al. 2026, MSSE 58(4):851-872): hypertrophy "
                "rises with volume (10 or more weekly sets); strength with 2-3 sets per session, "
                "2 or more sessions a week and loads of at least 80% 1RM; training to failure and "
                "periodization did not consistently change outcomes; healthy adults should "
                "train progressively."
            ),
            firmness="position_stand",
        ),
        Entry(
            id="parq-plus-12-month-validity",
            claim=(
                "PAR-Q+ clearance is valid for 12 months, or until the person's condition "
                "changes (Bredin et al. 2013, Can Fam Physician; the official form)."
            ),
            firmness="position_stand",
        ),
        Entry(
            id="plotkin-2022-load-vs-reps",
            claim=(
                "Progressing by adding load or by adding repetitions gave similar strength and "
                "hypertrophy over 8 weeks (Plotkin et al. 2022, PeerJ 10:e14142)."
            ),
            firmness="single_study",
        ),
        Entry(
            id="coleman-2024-training-break",
            claim=(
                "A one-week full break in the middle of 9 weeks lowered strength gains and did "
                "not change hypertrophy (Coleman et al. 2024, PeerJ 12:e16777)."
            ),
            firmness="single_study",
        ),
        Entry(
            id="rogerson-2024-deload-practice",
            claim=(
                "Surveyed strength athletes deload about every 5.6 weeks for about 6.4 days, "
                "mostly on a fixed schedule (Rogerson et al. 2024, Sports Med Open); practice, "
                "not an outcome trial."
            ),
            firmness="single_study",
        ),
        Entry(
            id="professional-decision-order",
            claim=(
                "Reevaluation order: verify the scan, loss rate, protein, strength, then "
                "methodology. A synthesis, not a published guideline."
            ),
            firmness="inference",
        ),
    ]
}


def check_citations(citations: list[str], person_tags: list[str], registry: Registry) -> Check:
    if not citations:
        return Check(ok=False, problems=[Problem(kind="no_citation")])
    problems = [
        Problem(kind="unknown_citation", citation=c) for c in citations if c not in registry
    ]
    known = [registry[c] for c in citations if c in registry]
    seen_pairs = set()
    for entry in known:
        for other in entry.conflicts_with:
            pair = frozenset((entry.id, other))
            both_cited = other in citations and entry.id in citations
            if both_cited and pair not in seen_pairs:
                seen_pairs.add(pair)
                problems.append(Problem(kind="incompatible", citation=entry.id, other=other))
        if not set(entry.requires_tags) <= set(person_tags):
            problems.append(Problem(kind="not_applicable", citation=entry.id))
    return Check(ok=not problems, problems=problems)
