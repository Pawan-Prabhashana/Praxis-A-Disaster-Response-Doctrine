"""Demo-seed integration test (requires live PostGIS + loaded seed data).

The seeding must be repeatable, and on Cyclone Ditwah the plan that counts
landslide risk must cover clearly more of the recorded impact.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import text

from app.db.session import engine
from app.db.sync_session import sync_engine
from app.services.demo.seed import _PLANS, _SEED, _run

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def postgis() -> Iterator[None]:
    try:
        with sync_engine.connect() as conn:
            has_regions = conn.execute(text("SELECT count(*) FROM admin_region")).scalar()
            if not has_regions:
                pytest.skip("Seed data not loaded; run `just data-load`.")
    except Exception as exc:
        pytest.fail(f"PostGIS not reachable. Run `just db-up && just migrate`. ({exc})")
    yield


async def test_demo_seed_is_idempotent_and_shows_the_blind_spot(postgis: None) -> None:
    first = await _run()
    assert await _run() == first
    with sync_engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT s.slug, p.name, count(DISTINCT r.id) AS runs,
                       max((a.result->'strategy_impact'->>'impact_captured_pct')::int) AS captured
                FROM playbook p
                JOIN scenario s ON s.id = p.scenario_id
                LEFT JOIN stress_run r ON r.playbook_id = p.id AND r.seed = :seed
                LEFT JOIN after_action a ON a.playbook_id = p.id
                WHERE p.name = ANY(:names)
                GROUP BY s.slug, p.name
                """
            ),
            {"seed": _SEED, "names": [plan[0] for plan in _PLANS]},
        ).all()
    assert rows
    assert all(r.runs == 1 for r in rows)
    captured = {r.name: r.captured for r in rows if r.slug == "2025-nov-cyclone-ditwah"}
    if captured:
        # Same budget, different ranking: landslide risk points at the real losses.
        assert captured["Flood and landslide risk"] > captured["Flood map only"] + 15
    await engine.dispose()
