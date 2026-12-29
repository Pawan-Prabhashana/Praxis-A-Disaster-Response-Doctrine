"""Orchestrate scenario data loads, end to end (multi-scenario)."""

from __future__ import annotations

from app.core.logging import get_logger
from app.db.sync_session import sync_session
from app.etl import seed_manifest as m
from app.ingest import (
    admin,
    closures,
    desinventar,
    flood,
    gdacs,
    hazard_flood,
    landslide,
    osm,
    weather,
)
from app.ingest.hazard_flood import FloodExtentUnavailableError
from app.ingest.landslide import LandslideSusceptibilityUnavailableError
from app.ingest.scenario import ensure_scenario

_log = get_logger("praxis.ingest.seed")


def _load_landslide() -> dict[str, object]:
    """Load the real landslide layer, or record a PENDING status if no source
    is dropped yet (NBRO / NASA susceptibility) — never fabricated."""
    _log.info("seed.step", step="landslide")
    try:
        return dict(landslide.run_landslide())
    except LandslideSusceptibilityUnavailableError as exc:
        _log.warning("seed.landslide_pending", detail=str(exc))
        return {"landslide_layers": 0, "landslide_status": "PENDING_FILE_DROP"}


def _load_shared(force: bool) -> dict[str, object]:
    """Load the scenario-independent layers once: admin (all districts), OSM
    (union bbox), national landslide placeholder, and current GDACS alerts."""
    results: dict[str, object] = {}
    _log.info("seed.step", step="admin")
    results.update(admin.run_admin(force=force))
    return results


def _load_scenario_layers(slug: str, force: bool) -> dict[str, object]:
    """Load the per-scenario layers for one scenario (admin + OSM must exist)."""
    man = m.get_manifest(slug)
    results: dict[str, object] = {}

    with sync_session() as session:
        ensure_scenario(session, man.slug)

    # Flood extent may need an operator drop-in file; if so, keep going and
    # surface it clearly (closures depend on the extent, so skip them too).
    try:
        results.update(hazard_flood.run_hazard_flood(man.slug, force=force))
        results.update(closures.run_closures(man.slug))
    except FloodExtentUnavailableError as exc:
        _log.warning("seed.flood_extent_pending", slug=man.slug, detail=str(exc))
        results["flood_extent_layers"] = 0
        results["flood_extent_status"] = "PENDING_FILE_DROP"

    results.update(flood.run_discharge(man.slug))
    results.update(weather.run_weather(man.slug))

    # DesInventar's record ends in 2019; a later event has no recorded outcomes,
    # so we skip the historical-incident load rather than attach stale cards to
    # the scenario. Learn then shows the honest no-outcomes state.
    if man.has_desinventar_outcomes:
        results.update(desinventar.run_desinventar(man.slug, force=force))
    else:
        _log.info("seed.desinventar_skipped", slug=man.slug, reason="post_coverage")
        results["historical_incidents"] = 0
        results["desinventar_status"] = "NO_COVERAGE_POST_2019"
    return results


def seed_scenario(slug: str | None = None, *, force: bool = False) -> dict[str, object]:
    """Load everything one scenario needs (shared layers + its own), in order."""
    man = m.get_manifest(slug)
    results = _load_shared(force=force)

    _log.info("seed.step", step="osm")
    results.update(osm.run_osm(force=force))

    _log.info("seed.step", step="scenario", slug=man.slug)
    results.update(_load_scenario_layers(man.slug, force=force))

    results.update(_load_landslide())
    _log.info("seed.step", step="gdacs")
    results.update(gdacs.run_gdacs())

    _log.info("seed.complete", slug=man.slug, summary=results)
    return results


def seed_all(*, force: bool = False) -> dict[str, object]:
    """Load the shared layers once, then every registered scenario's layers."""
    results = _load_shared(force=force)
    _log.info("seed.step", step="osm")
    results.update(osm.run_osm(force=force))

    for slug in m.all_slugs():
        _log.info("seed.step", step="scenario", slug=slug)
        for key, value in _load_scenario_layers(slug, force=force).items():
            # Namespace per-scenario counts so both scenarios show in the summary.
            results[f"{slug}:{key}"] = value

    results.update(_load_landslide())
    _log.info("seed.step", step="gdacs")
    results.update(gdacs.run_gdacs())

    _log.info("seed.all_complete")
    return results
