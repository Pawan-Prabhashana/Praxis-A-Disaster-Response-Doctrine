"""Ingest a scenario's satellite flood extent and who was in harm's way.

The extent comes from an HDX dataset or from an operator drop-in file under
``backend/data/manual/`` (see docs/SCENARIOS.md). If neither is available the
loader fails loudly: a flood extent is never fabricated.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from shapely.geometry import MultiPolygon
from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_engine, sync_session
from app.etl import seed_manifest as m
from app.etl.flood_mask import clean_parts, display_extent, district_exposure
from app.etl.geo import to_wgs84
from app.etl.hdx import get_dataset
from app.etl.http import CACHE_DIR, download_file
from app.etl.loading import replace_geo_by_source
from app.etl.provenance import upsert_data_source
from app.etl.rasters import prone_polygons
from app.ingest.scenario import require_scenario
from app.ml.replay import event_risk

_log = get_logger("praxis.ingest.hazard_flood")

MANUAL_DIR = Path(__file__).resolve().parents[2] / "data" / "manual"

WORLDPOP_URL = (
    "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/LKA/"
    "lka_ppp_2020_UNadj_constrained.tif"
)


class FloodExtentUnavailableError(RuntimeError):
    """Raised when a scenario's flood extent can be neither fetched nor found."""


def _read_hdx(fe: m.FloodExtentSource, *, force: bool) -> tuple[gpd.GeoDataFrame, str | None]:
    dataset = get_dataset(fe.hdx_dataset or "")
    resource = dataset.find(name_contains=fe.hdx_name_contains, fmt="SHP")
    zip_path = download_file(resource.url, f"{fe.source_key}.zip", force=force, timeout=900.0)
    return gpd.read_file(f"/vsizip/{zip_path}/{fe.hdx_shp_member or ''}"), dataset.license


def _read_drop_in(fe: m.FloodExtentSource) -> tuple[gpd.GeoDataFrame, str | None]:
    path = MANUAL_DIR / (fe.drop_filename or "")
    if not path.exists():
        raise FloodExtentUnavailableError(
            f"Flood extent for '{fe.source_key}' is not available: no HDX dataset is "
            f"configured and the drop-in file is missing.\n"
            f"  Obtain the real extent from: {fe.source_url}\n"
            f"  Save the flood polygon as: {path}\n"
            f"See docs/SCENARIOS.md. The extent is never fabricated."
        )
    if path.suffix.lower() in {".geojson", ".json"}:
        return gpd.read_file(path), fe.license
    return gpd.read_file(f"/vsizip/{path}/{fe.drop_shp_member or ''}"), fe.license


@lru_cache(maxsize=1)
def flood_parts(slug: str, *, force: bool = False) -> tuple[np.ndarray, str | None]:
    """The scenario's raw flood mask as single WGS84 polygons, plus its licence.

    Cached because the extent, the exposure and the closures all read it.
    """
    fe = m.get_manifest(slug).flood_extent
    gdf, license_ = _read_hdx(fe, force=force) if fe.hdx_dataset else _read_drop_in(fe)
    parts = clean_parts(to_wgs84(gdf))
    if len(parts) == 0:
        raise RuntimeError(f"Flood extent for {slug} contains no polygons")
    return parts, license_


def scenario_districts(slug: str) -> list[tuple[str, object, int | None]]:
    """``(pcode, geometry, population)`` for the scenario's districts."""
    gdf = gpd.read_postgis(
        text(
            "SELECT pcode, population, geom FROM admin_region "
            "WHERE level = 2 AND pcode = ANY(:pcodes) ORDER BY pcode"
        ),
        sync_engine,
        params={"pcodes": list(m.get_manifest(slug).district_pcodes)},
    )
    return [
        (r.pcode, r.geom, int(r.population) if r.population == r.population else None)
        for r in gdf.itertuples()
    ]


def _store_exposure(slug: str, scenario_id: int, parts: np.ndarray) -> dict[str, float]:
    path = download_file(WORLDPOP_URL, "lka_ppp_2020_UNadj_constrained.tif")
    with rasterio.open(path) as src:
        grid = src.read(1)
        grid = np.where((grid == src.nodata) | (grid < 0), 0, grid).astype("float32")
        transform = src.transform
    districts = scenario_districts(slug)
    rows = district_exposure(parts, districts, grid, transform)
    prone = {
        r.pcode: r.exposed_population
        for r in district_exposure(prone_polygons(), districts, grid, transform)
    }
    man = m.get_manifest(slug)
    risk = event_risk(man.event_start, man.event_end)

    with sync_session() as session:
        source_id = upsert_data_source(
            session,
            key="worldpop-2020-constrained",
            name="WorldPop 2020 constrained 100 m population (UN-adjusted)",
            url=WORLDPOP_URL,
            license="CC BY 4.0",
            notes="Overlaid on observed flood masks; rescaled to COD-PS district totals.",
        ).id
        session.execute(
            text("DELETE FROM district_exposure WHERE scenario_id = :sid"), {"sid": scenario_id}
        )
        session.execute(
            text(
                "INSERT INTO district_exposure "
                "(scenario_id, district_pcode, flooded_km2, exposed_population, "
                " landslide_prone_population, flood_probability, landslide_probability, source_id) "
                "VALUES (:sid, :pcode, :km2, :people, :prone, :p_flood, :p_slide, :src)"
            ),
            [
                {
                    "sid": scenario_id,
                    "pcode": r.pcode,
                    "km2": r.flooded_km2,
                    "people": r.exposed_population,
                    "prone": prone[r.pcode],
                    "p_flood": risk[r.pcode]["flood"],
                    "p_slide": risk[r.pcode]["landslide"],
                    "src": source_id,
                }
                for r in rows
            ],
        )
    return {
        "exposed_population": round(sum(r.exposed_population for r in rows)),
        "flooded_km2": round(sum(r.flooded_km2 for r in rows), 1),
    }


def run_hazard_flood(slug: str | None = None, *, force: bool = False) -> dict[str, float]:
    """Load the display extent and the measured exposure for a scenario."""
    man = m.get_manifest(slug)
    fe = man.flood_extent
    parts, license_ = flood_parts(man.slug, force=force)

    with sync_session() as session:
        scenario_id = require_scenario(session, man.slug).id
        source_id = upsert_data_source(
            session,
            key=fe.source_key,
            name=fe.source_name,
            url=fe.source_url,
            license=license_,
            notes="Satellite-derived flood mask. Map layer is closed/simplified for display; "
            "exposure is measured from the unmodified mask.",
        ).id

    clip = gpd.GeoSeries([g for _, g, _ in scenario_districts(man.slug)]).union_all()
    in_area = parts[_intersects(parts, clip)]
    layer = gpd.GeoDataFrame(
        {
            "scenario_id": [scenario_id],
            "layer_type": ["flood_extent"],
            "name": [fe.layer_name],
            "severity_label": ["inundated"],
            "description": [fe.layer_description],
            "is_synthetic": [False],
            "source_id": [source_id],
            "geometry": [display_extent(in_area)],
        },
        geometry="geometry",
        crs="EPSG:4326",
    )
    if fe.landslide_shp_member:
        slides = clean_parts(
            to_wgs84(
                gpd.read_file(f"/vsizip/{CACHE_DIR / fe.source_key}.zip/{fe.landslide_shp_member}")
            )
        )
        layer = pd.concat(
            [
                layer,
                layer.assign(
                    layer_type="landslide_observed",
                    name="Observed landslides (Sentinel-2)",
                    severity_label="landslide",
                    description="Landslide scars mapped by UNOSAT from Sentinel-2 imagery; "
                    "cloud hid part of the highlands, so this is a partial count.",
                    geometry=[MultiPolygon(list(slides))],
                ),
            ],
            ignore_index=True,
        )
    rows = replace_geo_by_source(layer, table="hazard_layer", source_id=source_id)
    exposure = _store_exposure(man.slug, scenario_id, parts)
    _log.info("hazard_flood.done", slug=man.slug, polygons=len(in_area), **exposure)
    return {"flood_extent_layers": rows, "flood_polygons": len(in_area), **exposure}


def _intersects(parts: np.ndarray, clip: object) -> np.ndarray:
    shapely.prepare(clip)
    return shapely.intersects(clip, parts)
