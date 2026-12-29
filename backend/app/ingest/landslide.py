"""Ingest national landslide susceptibility as a hazard layer.

An NBRO (National Building Research Organisation) zonation file is preferred if
an operator has obtained one and saved it as
``data/raw/nbro_landslide.{geojson,gpkg,zip}``. Otherwise NASA's global 1 km
susceptibility map (Stanley & Kirschbaum, 2017) is downloaded and its
moderate-to-very-high classes are vectorised.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import shapely
from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_engine, sync_session
from app.etl.geo import as_multipolygon, force_multipolygon_column, to_wgs84
from app.etl.http import CACHE_DIR
from app.etl.loading import replace_geo_by_source
from app.etl.provenance import upsert_data_source
from app.etl.rasters import PRONE_CLASS, prone_polygons

_log = get_logger("praxis.ingest.landslide")

_PROVIDED = ("nbro_landslide.geojson", "nbro_landslide.gpkg", "nbro_landslide.zip")
_LAYER = "landslide_susceptibility"


def _provided_file() -> Path | None:
    paths = (CACHE_DIR / name for name in _PROVIDED)
    return next((p for p in paths if p.exists() and p.stat().st_size > 0), None)


def _nasa_layer() -> gpd.GeoDataFrame:
    with sync_engine.connect() as conn:
        island = gpd.read_postgis(
            text("SELECT geom FROM admin_region WHERE level = 0"), conn
        ).geometry.union_all()
    area = as_multipolygon(shapely.union_all(prone_polygons()).intersection(island))
    return gpd.GeoDataFrame({"geometry": [area]}, geometry="geometry", crs="EPSG:4326")


def run_landslide() -> dict[str, object]:
    """(Re)load the susceptibility layer. Requires admin regions."""
    provided = _provided_file()
    if provided is not None:
        frame = force_multipolygon_column(to_wgs84(gpd.read_file(provided)))
        source = {
            "key": "nbro-landslide",
            "name": "NBRO landslide susceptibility zonation (provided file)",
            "url": "https://www.nbro.gov.lk/",
            "license": "NBRO, provided under request; verify terms",
            "notes": f"Loaded from operator-provided file {provided.name}.",
        }
        label = "zoned"
    else:
        frame = _nasa_layer()
        source = {
            "key": "nasa-landslide-susceptibility",
            "name": "NASA Global Landslide Susceptibility (Stanley & Kirschbaum, 2017)",
            "url": "https://gpm.nasa.gov/landslides/projects.html",
            "license": "NASA open data",
            "notes": f"Classes {PRONE_CLASS} (moderate) to 5 (very high). A 1 km global "
            "screening layer, not local zonation.",
        }
        label = "moderate or higher"

    with sync_session() as session:
        source_id = upsert_data_source(session, **source).id
        session.execute(text("DELETE FROM hazard_layer WHERE layer_type = :t"), {"t": _LAYER})
    frame = frame.assign(
        layer_type=_LAYER,
        name=source["name"],
        severity_label=label,
        description=source["notes"],
        is_synthetic=False,
        source_id=source_id,
    )
    rows = replace_geo_by_source(
        frame[["layer_type", "name", "severity_label", "description", "is_synthetic",
               "source_id", "geometry"]],
        table="hazard_layer",
        source_id=source_id,
    )  # fmt: skip
    _log.info("landslide.done", source=source["key"], rows=rows)
    return {"landslide_layers": rows, "landslide_source": source["key"]}
