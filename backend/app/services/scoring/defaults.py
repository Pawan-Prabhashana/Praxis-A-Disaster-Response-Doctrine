"""Data-driven default levers, so a new playbook starts somewhere sensible."""

from __future__ import annotations

import math

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.playbook import LeverSet, ResourcePosture
from app.services.scoring.gather import ScenarioFacts, choose_shelters, scenario_facts
from app.services.scoring.models import Assumptions

_COVERAGE_GOAL = 0.6  # prioritise the worst-hit districts until this share is covered
_MAX_DISTRICTS = 6
_MAX_SHELTERS = 120
_SUPPLY_FRACTION = 0.5  # leaves visible headroom in the scorecard


def default_levers(facts: ScenarioFacts) -> LeverSet:
    """The worst-hit districts, shelters shared by need, half the teams needed."""
    a = Assumptions()
    total = sum(r.at_risk for r in facts.regions)
    chosen, covered = [], 0.0
    for region in sorted(facts.regions, key=lambda r: (-r.at_risk, r.pcode)):
        if chosen and (covered >= _COVERAGE_GOAL * total or len(chosen) >= _MAX_DISTRICTS):
            break
        chosen.append(region.pcode)
        covered += region.at_risk
    need = a.displacement_rate * covered * _SUPPLY_FRACTION
    teams = max(5, math.ceil(need / a.team_capacity))
    return LeverSet(
        priority_region_pcodes=chosen,
        activated_shelter_ids=choose_shelters(facts, chosen, _MAX_SHELTERS),
        resources=ResourcePosture(response_teams=teams, boats=max(2, math.ceil(teams * 0.4))),
    )


async def suggest_default_levers(session: AsyncSession, *, scenario_id: int) -> LeverSet:
    """Suggest a starting strategy for a scenario."""
    return default_levers(await scenario_facts(session, scenario_id))
