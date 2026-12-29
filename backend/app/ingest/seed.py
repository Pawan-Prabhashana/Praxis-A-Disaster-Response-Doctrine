"""Orchestrate scenario data loads, end to end."""

from __future__ import annotations

from app.core.logging import get_logger
from app.db.sync_session import sync_session
from app.etl import seed_manifest as m
from app.etl.http import FetchError
from app.ingest import (
    admin,
    closures,
    desinventar,
    flood,
    gdacs,
    hazard_flood,
    impact,
    landslide,
    osm,
    outcomes,
)
from app.ingest.hazard_flood import FloodExtentUnavailableError
from app.ingest.scenario import ensure_scenario

_log = get_logger("praxis.ingest.seed")


def _load_shared(*, force: bool) -> dict[str, object]:
    """Load the layers every scenario shares: geography, OSM, losses, terrain."""
    results: dict[str, object] = {}
    results.update(admin.run_admin(force=force))
    results.update(osm.run_osm(force=force))
    results.update(impact.run_impact(force=force))
    results.update(landslide.run_landslide())
    try:
        results.update(gdacs.run_gdacs())
    except FetchError as exc:
        # Current alerts are a side panel; an outage there must not stop a load.
        _log.warning("seed.gdacs_unavailable", detail=str(exc))
        results["gdacs_status"] = "UNAVAILABLE"
    return results


def _load_scenario(slug: str, *, force: bool) -> dict[str, object]:
    """Load one scenario's own layers (shared layers must exist)."""
    hazard_flood.flood_parts(slug, force=force)  # fail before writing anything
    with sync_session() as session:
        ensure_scenario(session, slug)
    results: dict[str, object] = {}
    results.update(hazard_flood.run_hazard_flood(slug))
    results.update(closures.run_closures(slug))
    try:
        results.update(flood.run_discharge(slug))
    except FetchError as exc:
        # The river chart is supporting context; scoring never reads it.
        _log.warning("seed.discharge_unavailable", slug=slug, detail=str(exc))
        results["discharge_status"] = "UNAVAILABLE: re-run `ingest flood` later"
    results.update(desinventar.run_desinventar(slug))
    results.update(outcomes.run_outcomes(slug))
    _log.info("seed.scenario_done", slug=slug)
    return results


def seed_scenario(slug: str | None = None, *, force: bool = False) -> dict[str, object]:
    """Load the shared layers and one scenario."""
    man = m.get_manifest(slug)
    return {**_load_shared(force=force), **_load_scenario(man.slug, force=force)}


def seed_all(*, force: bool = False) -> dict[str, object]:
    """Load the shared layers once, then every scenario whose extent is available."""
    results = _load_shared(force=force)
    for slug in m.all_slugs():
        try:
            loaded = _load_scenario(slug, force=force)
        except FloodExtentUnavailableError as exc:
            _log.warning("seed.scenario_skipped", slug=slug, detail=str(exc))
            results[slug] = "SKIPPED: needs an operator-supplied flood extent"
            continue
        results.update({f"{slug}: {k}": v for k, v in loaded.items()})
    return results
