"""Resolve a scenario's data and a playbook's levers into ``ScoringInputs``.

This is the database boundary. Exposure and event risk are precomputed at load
time (``district_exposure``); only shelter reachability is spatial work here, and
it is cached per scenario for a few minutes.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.playbook import LeverSet, RegionContext, SheltersInRegions
from app.services.scoring.models import Assumptions, RegionInput, ResourceInputs, ScoringInputs

_REGIONS_SQL = text(
    """
    SELECT e.district_pcode AS pcode, a.name_en AS name,
           COALESCE(a.population, 0) AS population, e.flooded_km2,
           e.exposed_population, e.landslide_prone_population,
           e.flood_probability, e.landslide_probability,
           EXISTS (
               SELECT 1 FROM road_closure rc
               JOIN road_segment rs ON rs.id = rc.road_segment_id
               WHERE rc.scenario_id = :sid AND ST_Intersects(rs.geom, a.geom)
           ) AS access_impaired
    FROM district_exposure e
    JOIN admin_region a ON a.pcode = e.district_pcode AND a.level = 2
    WHERE e.scenario_id = :sid
    ORDER BY e.district_pcode
    """
)

# Planar ST_DWithin in degrees so both GIST indexes apply.
_SHELTERS_SQL = text(
    """
    SELECT s.id, s.capacity, s.kind, ds.parent_pcode AS pcode,
           NOT EXISTS (
               SELECT 1 FROM road_closure rc
               JOIN road_segment rs ON rs.id = rc.road_segment_id
               WHERE rc.scenario_id = :sid AND ST_DWithin(s.geom, rs.geom, :buffer)
           ) AS reachable
    FROM shelter s
    JOIN admin_region ds ON ds.id = s.admin_region_id AND ds.level = 3
    WHERE ds.parent_pcode IN (
        SELECT district_pcode FROM district_exposure WHERE scenario_id = :sid
    )
    ORDER BY s.id
    """
)
_METERS_PER_DEGREE = 111_320.0
_CACHE_TTL_S = 300.0


@dataclass(frozen=True)
class RegionFact:
    """Lever-independent facts for one district in one scenario."""

    pcode: str
    name: str
    population: int
    flooded_km2: float
    flood_exposed: float
    landslide_exposed: float
    flood_probability: float
    landslide_probability: float
    is_access_impaired: bool

    @property
    def at_risk(self) -> float:
        return self.flood_exposed + self.landslide_exposed


@dataclass(frozen=True)
class ShelterFact:
    """One candidate shelter."""

    id: int
    pcode: str
    capacity: float
    capacity_is_assumed: bool
    reachable: bool


@dataclass(frozen=True)
class ScenarioFacts:
    """Everything about a scenario that no lever changes."""

    regions: list[RegionFact]
    shelters: dict[int, ShelterFact]


_CACHE: dict[int, tuple[float, ScenarioFacts]] = {}


def clear_cache() -> None:
    """Forget cached scenario facts (tests, and after a reload)."""
    _CACHE.clear()


async def scenario_facts(session: AsyncSession, scenario_id: int) -> ScenarioFacts:
    """Load (or reuse) a scenario's districts and shelters."""
    cached = _CACHE.get(scenario_id)
    if cached is not None and time.monotonic() - cached[0] < _CACHE_TTL_S:
        return cached[1]

    a = Assumptions()
    regions = [
        RegionFact(
            pcode=r["pcode"],
            name=r["name"],
            population=int(r["population"]),
            flooded_km2=float(r["flooded_km2"]),
            flood_exposed=float(r["exposed_population"]),
            landslide_exposed=float(r["landslide_prone_population"])
            * float(r["landslide_probability"]),
            flood_probability=float(r["flood_probability"]),
            landslide_probability=float(r["landslide_probability"]),
            is_access_impaired=bool(r["access_impaired"]),
        )
        for r in (await session.execute(_REGIONS_SQL, {"sid": scenario_id})).mappings()
    ]
    buffer = a.closed_road_buffer_m / _METERS_PER_DEGREE
    rows = await session.execute(_SHELTERS_SQL, {"sid": scenario_id, "buffer": buffer})
    shelters = {
        r["id"]: ShelterFact(
            id=r["id"],
            pcode=r["pcode"],
            capacity=float(
                r["capacity"]
                if r["capacity"] is not None
                else a.assumed_shelter_capacity.get(
                    r["kind"], a.assumed_shelter_capacity["default"]
                )
            ),
            capacity_is_assumed=r["capacity"] is None,
            reachable=bool(r["reachable"]),
        )
        for r in rows.mappings()
    }
    facts = ScenarioFacts(regions, shelters)
    _CACHE[scenario_id] = (time.monotonic(), facts)
    return facts


def build_inputs(facts: ScenarioFacts, levers: LeverSet) -> ScoringInputs:
    """Apply a lever set to a scenario's facts."""
    priority = set(levers.priority_region_pcodes)
    threshold = levers.evacuation.at_risk_threshold
    named: dict[str, list[ShelterFact]] = {}
    for shelter_id in levers.activated_shelter_ids:
        shelter = facts.shelters.get(shelter_id)
        if shelter is not None:
            named.setdefault(shelter.pcode, []).append(shelter)

    regions = []
    for f in facts.regions:
        shelters = named.get(f.pcode, [])
        open_ = [s for s in shelters if s.reachable]
        cut_off = [s for s in shelters if not s.reachable]
        regions.append(
            RegionInput(
                pcode=f.pcode,
                name=f.name,
                population=f.population,
                flood_exposed=f.flood_exposed,
                landslide_exposed=f.landslide_exposed,
                is_priority=f.pcode in priority,
                is_evacuated=f.pcode in priority and 0 < threshold <= f.at_risk,
                is_access_impaired=f.is_access_impaired,
                shelters_reachable=len(open_),
                shelters_cut_off=len(cut_off),
                capacity_reachable=sum(s.capacity for s in open_),
                capacity_cut_off=sum(s.capacity for s in cut_off),
                capacity_assumed_count=sum(s.capacity_is_assumed for s in shelters),
            )
        )
    return ScoringInputs(
        regions=regions,
        resources=ResourceInputs(
            response_teams=levers.resources.response_teams,
            boats=levers.resources.boats,
            allocation=levers.resources.allocation,
        ),
        avoid_cut_off_shelters=levers.access.avoid_closed_roads,
    )


async def gather_scoring_inputs(
    session: AsyncSession, *, scenario_id: int, levers: LeverSet
) -> ScoringInputs:
    """Build the plain ``ScoringInputs`` for a scenario and lever set."""
    return build_inputs(await scenario_facts(session, scenario_id), levers)


async def region_context(session: AsyncSession, *, scenario_id: int) -> list[RegionContext]:
    """The scenario's districts, most people at risk first."""
    facts = await scenario_facts(session, scenario_id)
    return [
        RegionContext(
            pcode=f.pcode,
            name=f.name,
            population=f.population,
            at_risk_population=round(f.at_risk),
            flood_exposed=round(f.flood_exposed),
            landslide_exposed=round(f.landslide_exposed),
            flood_probability=round(f.flood_probability, 3),
            landslide_probability=round(f.landslide_probability, 3),
            is_access_impaired=f.is_access_impaired,
        )
        for f in sorted(facts.regions, key=lambda f: (-f.at_risk, f.pcode))
    ]


def choose_shelters(facts: ScenarioFacts, pcodes: list[str], limit: int) -> list[int]:
    """Pick up to ``limit`` shelters, shared between districts by people at risk.

    Within a district, reachable shelters come first, then larger ones. A district
    with too few candidates passes its unused share to the others.
    """
    at_risk = {f.pcode: f.at_risk for f in facts.regions}
    pools = {
        p: sorted(
            (s for s in facts.shelters.values() if s.pcode == p),
            key=lambda s: (not s.reachable, -s.capacity, s.id),
        )
        for p in dict.fromkeys(pcodes)
        if p in at_risk
    }
    chosen: list[int] = []
    remaining = limit
    # Smallest pools first, so what they cannot use flows on to the rest.
    order = sorted(pools, key=lambda p: (len(pools[p]) / (at_risk[p] + 1), p))
    for i, pcode in enumerate(order):
        weight = sum(at_risk[p] for p in order[i:]) or 1.0
        share = math.ceil(remaining * at_risk[pcode] / weight) if at_risk[pcode] else 0
        take = pools[pcode][: min(share, remaining)]
        chosen.extend(s.id for s in take)
        remaining -= len(take)
    return sorted(chosen)


async def shelters_in_regions(
    session: AsyncSession, *, scenario_id: int, pcodes: list[str], limit: int
) -> SheltersInRegions:
    """Suggested shelter ids inside the given districts, and how many exist."""
    facts = await scenario_facts(session, scenario_id)
    wanted = set(pcodes)
    return SheltersInRegions(
        ids=choose_shelters(facts, pcodes, limit),
        total=sum(s.pcode in wanted for s in facts.shelters.values()),
    )
