"""Application configuration.

All runtime configuration is sourced from environment variables (or a local
``.env`` file) via ``pydantic-settings``. Sensible defaults are provided so the
API can boot for local development without any manual setup, while every value
remains overridable in staging/production.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

# Names that Neon's Vercel integration sets. The direct connection comes first.
_PROVIDER_URL_VARS = ("DATABASE_URL_UNPOOLED", "DATABASE_URL")


def _with_driver(url: str, driver: str) -> str:
    """Point a Postgres URL at one driver, translating the TLS option it expects.

    Hosted databases hand out libpq URLs (``postgresql://...?sslmode=require``);
    asyncpg calls that option ``ssl`` and rejects libpq-only ones.
    """
    parsed = make_url(url)
    query = dict(parsed.query)
    tls = query.pop("sslmode", None) or query.pop("ssl", None)
    if driver == "asyncpg":
        query.pop("channel_binding", None)
    if tls:
        query["ssl" if driver == "asyncpg" else "sslmode"] = tls
    return parsed.set(drivername=f"postgresql+{driver}", query=query).render_as_string(
        hide_password=False
    )


class Settings(BaseSettings):
    """Strongly-typed application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="PRAXIS_",
        extra="ignore",
    )

    # --- Identity -----------------------------------------------------------
    app_name: str = "Praxis"
    app_version: str = "1.0.0"
    environment: str = "development"
    # Set by the entrypoint on Vercel, where instances start and stop with traffic.
    serverless: bool = False

    # --- API surface --------------------------------------------------------
    api_v1_prefix: str = "/api/v1"

    # --- Database -----------------------------------------------------------
    # Async SQLAlchemy URL. Defaults target the local Docker Compose Postgres
    # (host port 5433 — see docker-compose.yml / .env.example).
    database_url: str = "postgresql+asyncpg://praxis:praxis@localhost:5433/praxis"

    # --- Access --------------------------------------------------------------
    # When set, saving, changing or deleting anything needs this value in the
    # X-Praxis-Key header. Reading, previewing and searching stay open.
    # A serverless deployment is always public, so without a key it is read-only.
    edit_key: str | None = None

    # --- LLM (optional brief narration) --------------------------------------
    # Off by default: every brief renders in full from the deterministic template.
    # "anthropic" speaks the Messages API; "openai" speaks the chat-completions API
    # that Ollama (free, local), Groq, Gemini and OpenRouter all accept.
    llm_enabled: bool = False
    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    llm_api_key: str | None = None
    llm_model: str = "claude-sonnet-5-6"
    llm_base_url: str = "https://api.anthropic.com"
    llm_api_version: str = "2023-06-01"
    llm_max_tokens: int = 2000
    llm_timeout_s: float = 60.0

    @property
    def llm_ready(self) -> bool:
        """Narration is on and usable. A local OpenAI-style server needs no key."""
        return self.llm_enabled and (bool(self.llm_api_key) or self.llm_provider == "openai")

    # --- CORS ---------------------------------------------------------------
    # Comma-separated list of allowed origins for the browser client.
    # `NoDecode` disables pydantic-settings' automatic JSON decoding so a plain
    # comma-separated env value (e.g. "http://a,http://b") is handled by the
    # validator below rather than being rejected as invalid JSON.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        """Accept a comma-separated string as well as a native list value."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="before")
    @classmethod
    def _use_provider_database(cls, values: dict) -> dict:
        """On a serverless host, accept the database variables its provider sets."""
        serverless = str(values.get("serverless", "")).lower() in {"1", "true", "yes", "on"}
        if serverless and "database_url" not in values:
            url = next((os.environ[n] for n in _PROVIDER_URL_VARS if os.environ.get(n)), None)
            if url:
                values["database_url"] = url
        return values

    @field_validator("database_url")
    @classmethod
    def _normalise_database_url(cls, value: str) -> str:
        return _with_driver(value, "asyncpg")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def sync_database_url(self) -> str:
        """Synchronous SQLAlchemy URL derived from the async one.

        The API uses the async engine (asyncpg); the ETL layer uses a separate
        SYNC engine (psycopg) because GeoPandas ``to_postgis`` and bulk inserts
        are simplest against a blocking connection. Both point at the same DB.
        """
        return _with_driver(self.database_url, "psycopg")


@lru_cache
def get_settings() -> Settings:
    """Return a cached ``Settings`` instance (one per process)."""
    return Settings()
