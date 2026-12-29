"""The deterministic scoring core.

``score(inputs)`` is pure: identical inputs always give an identical
``ScoreResult``. No randomness, database, HTTP or clock. Every metric maps to a
formula in ``docs/SCORING.md``. ``batch.py`` evaluates the same formulas over
thousands of plans or samples at once; a test holds the two to each other.

Need and capacity are matched district by district: a bed in Colombo does not
shelter someone in Kandy. Every ratio is taken over the whole scenario's need, not
just the districts a plan chose, so leaving a hard-hit district out can never
improve a score.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.services.scoring.models import (
    Assumptions,
    CoverageGap,
    Provenance,
    RegionInput,
    ScoreResult,
    ScoringInputs,
    SubMetric,
)

# Explicit, documented weighting (sums to 1.0). See docs/SCORING.md.
WEIGHTS: dict[str, float] = {
    "population_coverage": 0.35,
    "shelter_adequacy": 0.30,
    "accessibility": 0.15,
    "resource_adequacy": 0.20,
}

# Metrics combine as a weighted GEOMETRIC mean, because they do not substitute for
# each other: any number of open shelters is worth nothing with no team to run
# them. (The Human Development Index moved to a geometric mean for this reason.)
# A plan that helps nobody therefore scores exactly 0.


def _safe_ratio(numerator: float, denominator: float) -> float:
    """Clamp numerator/denominator to [0, 1]; 0 when the denominator is 0."""
    if denominator <= 0:
        return 0.0
    return max(0.0, min(1.0, numerator / denominator))


@dataclass(frozen=True)
class RegionDemand:
    """What one district needs and what the plan makes usable there."""

    shelter_need: float
    rescue_need: float
    shelters_open: float
    shelters_usable: float
    capacity_usable: float


def region_demand(r: RegionInput, inputs: ScoringInputs) -> RegionDemand:
    """Resolve evacuation, access policy and closure severity for one district."""
    a: Assumptions = inputs.assumptions
    displaced = a.displacement_rate * r.at_risk_population
    shelter_need = displaced * (a.evacuation_shelter_factor if r.is_evacuated else 1.0)
    rescue_need = displaced * (a.evacuation_rescue_factor if r.is_evacuated else 1.0)

    # Severity rescales how many of the named shelters closures really cut off.
    named = r.shelters_reachable + r.shelters_cut_off
    cut_off = min(float(named), r.shelters_cut_off * inputs.closure_severity)
    if inputs.avoid_cut_off_shelters:
        # Cut-off shelters stay shut, so milder closures bring no upside, but
        # worse ones can still take out shelters believed reachable.
        opened = float(r.shelters_reachable)
        lost = min(opened, max(0.0, cut_off - r.shelters_cut_off))
        usable = opened - lost
        capacity = r.capacity_reachable * _safe_ratio(usable, opened)
    else:
        opened = float(named)
        usable = named - cut_off
        total = r.capacity_reachable + r.capacity_cut_off
        if inputs.closure_severity <= 1.0:
            regained = r.shelters_cut_off - cut_off
            capacity = r.capacity_reachable + r.capacity_cut_off * _safe_ratio(
                regained, r.shelters_cut_off
            )
        else:
            capacity = r.capacity_reachable * _safe_ratio(usable, r.shelters_reachable)
        capacity = min(capacity, total)
    return RegionDemand(shelter_need, rescue_need, opened, usable, capacity)


def score(inputs: ScoringInputs) -> ScoreResult:
    """Compute the transparent scorecard for a resolved set of inputs."""
    a = inputs.assumptions
    priority = [r for r in inputs.regions if r.is_priority]
    demand = [region_demand(r, inputs) for r in priority]
    left_out = a.displacement_rate * sum(
        r.at_risk_population for r in inputs.regions if not r.is_priority
    )

    total_at_risk = sum(r.at_risk_population for r in inputs.regions)
    covered = sum(r.at_risk_population for r in priority)
    landslide_share = _safe_ratio(sum(r.landslide_exposed for r in inputs.regions), total_at_risk)
    shelter_need = sum(d.shelter_need for d in demand) + left_out
    rescue_need = sum(d.rescue_need for d in demand)

    # 1. Coverage: share of the people in harm's way whose district is prioritised.
    coverage = SubMetric(
        key="population_coverage",
        score=_safe_ratio(covered, total_at_risk),
        weight=WEIGHTS["population_coverage"],
        provenance=Provenance.MODELLED if landslide_share > 0 else Provenance.REAL,
        raw={
            "covered_at_risk": round(covered),
            "total_at_risk": round(total_at_risk),
            "priority_regions": len(priority),
            "landslide_share_pct": round(100 * landslide_share),
        },
        notes=[
            "At risk = people inside the observed flood mask, plus people on "
            "landslide-prone slopes times the modelled landslide probability."
        ],
    )

    # 2. Shelter: beds that are usable where they are needed.
    sheltered = sum(min(d.capacity_usable, d.shelter_need) for d in demand)
    capacity = sum(d.capacity_usable for d in demand)
    assumed = sum(r.capacity_assumed_count for r in priority)
    shelter = SubMetric(
        key="shelter_adequacy",
        score=_safe_ratio(sheltered, shelter_need),
        weight=WEIGHTS["shelter_adequacy"],
        provenance=Provenance.ASSUMPTION if assumed else Provenance.REAL,
        raw={
            "people_needing_shelter": round(shelter_need),
            "people_sheltered": round(sheltered),
            "usable_capacity": round(capacity),
            "districts_short_of_beds": sum(d.capacity_usable < d.shelter_need for d in demand),
        },
        notes=(
            [f"{assumed} shelter(s) use an assumed capacity (none recorded in OpenStreetMap)."]
            if assumed
            else []
        ),
    )

    # 3. Accessibility: opened shelters that closures leave reachable.
    opened = sum(d.shelters_open for d in demand)
    usable = sum(d.shelters_usable for d in demand)
    access = SubMetric(
        key="accessibility",
        score=_safe_ratio(usable, opened),
        weight=WEIGHTS["accessibility"],
        provenance=Provenance.SYNTHETIC,
        raw={
            "reachable_shelters": round(usable),
            "opened_shelters": round(opened),
            "cut_off_shelters_named": sum(r.shelters_cut_off for r in priority),
            "access_impaired_regions": sum(r.is_access_impaired for r in priority),
        },
        notes=["Road closures are inferred from the flood mask; treat as indicative."],
    )

    # 4. Response capacity: teams and boats, split across districts by the plan.
    supply = (
        inputs.resources.response_teams * a.team_capacity + inputs.resources.boats * a.boat_capacity
    )
    if inputs.resources.allocation == "even" and demand:
        share = supply / len(demand)
        served = sum(min(share, d.rescue_need) for d in demand)
    else:
        served = min(supply, rescue_need)
    resources = SubMetric(
        key="resource_adequacy",
        score=_safe_ratio(served, rescue_need + left_out),
        weight=WEIGHTS["resource_adequacy"],
        provenance=Provenance.ASSUMPTION,
        raw={
            "people_needing_response": round(rescue_need + left_out),
            "people_served": round(served),
            "response_capacity": round(supply),
            "response_teams": inputs.resources.response_teams,
            "boats": inputs.resources.boats,
            "allocation": inputs.resources.allocation,
        },
    )

    metrics = [coverage, shelter, access, resources]
    overall = round(100.0 * math.prod(m.score**m.weight for m in metrics), 1)

    gaps = sorted(
        (
            CoverageGap(pcode=r.pcode, name=r.name, at_risk_population=round(r.at_risk_population))
            for r in inputs.regions
            if not r.is_priority and r.at_risk_population >= 1
        ),
        key=lambda g: (-g.at_risk_population, g.pcode),
    )
    evacuated = [r.name for r in priority if r.is_evacuated]

    return ScoreResult(
        overall=overall,
        metrics=metrics,
        coverage_gaps=gaps,
        totals={
            "total_at_risk": round(total_at_risk),
            "covered_at_risk": round(covered),
            "people_needing_shelter": round(shelter_need),
            "uncovered_at_risk": round(total_at_risk - covered),
        },
        uses_synthetic_data=True,  # accessibility always relies on inferred closures
        assumptions_used=_assumptions(a, assumed, evacuated),
    )


def _assumptions(a: Assumptions, assumed: int, evacuated: list[str]) -> list[str]:
    out = [
        f"Displacement rate: {a.displacement_rate:.0%} of the at-risk population needs shelter.",
        "Flood exposure is counted on a 100 m population grid (WorldPop) under the observed mask.",
    ]
    if evacuated:
        out.append(
            f"Evacuated early: {', '.join(evacuated)}. Evacuation multiplies shelter need by "
            f"{a.evacuation_shelter_factor:g} and rescue need by {a.evacuation_rescue_factor:g}."
        )
    if assumed > 0:
        out.append("Some shelter capacities are planning assumptions.")
    out.append("Resource posture is a user-entered planning input.")
    return out
