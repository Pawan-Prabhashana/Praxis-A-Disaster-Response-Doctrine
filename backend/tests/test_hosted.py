"""Running on Vercel with a hosted Postgres: settings, access and CDN caching."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.main import create_app

NEON = "postgresql://u:p%40ss@ep-x.aws.neon.tech/db?sslmode=require&channel_binding=require"


def test_provider_database_is_used_on_a_serverless_host(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://pooled/db")
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", NEON)
    settings = Settings(_env_file=None, serverless=True)
    assert settings.database_url == (
        "postgresql+asyncpg://u:p%40ss@ep-x.aws.neon.tech/db?ssl=require"
    )
    assert settings.sync_database_url == (
        "postgresql+psycopg://u:p%40ss@ep-x.aws.neon.tech/db?sslmode=require"
    )


def test_an_unrelated_database_url_is_ignored_elsewhere(monkeypatch):
    monkeypatch.delenv("PRAXIS_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://someone-elses/db")
    assert "someone-elses" not in Settings(_env_file=None).database_url


def test_our_own_variable_wins(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", NEON)
    monkeypatch.setenv("PRAXIS_DATABASE_URL", "postgresql+asyncpg://praxis:x@db:5432/praxis")
    assert Settings(_env_file=None, serverless=True).database_url == (
        "postgresql+asyncpg://praxis:x@db:5432/praxis"
    )


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PRAXIS_SERVERLESS", "true")
    monkeypatch.delenv("PRAXIS_EDIT_KEY", raising=False)
    get_settings.cache_clear()
    app = create_app()
    get_settings.cache_clear()
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize("headers", [{}, {"X-Praxis-Key": ""}, {"X-Praxis-Key": "guess"}])
async def test_a_public_server_without_a_key_is_read_only(client, headers):
    response = await client.post("/api/v1/scenarios/none/playbooks", json={}, headers=headers)
    assert response.status_code == 403


async def test_reference_data_is_cached_by_a_cdn_but_errors_are_not(client):
    good = await client.get("/api/v1/risk/replay?start=2025-11-25&end=2025-11-26")
    assert "max-age=86400" in good.headers["CDN-Cache-Control"]
    bad = await client.get("/api/v1/risk/replay?start=1900-01-01&end=1900-01-02")
    assert bad.status_code == 422
    assert "CDN-Cache-Control" not in bad.headers
