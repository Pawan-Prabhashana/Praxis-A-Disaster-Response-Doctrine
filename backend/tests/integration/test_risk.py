"""Optimiser and outcome endpoints against the loaded scenarios."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db.session import engine
from app.main import app

pytestmark = pytest.mark.integration

_DITWAH = "/api/v1/scenarios/2025-nov-cyclone-ditwah"


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        if (await c.get(_DITWAH)).status_code == 404:
            pytest.skip("Ditwah scenario not loaded; run `just data-load-all`.")
        yield c
    await engine.dispose()


async def test_ditwah_outcomes_match_the_official_totals(client: AsyncClient) -> None:
    body = (await client.get(f"{_DITWAH}/recorded-outcomes")).json()
    assert "DMC situation report" in body["source"]
    assert body["totals"]["deaths"] == 639
    assert body["totals"]["missing"] == 203
    assert body["totals"]["affected"] == 1_824_771


async def test_context_explains_why_a_district_is_at_risk(client: AsyncClient) -> None:
    regions = (await client.get(f"{_DITWAH}/playbook-context")).json()
    assert len(regions) == 25
    kandy = next(r for r in regions if r["name"] == "Kandy")
    assert kandy["landslide_exposed"] > 10 * kandy["flood_exposed"]
    assert regions[0]["name"] == "Kandy"


async def test_optimised_plan_can_be_saved_and_scores_the_same(client: AsyncClient) -> None:
    found = await client.post(f"{_DITWAH}/playbooks/optimize", json={})
    assert found.status_code == 200
    best = next(o for o in found.json()["options"] if o["role"] == "most_robust")
    created = await client.post(
        f"{_DITWAH}/playbooks", json={"name": "Optimised (test)", "levers": best["levers"]}
    )
    try:
        assert created.status_code == 201
        assert created.json()["score_result"]["overall"] == best["point_score"]
    finally:
        await client.delete(f"{_DITWAH}/playbooks/{created.json()['id']}")


async def test_district_boundaries(client: AsyncClient) -> None:
    collection = (await client.get("/api/v1/risk/districts")).json()
    assert len(collection["features"]) == 25
