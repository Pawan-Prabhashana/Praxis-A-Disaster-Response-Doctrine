"""Load the NATIONAL DesInventar hydromet record into ``impact_record``.

Streams the full export (all 25 districts, all years), keeps hydromet cards,
maps each to a COD-AB P-code via the versioned crosswalk, and upserts raw dated
facts. No time-aggregation happens here (leak-safe). DS-division P-codes are
resolved after load by point-in-polygon against COD admin level 3.

Idempotent via ``external_uid`` (the DesInventar card UUID).
"""

from __future__ import annotations

import warnings

import geopandas as gpd
from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_engine, sync_session
from app.etl.crosswalk import CROSSWALK_VERSION
from app.etl.desinventar_cards import iter_cards
from app.etl.http import download_file
from app.etl.impact_build import build_impact
from app.etl.provenance import upsert_data_source
from app.ingest.scenario import ScenarioNotReadyError

_log = get_logger("praxis.ingest.impact")

EXPORT_URL = "https://www.desinventar.net/DesInventar/download/DI_export_lka.zip"
NATIONAL_SOURCE_KEY = "desinventar-lka-national"
_BATCH = 1000

_INSERT_SQL = text(
    """
    INSERT INTO impact_record (
        external_uid, serial, event_type, event_type_raw, event_date,
        district_pcode, di_district_code, ds_code, ds_pcode,
        deaths, missing, injured, affected, houses_destroyed, houses_damaged,
        source_id, geom, created_at, updated_at
    ) VALUES (
        :external_uid, :serial, :event_type, :event_type_raw, :event_date,
        :district_pcode, :di_district_code, :ds_code, NULL,
        :deaths, :missing, :injured, :affected, :houses_destroyed, :houses_damaged,
        :source_id,
        CASE WHEN :lon IS NULL THEN NULL
             ELSE ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) END,
        now(), now()
    )
    ON CONFLICT (external_uid) DO UPDATE SET
        serial = EXCLUDED.serial,
        event_type = EXCLUDED.event_type,
        event_type_raw = EXCLUDED.event_type_raw,
        event_date = EXCLUDED.event_date,
        district_pcode = EXCLUDED.district_pcode,
        di_district_code = EXCLUDED.di_district_code,
        ds_code = EXCLUDED.ds_code,
        deaths = EXCLUDED.deaths,
        missing = EXCLUDED.missing,
        injured = EXCLUDED.injured,
        affected = EXCLUDED.affected,
        houses_destroyed = EXCLUDED.houses_destroyed,
        houses_damaged = EXCLUDED.houses_damaged,
        source_id = EXCLUDED.source_id,
        geom = EXCLUDED.geom,
        updated_at = now()
    """
)


def _ds_centroids(zip_path: str) -> dict[str, tuple[float, float]]:
    """Map DesInventar DS-division code → representative (lon, lat).

    The bundled ``dsdivi`` shapefile has no ``.prj``; its coordinates are WGS84
    degrees (verified: Sri Lanka bbox), so we set EPSG:4326 explicitly.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        gdf = gpd.read_file(f"/vsizip/{zip_path}/dsdivi.shp")
    gdf = gdf.set_crs(4326) if gdf.crs is None else gdf.to_crs(4326)
    pts = gdf.geometry.representative_point()
    return {str(code): (p.x, p.y) for code, p in zip(gdf["ds_code"], pts, strict=False)}


def _row_params(row: dict[str, object], source_id: int) -> dict[str, object]:
    geom = row.pop("geometry")
    params = dict(row)
    params["source_id"] = source_id
    params["lon"] = geom.x if geom is not None else None
    params["lat"] = geom.y if geom is not None else None
    return params


def run_impact(*, force: bool = False) -> dict[str, object]:
    """Load the national hydromet impact record. Requires admin level 3 loaded
    (for DS P-code resolution). Idempotent."""
    zip_path = download_file(EXPORT_URL, "DI_export_lka.zip", force=force, timeout=600.0)
    ds_centroids = _ds_centroids(str(zip_path))

    with sync_session() as session:
        probe = session.execute(text("SELECT 1 FROM admin_region WHERE level = 2 LIMIT 1")).first()
        if probe is None:
            raise ScenarioNotReadyError("Admin regions not loaded; run `ingest admin` first.")
        source = upsert_data_source(
            session,
            key=NATIONAL_SOURCE_KEY,
            name="DesInventar Sri Lanka — national hydromet loss record",
            url="https://www.desinventar.net/DesInventar/profiletab.jsp?countrycode=lka",
            license="DesInventar (UNDRR) — see database terms",
            notes=(
                "Every national hydromet card (flood/flash/urban/heavy rain/"
                f"landslide/cyclone/storm). Crosswalk {CROSSWALK_VERSION}. Raw facts "
                "only — no time-aggregated features (leak-safe for Phase 12)."
            ),
        )
        source_id = source.id

    scanned = kept = inserted = unmatched = no_geom = 0
    methods = {"discode": 0, "name": 0, "unmatched": 0}
    batch: list[dict[str, object]] = []

    with sync_engine.begin() as conn:
        for card in iter_cards(str(zip_path)):
            scanned += 1
            built = build_impact(card, ds_centroids)
            if built is None:
                continue
            kept += 1
            methods[built.crosswalk_method] += 1
            if built.row["district_pcode"] is None:
                unmatched += 1
            if built.row["geometry"] is None:
                no_geom += 1
            batch.append(_row_params(built.row, source_id))
            if len(batch) >= _BATCH:
                conn.execute(_INSERT_SQL, batch)
                inserted += len(batch)
                batch = []
        if batch:
            conn.execute(_INSERT_SQL, batch)
            inserted += len(batch)

    _resolve_ds_pcodes(source_id)
    _log.info(
        "impact.done", scanned=scanned, kept=kept, inserted=inserted,
        unmatched=unmatched, no_geom=no_geom,
    )  # fmt: skip
    return {
        "impact_records": inserted,
        "cards_scanned": scanned,
        "hydromet_kept": kept,
        "crosswalk_by_discode": methods["discode"],
        "crosswalk_by_name": methods["name"],
        "crosswalk_unmatched": unmatched,
        "without_geometry": no_geom,
    }


def _resolve_ds_pcodes(source_id: int) -> None:
    """Set ``ds_pcode`` by point-in-polygon against COD admin level 3."""
    with sync_engine.begin() as conn:
        conn.execute(
            text(
                """
                UPDATE impact_record r
                SET ds_pcode = a.pcode
                FROM admin_region a
                WHERE a.level = 3
                  AND r.source_id = :sid
                  AND r.geom IS NOT NULL
                  AND ST_Contains(a.geom, r.geom)
                """
            ),
            {"sid": source_id},
        )
