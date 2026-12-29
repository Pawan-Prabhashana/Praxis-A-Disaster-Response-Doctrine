"""National per-district daily precipitation from ERA5-Land (Open-Meteo archive).

ERA5-Land is ~0.1° (~9 km), so each district is represented by the AREA-WEIGHTED
mean of several grid points inside it — sampled on a ~0.1° lattice clipped to the
district polygon (evenly spaced interior points → arithmetic mean ≈ area mean).

Network politeness (Open-Meteo free, non-commercial tier — limits as published
at open-meteo.com/en/terms and the API docs, 2026-11):
  * ~10,000 API calls/day, 5,000/hour, 600/minute.
  * A historical-archive request returns a point's FULL date range in ONE call,
    so the whole national history costs ~1 call per grid point (~150 total) —
    far under the daily cap.
We still make the loader fully resumable (each point's response cached to disk;
cached points are skipped) and quota-aware (a configurable daily-call cap; on
reaching it we stop cleanly, keep progress, and print an ETA to resume).

Raw daily facts only — no antecedent/rolling features (leak-safe for Phase 12).
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

from app.core.logging import get_logger
from app.etl.http import CACHE_DIR, fetch_json

_log = get_logger("praxis.ingest.national_weather")

ARCHIVE_API = "https://archive-api.open-meteo.com/v1/archive"
WEATHER_MODEL = "ERA5-Land"
SOURCE_KEY = "openmeteo-era5land-national"
_ERA5LAND_DEG = 0.1  # grid spacing for interior sampling (≈ ERA5-Land resolution)
_RECORD_START = date(1974, 1, 1)  # DesInventar record start
# Published free-tier daily call budget; leave headroom. Override via env.
_DEFAULT_DAILY_CAP = 9000
_CACHE_SUBDIR = "era5land"


def daily_cap() -> int:
    """Per-run call cap (``PRAXIS_OPENMETEO_DAILY_CAP``, default 9000)."""
    raw = os.environ.get("PRAXIS_OPENMETEO_DAILY_CAP", "")
    try:
        return max(1, int(raw)) if raw else _DEFAULT_DAILY_CAP
    except ValueError:
        return _DEFAULT_DAILY_CAP


def sample_grid_points(polygon, spacing_deg: float = _ERA5LAND_DEG) -> list[tuple[float, float]]:
    """Evenly-spaced interior (lon, lat) points on a lattice clipped to ``polygon``.

    Falls back to the polygon's representative point when the district is smaller
    than the lattice spacing (so every district yields at least one point).
    """
    from shapely.geometry import Point

    minx, miny, maxx, maxy = polygon.bounds
    pts: list[tuple[float, float]] = []
    # Offset the lattice by half a cell so points sit at cell centres.
    y = miny + spacing_deg / 2
    while y <= maxy:
        x = minx + spacing_deg / 2
        while x <= maxx:
            if polygon.contains(Point(x, y)):
                pts.append((round(x, 4), round(y, 4)))
            x += spacing_deg
        y += spacing_deg
    if not pts:
        rp = polygon.representative_point()
        pts.append((round(rp.x, 4), round(rp.y, 4)))
    return pts


def parse_archive_precip(payload: dict) -> dict[date, float | None]:
    """Parse an Open-Meteo archive payload → {date: precipitation_mm}."""
    daily = payload.get("daily") or {}
    times = daily.get("time") or []
    precip = daily.get("precipitation_sum") or []
    out: dict[date, float | None] = {}
    for i, t in enumerate(times):
        v = precip[i] if i < len(precip) else None
        out[date.fromisoformat(t)] = float(v) if isinstance(v, int | float) else None
    return out


def district_daily_mean(
    per_point: list[dict[date, float | None]],
) -> dict[date, tuple[float | None, int]]:
    """Area-weighted (arithmetic over evenly-spaced points) daily mean.

    Returns ``{date: (mean_mm_or_None, n_points_with_data)}``. A day is None only
    when no point had a value; otherwise the mean is over the points that did.
    """
    acc: dict[date, list[float]] = defaultdict(list)
    for series in per_point:
        for d, v in series.items():
            if v is not None:
                acc[d].append(v)
    return {d: (sum(vs) / len(vs) if vs else None, len(vs)) for d, vs in acc.items()}


def _point_cache_path(pcode: str, lon: float, lat: float) -> Path:
    return CACHE_DIR / _CACHE_SUBDIR / f"{pcode}_{lat:.4f}_{lon:.4f}.json"


def _fetch_point(lon: float, lat: float, start: date, end: date) -> dict:
    return fetch_json(
        ARCHIVE_API,
        params={
            "latitude": lat,
            "longitude": lon,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "daily": "precipitation_sum",
            "models": "era5_land",
            "timezone": "UTC",
        },
        timeout=120.0,
    )


def _cached_or_fetch(
    pcode: str, lon: float, lat: float, start: date, end: date, *, calls_left: int, force: bool
) -> tuple[dict | None, bool]:
    """Return (payload, fetched?) — reading the per-point cache first. Returns
    (None, False) when a fetch is needed but the call budget is exhausted."""
    path = _point_cache_path(pcode, lon, lat)
    if path.exists() and path.stat().st_size > 0 and not force:
        return json.loads(path.read_text()), False
    if calls_left <= 0:
        return None, False
    payload = _fetch_point(lon, lat, start, end)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))
    return payload, True


def run_national_weather(*, force: bool = False, end: date | None = None) -> dict[str, object]:
    """Load area-weighted daily precipitation per district. Resumable + quota-aware.

    Requires admin level 2 loaded (district polygons). Each run fetches as many
    uncached grid points as the call budget allows, stores progress, and reports
    whether the build is complete or should be resumed.
    """
    import geopandas as gpd
    from sqlalchemy import text

    from app.db.sync_session import sync_engine, sync_session
    from app.etl.hdx import get_dataset
    from app.etl.http import download_file
    from app.etl.provenance import upsert_data_source

    end = end or datetime.now(UTC).date()
    cap = daily_cap()

    ab = get_dataset("cod-ab-lka")
    res = ab.find(name_contains="admin_boundaries", fmt="SHP")
    zp = download_file(res.url, "lka_admin_boundaries.shp.zip", force=False)
    adm2 = gpd.read_file(f"/vsizip/{zp}/lka_admin2.shp")[["adm2_pcode", "geometry"]].to_crs(4326)

    with sync_session() as session:
        probe = session.execute(text("SELECT 1 FROM admin_region WHERE level = 2 LIMIT 1")).first()
        if probe is None:
            from app.ingest.scenario import ScenarioNotReadyError

            raise ScenarioNotReadyError("Admin regions not loaded; run `ingest admin` first.")
        source_id = upsert_data_source(
            session,
            key=SOURCE_KEY,
            name="ERA5-Land daily precipitation (via Open-Meteo historical archive)",
            url="https://open-meteo.com/en/docs/historical-weather-api",
            license="Open-Meteo CC BY 4.0; ERA5-Land / Copernicus C3S",
            notes=(
                "Area-weighted district daily precipitation; multi-point ERA5-Land "
                f"(~0.1°) sampling from {_RECORD_START}. Raw daily facts only."
            ),
        ).id

    calls_left = cap
    fetched = districts_done = rows_written = 0
    pending_points = 0

    upsert = text(
        """
        INSERT INTO district_daily_weather
            (district_pcode, obs_date, precipitation_mm, grid_points, weather_model,
             source_id, created_at, updated_at)
        VALUES (:pcode, :obs_date, :precip, :grid_points, :model, :sid, now(), now())
        ON CONFLICT (district_pcode, obs_date) DO UPDATE SET
            precipitation_mm = EXCLUDED.precipitation_mm,
            grid_points = EXCLUDED.grid_points,
            weather_model = EXCLUDED.weather_model,
            source_id = EXCLUDED.source_id,
            updated_at = now()
        """
    )

    for _, drow in adm2.iterrows():
        pcode = drow["adm2_pcode"]
        points = sample_grid_points(drow.geometry)
        per_point: list[dict[date, float | None]] = []
        complete = True
        for lon, lat in points:
            payload, did_fetch = _cached_or_fetch(
                pcode, lon, lat, _RECORD_START, end, calls_left=calls_left, force=force
            )
            if did_fetch:
                fetched += 1
                calls_left -= 1
            if payload is None:  # budget exhausted → district incomplete this run
                complete = False
                pending_points += 1
                continue
            per_point.append(parse_archive_precip(payload))
        if not complete or not per_point:
            continue
        daily = district_daily_mean(per_point)
        batch = [
            {
                "pcode": pcode,
                "obs_date": d,
                "precip": mean,
                "grid_points": n,
                "model": WEATHER_MODEL,
                "sid": source_id,
            }
            for d, (mean, n) in sorted(daily.items())
        ]
        with sync_engine.begin() as conn:
            for i in range(0, len(batch), 5000):
                conn.execute(upsert, batch[i : i + 5000])
        rows_written += len(batch)
        districts_done += 1
        _log.info("national_weather.district", pcode=pcode, days=len(batch), points=len(points))

    done = pending_points == 0
    result: dict[str, object] = {
        "districts_completed": districts_done,
        "rows_written": rows_written,
        "points_fetched": fetched,
        "complete": done,
    }
    if not done:
        result["status"] = "RESUME_NEEDED"
        result["pending_points"] = pending_points
        result["eta_runs"] = -(-pending_points // cap)  # ceil
        _log.warning(
            "national_weather.resume_needed",
            pending_points=pending_points,
            cap=cap,
            eta_runs=result["eta_runs"],
        )
    return result
