"""Unit tests for the LIVE current-conditions service (no live network).

Every Open-Meteo call is mocked with respx. These assert the honesty contract:
live data is labelled and timestamped, a fetch failure degrades to a clearly
flagged stale reading, and with no cache the service raises rather than
fabricating a value.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from app.etl import seed_manifest as m
from app.etl.openmeteo import FLOOD_API, WEATHER_API
from app.services.conditions import live
from app.services.conditions.live import (
    ConditionsUnavailableError,
    get_current_conditions,
)

_SLUG = m.DEFAULT_SLUG

_FORECAST = {
    "current": {
        "time": "2026-09-20T10:00",
        "temperature_2m": 28.5,
        "precipitation": 0.4,
        "wind_speed_10m": 2.7,
    },
    "daily": {
        "time": ["2026-09-20", "2026-09-21", "2026-09-22"],
        "precipitation_sum": [3.0, 22.0, 8.5],
    },
}

_FLOOD = {
    "daily": {
        "time": ["2026-09-20", "2026-09-21", "2026-09-22"],
        "river_discharge": [140.0, 210.0, 175.0],
    },
}


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    live._reset_cache()
    yield
    live._reset_cache()


@respx.mock
async def test_live_conditions_are_labelled_and_populated() -> None:
    respx.get(WEATHER_API).mock(return_value=httpx.Response(200, json=_FORECAST))
    respx.get(FLOOD_API).mock(return_value=httpx.Response(200, json=_FLOOD))

    cond = await get_current_conditions(_SLUG)

    assert cond.is_live is True
    assert cond.stale is False
    assert cond.stale_reason is None
    assert cond.fetched_at is not None
    assert "not the historical event" in cond.disclaimer
    assert cond.temperature_c == 28.5
    assert cond.precipitation_mm == 0.4
    assert len(cond.rain_forecast) == 3
    assert cond.rain_forecast[1].precipitation_mm == 22.0
    assert cond.discharge is not None
    assert cond.discharge.current_m3s == 140.0
    assert cond.location.name  # a real named sample point


@respx.mock
async def test_second_call_within_ttl_is_served_from_cache() -> None:
    route = respx.get(WEATHER_API).mock(return_value=httpx.Response(200, json=_FORECAST))
    respx.get(FLOOD_API).mock(return_value=httpx.Response(200, json=_FLOOD))

    first = await get_current_conditions(_SLUG)
    second = await get_current_conditions(_SLUG)

    assert first.fetched_at == second.fetched_at
    assert route.call_count == 1  # not re-fetched


@respx.mock
async def test_fetch_failure_degrades_to_stale_last_known() -> None:
    weather = respx.get(WEATHER_API)
    weather.mock(return_value=httpx.Response(200, json=_FORECAST))
    respx.get(FLOOD_API).mock(return_value=httpx.Response(200, json=_FLOOD))
    good = await get_current_conditions(_SLUG)

    # Force cache expiry (monotonic now >> 0) so the refetch path runs.
    live._CACHE[_SLUG] = (0.0, good)
    weather.mock(return_value=httpx.Response(500))

    stale = await get_current_conditions(_SLUG)
    assert stale.stale is True
    assert stale.stale_reason is not None
    assert stale.temperature_c == good.temperature_c  # last-known, not fabricated
    assert stale.fetched_at == good.fetched_at


@respx.mock
async def test_no_cache_and_fetch_failure_raises() -> None:
    respx.get(WEATHER_API).mock(return_value=httpx.Response(503))
    with pytest.raises(ConditionsUnavailableError):
        await get_current_conditions(_SLUG)
