"""Fetch live regional conditions for a scenario.

Samples current weather and a short rainfall outlook at the scenario's primary
weather point, plus a GloFAS river-discharge outlook. Weather comes from
Open-Meteo, or from MET Norway when Open-Meteo is rate limited or down.

  * Every reading carries its source and a ``fetched_at`` timestamp.
  * Results are cached briefly to be polite to the providers.
  * If every provider fails, the last reading is returned with ``stale=True``;
    with nothing cached the caller gets a 503. A value is never invented.
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from app.core.logging import get_logger
from app.etl import seed_manifest as m
from app.etl.http import USER_AGENT
from app.etl.openmeteo import (
    FLOOD_API,
    WEATHER_API,
    CurrentWeather,
    WeatherDay,
    parse_current,
    parse_flood,
)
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
_SRI_LANKA = ZoneInfo("Asia/Colombo")
MET_NORWAY_API = "https://api.met.no/weatherapi/locationforecast/2.0/compact"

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


async def _fetch_met_norway(lat: float, lon: float) -> dict:
    """MET Norway's global forecast, the backup weather provider."""
    return await _fetch_json(MET_NORWAY_API, {"lat": round(lat, 4), "lon": round(lon, 4)})


def parse_met_norway(payload: dict) -> CurrentWeather:
    """Current values plus daily rainfall summed from hourly and 6-hourly steps."""
    series = payload["properties"]["timeseries"]
    now = series[0]
    instant = now["data"]["instant"]["details"]
    daily: dict[date, float] = {}
    covered_until: datetime | None = None
    for step in series:
        start = datetime.fromisoformat(step["time"])
        if covered_until is not None and start < covered_until:
            continue
        for block, hours in (("next_1_hours", 1), ("next_6_hours", 6)):
            if block in step["data"]:
                day = start.astimezone(_SRI_LANKA).date()
                amount = step["data"][block]["details"].get("precipitation_amount", 0.0)
                daily[day] = daily.get(day, 0.0) + amount
                covered_until = start + timedelta(hours=hours)
                break
    next_hour = now["data"].get("next_1_hours", {}).get("details", {})
    return CurrentWeather(
        observed_at=now["time"],
        temperature_c=instant.get("air_temperature"),
        precipitation_mm=next_hour.get("precipitation_amount"),
        wind_speed_ms=instant.get("wind_speed"),
        forecast=[
            WeatherDay(day, round(amount, 1), None, None)
            for day, amount in sorted(daily.items())[:_FORECAST_DAYS]
        ],
    )


async def _weather_now(lat: float, lon: float) -> tuple[CurrentWeather, str]:
    """Current weather and the name of the provider that supplied it."""
    try:
        return parse_current(await _fetch_forecast(lat, lon)), "Open-Meteo"
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        _log.warning("conditions.primary_failed", detail=str(exc)[:200])
        return parse_met_norway(await _fetch_met_norway(lat, lon)), "MET Norway"


async def _build_live(man: m.ScenarioManifest) -> CurrentConditions:
    """Fetch and assemble a fresh live reading. Raises if every provider fails."""
    wp = man.weather_points[0]
    cur, provider = await _weather_now(wp.lat, wp.lon)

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
                    DischargeOutlookDay(date=d.valid_date, discharge_m3s=d.mean) for d in flood_days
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
        source=f"{provider} (weather), GloFAS via Open-Meteo (river discharge)",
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
