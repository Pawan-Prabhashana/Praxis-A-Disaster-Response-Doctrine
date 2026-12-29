"""Fetch recent and forecast rainfall for every district.

History and forecast come from separate Open-Meteo services with separate limits,
so either can fail without taking the outlook down: the forecast prefers the
51-member ECMWF ensemble and falls back to the deterministic run; the history
prefers the forecast service's own past days and falls back to the archive.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

import httpx
import numpy as np

from app.core.logging import get_logger
from app.etl.http import USER_AGENT
from app.etl.openmeteo import ARCHIVE_API, ENSEMBLE_API, WEATHER_API
from app.ml.dataset import RAIN_POINTS_FILE, day_axis, load_districts
from app.ml.features import WARMUP_DAYS

_log = get_logger("praxis.risk.rainfall")

FORECAST_DAYS = 7
HISTORY_DAYS = WARMUP_DAYS
_TIMEZONE = "Asia/Colombo"
_TIMEOUT = 25.0
# Ensemble totals carry rounding artefacts down to about -0.2 mm; those become 0.
_MIN_PLAUSIBLE_MM = -1.0
_MAX_PLAUSIBLE_MM = 1000.0


class RainfallUnavailableError(RuntimeError):
    """No provider returned a complete rainfall window."""


@dataclass(frozen=True)
class RainWindow:
    """``HISTORY_DAYS`` observed days followed by ``FORECAST_DAYS`` forecast days."""

    dates: np.ndarray  # datetime64[D], (H + F,)
    mean: np.ndarray  # (M, H + F, D) per ensemble member
    peak: np.ndarray  # (M, H + F, D)
    source: str

    @property
    def members(self) -> int:
        return self.mean.shape[0]


@dataclass(frozen=True)
class _Points:
    lat: list[float]
    lon: list[float]
    weights: np.ndarray  # (D, P); each row sums to 1

    def params(self) -> dict[str, str]:
        return {
            "latitude": ",".join(f"{v:.3f}" for v in self.lat),
            "longitude": ",".join(f"{v:.3f}" for v in self.lon),
            "daily": "precipitation_sum",
            "timezone": _TIMEZONE,
        }

    def to_districts(self, rain: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(..., P) point rain to (..., D) weighted mean and wettest point."""
        peak = np.stack([rain[..., w > 0].max(axis=-1) for w in self.weights], axis=-1)
        return rain @ self.weights.T, peak


@lru_cache(maxsize=1)
def load_points() -> _Points:
    """The sampling points chosen when the training data was built."""
    row = {d.pcode: i for i, d in enumerate(load_districts())}
    with RAIN_POINTS_FILE.open(newline="", encoding="utf-8") as fh:
        records = list(csv.DictReader(fh))
    index: dict[tuple[float, float], int] = {}
    for r in records:
        index.setdefault((float(r["lat"]), float(r["lon"])), len(index))
    weights = np.zeros((len(row), len(index)))
    for r in records:
        weights[row[r["pcode"]], index[float(r["lat"]), float(r["lon"])]] = float(r["weight"])
    return _Points([k[0] for k in index], [k[1] for k in index], weights)


async def _get(client: httpx.AsyncClient, url: str, params: dict[str, Any]) -> list[dict]:
    response = await client.get(url, params=params)
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, list) else [payload]


def parse_daily(
    payload: list[dict], points: int, first: date, days: int, *, members: bool
) -> np.ndarray:
    """Turn a multi-location payload into (M, days, P), or raise ``ValueError``.

    Missing days, missing members and implausible totals all raise: a silent zero
    here would read as "no rain" and hide a storm.
    """
    if len(payload) != points:
        raise ValueError(f"expected {points} locations, got {len(payload)}")
    wanted = [(first + timedelta(days=i)).isoformat() for i in range(days)]
    columns = []
    for location in payload:
        daily = location["daily"]
        position = {d: i for i, d in enumerate(daily["time"])}
        rows = [position[d] for d in wanted] if set(wanted) <= set(position) else None
        if rows is None:
            raise ValueError("payload does not cover the requested dates")
        keys = ["precipitation_sum"]
        if members:
            keys += sorted(k for k in daily if k.startswith("precipitation_sum_member"))
        columns.append(np.array([[daily[k][i] for i in rows] for k in keys], dtype="float64"))
    if len({c.shape for c in columns}) != 1:
        raise ValueError("locations returned different member counts")
    rain = np.stack(columns, axis=-1)
    if np.isnan(rain).any():
        raise ValueError("payload has missing rainfall values")
    if (rain < _MIN_PLAUSIBLE_MM).any() or (rain > _MAX_PLAUSIBLE_MM).any():
        raise ValueError("payload has implausible rainfall values")
    return np.maximum(rain, 0.0)


async def fetch_window(today: date) -> RainWindow:
    """History up to yesterday plus the forecast from today."""
    points = load_points()
    n = len(points.lat)
    base = points.params()
    start = today - timedelta(days=HISTORY_DAYS)
    yesterday = today - timedelta(days=1)

    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=_TIMEOUT, follow_redirects=True
    ) as client:

        async def attempt(label: str, url: str, extra: dict[str, Any], **shape: Any):
            try:
                return parse_daily(await _get(client, url, {**base, **extra}), n, **shape)
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                _log.warning("risk.provider_failed", provider=label, detail=str(exc)[:200])
                return None

        history = {"first": start, "days": HISTORY_DAYS, "members": False}
        ahead = {"first": today, "days": FORECAST_DAYS}
        run = {"past_days": HISTORY_DAYS, "forecast_days": FORECAST_DAYS}
        combined = await attempt(
            "forecast",
            WEATHER_API,
            run,
            first=start,
            days=HISTORY_DAYS + FORECAST_DAYS,
            members=False,
        )
        past = combined[:, :HISTORY_DAYS] if combined is not None else None
        if past is None:
            span = {"start_date": start.isoformat(), "end_date": yesterday.isoformat()}
            past = await attempt("archive", ARCHIVE_API, span, **history)
        if past is None:
            raise RainfallUnavailableError("no provider returned recent rainfall")

        source = "ECMWF ensemble via Open-Meteo"
        future = await attempt(
            "ensemble",
            ENSEMBLE_API,
            {"models": "ecmwf_ifs025_ensemble", "forecast_days": FORECAST_DAYS},
            **ahead,
            members=True,
        )
        if future is None and combined is not None:
            source = "Deterministic forecast via Open-Meteo (ensemble unavailable)"
            future = combined[:, HISTORY_DAYS:]
        if future is None:
            raise RainfallUnavailableError("no provider returned a rainfall forecast")

    rain = np.concatenate([np.repeat(past, len(future), axis=0), future], axis=1)
    mean, peak = points.to_districts(rain)
    return RainWindow(day_axis(start, rain.shape[1]), mean, peak, source)
