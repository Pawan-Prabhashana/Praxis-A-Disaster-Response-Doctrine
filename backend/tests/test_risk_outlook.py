"""Live outlook: provider fallbacks, payload checks, and staleness."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
import respx

from app.etl.openmeteo import ARCHIVE_API, ENSEMBLE_API, WEATHER_API
from app.ml.dataset import day_axis
from app.ml.model import load_model
from app.services.risk import outlook as service
from app.services.risk.outlook import LiveOutlook, OutlookUnavailableError, score_window
from app.services.risk.rainfall import (
    FORECAST_DAYS,
    HISTORY_DAYS,
    RainfallUnavailableError,
    RainWindow,
    fetch_window,
    load_points,
    parse_daily,
)

_TODAY = date(2026, 6, 1)


def _payload(first: date, days: int, mm: float, members: int = 0) -> list[dict]:
    time = [(first + timedelta(days=i)).isoformat() for i in range(days)]
    daily: dict[str, list] = {"time": time, "precipitation_sum": [mm] * days}
    for m in range(1, members + 1):
        daily[f"precipitation_sum_member{m:02d}"] = [mm + m] * days
    return [{"daily": daily} for _ in load_points().lat]


def _ok(payload: list[dict]) -> httpx.Response:
    return httpx.Response(200, json=payload)


def _combined() -> list[dict]:
    return _payload(_TODAY - timedelta(days=HISTORY_DAYS), HISTORY_DAYS + FORECAST_DAYS, 4.0)


def test_every_district_has_sampling_points() -> None:
    points = load_points()
    assert points.weights.shape == (25, len(points.lat))
    assert np.allclose(points.weights.sum(axis=1), 1, atol=1e-3)
    mean, peak = points.to_districts(np.full((2, len(points.lat)), 7.0))
    assert np.allclose(mean, 7, atol=0.01)
    assert (peak == 7).all()


@respx.mock
async def test_ensemble_window_joins_history_and_forecast() -> None:
    respx.get(WEATHER_API).mock(return_value=_ok(_combined()))
    respx.get(ENSEMBLE_API).mock(return_value=_ok(_payload(_TODAY, FORECAST_DAYS, 10.0, 2)))
    window = await fetch_window(_TODAY)
    assert window.members == 3
    assert window.mean.shape == (3, HISTORY_DAYS + FORECAST_DAYS, 25)
    assert np.allclose(window.mean[:, HISTORY_DAYS - 1], 4, atol=0.01)
    assert np.allclose(window.mean[:, HISTORY_DAYS, 0], [10, 11, 12], atol=0.01)
    assert str(window.dates[HISTORY_DAYS]) == _TODAY.isoformat()


@respx.mock
async def test_falls_back_to_archive_and_to_deterministic_run() -> None:
    respx.get(WEATHER_API).mock(return_value=httpx.Response(429))
    start = _TODAY - timedelta(days=HISTORY_DAYS)
    respx.get(ARCHIVE_API).mock(return_value=_ok(_payload(start, HISTORY_DAYS, 1.0)))
    respx.get(ENSEMBLE_API).mock(return_value=_ok(_payload(_TODAY, FORECAST_DAYS, 2.0, 1)))
    assert (await fetch_window(_TODAY)).members == 2

    respx.get(WEATHER_API).mock(return_value=_ok(_combined()))
    respx.get(ENSEMBLE_API).mock(return_value=httpx.Response(503))
    window = await fetch_window(_TODAY)
    assert window.members == 1
    assert "ensemble unavailable" in window.source


@respx.mock
async def test_no_provider_raises() -> None:
    for url in (WEATHER_API, ARCHIVE_API, ENSEMBLE_API):
        respx.get(url).mock(return_value=httpx.Response(500))
    with pytest.raises(RainfallUnavailableError):
        await fetch_window(_TODAY)


@pytest.mark.parametrize(
    ("corrupt", "message"),
    [
        (lambda p: p.pop(), "locations"),
        (lambda p: p[0]["daily"]["precipitation_sum"].__setitem__(1, None), "missing"),
        (lambda p: p[0]["daily"]["precipitation_sum"].__setitem__(1, -50.0), "implausible"),
        (lambda p: p[0]["daily"]["precipitation_sum"].__setitem__(1, 9e4), "implausible"),
        (lambda p: p[0]["daily"]["time"].__setitem__(0, "1999-01-01"), "cover"),
    ],
)
def test_bad_payloads_are_rejected_not_read_as_dry(corrupt, message: str) -> None:
    payload = _payload(_TODAY, 3, 5.0)
    corrupt(payload)
    with pytest.raises(ValueError, match=message):
        parse_daily(payload, len(load_points().lat), _TODAY, 3, members=False)


def test_tiny_negative_artefacts_become_zero() -> None:
    payload = _payload(_TODAY, 3, -0.1)
    rain = parse_daily(payload, len(load_points().lat), _TODAY, 3, members=False)
    assert (rain == 0).all()


def _window(members: int, mm: float) -> RainWindow:
    days = HISTORY_DAYS + FORECAST_DAYS
    rng = np.random.default_rng(0)
    rain = np.full((members, days, 25), 3.0)
    rain[:, HISTORY_DAYS:] = mm * rng.uniform(0.2, 1.8, (members, FORECAST_DAYS, 1))
    dates = day_axis(_TODAY - timedelta(days=HISTORY_DAYS), days)
    return RainWindow(dates, rain, rain, "test")


def test_ensemble_outlook_is_ranked_and_banded() -> None:
    result = score_window(_window(12, 80.0), load_model())
    assert result.ensemble_members == 12
    assert len(result.dates) == FORECAST_DAYS
    assert len(result.districts) == 25
    severity = [service.TIERS.index(d.tier) for d in result.districts]
    assert severity == sorted(severity, reverse=True)
    day = result.districts[0].days[3]
    assert day.landslide.low <= day.landslide.high
    assert day.rain_low < day.rain_mm < day.rain_high
    assert result.districts[0].drivers


def test_single_run_has_no_band() -> None:
    result = score_window(_window(1, 20.0), load_model())
    assert result.ensemble_members is None
    assert result.districts[0].days[0].flood.low is None


class _Session:
    """The slice of ``AsyncSession`` the service uses."""

    def __init__(self, stored: object | None = None) -> None:
        self.added: list = []
        self._stored = stored

    def add(self, row: object) -> None:
        self.added.append(row)

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...

    async def execute(self, _query: object) -> SimpleNamespace:
        return SimpleNamespace(scalar_one_or_none=lambda: self._stored)


async def test_outage_serves_last_snapshot_as_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    async def down(_today: date) -> RainWindow:
        raise RainfallUnavailableError("down")

    async def up(_today: date) -> RainWindow:
        return _window(2, 10.0)

    session = _Session()
    monkeypatch.setattr(service, "fetch_window", up)
    fresh = await LiveOutlook().get(session)
    assert not fresh.stale
    assert len(session.added) == 1

    monkeypatch.setattr(service, "fetch_window", down)
    stored = SimpleNamespace(payload=session.added[0].payload)
    stale = await LiveOutlook().get(_Session(stored))
    assert stale.stale
    assert stale.issued_at == fresh.issued_at
    with pytest.raises(OutlookUnavailableError):
        await LiveOutlook().get(_Session())


async def test_outlook_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    async def once(_today: date) -> RainWindow:
        nonlocal calls
        calls += 1
        return _window(1, 10.0)

    monkeypatch.setattr(service, "fetch_window", once)
    live = LiveOutlook()
    await live.get(_Session())
    await live.get(_Session())
    assert calls == 1


async def test_replay_endpoint_reports_what_happened(client) -> None:
    ditwah = await client.get("/api/v1/risk/replay?start=2025-11-25&end=2025-12-01")
    assert ditwah.status_code == 200
    body = ditwah.json()
    assert body["mode"] == "replay"
    assert body["out_of_fold"] is False
    assert body["recorded"][0]["name"] == "Kandy"
    assert body["recorded"][0]["deaths"] == 234
    assert "not a forecast" in body["source"]

    monsoon = (await client.get("/api/v1/risk/replay?start=2017-05-23&end=2017-05-29")).json()
    assert monsoon["out_of_fold"] is True
    assert monsoon["recorded_source"] == "DesInventar Sri Lanka"

    for query in ("start=2017-05-29&end=2017-05-23", "start=2017-05-01&end=2017-06-01",
                  "start=2008-05-01&end=2008-05-02"):  # fmt: skip
        assert (await client.get(f"/api/v1/risk/replay?{query}")).status_code == 422


async def test_analogs_exclude_the_event_itself(client) -> None:
    body = (await client.get("/api/v1/risk/replay/analogs?day=2017-05-26")).json()
    days = [date.fromisoformat(a["date"]) for a in body["analogs"]]
    assert len(days) == 5
    assert all(abs((d - date(2017, 5, 26)).days) > 30 for d in days)
    gaps = [abs((a - b).days) for i, a in enumerate(days) for b in days[i + 1 :]]
    assert min(gaps) > 14
    assert (await client.get("/api/v1/risk/replay/analogs?day=1950-01-01")).status_code == 422


async def test_model_card_states_limits(client) -> None:
    card = (await client.get("/api/v1/risk/model")).json()
    assert card["evaluation"]["landslide"]["chosen"] == "logistic"
    assert len(card["limitations"]) >= 5
