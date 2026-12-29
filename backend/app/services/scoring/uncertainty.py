"""Uncertainty model for stress-testing playbooks.

The scenarios are past events, so there is no forecast ensemble to draw on.
Praxis perturbs the scoring inputs over documented distributions instead: this is
epistemic uncertainty about the inputs, not measured meteorological spread. Each
parameter carries its distribution, a stated basis and an honesty class (see
docs/UNCERTAINTY.md).

Sampling is deterministic given a seed.
"""

from __future__ import annotations

from enum import StrEnum

import numpy as np
from pydantic import BaseModel

from app.services.scoring.batch import Plans, Samples
from app.services.scoring.models import ScoringInputs

UNCERTAINTY_SCHEMA_VERSION = 2


class ParamClass(StrEnum):
    """Honesty class of an uncertainty parameter (surfaced in the UI)."""

    REAL_UNCERTAINTY = "real_uncertainty"  # genuine error on real data
    ASSUMPTION = "assumption"  # planning assumption / decision variable
    SYNTHETIC_DERIVED = "synthetic_derived"  # derived from flagged sample data


class DistKind(StrEnum):
    TRIANGULAR = "triangular"
    UNIFORM = "uniform"
    CONSTANT = "constant"


class Distribution(BaseModel):
    """A 1-D sampling distribution. ``mode`` is used by triangular/constant."""

    kind: DistKind
    low: float = 0.0
    high: float = 1.0
    mode: float = 1.0

    def draw(self, rng: np.random.Generator, n: int) -> np.ndarray:
        if self.kind is DistKind.TRIANGULAR and self.high > self.low:
            return rng.triangular(self.low, self.mode, self.high, n)
        if self.kind is DistKind.UNIFORM:
            return rng.uniform(self.low, self.high, n)
        return np.full(n, self.mode)

    def summary(self) -> str:
        if self.kind is DistKind.TRIANGULAR:
            return f"triangular(min={self.low:g}, mode={self.mode:g}, max={self.high:g})"
        if self.kind is DistKind.UNIFORM:
            return f"uniform({self.low:g}, {self.high:g})"
        return f"constant({self.mode:g})"


class UncertaintyParam(BaseModel):
    """One perturbed input: its distribution, basis, honesty class, and toggle."""

    key: str
    label: str
    param_class: ParamClass
    distribution: Distribution
    basis: str
    enabled: bool = True


class UncertaintyConfig(BaseModel):
    """The full, versioned set of uncertainty parameters + robustness target."""

    version: int = UNCERTAINTY_SCHEMA_VERSION
    target_score: float = 60.0
    params: list[UncertaintyParam]

    def by_key(self) -> dict[str, UncertaintyParam]:
        return {p.key: p for p in self.params}


# --- Parameter keys (stable identifiers) ------------------------------------
DISPLACEMENT_RATE = "displacement_rate"
AT_RISK_POPULATION = "at_risk_population"
LANDSLIDE_RISK = "landslide_risk"
RESOURCE_EFFECTIVENESS = "resource_effectiveness"
SHELTER_CAPACITY = "shelter_capacity"
CLOSURE_REALIZATION = "closure_realization"


def default_uncertainty_config() -> UncertaintyConfig:
    """The default configuration, documented in UNCERTAINTY.md."""
    return UncertaintyConfig(
        target_score=60.0,
        params=[
            UncertaintyParam(
                key=DISPLACEMENT_RATE,
                label="Displacement rate",
                param_class=ParamClass.ASSUMPTION,
                distribution=Distribution(kind=DistKind.TRIANGULAR, low=0.08, mode=0.15, high=0.30),
                basis=(
                    "Share of at-risk population needing shelter. Planning assumption informed by "
                    "IFRC/UNHCR/Sphere rules of thumb; the displaced share varies widely by event. "
                    "Mode = Phase-4 point value (0.15). No single authoritative value."
                ),
            ),
            UncertaintyParam(
                key=AT_RISK_POPULATION,
                label="Flood exposure",
                param_class=ParamClass.REAL_UNCERTAINTY,
                distribution=Distribution(kind=DistKind.TRIANGULAR, low=0.60, mode=1.0, high=1.50),
                basis=(
                    "Error on people counted under the flood mask. Radar misses water under trees "
                    "and buildings and can mistake wet paddy for flood; our counts for Cyclone "
                    "Ditwah are about twice UNOSAT's own from the same mask, so the band is wide."
                ),
            ),
            UncertaintyParam(
                key=LANDSLIDE_RISK,
                label="Landslide risk",
                param_class=ParamClass.REAL_UNCERTAINTY,
                distribution=Distribution(kind=DistKind.TRIANGULAR, low=0.50, mode=1.0, high=1.60),
                basis=(
                    "Error on the modelled landslide probability. In 2012-2019 validation the "
                    "observed rate ran from about half to twice the forecast in the upper bins."
                ),
            ),
            UncertaintyParam(
                key=RESOURCE_EFFECTIVENESS,
                label="Resource effectiveness",
                param_class=ParamClass.ASSUMPTION,
                distribution=Distribution(kind=DistKind.TRIANGULAR, low=0.6, mode=1.0, high=1.2),
                basis=(
                    "Multiplier on people served per team/boat. Planning assumption, no source — "
                    "real-world effectiveness is uncertain and context-dependent."
                ),
            ),
            UncertaintyParam(
                key=SHELTER_CAPACITY,
                label="Shelter capacity",
                param_class=ParamClass.ASSUMPTION,
                distribution=Distribution(kind=DistKind.TRIANGULAR, low=0.7, mode=1.0, high=1.3),
                basis=(
                    "Multiplier on assumed shelter capacity (OSM records none). Spread reflects "
                    "Sphere minimum-space ranges; planning assumption."
                ),
            ),
            UncertaintyParam(
                key=CLOSURE_REALIZATION,
                label="Road-closure severity",
                param_class=ParamClass.SYNTHETIC_DERIVED,
                distribution=Distribution(kind=DistKind.TRIANGULAR, low=0.5, mode=1.0, high=1.5),
                basis=(
                    "Multiplier on how many shelters closures cut off. Closures are inferred "
                    "from the flood mask, not reported, so they stay flagged as synthetic."
                ),
            ),
        ],
    )


def draw_samples(base: ScoringInputs, config: UncertaintyConfig, *, n: int, seed: int) -> Samples:
    """Draw ``n`` joint samples of every uncertain input.

    A disabled parameter collapses to its point value, so with everything off each
    sample reproduces the deterministic score exactly. Parameters are drawn in a
    fixed order from independent streams: toggling one leaves the others' draws
    unchanged.
    """
    by_key = config.by_key()
    streams = dict(
        zip(
            (DISPLACEMENT_RATE, AT_RISK_POPULATION, LANDSLIDE_RISK, RESOURCE_EFFECTIVENESS,
             SHELTER_CAPACITY, CLOSURE_REALIZATION),
            np.random.default_rng(seed).spawn(6),
            strict=True,
        )
    )  # fmt: skip

    def draw(key: str, point: float) -> np.ndarray:
        param = by_key.get(key)
        if param is None or not param.enabled:
            return np.full(n, point)
        return param.distribution.draw(streams[key], n)

    a = base.assumptions
    flood = np.array([r.flood_exposed for r in base.regions])
    landslide = np.array([r.landslide_exposed for r in base.regions])
    effectiveness = draw(RESOURCE_EFFECTIVENESS, 1.0)
    return Samples(
        displacement_rate=draw(DISPLACEMENT_RATE, a.displacement_rate),
        team_capacity=a.team_capacity * effectiveness,
        boat_capacity=a.boat_capacity * effectiveness,
        shelter_capacity_factor=draw(SHELTER_CAPACITY, 1.0),
        closure_severity=draw(CLOSURE_REALIZATION, base.closure_severity),
        at_risk=np.outer(draw(AT_RISK_POPULATION, 1.0), flood)
        + np.outer(draw(LANDSLIDE_RISK, 1.0), landslide),
    )


def as_plan(inputs: ScoringInputs) -> Plans:
    """A single plan as a one-row batch."""

    def row(name: str, dtype: str = "float64") -> np.ndarray:
        return np.array([[getattr(r, name) for r in inputs.regions]], dtype=dtype)

    return Plans(
        priority=row("is_priority", "bool"),
        evacuated=row("is_evacuated", "bool"),
        shelters_reachable=row("shelters_reachable"),
        shelters_cut_off=row("shelters_cut_off"),
        capacity_reachable=row("capacity_reachable"),
        capacity_cut_off=row("capacity_cut_off"),
        teams=np.array([inputs.resources.response_teams], dtype="float64"),
        boats=np.array([inputs.resources.boats], dtype="float64"),
        even_allocation=np.array([inputs.resources.allocation == "even"]),
        avoid_cut_off=np.array([inputs.avoid_cut_off_shelters]),
    )
