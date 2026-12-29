"""Ingest a scenario's real satellite flood extent as its hazard layer.

The extent comes from either an HDX dataset (fetched, e.g. the 2017 Netherlands
Red Cross mask) or an operator-provided drop-in file under ``backend/data/manual/``
(for events without a programmatically fetchable polygon, e.g. the 2016 UNOSAT
Kelani extent — see docs/SCENARIOS.md). If neither is available the loader FAILS
LOUDLY — a flood extent is never fabricated. The raw polygons are clipped to the
scenario bbox, dissolved, morphologically closed, and simplified for display,
identically regardless of source.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
from shapely import make_valid
from shapely.geometry import MultiPolygon

from app.core.logging import get_logger
from app.db.sync_session import sync_session
from app.etl import seed_manifest as m
from app.etl.geo import as_multipolygon, to_wgs84
from app.etl.hdx import get_dataset
from app.etl.http import download_file
from app.etl.loading import replace_geo_by_source
from app.etl.provenance import upsert_data_source
from app.ingest.scenario import require_scenario

_log = get_logger("praxis.ingest.hazard_flood")

# Operator drop-in directory for extents that cannot be fetched programmatically.
MANUAL_DIR = Path(__file__).resolve().parents[2] / "data" / "manual"

_SIMPLIFY_TOLERANCE_DEG = 0.0005  # ~50 m
_CLOSE_BUFFER_DEG = 0.0018  # ~200 m morphological close to merge raster cells
_MIN_PART_AREA_DEG2 = 2e-6  # drop isolated slivers below ~2.5 ha

Bbox = tuple[float, float, float, float]


class FloodExtentUnavailableError(RuntimeError):
    """Raised when a scenario's flood extent can be neither fetched nor found."""


def _read_hdx_extent(
    fe: m.FloodExtentSource, bbox: Bbox, *, force: bool
) -> tuple[gpd.GeoDataFrame, str | None]:
    ds = get_dataset(fe.hdx_dataset)  # type: ignore[arg-type]
    res = ds.find(name_contains=fe.hdx_name_contains, fmt="SHP")
    zip_path = download_file(res.url, f"{fe.source_key}.zip", force=force)
    member = fe.hdx_shp_member or ""
    gdf = gpd.read_file(f"/vsizip/{zip_path}/{member}", bbox=bbox)
    return gdf, ds.license


def _read_drop_extent(
    fe: m.FloodExtentSource, bbox: Bbox
) -> tuple[gpd.GeoDataFrame, str | None]:
    path = MANUAL_DIR / (fe.drop_filename or "")
    if not path.exists():
        raise FloodExtentUnavailableError(
            f"Flood extent for '{fe.source_key}' is not available. No HDX dataset is "
            f"configured and the drop-in file is missing.\n"
            f"  Obtain the real extent from: {fe.source_url}\n"
            f"  Save the flood polygon as: {path}\n"
            f"  (a .geojson polygon, or a zipped shapefile — set drop_shp_member).\n"
            f"See docs/SCENARIOS.md. The extent is never fabricated."
        )
    if path.suffix.lower() in {".geojson", ".json"}:
        gdf = gpd.read_file(path, bbox=bbox)
    else:  # zipped shapefile
        member = fe.drop_shp_member or ""
        gdf = gpd.read_file(f"/vsizip/{path}/{member}", bbox=bbox)
    return gdf, fe.license


def run_hazard_flood(slug: str | None = None, *, force: bool = False) -> dict[str, int]:
    """Load the dissolved flood extent for a scenario. Idempotent."""
    man = m.get_manifest(slug)
    fe = man.flood_extent
    with sync_session() as session:
        scenario = require_scenario(session, man.slug)
        scenario_id = scenario.id
        bbox = (
            scenario.bbox_min_lon,
            scenario.bbox_min_lat,
            scenario.bbox_max_lon,
            scenario.bbox_max_lat,
        )

    if fe.hdx_dataset:
        gdf, license_ = _read_hdx_extent(fe, bbox, force=force)
    else:
        gdf, license_ = _read_drop_extent(fe, bbox)

    if gdf.empty:
        raise RuntimeError(f"Flood extent clip returned no polygons for {man.slug} bbox {bbox}")
    gdf = to_wgs84(gdf)

    _log.info("hazard_flood.dissolving", slug=man.slug, polygons=len(gdf))
    dissolved = gdf.geometry.union_all()
    # Morphologically close the raster-derived mask so adjacent flooded cells
    # merge into contiguous inundation areas, then simplify for display.
    closed = dissolved.buffer(_CLOSE_BUFFER_DEG).buffer(-_CLOSE_BUFFER_DEG * 0.85)
    closed = make_valid(closed).simplify(_SIMPLIFY_TOLERANCE_DEG, preserve_topology=True)
    multi = as_multipolygon(closed)
    if multi is None:
        raise RuntimeError("Dissolved flood extent is not polygonal")
    parts = [g for g in multi.geoms if g.area >= _MIN_PART_AREA_DEG2]
    if parts:
        multi = MultiPolygon(parts)
    _log.info("hazard_flood.dissolved", slug=man.slug, parts=len(multi.geoms))

    with sync_session() as session:
        source = upsert_data_source(
            session,
            key=fe.source_key,
            name=fe.source_name,
            url=fe.source_url,
            license=license_,
            notes="Satellite-derived flood extent; clipped to scenario bbox and dissolved.",
        )
        source_id = source.id

    layer = gpd.GeoDataFrame(
        {
            "scenario_id": [scenario_id],
            "layer_type": ["flood_extent"],
            "name": [fe.layer_name],
            "severity_class": [None],
            "severity_label": ["inundated"],
            "description": [fe.layer_description],
            "is_synthetic": [False],
            "source_id": [source_id],
            "geometry": [multi],
        },
        geometry="geometry",
        crs="EPSG:4326",
    )
    rows = replace_geo_by_source(layer, table="hazard_layer", source_id=source_id)
    return {"flood_extent_layers": rows, "source_polygons_clipped": len(gdf)}
