"""Per-district static terrain/exposure features (leak-safe).

Zonal statistics over two real open rasters, plus demography/geography from
COD-AB/COD-PS:
  * Copernicus DEM GLO-90 (AWS Open Data, public, no key) → elevation + slope.
  * NASA Global Landslide Susceptibility (Stanley & Kirschbaum, ~1 km, open) →
    mean susceptibility + high-class share.

The rasters are large, so they are operator-prepared drop-ins under
``backend/data/manual/`` (exact fetch/prep commands in docs/DATASET.md). If a
raster is missing the loader FAILS LOUDLY with instructions — never fabricated.

Every field is time-invariant and never derived from outcomes or event-specific
flood extents, so Phase 12 may use these directly without leakage.
"""

from __future__ import annotations

from pathlib import Path

from app.core.logging import get_logger
from app.etl.zonal import (
    metric_pixel_size,
    read_masked,
    summarize_susceptibility,
    summarize_terrain,
)

_log = get_logger("praxis.ingest.static_features")

MANUAL_DIR = Path(__file__).resolve().parents[2] / "data" / "manual"
DEM_FILE = MANUAL_DIR / "copernicus_dem_glo90_lka.tif"
SUSCEPTIBILITY_FILE = MANUAL_DIR / "nasa_landslide_susceptibility_lka.tif"

SOURCE_KEY = "praxis-district-static-features"
# NASA susceptibility classes run 0 (very low) … 5 (very high); "high/very-high"
# is classes >= 4. Documented + configurable in docs/DATASET.md.
_SUSC_HIGH_THRESHOLD = 4.0


class StaticRasterUnavailableError(RuntimeError):
    """Raised when a required static raster drop-in is missing."""


_DEM_HINT = (
    "Copernicus DEM GLO-90 (AWS Open Data, public, no key). Fetch the tiles "
    "covering Sri Lanka (N05-N10, E079-E082) from s3://copernicus-dem-90m/ "
    "(https://registry.opendata.aws/copernicus-dem/), mosaic to EPSG:4326, and "
    f"save as:\n  {DEM_FILE}\n"
    "e.g. `gdalbuildvrt lka.vrt Copernicus_DSM_COG_30_N0*_E0*_DEM.tif && "
    "gdal_translate lka.vrt copernicus_dem_glo90_lka.tif`."
)
_SUSC_HINT = (
    "NASA Global Landslide Susceptibility Map (Stanley & Kirschbaum, 2017, ~1 km, "
    "open). Download the GeoTIFF, clip to Sri Lanka, and save as:\n"
    f"  {SUSCEPTIBILITY_FILE}\n"
    "Source: https://maps.nccs.nasa.gov/arcgis/ (Global Landslide Susceptibility) "
    "or the published dataset DOI (see docs/DATASET.md)."
)


def _require(path: Path, hint: str) -> None:
    if not path.exists():
        raise StaticRasterUnavailableError(
            f"Required static raster is missing: {path}\n{hint}\n"
            "The feature is never fabricated — see docs/DATASET.md."
        )


def run_static_features(*, force: bool = False) -> dict[str, object]:
    """Compute and load per-district static features. Requires admin level 2 and
    the DEM + susceptibility drop-ins. Idempotent."""
    import geopandas as gpd
    from sqlalchemy import text

    from app.db.sync_session import sync_engine, sync_session
    from app.etl.hdx import get_dataset
    from app.etl.http import download_file
    from app.etl.provenance import upsert_data_source

    _require(DEM_FILE, _DEM_HINT)
    _require(SUSCEPTIBILITY_FILE, _SUSC_HINT)

    ab = get_dataset("cod-ab-lka")
    zp = download_file(
        ab.find(name_contains="admin_boundaries", fmt="SHP").url,
        "lka_admin_boundaries.shp.zip",
        force=False,
    )
    adm2 = gpd.read_file(f"/vsizip/{zp}/lka_admin2.shp").to_crs(4326)
    adm0 = gpd.read_file(f"/vsizip/{zp}/lka_admin0.shp").to_crs(4326)
    coast = adm0.to_crs(32644).geometry.union_all().boundary  # national coastline

    with sync_session() as session:
        probe = session.execute(text("SELECT 1 FROM admin_region WHERE level = 2 LIMIT 1")).first()
        if probe is None:
            from app.ingest.scenario import ScenarioNotReadyError

            raise ScenarioNotReadyError("Admin regions not loaded; run `ingest admin` first.")
        source_id = upsert_data_source(
            session,
            key=SOURCE_KEY,
            name="Praxis district static features (DEM GLO-90 + NASA susceptibility + COD)",
            url="https://registry.opendata.aws/copernicus-dem/",
            license="Copernicus DEM: ESA/EU open; NASA susceptibility: open (see docs)",
            notes=(
                "Static terrain/exposure per district: zonal stats over Copernicus "
                "DEM GLO-90 and NASA landslide susceptibility, plus COD-AB/PS "
                "demography. Leak-safe (no temporal/outcome derivation)."
            ),
        ).id
        pop = {
            r[0]: r[1]
            for r in session.execute(
                text("SELECT pcode, population FROM admin_region WHERE level = 2")
            )
        }

    adm2_m = adm2.to_crs(32644)
    rows: list[dict[str, object]] = []
    for (_, d), (_, dm) in zip(adm2.iterrows(), adm2_m.iterrows(), strict=False):
        pcode = d["adm2_pcode"]
        dem, transform = read_masked(str(DEM_FILE), d.geometry)
        lat = d.geometry.centroid.y
        px_m, py_m = metric_pixel_size(transform, lat)
        terrain = summarize_terrain(dem, px_m, py_m)
        susc, _ = read_masked(str(SUSCEPTIBILITY_FILE), d.geometry)
        susc_mean, susc_high = summarize_susceptibility(susc, high_threshold=_SUSC_HIGH_THRESHOLD)
        area_km2 = dm.geometry.area / 1e6
        population = pop.get(pcode)
        rows.append(
            {
                "pcode": pcode,
                "elev_mean": terrain.elev_mean_m,
                "elev_p90": terrain.elev_p90_m,
                "slope_mean": terrain.slope_mean_deg,
                "slope_p90": terrain.slope_p90_deg,
                "slope_gt25": terrain.slope_gt25_share,
                "susc_mean": susc_mean,
                "susc_high": susc_high,
                "population": int(population) if population is not None else None,
                "area_km2": area_km2,
                "density": (population / area_km2) if population and area_km2 else None,
                "coast_km": dm.geometry.distance(coast) / 1000.0,
                "sid": source_id,
            }
        )
        _log.info("static_features.district", pcode=pcode, elev=terrain.elev_mean_m)

    upsert = text(
        """
        INSERT INTO district_static_features
            (district_pcode, elev_mean_m, elev_p90_m, slope_mean_deg, slope_p90_deg,
             slope_gt25_share, landslide_susc_mean, landslide_susc_high_share,
             population, area_km2, population_density, dist_to_coast_km,
             source_id, created_at, updated_at)
        VALUES (:pcode, :elev_mean, :elev_p90, :slope_mean, :slope_p90, :slope_gt25,
                :susc_mean, :susc_high, :population, :area_km2, :density, :coast_km,
                :sid, now(), now())
        ON CONFLICT (district_pcode) DO UPDATE SET
            elev_mean_m = EXCLUDED.elev_mean_m, elev_p90_m = EXCLUDED.elev_p90_m,
            slope_mean_deg = EXCLUDED.slope_mean_deg, slope_p90_deg = EXCLUDED.slope_p90_deg,
            slope_gt25_share = EXCLUDED.slope_gt25_share,
            landslide_susc_mean = EXCLUDED.landslide_susc_mean,
            landslide_susc_high_share = EXCLUDED.landslide_susc_high_share,
            population = EXCLUDED.population, area_km2 = EXCLUDED.area_km2,
            population_density = EXCLUDED.population_density,
            dist_to_coast_km = EXCLUDED.dist_to_coast_km,
            source_id = EXCLUDED.source_id, updated_at = now()
        """
    )
    with sync_engine.begin() as conn:
        conn.execute(upsert, rows)
    return {"district_static_features": len(rows)}
