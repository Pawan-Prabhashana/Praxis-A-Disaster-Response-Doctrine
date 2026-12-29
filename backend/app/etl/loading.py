"""Database write helpers for the ETL layer (sync engine).

Two idempotent strategies, chosen by whether anything points at the rows:

* ``upsert_geo`` for shared layers that other tables or saved playbooks refer to
  by id (districts, shelters, roads). A row that still exists upstream keeps its
  primary key, so reloading never orphans a playbook, closure or incident.
* ``replace_geo_by_source`` for leaf layers nothing refers to (flood extents,
  incidents): delete the source's rows and re-insert.

Geometry is written with GeoPandas ``to_postgis`` (native WKB).
"""

from __future__ import annotations

import geopandas as gpd
from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_engine

_log = get_logger("praxis.etl.loading")


def replace_geo_by_source(
    gdf: gpd.GeoDataFrame,
    *,
    table: str,
    source_id: int,
    geom_col: str = "geom",
) -> int:
    """Delete a source's rows in ``table`` and append ``gdf`` (idempotent reload).

    ``gdf`` must already be EPSG:4326 and carry every NOT NULL column the table
    requires (including ``source_id``). Returns the number of rows written.
    """
    if gdf.empty:
        raise ValueError(f"Refusing to load an empty GeoDataFrame into {table!r}")

    frame = gdf.rename_geometry(geom_col) if gdf.geometry.name != geom_col else gdf
    # Drop all-null attribute columns so pandas doesn't coerce integer NULLs to
    # float NaN (which PostgreSQL INTEGER columns reject).
    empty_cols = [
        col for col in frame.columns if col != frame.geometry.name and frame[col].isna().all()
    ]
    if empty_cols:
        frame = frame.drop(columns=empty_cols)

    with sync_engine.begin() as conn:
        conn.execute(text(f"DELETE FROM {table} WHERE source_id = :sid"), {"sid": source_id})

    # to_postgis manages its own connection; append after the delete is committed.
    frame.to_postgis(table, sync_engine, if_exists="append", index=False)
    _log.info("etl.loaded", table=table, rows=len(frame), source_id=source_id)
    return len(frame)


def upsert_geo(gdf: gpd.GeoDataFrame, *, table: str, key: str, geom_col: str = "geom") -> int:
    """Insert or update rows matched on the natural key ``key``, preserving ids.

    Rows are staged in a scratch table so the merge is a single statement. Does
    not delete anything; call ``prune_missing`` once every batch is in.
    """
    if gdf.empty:
        raise ValueError(f"Refusing to load an empty GeoDataFrame into {table!r}")

    frame = gdf.rename_geometry(geom_col) if gdf.geometry.name != geom_col else gdf
    frame = frame.drop(
        columns=[c for c in frame.columns if c != geom_col and frame[c].isna().all()]
    )
    staging = f"_staging_{table}"
    columns = ", ".join(frame.columns)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in frame.columns if c != key)

    with sync_engine.begin() as conn:
        frame.to_postgis(staging, conn, if_exists="replace", index=False)
        conn.execute(
            text(
                f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {staging} "
                f"ON CONFLICT ({key}) DO UPDATE SET {updates}, updated_at = now()"
            )
        )
        conn.execute(text(f"DROP TABLE {staging}"))
    _log.info("etl.upserted", table=table, rows=len(frame))
    return len(frame)


def prune_missing(table: str, *, key: str, source_id: int, keep: list[str]) -> int:
    """Delete a source's rows whose natural key is no longer published upstream."""
    with sync_engine.begin() as conn:
        result = conn.execute(
            text(f"DELETE FROM {table} WHERE source_id = :sid AND NOT ({key} = ANY(:keep))"),
            {"sid": source_id, "keep": keep},
        )
    return int(result.rowcount)


def delete_scenario_layer(table: str, *, source_id: int, scenario_id: int) -> None:
    """Delete rows for a given source+scenario (for scenario-scoped reloads)."""
    with sync_engine.begin() as conn:
        conn.execute(
            text(f"DELETE FROM {table} WHERE source_id = :sid AND scenario_id = :scid"),
            {"sid": source_id, "scid": scenario_id},
        )
