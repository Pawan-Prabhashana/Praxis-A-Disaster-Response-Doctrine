"""The optional edit key: reading stays open, changing stored data does not."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import create_app

PLAYBOOKS = "/api/v1/scenarios/none/playbooks"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PRAXIS_EDIT_KEY", "open-sesame")
    get_settings.cache_clear()
    app = create_app()
    get_settings.cache_clear()

    @app.api_route(PLAYBOOKS, methods=["GET", "POST"])
    async def _stub() -> dict[str, bool]:
        return {"reached": True}

    # Put the stub ahead of the real, database-backed route.
    app.router.routes.insert(0, app.router.routes.pop())
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_reading_needs_no_key(client):
    assert (await client.get(PLAYBOOKS)).status_code == 200


@pytest.mark.parametrize("headers", [{}, {"X-Praxis-Key": "wrong"}])
async def test_saving_without_the_key_is_refused(client, headers):
    response = await client.post(PLAYBOOKS, json={}, headers=headers)
    assert response.status_code == 401
    assert "edit key" in response.json()["detail"]


async def test_saving_with_the_key_works(client):
    response = await client.post(PLAYBOOKS, json={}, headers={"X-Praxis-Key": "open-sesame"})
    assert response.status_code == 200


async def test_stateless_posts_stay_open(client):
    # Reaches validation (422), so the key did not stop it.
    response = await client.post("/api/v1/scenarios/none/playbooks/optimize", content=b"{")
    assert response.status_code == 422


async def test_a_malformed_request_id_is_replaced(client):
    response = await client.get(PLAYBOOKS, headers={"X-Request-ID": "x" * 500})
    assert len(response.headers["X-Request-ID"]) == 32
