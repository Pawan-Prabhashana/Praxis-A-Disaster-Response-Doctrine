"""District risk outlook endpoints: live forecast, historical replay, model card."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from anyio import to_thread
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.caching import FORECAST, REFERENCE
from app.api.geojson import feature_collection
from app.db.session import get_session
from app.ml.replay import OutsideRecordError
from app.schemas.risk import AnalogResponse, ModelCard, ReplayBounds, RiskOutlook
from app.services.risk.outlook import (
    MAX_REPLAY_DAYS,
    OutlookUnavailableError,
    bounds,
    live_outlook,
    model_card,
    outlook_analogs,
    replay_analogs,
    replay_outlook,
)

router = APIRouter(prefix="/risk", tags=["risk"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
_DISTRICT_TOLERANCE_DEG = 0.004


async def _live(session: AsyncSession) -> RiskOutlook:
    try:
        return await live_outlook.get(session)
    except OutlookUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=f"No live risk outlook is available right now: {exc}"
        ) from exc


@router.get(
    "/outlook",
    response_model=RiskOutlook,
    summary="Seven-day district risk outlook",
    dependencies=[FORECAST],
)
async def outlook(session: SessionDep) -> RiskOutlook:
    """Flood and landslide impact probability per district, from the ECMWF ensemble.

    Falls back to the last issued outlook, marked ``stale``, if the weather
    provider is unavailable."""
    return await _live(session)


@router.get(
    "/analogs",
    response_model=AnalogResponse,
    summary="Past storms like the coming one",
    dependencies=[FORECAST],
)
async def analogs(session: SessionDep) -> AnalogResponse:
    current = await _live(session)
    return await to_thread.run_sync(outlook_analogs, current)


@router.get(
    "/replay/bounds",
    response_model=ReplayBounds,
    summary="Dates that can be replayed",
    dependencies=[REFERENCE],
)
async def replay_range() -> ReplayBounds:
    return bounds()


@router.get(
    "/replay", response_model=RiskOutlook, summary="Replay past days", dependencies=[REFERENCE]
)
async def replay(
    start: Annotated[date, Query(description="First day (inclusive).")],
    end: Annotated[date, Query(description="Last day (inclusive).")],
) -> RiskOutlook:
    """Model output for past days beside the losses then recorded. Never uses a
    model that trained on the days being replayed."""
    if (end - start).days >= MAX_REPLAY_DAYS:
        raise HTTPException(422, f"A replay covers at most {MAX_REPLAY_DAYS} days")
    try:
        return await to_thread.run_sync(replay_outlook, start, end)
    except OutsideRecordError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/replay/analogs",
    response_model=AnalogResponse,
    summary="Past storms like a past day",
    dependencies=[REFERENCE],
)
async def past_analogs(day: Annotated[date, Query()]) -> AnalogResponse:
    try:
        return await to_thread.run_sync(replay_analogs, day)
    except KeyError as exc:
        raise HTTPException(422, "Day is outside the rainfall record") from exc


@router.get(
    "/model",
    response_model=ModelCard,
    summary="Model card and validation results",
    dependencies=[REFERENCE],
)
async def model() -> ModelCard:
    return model_card()


@router.get("/districts", summary="District boundaries (GeoJSON)", dependencies=[REFERENCE])
async def districts(session: SessionDep) -> dict[str, Any]:
    return await feature_collection(
        session,
        """
        SELECT jsonb_build_object(
            'type', 'Feature',
            'geometry', ST_AsGeoJSON(ST_SimplifyPreserveTopology(a.geom, :tol), 4)::jsonb,
            'properties', jsonb_build_object(
                'pcode', a.pcode, 'name_en', a.name_en, 'name_si', a.name_si, 'name_ta', a.name_ta
            )
        ) AS feature
        FROM admin_region a WHERE a.level = 2
        """,
        {"tol": _DISTRICT_TOLERANCE_DEG},
    )
