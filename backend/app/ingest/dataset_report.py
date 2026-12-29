"""Honest report on the national training dataset tables.

Prints, per table: row count, date coverage, and column missingness; plus the
crosswalk match rate, impact base rates by district, and counts by reporting era
(the 2005 reporting-regime change is explicit). Read-only.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import text

from app.db.sync_session import sync_session

# Reporting eras — DesInventar's coverage is uneven; the mid-2000s jump is real.
_ERAS = (("pre-2005", 0, 2004), ("2005-2009", 2005, 2009), ("2010-2019", 2010, 2019))
_IMPACT_QTY_COLS = (
    "deaths", "missing", "injured", "affected", "houses_destroyed", "houses_damaged",
)  # fmt: skip


@dataclass
class DatasetReport:
    """Structured dataset report (so the CLI render stays dumb)."""

    impact_rows: int = 0
    impact_date_min: str | None = None
    impact_date_max: str | None = None
    crosswalk_matched: int = 0
    crosswalk_match_rate: float = 0.0
    missingness: dict[str, float] = field(default_factory=dict)
    by_event_type: dict[str, int] = field(default_factory=dict)
    by_era: dict[str, int] = field(default_factory=dict)
    by_district: list[tuple[str, int, int]] = field(default_factory=list)  # pcode, records, deaths
    weather_rows: int = 0
    weather_date_min: str | None = None
    weather_date_max: str | None = None
    weather_districts: int = 0
    static_rows: int = 0


def build_dataset_report() -> DatasetReport:
    """Compute the dataset report from the loaded tables."""
    rep = DatasetReport()
    with sync_session() as s:
        total = s.execute(text("SELECT count(*) FROM impact_record")).scalar() or 0
        rep.impact_rows = int(total)
        if total:
            dmin, dmax = s.execute(
                text("SELECT min(event_date), max(event_date) FROM impact_record")
            ).one()
            rep.impact_date_min = str(dmin) if dmin else None
            rep.impact_date_max = str(dmax) if dmax else None
            matched = s.execute(
                text("SELECT count(*) FROM impact_record WHERE district_pcode IS NOT NULL")
            ).scalar() or 0
            rep.crosswalk_matched = int(matched)
            rep.crosswalk_match_rate = round(100.0 * matched / total, 2)
            for col in _IMPACT_QTY_COLS:
                nulls = s.execute(
                    text(f"SELECT count(*) FROM impact_record WHERE {col} IS NULL")
                ).scalar() or 0
                rep.missingness[col] = round(100.0 * int(nulls) / total, 1)
            rep.by_event_type = {
                r[0]: int(r[1])
                for r in s.execute(
                    text(
                        "SELECT event_type, count(*) FROM impact_record "
                        "GROUP BY event_type ORDER BY count(*) DESC"
                    )
                )
            }
            for label, lo, hi in _ERAS:
                n = s.execute(
                    text(
                        "SELECT count(*) FROM impact_record "
                        "WHERE extract(year FROM event_date) BETWEEN :lo AND :hi"
                    ),
                    {"lo": lo, "hi": hi},
                ).scalar() or 0
                rep.by_era[label] = int(n)
            rep.by_district = [
                (r[0], int(r[1]), int(r[2] or 0))
                for r in s.execute(
                    text(
                        "SELECT district_pcode, count(*), COALESCE(sum(deaths), 0) "
                        "FROM impact_record WHERE district_pcode IS NOT NULL "
                        "GROUP BY district_pcode ORDER BY count(*) DESC"
                    )
                )
            ]

        rep.weather_rows = int(
            s.execute(text("SELECT count(*) FROM district_daily_weather")).scalar() or 0
        )
        if rep.weather_rows:
            wmin, wmax = s.execute(
                text("SELECT min(obs_date), max(obs_date) FROM district_daily_weather")
            ).one()
            rep.weather_date_min = str(wmin) if wmin else None
            rep.weather_date_max = str(wmax) if wmax else None
            rep.weather_districts = int(
                s.execute(
                    text("SELECT count(DISTINCT district_pcode) FROM district_daily_weather")
                ).scalar() or 0
            )
        rep.static_rows = int(
            s.execute(text("SELECT count(*) FROM district_static_features")).scalar() or 0
        )
    return rep
