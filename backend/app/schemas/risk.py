"""Schemas for the district risk outlook."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Tier = Literal["low", "elevated", "high", "extreme"]


class HazardRisk(BaseModel):
    """Probability of a material impact on this day or the two after it."""

    probability: float
    low: float | None = None  # 5th percentile across ensemble members
    high: float | None = None  # 95th percentile
    tier: Tier


class DistrictDay(BaseModel):
    """One district on one day."""

    date: date
    rain_mm: float
    rain_low: float | None = None
    rain_high: float | None = None
    flood: HazardRisk
    landslide: HazardRisk


class Driver(BaseModel):
    """How much one group of inputs raised or lowered the score (log-odds)."""

    key: str
    contribution: float


class DistrictOutlook(BaseModel):
    """A district's outlook over the window, led by its worst day."""

    pcode: str
    name: str
    tier: Tier
    leading_hazard: Literal["flood", "landslide"]
    peak_date: date
    peak_probability: float
    drivers: list[Driver] = Field(default_factory=list)
    days: list[DistrictDay]


class RecordedLoss(BaseModel):
    """What was later recorded in a district (replays only)."""

    pcode: str
    name: str
    deaths: int
    missing: int
    affected: int


class RiskOutlook(BaseModel):
    """An issued outlook, live or replayed."""

    mode: Literal["live", "replay"]
    issued_at: datetime
    dates: list[date]
    districts: list[DistrictOutlook]
    model_version: str
    horizon_days: int
    ensemble_members: int | None = None
    source: str
    stale: bool = False
    stale_reason: str | None = None
    # Replays of 2010-2019 come from cross-validation models that never saw the day.
    out_of_fold: bool = False
    recorded: list[RecordedLoss] = Field(default_factory=list)
    recorded_source: str | None = None
    disclaimer: str = (
        "Experimental model output for decision support. Not an official warning: follow the "
        "Disaster Management Centre, the Department of Meteorology and NBRO."
    )


class Analog(BaseModel):
    """A past storm with a similar island-wide rainfall pattern."""

    date: date
    similarity: float  # 0..1
    island_rain_mm: float
    deaths: int
    affected: int
    worst_districts: list[str]


class AnalogResponse(BaseModel):
    """The closest past storms to one day's rainfall."""

    reference_date: date
    analogs: list[Analog]


class ReplayBounds(BaseModel):
    """The span that can be replayed, and notable events inside it."""

    first: date
    last: date
    events: list[dict[str, Any]]


class ModelCard(BaseModel):
    """What the model is, how well it does, and where it fails."""

    version: str
    trained_on: list[int]
    horizon_days: int
    tier_thresholds: dict[str, list[float]]
    evaluation: dict[str, Any]
    limitations: list[str]
