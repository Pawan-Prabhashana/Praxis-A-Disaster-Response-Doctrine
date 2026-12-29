"""Typed, serializable data structures for the scoring core.

These are plain data (pydantic) with no DB/HTTP coupling, so the scoring core is
unit-testable in isolation and Phase 5 can construct/perturb ``ScoringInputs``
directly. ``LEVER_SCHEMA_VERSION`` / ``SCORE_SCHEMA_VERSION`` keep the payloads
versioned for forward compatibility.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

LEVER_SCHEMA_VERSION = 1
SCORE_SCHEMA_VERSION = 2


class Provenance(StrEnum):
    """Where a metric's inputs come from — surfaced in the UI, never hidden."""

    REAL = "real"
    MODELLED = "modelled"  # rests partly on the risk model's probabilities
    SYNTHETIC = "synthetic"  # derived from flagged sample data (e.g. road closures)
    ASSUMPTION = "assumption"  # derived from a documented planning assumption


class Assumptions(BaseModel):
    """Documented planning assumptions (constants, not real data)."""

    displacement_rate: float = 0.15  # fraction of at-risk population needing shelter
    team_capacity: float = 500  # people supportable per response team
    boat_capacity: float = 200  # people supportable per boat
    closed_road_buffer_m: int = 500  # shelter unreachable if within this of a closure
    # Ordering an evacuation moves people early: more of them need a bed, fewer
    # need rescuing where they are.
    evacuation_shelter_factor: float = 2.0
    evacuation_rescue_factor: float = 0.5
    assumed_shelter_capacity: dict[str, int] = Field(
        default_factory=lambda: {
            "school": 500,
            "college": 800,
            "community_centre": 200,
            "default": 300,
        }
    )


class RegionInput(BaseModel):
    """One district: who is in harm's way and which shelters the plan opens there.

    ``at_risk`` is people inside the observed flood mask plus people on
    landslide-prone slopes weighted by the modelled landslide probability.
    """

    pcode: str
    name: str
    population: int
    flood_exposed: float
    landslide_exposed: float
    is_priority: bool
    is_evacuated: bool = False
    is_access_impaired: bool = False  # a closed road crosses the district (inferred)

    # Shelters the plan names, split by whether inferred closures cut them off.
    shelters_reachable: int = 0
    shelters_cut_off: int = 0
    capacity_reachable: float = 0.0
    capacity_cut_off: float = 0.0
    capacity_assumed_count: int = 0  # how many used an assumed capacity

    @property
    def at_risk_population(self) -> float:
        return self.flood_exposed + self.landslide_exposed


class ResourceInputs(BaseModel):
    """Resource posture — user-entered planning decision variables."""

    response_teams: int
    boats: int
    allocation: str  # "proportional_to_need" | "even"


class ScoringInputs(BaseModel):
    """Everything the pure core needs, already resolved from the database."""

    version: int = LEVER_SCHEMA_VERSION
    regions: list[RegionInput]
    resources: ResourceInputs
    assumptions: Assumptions = Field(default_factory=Assumptions)
    # False keeps cut-off shelters open as a hedge against closures being wrong.
    avoid_cut_off_shelters: bool = True
    # 1.0 = closures exactly as inferred; the stress test varies this.
    closure_severity: float = 1.0


class SubMetric(BaseModel):
    """One scored dimension with its raw numbers and provenance."""

    key: str
    score: float  # 0..1
    weight: float
    provenance: Provenance
    raw: dict[str, float | int | str]
    notes: list[str] = Field(default_factory=list)


class CoverageGap(BaseModel):
    """An at-risk region left out of the strategy's priority set."""

    pcode: str
    name: str
    at_risk_population: float


class ScoreResult(BaseModel):
    """The full, transparent scorecard for one playbook."""

    version: int = SCORE_SCHEMA_VERSION
    overall: float  # 0..100
    metrics: list[SubMetric]
    coverage_gaps: list[CoverageGap]
    totals: dict[str, float]
    uses_synthetic_data: bool
    assumptions_used: list[str]
