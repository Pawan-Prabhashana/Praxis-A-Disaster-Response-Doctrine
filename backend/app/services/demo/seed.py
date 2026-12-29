"""Seed two comparable playbooks per scenario, with stress runs and reviews.

Both plans get the same budget. One ranks districts by flood exposure alone, the
usual planning basis; the other by flood exposure plus modelled landslide risk.
Where losses were recorded, Learn can then show which plan pointed at the
districts that were really hit. Nothing is tuned to an outcome: both plans come
from the same rule and differ only in the ranking.

Idempotent: playbooks are matched by name and refreshed in place.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import SessionLocal
from app.models.after_action import AfterAction
from app.models.playbook import Playbook
from app.models.stress_run import StressRun
from app.schemas.playbook import LeverSet, ResourcePosture
from app.services.after_action.analysis import build_after_action
from app.services.after_action.gather import (
    event_year_for,
    predictions_from_inputs,
    recorded_outcomes,
)
from app.services.after_action.lessons import generate_lessons
from app.services.scoring.core import score
from app.services.scoring.gather import (
    RegionFact,
    ScenarioFacts,
    build_inputs,
    choose_shelters,
    scenario_facts,
)
from app.services.scoring.stress import run_stress_test
from app.services.scoring.uncertainty import default_uncertainty_config

_DISTRICTS = 5
_SHELTERS = 250
_TEAMS, _BOATS = 200, 60
_SEED = 424242
_ITERATIONS = 2000

_PLANS: tuple[tuple[str, str, Callable[[RegionFact], float]], ...] = (
    (
        "Flood map only",
        "Prioritises the districts with the most people inside the flood extent.",
        lambda r: r.flood_exposed,
    ),
    (
        "Flood and landslide risk",
        "Prioritises by people in the flood extent plus people on landslide-prone slopes, "
        "weighted by modelled landslide probability. Same budget as the flood-only plan.",
        lambda r: r.at_risk,
    ),
)


def showcase_levers(facts: ScenarioFacts, rank_by: Callable[[RegionFact], float]) -> LeverSet:
    """The top districts under one ranking, with the shared showcase budget."""
    ranked = sorted(facts.regions, key=lambda r: (-rank_by(r), r.pcode))
    pcodes = [r.pcode for r in ranked[:_DISTRICTS]]
    return LeverSet(
        priority_region_pcodes=pcodes,
        activated_shelter_ids=choose_shelters(facts, pcodes, _SHELTERS),
        resources=ResourcePosture(response_teams=_TEAMS, boats=_BOATS),
    )


async def _upsert_plan(
    session: AsyncSession, scenario_id: int, slug: str, facts: ScenarioFacts, plan: tuple
) -> str:
    name, description, rank_by = plan
    levers = showcase_levers(facts, rank_by)
    inputs = build_inputs(facts, levers)
    result = score(inputs)
    playbook = (
        await session.execute(
            select(Playbook).where(Playbook.scenario_id == scenario_id, Playbook.name == name)
        )
    ).scalar_one_or_none()
    if playbook is None:
        playbook = Playbook(scenario_id=scenario_id, name=name)
        session.add(playbook)
    playbook.description = description
    playbook.levers = levers.model_dump(mode="json")
    playbook.score_result = result.model_dump(mode="json")
    await session.flush()

    # Runs and reviews describe the levers above, so replace rather than keep them.
    await session.execute(
        delete(StressRun).where(StressRun.playbook_id == playbook.id, StressRun.seed == _SEED)
    )
    await session.execute(delete(AfterAction).where(AfterAction.playbook_id == playbook.id))
    config = default_uncertainty_config()
    stress = run_stress_test(inputs, config, n_iterations=_ITERATIONS, seed=_SEED)
    session.add(
        StressRun(
            scenario_id=scenario_id,
            playbook_id=playbook.id,
            n_iterations=_ITERATIONS,
            seed=_SEED,
            config=config.model_dump(mode="json"),
            result=stress.model_dump(mode="json"),
        )
    )
    summary = f"score {result.overall:.1f}, worst plausible {stress.robustness.worst_plausible:.1f}"

    recorded = await recorded_outcomes(
        session, scenario_id=scenario_id, region_names={r.pcode: r.name for r in facts.regions}
    )
    if recorded.available:
        year = await event_year_for(session, scenario_id)
        review = build_after_action(
            slug,
            name,
            year,
            predictions_from_inputs(inputs),
            recorded.districts,
            recorded.source or "unknown",
        )
        lessons = await generate_lessons(review, Settings(llm_enabled=False))
        session.add(
            AfterAction(
                scenario_id=scenario_id,
                playbook_id=playbook.id,
                event_year=year,
                generator=lessons.generator,
                model=None,
                result=review.model_dump(mode="json"),
                lessons=lessons.model_dump(mode="json"),
            )
        )
        summary += f", {review.strategy_impact.impact_captured_pct}% of recorded impact covered"
    return summary


async def _run() -> dict[str, str]:
    out: dict[str, str] = {}
    async with SessionLocal() as session:
        rows = (await session.execute(text("SELECT id, slug FROM scenario ORDER BY id"))).all()
        for scenario_id, slug in rows:
            facts = await scenario_facts(session, scenario_id)
            if not facts.regions:
                continue
            for plan in _PLANS:
                out[f"{slug} / {plan[0]}"] = await _upsert_plan(
                    session, scenario_id, slug, facts, plan
                )
        if not out:
            raise RuntimeError("No scenario is loaded. Run `just data-load-all` first.")
        await session.commit()
    return out


def seed_demo() -> dict[str, str]:
    """Create or refresh the showcase playbooks; return a summary per plan."""
    return asyncio.run(_run())
