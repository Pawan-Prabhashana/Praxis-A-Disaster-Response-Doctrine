# Praxis API image, with a second target that carries the geospatial tools.
#   runtime  the API (default): no GDAL, runs as a non-root user
#   loader   the data CLI, used by `just prod-data-load` and `just prod-demo-seed`

FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first, so code changes reuse this layer.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

COPY README.md alembic.ini ./
COPY app ./app
COPY migrations ./migrations
COPY docker ./docker
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


FROM builder AS loader-builder
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra etl


FROM python:3.12-slim AS base
# LightGBM links against OpenMP, which the slim image leaves out.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system praxis \
    && useradd --system --gid praxis --home /app praxis
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1


FROM base AS loader
# rasterio and pyogrio wheels bundle GDAL but still need the system's libexpat.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=loader-builder --chown=praxis:praxis /app /app
RUN mkdir -p /app/data/raw && chown -R praxis:praxis /app/data
USER praxis
ENTRYPOINT ["python", "-m", "app.cli"]


FROM base AS runtime
COPY --from=builder --chown=praxis:praxis /app /app
USER praxis
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=3).status==200 else 1)"
ENTRYPOINT ["bash", "/app/docker/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
