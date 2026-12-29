"""Derive likely road closures from the observed flood mask.

No open closure record exists for these events, so a road is marked closed when
at least ``MIN_FLOODED_M`` of it lies under mapped water. The rule is an
inference, so every closure is flagged synthetic.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import shapely
from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_engine, sync_session
from app.etl import seed_manifest as m
from app.etl.provenance import upsert_data_source
from app.ingest.hazard_flood import flood_parts
from app.ingest.scenario import require_scenario

_log = get_logger("praxis.ingest.closures")

# Shorter overlaps are mostly mask noise or a bridge crossing its own river.
MIN_FLOODED_M = 100.0
_SRI_LANKA_UTM = 32644


def flooded_lengths(roads: np.ndarray, parts: np.ndarray) -> np.ndarray:
    """Metres of each road lying inside the flood polygons (projected inputs)."""
    tree = shapely.STRtree(parts)
    road_idx, part_idx = tree.query(roads, predicate="intersects")
    overlap = shapely.length(shapely.intersection(roads[road_idx], parts[part_idx]))
    return np.bincount(road_idx, overlap, len(roads))


def run_closures(slug: str | None = None) -> dict[str, int]:
    """(Re)create the inferred closures for one scenario."""
    man = m.get_manifest(slug)
    with sync_session() as session:
        scenario_id = require_scenario(session, man.slug).id
        source_id = upsert_data_source(
            session,
            key="synthetic-closures",
            name="Inferred road closures (roads under the observed flood mask)",
            license="derived",
            notes=f"Road segments with at least {MIN_FLOODED_M:.0f} m inside the flood mask. "
            "Not an official closure record, so flagged synthetic.",
            is_synthetic=True,
        ).id

    roads = gpd.read_postgis(
        text(
            """
            SELECT r.id, r.geom FROM road_segment r
            WHERE EXISTS (
                SELECT 1 FROM admin_region a
                WHERE a.level = 2 AND a.pcode = ANY(:pcodes) AND ST_Intersects(a.geom, r.geom)
            )
            """
        ),
        sync_engine,
        params={"pcodes": list(man.district_pcodes)},
    ).to_crs(_SRI_LANKA_UTM)
    parts, _ = flood_parts(man.slug)
    projected = gpd.GeoSeries(parts, crs=4326).to_crs(_SRI_LANKA_UTM).values
    lengths = flooded_lengths(np.asarray(roads.geometry.values), np.asarray(projected))
    closed = lengths >= MIN_FLOODED_M

    with sync_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM road_closure WHERE scenario_id = :sid"), {"sid": scenario_id}
        )
        if closed.any():
            conn.execute(
                text(
                    "INSERT INTO road_closure "
                    "(road_segment_id, scenario_id, reason, is_synthetic, source_id) "
                    "VALUES (:road, :sid, :reason, true, :src)"
                ),
                [
                    {
                        "road": int(road_id),
                        "sid": scenario_id,
                        "reason": f"About {metres:,.0f} m under mapped flood water (inferred).",
                        "src": source_id,
                    }
                    for road_id, metres in zip(roads["id"][closed], lengths[closed], strict=True)
                ],
            )
    _log.info("closures.done", slug=man.slug, closures=int(closed.sum()))
    return {"road_closures": int(closed.sum())}
