"""Load recorded losses per district for a scenario's event window.

Two real sources, chosen by the manifest: the DesInventar record summed over the
event window, or an official situation report transcribed to a CSV under
``app/etl/reference/`` for events the record does not cover.
"""

from __future__ import annotations

from sqlalchemy import text

from app.core.logging import get_logger
from app.db.sync_session import sync_session
from app.etl import seed_manifest as m
from app.etl.provenance import upsert_data_source
from app.ingest.reference import read_report
from app.ingest.scenario import require_scenario

_log = get_logger("praxis.ingest.outcomes")

_FROM_IMPACT = text(
    """
    INSERT INTO district_outcome (scenario_id, district_pcode, deaths, missing, affected,
                                  houses_destroyed, houses_damaged, record_count, source_id)
    SELECT :scenario_id, district_pcode,
           COALESCE(sum(deaths), 0), COALESCE(sum(missing), 0), COALESCE(sum(affected), 0),
           COALESCE(sum(houses_destroyed), 0), COALESCE(sum(houses_damaged), 0),
           count(*), :source_id
    FROM impact_record
    WHERE district_pcode = ANY(:pcodes) AND event_date BETWEEN :start AND :end
    GROUP BY district_pcode
    """
)

_FROM_REPORT = text(
    """
    INSERT INTO district_outcome (scenario_id, district_pcode, deaths, missing, affected,
                                  houses_destroyed, houses_damaged, displaced, record_count,
                                  source_id)
    VALUES (:scenario_id, :pcode, :deaths, :missing, :affected, :houses_destroyed,
            :houses_damaged, :displaced, 1, :source_id)
    """
)


def run_outcomes(slug: str | None = None) -> dict[str, object]:
    """(Re)load ``district_outcome`` for one scenario."""
    man = m.get_manifest(slug)
    report = man.outcome_report
    if report is None and not man.has_desinventar_outcomes:
        return {"district_outcomes": 0, "outcomes_status": "NOT_RECORDED"}

    with sync_session() as session:
        scenario_id = require_scenario(session, man.slug).id
        session.execute(
            text("DELETE FROM district_outcome WHERE scenario_id = :s"), {"s": scenario_id}
        )
        if report is not None:
            source_id = upsert_data_source(
                session,
                key=report.source_key,
                name=report.source_name,
                url=report.source_url,
                license=report.license,
                notes=report.notes,
            ).id
            rows = read_report(report.filename)
            session.execute(
                _FROM_REPORT,
                [{**r, "scenario_id": scenario_id, "source_id": source_id} for r in rows],
            )
            count = len(rows)
        else:
            source_id = upsert_data_source(
                session,
                key=man.desinventar_source_key,
                name=man.desinventar_source_name,
                url="https://www.desinventar.net/DesInventar/profiletab.jsp?countrycode=lka",
                license="DesInventar (UNDRR), see database terms",
                notes="Loss records summed per district over the scenario's event window.",
            ).id
            count = session.execute(
                _FROM_IMPACT,
                {
                    "scenario_id": scenario_id,
                    "source_id": source_id,
                    "pcodes": list(man.district_pcodes),
                    "start": man.outcome_start or man.event_start,
                    "end": man.outcome_end or man.event_end,
                },
            ).rowcount
    _log.info("outcomes.done", slug=man.slug, districts=count)
    return {"district_outcomes": int(count)}
