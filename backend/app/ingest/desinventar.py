"""Attach historical incidents to a scenario from the national loss record.

``impact_record`` (see ``app.ingest.impact``) already holds every parsed
hydromet card, so this selects the flood, landslide and cyclone records with a
material loss in the scenario's districts instead of re-reading the export.
"""

from __future__ import annotations

from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_engine, sync_session
from app.etl import seed_manifest as m
from app.etl.provenance import upsert_data_source
from app.ingest.scenario import require_scenario

_log = get_logger("praxis.ingest.desinventar")

_INSERT = text(
    """
    INSERT INTO incident (external_id, type, severity, description, occurred_at,
                          admin_region_id, scenario_id, source_id, is_synthetic, geom)
    SELECT 'desinventar:' || r.external_uid,
           initcap(replace(r.event_type, '_', ' ')),
           CASE WHEN r.deaths > 0 THEN 'fatal'
                WHEN r.affected >= 1000 THEN 'major'
                ELSE 'significant' END,
           format('%s in %s. Deaths: %s, affected: %s, houses destroyed: %s.',
                  initcap(replace(r.event_type, '_', ' ')), a.name_en,
                  COALESCE(r.deaths::text, 'not recorded'),
                  COALESCE(r.affected::text, 'not recorded'),
                  COALESCE(r.houses_destroyed::text, 'not recorded')),
           r.event_date::timestamp AT TIME ZONE 'UTC',
           a.id, :scenario_id, :source_id, false, r.geom
    FROM impact_record r
    JOIN admin_region a ON a.level = 2 AND a.pcode = r.district_pcode
    WHERE r.district_pcode = ANY(:pcodes)
      AND r.geom IS NOT NULL
      AND r.event_type IN ('flood', 'flash_flood', 'urban_flood', 'landslide', 'cyclone')
      AND (r.deaths > 0 OR r.houses_destroyed > 0 OR r.affected >= 100)
    """
)


def run_desinventar(slug: str | None = None) -> dict[str, int]:
    """(Re)load a scenario's historical incidents. Requires ``ingest impact``."""
    man = m.get_manifest(slug)
    with sync_session() as session:
        scenario_id = require_scenario(session, man.slug).id
        source_id = upsert_data_source(
            session,
            key=man.desinventar_source_key,
            name=man.desinventar_source_name,
            url="https://www.desinventar.net/DesInventar/profiletab.jsp?countrycode=lka",
            license="DesInventar (UNDRR), see database terms",
            notes="Flood, landslide and cyclone records with a recorded material loss, "
            "1974-2020, in this scenario's districts.",
        ).id
    with sync_engine.begin() as conn:
        conn.execute(text("DELETE FROM incident WHERE source_id = :s"), {"s": source_id})
        rows = conn.execute(
            _INSERT,
            {
                "scenario_id": scenario_id,
                "source_id": source_id,
                "pcodes": list(man.district_pcodes),
            },
        ).rowcount
    _log.info("desinventar.done", slug=man.slug, incidents=rows)
    return {"historical_incidents": int(rows)}
