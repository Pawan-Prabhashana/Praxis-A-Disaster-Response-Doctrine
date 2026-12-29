"""Coverage and quality report on the national loss record. Read-only."""

from __future__ import annotations

from sqlalchemy import text

from app.db.sync_session import sync_engine

_QUANTITIES = (
    "deaths", "missing", "injured", "affected", "houses_destroyed", "houses_damaged",
)  # fmt: skip


def build_dataset_report() -> dict[str, object]:
    """Row counts, crosswalk match rate, missingness, and counts by type and era."""
    missing = ", ".join(f"round(100.0 * avg(({c} IS NULL)::int), 1) AS {c}" for c in _QUANTITIES)
    with sync_engine.connect() as conn:
        head = conn.execute(
            text(
                "SELECT count(*) AS rows, min(event_date) AS first, max(event_date) AS last, "
                "round(100.0 * avg((district_pcode IS NOT NULL)::int), 2) AS matched "
                "FROM impact_record"
            )
        ).one()
        gaps = conn.execute(text(f"SELECT {missing} FROM impact_record")).one()
        by_type = conn.execute(
            text("SELECT event_type, count(*) FROM impact_record GROUP BY 1 ORDER BY 2 DESC")
        ).all()
        by_era = conn.execute(
            text(
                "SELECT CASE WHEN event_date < '2005-01-01' THEN 'before 2005' "
                "WHEN event_date < '2010-01-01' THEN '2005-2009' ELSE '2010 onwards' END, "
                "count(*) FROM impact_record GROUP BY 1 ORDER BY min(event_date)"
            )
        ).all()
    return {
        "records": f"{head.rows:,} ({head.first} to {head.last})",
        "matched to a district": f"{head.matched}%",
        "not recorded": ", ".join(f"{k} {v}%" for k, v in gaps._mapping.items()),
        "by type": ", ".join(f"{k} {n:,}" for k, n in by_type),
        "by reporting era": ", ".join(f"{k} {n:,}" for k, n in by_era),
    }
