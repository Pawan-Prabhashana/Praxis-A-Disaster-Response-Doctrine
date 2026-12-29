"""Create/refresh a scenario and provide scenario lookup helpers (multi-scenario).

Every helper takes a scenario ``slug`` (defaulting to the registry default), so
the ETL is genuinely multi-scenario. Scenario config lives in the registry
(``etl/seed_manifest``); nothing about a specific event is hardcoded here.
"""

from __future__ import annotations

from dataclasses import dataclass

from geoalchemy2.shape import from_shape
from shapely.geometry import Point
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.etl import seed_manifest as m
from app.etl.provenance import upsert_data_source
from app.models.scenario import Scenario

_log = get_logger("praxis.ingest.scenario")


class ScenarioNotReadyError(RuntimeError):
    """Raised when a pipeline needs the scenario/admin data but it is absent."""


@dataclass(frozen=True)
class Bounds:
    """Scenario extent + representative centre."""

    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float
    center_lon: float
    center_lat: float


def _district_bounds(session: Session, pcodes: tuple[str, ...]) -> Bounds:
    """Compute the bbox/centre of the given districts from loaded admin regions."""
    row = session.execute(
        text(
            """
            SELECT ST_XMin(ext), ST_YMin(ext), ST_XMax(ext), ST_YMax(ext),
                   ST_X(ST_Centroid(col)), ST_Y(ST_Centroid(col))
            FROM (
                SELECT ST_Extent(geom) AS ext, ST_Collect(geom) AS col
                FROM admin_region
                WHERE pcode = ANY(:pcodes)
            ) t
            """
        ),
        {"pcodes": list(pcodes)},
    ).one()
    if row[0] is None:
        raise ScenarioNotReadyError(
            "District admin regions are not loaded; run `ingest admin` first."
        )
    return Bounds(*[float(v) for v in row])


def union_bounds(session: Session) -> Bounds:
    """Bbox/centre covering EVERY scenario's districts — used for the shared OSM
    load (shelters/roads are global infrastructure, not event-scoped)."""
    return _district_bounds(session, m.all_district_pcodes())


def get_scenario(session: Session, slug: str | None = None) -> Scenario | None:
    """Return the scenario row for ``slug`` (or the default), or None."""
    man = m.get_manifest(slug)
    return session.scalar(select(Scenario).where(Scenario.slug == man.slug))


def require_scenario(session: Session, slug: str | None = None) -> Scenario:
    """Return the scenario for ``slug`` or fail loudly."""
    scenario = get_scenario(session, slug)
    if scenario is None:
        man = m.get_manifest(slug)
        raise ScenarioNotReadyError(
            f"Scenario '{man.slug}' is not present; run `seed-scenario "
            f"--scenario {man.slug}` (or `ingest admin` then the scenario step) first."
        )
    return scenario


def ensure_scenario(session: Session, slug: str | None = None) -> Scenario:
    """Create or update a scenario, deriving its extent from admin data."""
    man = m.get_manifest(slug)
    bounds = _district_bounds(session, man.district_pcodes)
    source = upsert_data_source(
        session,
        key=man.seed_source_key,
        name=man.seed_source_name,
        url=man.seed_source_url,
        license="Curated from public records (see docs/DATA_SOURCES.md)",
        notes="Real historical event; hazard/impact layers carry their own sources.",
        is_synthetic=False,
    )

    scenario = get_scenario(session, man.slug)
    center = from_shape(Point(bounds.center_lon, bounds.center_lat), srid=4326)
    if scenario is None:
        scenario = Scenario(slug=man.slug)
        session.add(scenario)

    scenario.name = man.name
    scenario.hazard_type = man.hazard_type
    scenario.status = man.status
    scenario.event_date = man.event_date
    scenario.event_start = man.event_start
    scenario.event_end = man.event_end
    scenario.description = man.description
    scenario.bbox_min_lon = bounds.min_lon
    scenario.bbox_min_lat = bounds.min_lat
    scenario.bbox_max_lon = bounds.max_lon
    scenario.bbox_max_lat = bounds.max_lat
    scenario.center = center
    scenario.source_id = source.id
    session.flush()
    _log.info("scenario.ready", slug=scenario.slug, bbox=bounds)
    return scenario
