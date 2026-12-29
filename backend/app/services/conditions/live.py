"""Fetch LIVE regional conditions for a scenario, honestly.

The one live surface in Praxis. It samples current weather + a short rainfall
outlook (Open-Meteo forecast API) and a short river-discharge outlook (GloFAS
flood API) at the scenario's primary weather/river point, right now.

Honesty rules (non-negotiable):
  * Data is marked ``is_live`` with a ``fetched_at`` timestamp and the source.
  * Results are cached briefly (``_TTL_SECONDS``) to avoid hammering the API.
  * On a fetch failure we return the last-known values with ``stale=True`` and a
    reason — we NEVER fabricate a reading. With no cache to fall back on, the
    caller gets a clear error (503) rather than invented numbers.

Fetching is isolated in ``_fetch_forecast`` / ``_fetch_flood`` so tests mock those
(no live network in tests).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import httpx

from app.core.logging import get_logger
from app.etl import seed_manifest as m
from app.etl.http import USER_AGENT
from app.etl.openmeteo import FLOOD_API, WEATHER_API, parse_current, parse_flood
from app.schemas.conditions import (
    ConditionsLocation,
    CurrentConditions,
    DischargeOutlook,
    DischargeOutlookDay,
    RainForecastDay,
)

_log = get_logger("praxis.conditions")

_TTL_SECONDS = 600  # serve a cached live reading for up to 10 minutes
_FORECAST_DAYS = 5
_TIMEOUT = 12.0

# slug -> (monotonic fetched-at, payload). Process-local best-effort cache.
_CACHE: dict[str, tuple[float, CurrentConditions]] = {}


class ConditionsUnavailableError(RuntimeError):
    """Raised when live conditions cannot be fetched and no cache exists."""


async def _fetch_json(url: str, params: dict) -> dict:
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=_TIMEOUT, follow_redirects=True
    ) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()


async def _fetch_forecast(lat: float, lon: float) -> dict:
    """Live current weather + short daily rainfall outlook."""
    return await _fetch_json(
        WEATHER_API,
        {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,precipitation,wind_speed_10m",
            "daily": "precipitation_sum",
            "wind_speed_unit": "ms",
            "forecast_days": _FORECAST_DAYS,
            "timezone": "auto",
        },
    )


async def _fetch_flood(lat: float, lon: float) -> dict:
    """Live GloFAS river-discharge outlook (today → short horizon)."""
    today = datetime.now(UTC).date()
    return await _fetch_json(
        FLOOD_API,
        {
            "latitude": lat,
            "longitude": lon,
            "daily": "river_discharge",
            "start_date": today.isoformat(),
            "end_date": (today + timedelta(days=_FORECAST_DAYS - 1)).isoformat(),
        },
    )


async def _build_live(man: m.ScenarioManifest) -> CurrentConditions:
    """Fetch and assemble a fresh live reading. Raises on fetch failure."""
    wp = man.weather_points[0]
    forecast_payload = await _fetch_forecast(wp.lat, wp.lon)
    cur = parse_current(forecast_payload)

    discharge: DischargeOutlook | None = None
    if man.river_points:
        rp = man.river_points[0]
        try:
            flood_days = parse_flood(await _fetch_flood(rp.lat, rp.lon))
            discharge = DischargeOutlook(
                river_name=rp.river_name,
                point_name=rp.name,
                lat=rp.lat,
                lon=rp.lon,
                current_m3s=flood_days[0].mean if flood_days else None,
                series=[
                    DischargeOutlookDay(date=d.valid_date, discharge_m3s=d.mean)
                    for d in flood_days
                ],
            )
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            # Discharge is supplementary; keep the weather reading if it fails.
            _log.warning("conditions.discharge_failed", slug=man.slug, detail=str(exc))

    return CurrentConditions(
        scenario_slug=man.slug,
        is_live=True,
        stale=False,
        fetched_at=datetime.now(UTC),
        location=ConditionsLocation(name=wp.name, lat=wp.lat, lon=wp.lon),
        observed_at=cur.observed_at,
        temperature_c=cur.temperature_c,
        precipitation_mm=cur.precipitation_mm,
        wind_speed_ms=cur.wind_speed_ms,
        rain_forecast=[
            RainForecastDay(date=d.valid_date, precipitation_mm=d.precipitation_mm)
            for d in cur.forecast
        ],
        discharge=discharge,
    )


async def get_current_conditions(slug: str) -> CurrentConditions:
    """Return live regional conditions for a scenario, honestly (see module docstring)."""
    man = m.get_manifest(slug)
    now = time.monotonic()

    cached = _CACHE.get(man.slug)
    if cached is not None and (now - cached[0]) < _TTL_SECONDS:
        return cached[1]  # fresh enough — serve the cached live reading

    try:
        live = await _build_live(man)
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        _log.warning("conditions.fetch_failed", slug=man.slug, detail=str(exc))
        if cached is not None:
            # Degrade gracefully: last-known values, clearly flagged stale.
            stale = cached[1].model_copy(
                update={
                    "stale": True,
                    "stale_reason": (
                        "Live fetch failed; showing the last successful reading. "
                        "Conditions may have changed."
                    ),
                }
            )
            return stale
        raise ConditionsUnavailableError(
            f"Live conditions for '{man.slug}' are unavailable and no recent "
            f"reading is cached: {exc}"
        ) from exc

    _CACHE[man.slug] = (now, live)
    return live


def _reset_cache() -> None:
    """Test helper — clear the process-local cache."""
    _CACHE.clear()


__all__ = ["ConditionsUnavailableError", "get_current_conditions"]
