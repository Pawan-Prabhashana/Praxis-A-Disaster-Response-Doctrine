"""Ingest landslide susceptibility as a REAL hazard layer.

Two real sources, in preference order — no synthetic fabrication:

  1. NBRO (National Building Research Organisation) zonation, the authoritative
     higher-resolution product, if an operator drops a file at
     ``data/raw/nbro_landslide.{geojson,gpkg,zip}``; OR
  2. the NASA Global Landslide Susceptibility map (Stanley & Kirschbaum, ~1 km,
     open) dropped at ``data/manual/nasa_landslide_susceptibility_lka.tif`` — the
     high/very-high classes are vectorised, clipped to Sri Lanka, and loaded as a
     real susceptibility layer (with a resolution caveat).

If neither is available the loader FAILS LOUDLY (it previously emitted a flagged
synthetic placeholder; that is removed). ``seed`` treats this like the flood-extent
drop-in: it records a PENDING status and keeps going, never fabricating.

Landslide susceptibility is a DISPLAY layer only — it is not a scoring input, so
switching the synthetic placeholder for the real map changes no score.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_engine, sync_session
from app.etl.geo import as_multipolygon, force_multipolygon_column, to_wgs84
from app.etl.http import CACHE_DIR
from app.etl.loading import replace_geo_by_source
from app.etl.provenance import upsert_data_source
from app.ingest.scenario import require_scenario
from app.ingest.static_features import _SUSC_HIGH_THRESHOLD, SUSCEPTIBILITY_FILE

_log = get_logger("praxis.ingest.landslide")

_PROVIDED_CANDIDATES = ("nbro_landslide.geojson", "nbro_landslide.gpkg", "nbro_landslide.zip")
_SUSC_KEYS = ("synthetic-landslide", "nbro-landslide", "nasa-landslide-susceptibility")

_HAZARD_COLS = [
    "scenario_id", "layer_type", "name", "severity_class", "severity_label",
    "description", "is_synthetic", "source_id", "geometry",
]  # fmt: skip


class LandslideSusceptibilityUnavailableError(RuntimeError):
    """Raised when neither an NBRO drop nor the NASA susceptibility raster exists."""


def _provided_file() -> Path | None:
    for name in _PROVIDED_CANDIDATES:
        path = CACHE_DIR / name
        if path.exists() and path.stat().st_size > 0:
            return path
    return None


def _load_real(path: Path) -> dict[str, int]:
    gdf = force_multipolygon_column(to_wgs84(gpd.read_file(path)))
    with sync_session() as session:
        require_scenario(session)
        source_id = upsert_data_source(
            session,
            key="nbro-landslide",
            name="NBRO landslide susceptibility zonation (provided file)",
            url="https://www.nbro.gov.lk/",
            license="NBRO — provided under request; verify terms",
            notes=f"Loaded from operator-provided file {path.name}.",
            is_synthetic=False,
        ).id
    gdf = gdf.assign(
        scenario_id=None,
        layer_type="landslide_susceptibility",
        name="NBRO landslide susceptibility",
        severity_class=None,
        severity_label=None,
        description="Landslide susceptibility zonation from a provided NBRO file (real).",
        is_synthetic=False,
        source_id=source_id,
    )
    rows = replace_geo_by_source(gdf[_HAZARD_COLS], table="hazard_layer", source_id=source_id)
    return {"landslide_layers_nbro": rows}


def _load_nasa() -> dict[str, int]:
    """Vectorise the NASA susceptibility high/very-high classes as a real layer."""
    import rasterio
    from rasterio.features import shapes
    from rasterio.mask import mask as rio_mask
    from rasterio.warp import transform_geom
    from shapely.geometry import shape
    from shapely.ops import unary_union

    # Country boundary (COD-AB adm0) to clip ocean / neighbouring pixels.
    from app.etl.hdx import get_dataset
    from app.etl.http import download_file

    zp = download_file(
        get_dataset("cod-ab-lka").find(name_contains="admin_boundaries", fmt="SHP").url,
        "lka_admin_boundaries.shp.zip",
        force=False,
    )
    country = gpd.read_file(f"/vsizip/{zp}/lka_admin0.shp").to_crs(4326).geometry.union_all()

    with rasterio.open(SUSCEPTIBILITY_FILE) as src:
        geom = country.__geo_interface__
        if src.crs and src.crs.to_epsg() != 4326:
            geom = transform_geom("EPSG:4326", src.crs, geom)
        arr, transform = rio_mask(src, [geom], crop=True, filled=True)
        band = arr[0]
        high = band >= _SUSC_HIGH_THRESHOLD
        if src.nodata is not None:
            high &= band != src.nodata
        polys = [
            shape(geo)
            for geo, val in shapes(high.astype("uint8"), mask=high, transform=transform)
            if val == 1
        ]
    if not polys:
        raise RuntimeError("NASA susceptibility raster produced no high-class polygons.")
    dissolved = unary_union(polys)
    if src.crs and src.crs.to_epsg() not in (4326, None):
        dissolved = (
            gpd.GeoSeries([dissolved], crs=src.crs).to_crs(4326).iloc[0]  # type: ignore[arg-type]
        )
    dissolved = dissolved.intersection(country)
    multi = as_multipolygon(dissolved)

    with sync_session() as session:
        require_scenario(session)
        source_id = upsert_data_source(
            session,
            key="nasa-landslide-susceptibility",
            name="NASA Global Landslide Susceptibility (Stanley & Kirschbaum)",
            url="https://gpm.nasa.gov/landslides/projects.html",
            license="NASA — open; global ~1 km susceptibility model",
            notes=(
                "REAL global landslide-susceptibility model, high/very-high classes "
                "(≥ threshold) vectorised and clipped to Sri Lanka. Coarse (~1 km) "
                "relative to NBRO — a national screening layer, not local zonation."
            ),
            is_synthetic=False,
        ).id

    gdf = gpd.GeoDataFrame(
        {
            "scenario_id": [None],
            "layer_type": ["landslide_susceptibility"],
            "name": ["NASA landslide susceptibility (high/very-high, ~1 km)"],
            "severity_class": [int(_SUSC_HIGH_THRESHOLD)],
            "severity_label": ["high"],
            "description": [
                "NASA global landslide susceptibility, high/very-high classes "
                "(real; ~1 km screening resolution — NBRO preferred where available)."
            ],
            "is_synthetic": [False],
            "source_id": [source_id],
            "geometry": [multi],
        },
        geometry="geometry",
        crs="EPSG:4326",
    )
    gdf = gdf[gdf.geometry.notna()]
    rows = replace_geo_by_source(gdf, table="hazard_layer", source_id=source_id)
    return {"landslide_layers_nasa": rows}


def run_landslide() -> dict[str, int]:
    """Load real NBRO zonation if provided, else the real NASA susceptibility map.

    Fails loudly when neither source is available — no synthetic fallback.
    """
    with sync_engine.begin() as conn:
        conn.execute(
            text(
                """
                DELETE FROM hazard_layer
                WHERE layer_type = 'landslide_susceptibility'
                  AND source_id IN (SELECT id FROM data_source WHERE key = ANY(:keys))
                """
            ),
            {"keys": list(_SUSC_KEYS)},
        )
    provided = _provided_file()
    if provided is not None:
        _log.info("landslide.using_nbro", file=provided.name)
        return _load_real(provided)
    if SUSCEPTIBILITY_FILE.exists():
        _log.info("landslide.using_nasa")
        return _load_nasa()
    raise LandslideSusceptibilityUnavailableError(
        "No landslide susceptibility source available. Drop an NBRO file at "
        f"{CACHE_DIR}/nbro_landslide.(geojson|gpkg|zip), or the NASA susceptibility "
        f"GeoTIFF at {SUSCEPTIBILITY_FILE} (see docs/DATASET.md). Never fabricated."
    )
