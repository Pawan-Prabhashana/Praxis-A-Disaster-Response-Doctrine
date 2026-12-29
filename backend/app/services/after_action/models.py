"""Typed, serializable structures for the after-action analysis.

Plain data (pydantic), no DB/HTTP coupling — so the analysis core is pure and
unit-testable, mirroring the Phase-4/5 scoring architecture.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

AFTER_ACTION_VERSION = 2

# Composite recorded-impact weights (documented in docs/AFTER_ACTION.md). Each
# component is min-max normalised across the district set first, so no raw scale
# dominates; loss of life (dead and missing) is weighted highest, then homes
# destroyed, then people affected.
IMPACT_WEIGHTS: dict[str, float] = {
    "deaths": 0.5,
    "houses_destroyed": 0.3,
    "affected": 0.2,
}


class RegionPrediction(BaseModel):
    """What Praxis would have said about a district before the event.

    ``at_risk_population`` is the multi-hazard figure plans are scored on;
    ``flood_exposed`` is its flood-only part, kept so the review can show what
    planning on floods alone would have ranked.
    """

    pcode: str
    name: str
    at_risk_population: int
    flood_exposed: int = 0
    is_priority: bool


class DistrictOutcome(BaseModel):
    """Recorded losses for one district over the event window.

    ``has_data`` is False when the source holds nothing for the district, which is
    shown as "no recorded data" rather than as a zero.
    """

    pcode: str
    name: str
    deaths: int = 0
    missing: int = 0
    affected: int = 0
    houses_destroyed: int = 0
    displaced: int | None = None
    incident_count: int = 0
    has_data: bool = False


class LessonSeverity(StrEnum):
    INFO = "info"
    WARN = "warn"
    CRIT = "crit"


class Lesson(BaseModel):
    """One structured, numbers-traceable lesson."""

    key: str
    severity: LessonSeverity
    title: str
    detail: str


class DistrictComparison(BaseModel):
    """Predicted vs. recorded for one district (the join, per district)."""

    pcode: str
    name: str
    # Predicted side (Praxis).
    at_risk_population: int
    is_priority: bool
    predicted_rank: int  # 1 = highest predicted at-risk
    flood_only_rank: int = 0  # the rank flood exposure alone would give
    # Recorded side.
    deaths: int
    missing: int = 0
    affected: int
    houses_destroyed: int
    incident_count: int
    has_data: bool
    impact_score: float  # 0..100 composite (0 when no recorded data)
    impact_rank: int  # 1 = highest recorded impact
    # Predicted rank minus recorded rank: >0 = under-prioritised (recorded worse
    # than predicted), <0 = over-prioritised.
    rank_delta: int
    under_prioritised: bool  # high recorded impact, ranked lower than it deserved
    is_blind_spot: bool  # recorded impact but NOT in the priority set


class AlignmentMeasure(BaseModel):
    """MODEL validation (scenario-level, NOT a per-strategy verdict).

    Measures how well an at-risk estimate ranked districts against recorded
    impact. This depends only on
    the scenario's at-risk estimate and recorded outcomes — it is identical for
    every playbook, so it validates the MODEL, not the chosen strategy. The
    per-strategy verdict is ``StrategyImpact``.
    """

    spearman: float  # rank correlation in [-1, 1]
    label: str  # "strong" | "moderate" | "weak" | "inverted"
    top_k: int
    top_k_overlap: int  # districts in both predicted top-k and recorded top-k
    n_districts: int
    n_with_data: int


class StrategyImpact(BaseModel):
    """Per-STRATEGY verdict: how well THIS playbook's priority set covered the
    districts that actually recorded the worst impact. Unlike ``AlignmentMeasure``
    this genuinely differs per playbook."""

    # Share of total recorded composite impact in districts THIS playbook
    # prioritised (0..100). Defaults keep legacy stored snapshots (pre-field)
    # loadable; every freshly built result sets these explicitly.
    impact_captured_pct: int = 0
    top_k: int = 0
    # Of the top-k hardest-hit districts (with recorded data), how many THIS
    # playbook prioritised.
    top_impact_prioritised: int = 0
    # Districts with recorded impact this playbook did NOT prioritise (the misses
    # that matter most), highest impact first — same as ``blind_spots``.
    missed_high_impact: int = 0


class AfterActionResult(BaseModel):
    """The full, pure after-action analysis (real numbers + flags, no narration)."""

    version: int = AFTER_ACTION_VERSION
    scenario_slug: str
    playbook_name: str
    event_year: int | None
    districts: list[DistrictComparison]
    # Scenario-level MODEL validation (identical for every playbook).
    alignment: AlignmentMeasure
    # The same check for flood exposure alone, the usual planning basis.
    flood_only_alignment: AlignmentMeasure | None = None
    outcome_source: str = "DesInventar Sri Lanka"
    # Per-STRATEGY verdict (differs per playbook) — the headline of the review.
    strategy_impact: StrategyImpact = Field(default_factory=StrategyImpact)
    # Highest recorded impact first among districts NOT in the priority set.
    blind_spots: list[DistrictComparison] = Field(default_factory=list)
    # Highest recorded-impact district that was under-prioritised (the headline
    # lesson), if any.
    worst_under_prioritised: DistrictComparison | None = None
    totals: dict[str, int] = Field(default_factory=dict)
    impact_weights: dict[str, float] = Field(default_factory=lambda: dict(IMPACT_WEIGHTS))
    # Recorded outcomes are REAL DesInventar data; the predicted side uses Praxis
    # scoring which includes synthetic (road-closure) and assumption inputs.
    predicted_uses_synthetic: bool = True
    recorded_is_real: bool = True
