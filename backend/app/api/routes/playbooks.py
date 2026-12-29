"""Playbook CRUD, scoring, and default-suggestion endpoints."""

from __future__ import annotations

import secrets
from functools import partial
from typing import Annotated

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.models.playbook import Playbook
from app.models.stress_run import StressRun
from app.schemas.playbook import (
    LeverSet,
    PlaybookCreate,
    PlaybookRead,
    PlaybookUpdate,
    RegionContext,
    SheltersInRegions,
)
from app.schemas.stress import StressRunRead, StressTestRequest
from app.services.scoring.core import score
from app.services.scoring.defaults import default_levers, suggest_default_levers
from app.services.scoring.gather import (
    gather_scoring_inputs,
    region_context,
    scenario_facts,
    shelters_in_regions,
)
from app.services.scoring.models import ScoreResult
from app.services.scoring.optimize import OptimizeRequest, OptimizeResult, optimize
from app.services.scoring.stress import StressResult, run_stress_test
from app.services.scoring.uncertainty import UncertaintyConfig, default_uncertainty_config

_MAX_SHELTER_ACTIVATION = 500
_MAX_SEED = 2_147_483_647
# A search takes seconds of CPU; run at most two at once.
_SEARCH_LIMIT = CapacityLimiter(2)

router = APIRouter(prefix="/scenarios/{slug}", tags=["playbooks"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _scenario_id(slug: str, session: AsyncSession) -> int:
    row = (
        await session.execute(text("SELECT id FROM scenario WHERE slug = :slug"), {"slug": slug})
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Scenario '{slug}' not found")
    return int(row[0])


async def _score_levers(session: AsyncSession, scenario_id: int, levers: LeverSet) -> ScoreResult:
    inputs = await gather_scoring_inputs(session, scenario_id=scenario_id, levers=levers)
    return score(inputs)


def _to_read(pb: Playbook, slug: str) -> PlaybookRead:
    return PlaybookRead(
        id=pb.id,
        scenario_slug=slug,
        name=pb.name,
        description=pb.description,
        levers=LeverSet.model_validate(pb.levers),
        score_result=ScoreResult.model_validate(pb.score_result) if pb.score_result else None,
        created_at=pb.created_at,
        updated_at=pb.updated_at,
    )


async def _get_playbook(session: AsyncSession, scenario_id: int, playbook_id: int) -> Playbook:
    pb = await session.get(Playbook, playbook_id)
    if pb is None or pb.scenario_id != scenario_id:
        raise HTTPException(status_code=404, detail=f"Playbook {playbook_id} not found")
    return pb


@router.get("/playbook-defaults", response_model=LeverSet, summary="Suggested starting levers")
async def playbook_defaults(slug: str, session: SessionDep) -> LeverSet:
    scenario_id = await _scenario_id(slug, session)
    return await suggest_default_levers(session, scenario_id=scenario_id)


@router.get(
    "/playbook-context",
    response_model=list[RegionContext],
    summary="Candidate priority regions with population + at-risk",
)
async def playbook_context(slug: str, session: SessionDep) -> list[RegionContext]:
    scenario_id = await _scenario_id(slug, session)
    return await region_context(session, scenario_id=scenario_id)


@router.get(
    "/shelters-in-regions",
    response_model=SheltersInRegions,
    summary="Suggested shelters within the given regions, shared by need",
)
async def shelters_in_regions_endpoint(
    slug: str, session: SessionDep, pcodes: str = "", limit: int = _MAX_SHELTER_ACTIVATION
) -> SheltersInRegions:
    scenario_id = await _scenario_id(slug, session)
    codes = [c for c in (p.strip() for p in pcodes.split(",")) if c]
    return await shelters_in_regions(
        session,
        scenario_id=scenario_id,
        pcodes=codes,
        limit=max(0, min(limit, _MAX_SHELTER_ACTIVATION)),
    )


@router.post(
    "/playbooks/preview-score",
    response_model=ScoreResult,
    summary="Score a lever set without saving (live preview)",
)
async def preview_score(slug: str, levers: LeverSet, session: SessionDep) -> ScoreResult:
    scenario_id = await _scenario_id(slug, session)
    return await _score_levers(session, scenario_id, levers)


@router.post(
    "/playbooks/optimize",
    response_model=OptimizeResult,
    summary="Search for robust strategies within a resource budget",
)
async def optimize_playbooks(
    slug: str, payload: OptimizeRequest, session: SessionDep
) -> OptimizeResult:
    """Multi-objective search (NSGA-II): worst-plausible score against effort.
    Deterministic for a given seed. Nothing is saved."""
    facts = await scenario_facts(session, await _scenario_id(slug, session))
    if not facts.regions:
        raise HTTPException(409, "This scenario has no exposure data loaded")
    config = default_uncertainty_config()
    config.target_score = payload.target_score
    return await to_thread.run_sync(
        optimize, facts, payload, config, default_levers(facts), limiter=_SEARCH_LIMIT
    )


@router.get("/playbooks", response_model=list[PlaybookRead], summary="List playbooks")
async def list_playbooks(slug: str, session: SessionDep) -> list[PlaybookRead]:
    scenario_id = await _scenario_id(slug, session)
    rows = (
        (
            await session.execute(
                select(Playbook)
                .where(Playbook.scenario_id == scenario_id)
                .order_by(Playbook.created_at)
            )
        )
        .scalars()
        .all()
    )
    return [_to_read(pb, slug) for pb in rows]


@router.post(
    "/playbooks",
    response_model=PlaybookRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a playbook (scores on write)",
)
async def create_playbook(slug: str, payload: PlaybookCreate, session: SessionDep) -> PlaybookRead:
    scenario_id = await _scenario_id(slug, session)
    result = await _score_levers(session, scenario_id, payload.levers)
    pb = Playbook(
        scenario_id=scenario_id,
        name=payload.name,
        description=payload.description,
        levers=payload.levers.model_dump(mode="json"),
        score_result=result.model_dump(mode="json"),
    )
    session.add(pb)
    await session.commit()
    await session.refresh(pb)
    return _to_read(pb, slug)


@router.get("/playbooks/{playbook_id}", response_model=PlaybookRead, summary="Get a playbook")
async def get_playbook(slug: str, playbook_id: int, session: SessionDep) -> PlaybookRead:
    scenario_id = await _scenario_id(slug, session)
    pb = await _get_playbook(session, scenario_id, playbook_id)
    return _to_read(pb, slug)


@router.put("/playbooks/{playbook_id}", response_model=PlaybookRead, summary="Update a playbook")
async def update_playbook(
    slug: str, playbook_id: int, payload: PlaybookUpdate, session: SessionDep
) -> PlaybookRead:
    scenario_id = await _scenario_id(slug, session)
    pb = await _get_playbook(session, scenario_id, playbook_id)
    if payload.name is not None:
        pb.name = payload.name
    if payload.description is not None:
        pb.description = payload.description
    if payload.levers is not None:
        pb.levers = payload.levers.model_dump(mode="json")
        result = await _score_levers(session, scenario_id, payload.levers)
        pb.score_result = result.model_dump(mode="json")
    await session.commit()
    await session.refresh(pb)
    return _to_read(pb, slug)


@router.delete(
    "/playbooks/{playbook_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a playbook",
)
async def delete_playbook(slug: str, playbook_id: int, session: SessionDep) -> Response:
    scenario_id = await _scenario_id(slug, session)
    pb = await _get_playbook(session, scenario_id, playbook_id)
    await session.delete(pb)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/playbooks/{playbook_id}/score",
    response_model=ScoreResult,
    summary="Recompute and cache a playbook's scorecard",
)
async def score_playbook(slug: str, playbook_id: int, session: SessionDep) -> ScoreResult:
    scenario_id = await _scenario_id(slug, session)
    pb = await _get_playbook(session, scenario_id, playbook_id)
    result = await _score_levers(session, scenario_id, LeverSet.model_validate(pb.levers))
    pb.score_result = result.model_dump(mode="json")
    await session.commit()
    return result


# --- Stress-testing (Phase 5) ----------------------------------------------
@router.get(
    "/uncertainty-defaults",
    response_model=UncertaintyConfig,
    summary="Default uncertainty config (each param's class + basis)",
)
async def uncertainty_defaults(slug: str, session: SessionDep) -> UncertaintyConfig:
    await _scenario_id(slug, session)
    return default_uncertainty_config()


def _stress_run_read(run: StressRun, slug: str) -> StressRunRead:
    return StressRunRead(
        id=run.id,
        playbook_id=run.playbook_id,
        scenario_slug=slug,
        n_iterations=run.n_iterations,
        seed=run.seed,
        created_at=run.created_at,
        result=StressResult.model_validate(run.result),
    )


@router.post(
    "/playbooks/{playbook_id}/stress-test",
    response_model=StressRunRead,
    status_code=status.HTTP_201_CREATED,
    summary="Run a seeded Monte Carlo stress-test (modeled uncertainty)",
)
async def stress_test(
    slug: str, playbook_id: int, payload: StressTestRequest, session: SessionDep
) -> StressRunRead:
    scenario_id = await _scenario_id(slug, session)
    pb = await _get_playbook(session, scenario_id, playbook_id)

    config = payload.config or default_uncertainty_config()
    seed = payload.seed if payload.seed is not None else secrets.randbelow(_MAX_SEED)

    # Gather (DB) once, then run the CPU-bound Monte Carlo off the event loop so
    # concurrent requests are never blocked. The inner loop is pure/deterministic.
    base = await gather_scoring_inputs(
        session, scenario_id=scenario_id, levers=LeverSet.model_validate(pb.levers)
    )
    result = await to_thread.run_sync(
        partial(run_stress_test, base, config, n_iterations=payload.n_iterations, seed=seed)
    )

    run = StressRun(
        scenario_id=scenario_id,
        playbook_id=pb.id,
        n_iterations=payload.n_iterations,
        seed=seed,
        config=config.model_dump(mode="json"),
        result=result.model_dump(mode="json"),
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return _stress_run_read(run, slug)


@router.get(
    "/playbooks/{playbook_id}/stress-runs",
    response_model=list[StressRunRead],
    summary="List a playbook's stress-test runs (newest first)",
)
async def list_stress_runs(slug: str, playbook_id: int, session: SessionDep) -> list[StressRunRead]:
    scenario_id = await _scenario_id(slug, session)
    await _get_playbook(session, scenario_id, playbook_id)
    rows = (
        (
            await session.execute(
                select(StressRun)
                .where(StressRun.playbook_id == playbook_id)
                .order_by(StressRun.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_stress_run_read(run, slug) for run in rows]


@router.get(
    "/playbooks/{playbook_id}/stress-runs/{run_id}",
    response_model=StressRunRead,
    summary="Get one stress-test run",
)
async def get_stress_run(
    slug: str, playbook_id: int, run_id: int, session: SessionDep
) -> StressRunRead:
    scenario_id = await _scenario_id(slug, session)
    await _get_playbook(session, scenario_id, playbook_id)
    run = await session.get(StressRun, run_id)
    if run is None or run.playbook_id != playbook_id:
        raise HTTPException(status_code=404, detail=f"Stress run {run_id} not found")
    return _stress_run_read(run, slug)
