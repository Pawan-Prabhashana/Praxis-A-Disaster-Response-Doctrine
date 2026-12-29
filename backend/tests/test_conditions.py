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

    live._CACHE[_SLUG] = (float("-inf"), good)  # expired, so the refetch path runs
    weather.mock(return_value=httpx.Response(500))
    respx.get(live.MET_NORWAY_API).mock(return_value=httpx.Response(500))

    stale = await get_current_conditions(_SLUG)
    assert stale.stale is True
    assert stale.stale_reason is not None
    assert stale.temperature_c == good.temperature_c  # last-known, not fabricated
    assert stale.fetched_at == good.fetched_at


@respx.mock
async def test_no_cache_and_fetch_failure_raises() -> None:
    respx.get(WEATHER_API).mock(return_value=httpx.Response(503))
    respx.get(live.MET_NORWAY_API).mock(return_value=httpx.Response(503))
    with pytest.raises(ConditionsUnavailableError):
        await get_current_conditions(_SLUG)


def _step(time: str, **blocks: float) -> dict:
    data = {"instant": {"details": {"air_temperature": 24.0, "wind_speed": 3.0}}}
    for name, amount in blocks.items():
        data[name] = {"details": {"precipitation_amount": amount}}
    return {"time": time, "data": data}


@respx.mock
async def test_rate_limit_falls_back_to_met_norway() -> None:
    respx.get(WEATHER_API).mock(return_value=httpx.Response(429))
    respx.get(FLOOD_API).mock(return_value=httpx.Response(200, json=_FLOOD))
    series = [
        # 17:00 UTC is 22:30 in Sri Lanka; 19:00 UTC is already tomorrow there.
        _step("2026-09-20T17:00:00Z", next_1_hours=1.0, next_6_hours=99.0),
        _step("2026-09-20T18:00:00Z", next_1_hours=2.0),
        _step("2026-09-20T19:00:00Z", next_6_hours=6.0),
        _step("2026-09-20T20:00:00Z", next_6_hours=50.0),  # inside the block above
        _step("2026-09-21T01:00:00Z", next_6_hours=4.0),
    ]
    payload = {"properties": {"timeseries": series}}
    respx.get(live.MET_NORWAY_API).mock(return_value=httpx.Response(200, json=payload))

    cond = await get_current_conditions(_SLUG)

    assert cond.stale is False
    assert cond.source.startswith("MET Norway")
    assert cond.temperature_c == 24.0
    assert [d.precipitation_mm for d in cond.rain_forecast] == [3.0, 10.0]
