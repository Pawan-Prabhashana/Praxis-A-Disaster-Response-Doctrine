"""Loader guarantees that need a real PostGIS but no seeded data."""

from __future__ import annotations

from collections.abc import Iterator

import geopandas as gpd
import pytest
from shapely.geometry import Point
from sqlalchemy import text

from app.db.sync_session import sync_engine, sync_session
from app.etl.loading import prune_missing, upsert_geo
from app.etl.provenance import upsert_data_source

pytestmark = pytest.mark.integration

_SOURCE = "__praxis_loading_test__"


@pytest.fixture
def source_id() -> Iterator[int]:
    with sync_session() as session:
        sid = upsert_data_source(session, key=_SOURCE, name="loading test").id
    yield sid
    with sync_engine.begin() as conn:
        conn.execute(text("DELETE FROM shelter WHERE source_id = :s"), {"s": sid})
        conn.execute(text("DELETE FROM data_source WHERE id = :s"), {"s": sid})


def _frame(source_id: int, rows: dict[str, str]) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {
            "osm_id": list(rows),
            "name": list(rows.values()),
            "kind": "school",
            "capacity": None,
            "source_id": source_id,
            "is_synthetic": False,
        },
        geometry=[Point(80 + i / 100, 7) for i in range(len(rows))],
        crs="EPSG:4326",
    )


def _ids(source_id: int) -> dict[str, tuple[int, str]]:
    with sync_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT osm_id, id, name FROM shelter WHERE source_id = :s"), {"s": source_id}
        )
        return {r.osm_id: (r.id, r.name) for r in rows}


def test_reload_keeps_primary_keys(source_id: int) -> None:
    """Saved playbooks store shelter ids, so a reload must never renumber them."""
    upsert_geo(_frame(source_id, {"t/1": "One", "t/2": "Two"}), table="shelter", key="osm_id")
    before = _ids(source_id)
    renamed = {"t/3": "Three", "t/2": "Two renamed", "t/1": "One"}
    upsert_geo(_frame(source_id, renamed), table="shelter", key="osm_id")
    after = _ids(source_id)
    assert after["t/1"] == before["t/1"]
    assert after["t/2"] == (before["t/2"][0], "Two renamed")
    assert "t/3" in after


def test_prune_removes_only_what_upstream_dropped(source_id: int) -> None:
    upsert_geo(_frame(source_id, {"t/1": "One", "t/2": "Two"}), table="shelter", key="osm_id")
    assert prune_missing("shelter", key="osm_id", source_id=source_id, keep=["t/2"]) == 1
    assert set(_ids(source_id)) == {"t/2"}


def test_empty_frame_is_refused(source_id: int) -> None:
    with pytest.raises(ValueError, match="empty"):
        upsert_geo(_frame(source_id, {}), table="shelter", key="osm_id")
