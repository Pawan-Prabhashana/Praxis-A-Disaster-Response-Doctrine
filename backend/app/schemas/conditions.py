"""Schemas for the LIVE current-conditions panel.

This is the one place Praxis serves genuinely live data. It is deliberately
scoped and labelled: current weather + a short rainfall/discharge outlook for the
scenario's REGION, fetched now from Open-Meteo — NOT the historical event being
replayed, and NOT a live disaster feed. The honesty model is preserved: every
payload carries ``is_live``, ``fetched_at``, the source, and (on a fetch failure)
a ``stale`` flag with the last-known values rather than fabricated ones.
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class ConditionsLocation(BaseModel):
    """The sample point the live reading was taken at."""

    name: str
    lat: float
    lon: float


class RainForecastDay(BaseModel):
    """One day of the short rainfall outlook (mm)."""

    date: date
    precipitation_mm: float | None


class DischargeOutlookDay(BaseModel):
    """One day of the short river-discharge outlook (m³/s)."""

    date: date
    discharge_m3s: float | None


class DischargeOutlook(BaseModel):
    """Live GloFAS discharge outlook for the scenario's primary river point."""

    river_name: str
    point_name: str
    lat: float
    lon: float
    current_m3s: float | None
    series: list[DischargeOutlookDay] = Field(default_factory=list)


class CurrentConditions(BaseModel):
    """Live regional conditions for a scenario. See module docstring."""

    scenario_slug: str
    is_live: bool = True
    stale: bool = False
    fetched_at: datetime
    source: str = "Open-Meteo (forecast + GloFAS flood API)"
    source_url: str = "https://open-meteo.com/"
    # Plain-language guard so the panel is never mistaken for the 2017/2016 event.
    disclaimer: str = (
        "Live regional weather for context only — this is current conditions in the "
        "scenario area, not the historical event and not an official disaster alert."
    )
    stale_reason: str | None = None
    location: ConditionsLocation
    observed_at: str | None = None
    temperature_c: float | None = None
    precipitation_mm: float | None = None
    wind_speed_ms: float | None = None
    rain_forecast: list[RainForecastDay] = Field(default_factory=list)
    discharge: DischargeOutlook | None = None
