"""Current-conditions endpoint integration tests (live PostGIS; Open-Meteo mocked).

Open-Meteo is stubbed with respx so no live network call is made. Asserts the
endpoint resolves a real scenario, returns the honesty-labelled live payload, and
404s an unknown slug.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.session import engine
from app.db.sync_session import sync_engine
from app.etl.openmeteo import FLOOD_API, WEATHER_API
from app.main import app
from app.services.conditions import live

pytestmark = pytest.mark.integration

_FORECAST = {
    "current": {
        "time": "2026-09-20T10:00",
        "temperature_2m": 29.1,
        "precipitation": 0.8,
        "wind_speed_10m": 3.4,
    },
    "daily": {"time": ["2026-09-20", "2026-09-21"], "precipitation_sum": [4.0, 15.0]},
}
_FLOOD = {"daily": {"time": ["2026-09-20", "2026-09-21"], "river_discharge": [160.0, 220.0]}}


@pytest.fixture(scope="module")
def postgis() -> Iterator[None]:
    try:
        with sync_engine.connect() as conn:
            if not conn.execute(text("SELECT PostGIS_Version()")).scalar():
                pytest.fail("PostGIS_Version() returned empty")
    except Exception as exc:
        pytest.fail(f"PostGIS not reachable. Run `just db-up && just migrate`. ({exc})")
    yield


@pytest_asyncio.fixture
async def client(postgis: None) -> AsyncGenerator[AsyncClient, None]:
    live._reset_cache()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    live._reset_cache()
    await engine.dispose()


async def _slug(client: AsyncClient) -> str:
    scenarios = (await client.get("/api/v1/scenarios")).json()
    assert scenarios, "Seed scenario missing; run `just data-load`."
    return scenarios[0]["slug"]


@respx.mock
async def test_current_conditions_are_live_and_labelled(client: AsyncClient) -> None:
    respx.get(WEATHER_API).mock(return_value=httpx.Response(200, json=_FORECAST))
    respx.get(FLOOD_API).mock(return_value=httpx.Response(200, json=_FLOOD))

    slug = await _slug(client)
    resp = await client.get(f"/api/v1/scenarios/{slug}/current-conditions")
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_live"] is True
    assert body["stale"] is False
    assert body["temperature_c"] == 29.1
    assert "not the historical event" in body["disclaimer"]
    assert body["location"]["name"]


async def test_current_conditions_unknown_scenario_404(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/scenarios/no-such-scenario/current-conditions")
    assert resp.status_code == 404
