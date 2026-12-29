"""National weather loader pure helpers + cache/resume/quota (mocked HTTP)."""

from __future__ import annotations

from datetime import date

import httpx
import respx
from shapely.geometry import Polygon

from app.ingest import national_weather as nw


def test_sample_grid_points_interior_and_fallback() -> None:
    big = Polygon([(0, 0), (0, 1), (1, 1), (1, 0)])
    pts = nw.sample_grid_points(big, spacing_deg=0.25)
    assert len(pts) >= 4
    assert all(big.contains(__import__("shapely").geometry.Point(x, y)) for x, y in pts)
    # A sub-cell polygon still yields at least one (representative) point.
    tiny = Polygon([(0, 0), (0, 0.01), (0.01, 0.01), (0.01, 0)])
    assert len(nw.sample_grid_points(tiny, spacing_deg=0.1)) == 1


def test_parse_archive_precip() -> None:
    payload = {"daily": {"time": ["2016-05-16", "2016-05-17"], "precipitation_sum": [10.0, None]}}
    out = nw.parse_archive_precip(payload)
    assert out[date(2016, 5, 16)] == 10.0
    assert out[date(2016, 5, 17)] is None


def test_district_daily_mean_area_weight_and_missing() -> None:
    a = {date(2016, 5, 16): 10.0, date(2016, 5, 17): None}
    b = {date(2016, 5, 16): 20.0, date(2016, 5, 17): 4.0}
    out = nw.district_daily_mean([a, b])
    assert out[date(2016, 5, 16)] == (15.0, 2)  # mean of 10 and 20
    assert out[date(2016, 5, 17)] == (4.0, 1)  # only b had data


def test_daily_cap_env(monkeypatch) -> None:
    monkeypatch.delenv("PRAXIS_OPENMETEO_DAILY_CAP", raising=False)
    assert nw.daily_cap() == 9000
    monkeypatch.setenv("PRAXIS_OPENMETEO_DAILY_CAP", "50")
    assert nw.daily_cap() == 50
    monkeypatch.setenv("PRAXIS_OPENMETEO_DAILY_CAP", "oops")
    assert nw.daily_cap() == 9000


@respx.mock
def test_cached_or_fetch_caches_then_reuses(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(nw, "CACHE_DIR", tmp_path)
    route = respx.get(nw.ARCHIVE_API).mock(
        return_value=httpx.Response(200, json={"daily": {"time": [], "precipitation_sum": []}})
    )
    args = ("LK11", 79.9, 6.9, date(1974, 1, 1), date(2024, 1, 1))

    payload, fetched = nw._cached_or_fetch(*args, calls_left=5, force=False)
    assert payload is not None and fetched is True
    assert route.call_count == 1

    # Second call hits the on-disk cache — no new request.
    payload2, fetched2 = nw._cached_or_fetch(*args, calls_left=5, force=False)
    assert payload2 is not None and fetched2 is False
    assert route.call_count == 1


@respx.mock
def test_cached_or_fetch_respects_exhausted_budget(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(nw, "CACHE_DIR", tmp_path)
    respx.get(nw.ARCHIVE_API).mock(return_value=httpx.Response(200, json={"daily": {}}))
    payload, fetched = nw._cached_or_fetch(
        "LK11", 79.9, 6.9, date(1974, 1, 1), date(2024, 1, 1), calls_left=0, force=False
    )
    assert payload is None and fetched is False  # no fetch when budget is spent
