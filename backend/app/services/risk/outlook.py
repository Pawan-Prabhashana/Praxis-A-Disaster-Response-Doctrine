"""Turn rainfall into a district outlook: live, replayed, and by analogy."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.ingest.reference import read_report
from app.ml.dataset import HORIZON_DAYS, load_impacts, load_rainfall
from app.ml.features import WARMUP_DAYS, rolling_sum
from app.ml.model import HAZARDS, TIERS, HazardScore, RiskModel, load_model
from app.ml.replay import replay, replay_bounds
from app.models.risk_snapshot import RiskSnapshot
from app.schemas.risk import (
    Analog,
    AnalogResponse,
    DistrictDay,
    DistrictOutlook,
    Driver,
    HazardRisk,
    ModelCard,
    RecordedLoss,
    ReplayBounds,
    RiskOutlook,
)
from app.services.risk.rainfall import (
    FORECAST_DAYS,
    HISTORY_DAYS,
    RainfallUnavailableError,
    RainWindow,
    fetch_window,
)

_log = get_logger("praxis.risk.outlook")

_TTL_S = 3 * 3600  # the ensemble updates every six hours
_RETRY_AFTER_FAILURE_S = 300
MAX_REPLAY_DAYS = 14
_SRI_LANKA = ZoneInfo("Asia/Colombo")

_DITWAH = (date(2025, 11, 22), date(2025, 12, 7))
_DITWAH_REPORT = "ditwah_2025_dmc_sitrep.csv"
_LOSS_RECORD_END = date(2019, 12, 31)

NOTABLE_EVENTS = [
    {"key": "ditwah", "name": "Cyclone Ditwah", "start": "2025-11-25", "end": "2025-12-01"},
    {"key": "monsoon-2024", "name": "June 2024 floods", "start": "2024-05-31", "end": "2024-06-05"},
    {"key": "monsoon-2017", "name": "May 2017 floods", "start": "2017-05-23", "end": "2017-05-29"},
    {"key": "roanu", "name": "Cyclone Roanu", "start": "2016-05-14", "end": "2016-05-20"},
]

LIMITATIONS = [
    "Skill is measured with observed rainfall. A live outlook also inherits the weather "
    "forecast's own error, which grows with lead time.",
    "Labels come from reported losses. Under-reported districts look safer than they are, and "
    "the record ends in 2019.",
    "Most alerts are false alarms: even the top 1% of district-days are followed by a material "
    "impact only about one time in four for floods and one in ten for landslides.",
    "A district is one number. It cannot say which slope or which street.",
    "Rainfall is averaged over roughly 25 km cells, so short local cloudbursts are smoothed out.",
    "The landslide model over-predicts in its highest probability band, where data are few.",
]


class OutlookUnavailableError(RuntimeError):
    """No live outlook can be computed and none was ever stored."""


def _risk(
    model: RiskModel, hazard: str, p: float, low: float | None = None, high: float | None = None
) -> HazardRisk:
    return HazardRisk(
        probability=round(p, 4),
        low=None if low is None else round(low, 4),
        high=None if high is None else round(high, 4),
        tier=model.tier(hazard, p),  # type: ignore[arg-type]
    )


def _drivers(scores: dict[str, HazardScore], hazard: str, t: int, j: int) -> list[Driver]:
    """The leading hazard's drivers, relative to that district's average outlook."""
    parts = [
        Driver(key=k, contribution=round(float(v[t, j]), 3))
        for k, v in scores[hazard].drivers.items()
    ]
    return sorted(parts, key=lambda d: -abs(d.contribution))


def assemble(
    model: RiskModel,
    dates: list[date],
    rain: np.ndarray,
    scores: dict[str, HazardScore],
    bands: dict[str, tuple[np.ndarray, np.ndarray]] | None = None,
    rain_band: tuple[np.ndarray, np.ndarray] | None = None,
) -> list[DistrictOutlook]:
    """Build per-district outlooks, most severe first. Arrays are (days, districts)."""
    out = []
    for j, district in enumerate(model.districts):
        days = []
        for t, day in enumerate(dates):
            hazards = {
                h: _risk(
                    model,
                    h,
                    float(scores[h].probability[t, j]),
                    float(bands[h][0][t, j]) if bands else None,
                    float(bands[h][1][t, j]) if bands else None,
                )
                for h in HAZARDS
            }
            days.append(
                DistrictDay(
                    date=day,
                    rain_mm=round(float(rain[t, j]), 1),
                    rain_low=round(float(rain_band[0][t, j]), 1) if rain_band else None,
                    rain_high=round(float(rain_band[1][t, j]), 1) if rain_band else None,
                    **hazards,
                )
            )
        # Tiers are comparable across hazards; raw probabilities are not, because
        # landslides are rarer. Rank by tier first, then probability.
        t, hazard = max(
            ((t, h) for t in range(len(dates)) for h in HAZARDS),
            key=lambda th: (
                TIERS.index(getattr(days[th[0]], th[1]).tier),
                getattr(days[th[0]], th[1]).probability,
            ),
        )
        peak = getattr(days[t], hazard)
        out.append(
            DistrictOutlook(
                pcode=district.pcode,
                name=district.name,
                tier=peak.tier,
                leading_hazard=hazard,  # type: ignore[arg-type]
                peak_date=dates[t],
                peak_probability=peak.probability,
                drivers=_drivers(scores, hazard, t, j),
                days=days,
            )
        )
    return sorted(out, key=lambda d: (-TIERS.index(d.tier), -d.peak_probability, d.pcode))


def score_window(window: RainWindow, model: RiskModel) -> RiskOutlook:
    """Score every ensemble member, then average.

    Averaging probabilities over members folds the forecast's uncertainty into the
    risk itself; the 5th and 95th percentiles show how much the members disagree.
    """
    runs = [
        model.score(window.dates, window.mean[m], window.peak[m]) for m in range(window.members)
    ]
    stacked = {h: np.stack([r[h].probability for r in runs]) for h in HAZARDS}
    scores = {
        h: HazardScore(
            stacked[h].mean(axis=0),
            {k: np.mean([r[h].drivers[k] for r in runs], axis=0) for k in runs[0][h].drivers},
        )
        for h in HAZARDS
    }
    ahead = window.mean[:, HISTORY_DAYS:]
    is_ensemble = window.members > 1
    dates = [d.astype(date) for d in window.dates[HISTORY_DAYS:]]
    return RiskOutlook(
        mode="live",
        issued_at=datetime.now(UTC),
        dates=dates,
        districts=assemble(
            model,
            dates,
            ahead.mean(axis=0),
            scores,
            {h: tuple(np.quantile(stacked[h], [0.05, 0.95], axis=0)) for h in HAZARDS}
            if is_ensemble
            else None,
            tuple(np.quantile(ahead, [0.05, 0.95], axis=0)) if is_ensemble else None,
        ),
        model_version=model.version,
        horizon_days=HORIZON_DAYS,
        ensemble_members=window.members if is_ensemble else None,
        source=window.source,
    )


class LiveOutlook:
    """Caches the live outlook and falls back to the last stored one."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._current: RiskOutlook | None = None
        self._refresh_at = 0.0

    async def get(self, session: AsyncSession) -> RiskOutlook:
        """The current outlook; refreshed at most every few hours."""
        if self._current is not None and time.monotonic() < self._refresh_at:
            return self._current
        async with self._lock:
            if self._current is not None and time.monotonic() < self._refresh_at:
                return self._current
            try:
                window = await fetch_window(datetime.now(_SRI_LANKA).date())
                fresh = await asyncio.to_thread(score_window, window, load_model())
            except RainfallUnavailableError as exc:
                return await self._fall_back(session, str(exc))
            self._current, self._refresh_at = fresh, time.monotonic() + _TTL_S
            await self._store(session, fresh)
            return fresh

    async def _store(self, session: AsyncSession, outlook: RiskOutlook) -> None:
        try:
            session.add(
                RiskSnapshot(issued_at=outlook.issued_at, payload=outlook.model_dump(mode="json"))
            )
            await session.commit()
        except SQLAlchemyError as exc:
            await session.rollback()
            _log.warning("risk.snapshot_not_stored", error=str(exc))

    async def _fall_back(self, session: AsyncSession, reason: str) -> RiskOutlook:
        previous = self._current
        if previous is None:
            row = (
                await session.execute(
                    select(RiskSnapshot).order_by(RiskSnapshot.issued_at.desc()).limit(1)
                )
            ).scalar_one_or_none()
            previous = RiskOutlook.model_validate(row.payload) if row is not None else None
        if previous is None:
            raise OutlookUnavailableError(reason)
        self._current = previous.model_copy(
            update={
                "stale": True,
                "stale_reason": "The weather provider is unavailable, so this is the last "
                "outlook issued. Conditions may have changed.",
            }
        )
        self._refresh_at = time.monotonic() + _RETRY_AFTER_FAILURE_S
        return self._current


live_outlook = LiveOutlook()


def _recorded(start: date, end: date) -> tuple[list[RecordedLoss], str | None]:
    """Losses recorded in the window, worst first, and their source."""
    names = {d.pcode: d.name for d in load_model().districts}
    totals: dict[str, list[int]] = {}
    source = None
    if start <= _DITWAH[1] and end >= _DITWAH[0]:
        source = "DMC situation report, 10 December 2025"
        for row in read_report(_DITWAH_REPORT):
            totals[row["pcode"]] = [row["deaths"], row["missing"], row["affected"]]
    elif end <= _LOSS_RECORD_END:
        source = "DesInventar Sri Lanka"
        for i in load_impacts():
            if start <= i.day <= end and i.hazard != "wind":
                entry = totals.setdefault(i.pcode, [0, 0, 0])
                for k, value in enumerate((i.deaths, i.missing, i.affected)):
                    entry[k] += value
    losses = [
        RecordedLoss(pcode=p, name=names[p], deaths=v[0], missing=v[1], affected=v[2])
        for p, v in totals.items()
        if any(v)
    ]
    return sorted(losses, key=lambda r: (-(r.deaths + r.missing), -r.affected)), source


def replay_outlook(start: date, end: date) -> RiskOutlook:
    """What the model says about past days, beside what was then recorded."""
    past = replay(start, end)
    model = load_model()
    recorded, source = _recorded(start, end)
    return RiskOutlook(
        mode="replay",
        issued_at=datetime.combine(end, datetime.min.time(), tzinfo=UTC),
        dates=past.dates,
        districts=assemble(model, past.dates, past.rain, past.scores),
        model_version=model.version,
        horizon_days=HORIZON_DAYS,
        source="Observed satellite rainfall (CHIRPS v2.0), not a forecast",
        out_of_fold=past.out_of_fold,
        recorded=recorded,
        recorded_source=source,
    )


def bounds() -> ReplayBounds:
    """What can be replayed."""
    first, last = replay_bounds()
    return ReplayBounds(first=first, last=last, events=NOTABLE_EVENTS)


def _loss_by_day() -> dict[date, dict[str, tuple[int, int]]]:
    out: dict[date, dict[str, tuple[int, int]]] = {}
    for i in load_impacts():
        if i.hazard == "wind":
            continue
        deaths, affected = out.setdefault(i.day, {}).get(i.pcode, (0, 0))
        out[i.day][i.pcode] = (deaths + i.deaths + i.missing, affected + i.affected)
    return out


def find_analogs(three_day_rain: np.ndarray, reference: date, limit: int = 5) -> AnalogResponse:
    """Past storms whose three-day rainfall map looks most like this one.

    Distance is taken on square-root rainfall so that neither one drenched
    district nor many damp ones dominate. Storms are kept two weeks apart.
    """
    record = load_rainfall()
    model = load_model()
    last = record.index_of(_LOSS_RECORD_END)
    maps = np.sqrt(np.maximum(rolling_sum(record.mean[: last + 1], 3), 0))
    target = np.sqrt(np.maximum(three_day_rain, 0))
    distance = np.sqrt(((maps - target) ** 2).mean(axis=1))
    distance[:WARMUP_DAYS] = np.inf
    here = (np.datetime64(reference, "D") - record.dates[0]).astype(int)
    spread = float(np.sqrt((target**2).mean())) or 1.0
    losses = _loss_by_day()
    names = {d.pcode: d.name for d in model.districts}

    analogs: list[Analog] = []
    blocked = np.abs(np.arange(len(distance)) - here) <= 30
    while len(analogs) < limit:
        candidate = int(np.where(blocked, np.inf, distance).argmin())
        if blocked[candidate] or not np.isfinite(distance[candidate]):
            break
        day = record.dates[candidate].astype(date)
        window: dict[str, tuple[int, int]] = {}
        for offset in range(-2, HORIZON_DAYS + 1):
            for pcode, (dead, hit) in losses.get(day + timedelta(days=offset), {}).items():
                d0, a0 = window.get(pcode, (0, 0))
                window[pcode] = (d0 + dead, a0 + hit)
        worst = sorted(window, key=lambda p: (-window[p][0], -window[p][1]))[:3]
        analogs.append(
            Analog(
                date=day,
                similarity=round(max(0.0, 1 - float(distance[candidate]) / spread), 3),
                island_rain_mm=round(float((maps[candidate] ** 2).mean()), 1),
                deaths=sum(v[0] for v in window.values()),
                affected=sum(v[1] for v in window.values()),
                worst_districts=[names[p] for p in worst],
            )
        )
        blocked |= np.abs(np.arange(len(distance)) - candidate) <= 14
    return AnalogResponse(reference_date=reference, analogs=analogs)


def replay_analogs(day: date) -> AnalogResponse:
    """Analogs for a past day's observed rainfall."""
    record = load_rainfall()
    i = record.index_of(day)
    return find_analogs(record.mean[max(0, i - 2) : i + 1].sum(axis=0), day)


def outlook_analogs(outlook: RiskOutlook) -> AnalogResponse:
    """Analogs for the wettest three days of a live outlook."""
    order = {d.pcode: j for j, d in enumerate(load_model().districts)}
    rain = np.zeros((len(outlook.dates), len(order)))
    for district in outlook.districts:
        rain[:, order[district.pcode]] = [d.rain_mm for d in district.days]
    totals = rolling_sum(rain, 3)
    t = int(totals.sum(axis=1).argmax())
    return find_analogs(totals[t], outlook.dates[t])


def model_card() -> ModelCard:
    """The published facts about the shipped model."""
    spec = load_model().spec
    return ModelCard(
        version=spec["version"],
        trained_on=spec["trained_on"],
        horizon_days=spec["horizon_days"],
        tier_thresholds={h: spec[h]["tier_thresholds"] for h in HAZARDS},
        evaluation=spec["evaluation"],
        limitations=LIMITATIONS,
    )


__all__ = ["FORECAST_DAYS", "MAX_REPLAY_DAYS", "live_outlook"]
