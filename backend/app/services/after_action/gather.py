"""DB boundary for the after-action review.

Reads recorded losses per district from ``district_outcome`` (DesInventar summed
over the event window, or an official situation report) and returns plain data.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.after_action.models import DistrictOutcome, RegionPrediction
from app.services.scoring.models import ScoringInputs

_OUTCOMES_SQL = text(
    """
    SELECT o.district_pcode AS pcode, o.deaths, o.missing, o.affected, o.houses_destroyed,
           o.displaced, o.record_count, ds.name AS source, ds.url AS source_url
    FROM district_outcome o
    JOIN data_source ds ON ds.id = o.source_id
    WHERE o.scenario_id = :sid
    """
)


@dataclass(frozen=True)
class RecordedOutcomes:
    """Losses for every district in the scenario, and where they came from."""

    districts: list[DistrictOutcome]
    source: str | None
    source_url: str | None

    @property
    def available(self) -> bool:
        return any(d.has_data for d in self.districts)


async def event_year_for(session: AsyncSession, scenario_id: int) -> int | None:
    """The scenario's event year, for display."""
    return (
        await session.execute(
            text("SELECT EXTRACT(YEAR FROM event_date)::int FROM scenario WHERE id = :sid"),
            {"sid": scenario_id},
        )
    ).scalar_one_or_none()


async def recorded_outcomes(
    session: AsyncSession, *, scenario_id: int, region_names: dict[str, str]
) -> RecordedOutcomes:
    """Losses for the given districts (pcode -> name). Districts the source does not
    mention come back with ``has_data=False``, never as a recorded zero."""
    rows = {
        r["pcode"]: r
        for r in (await session.execute(_OUTCOMES_SQL, {"sid": scenario_id})).mappings()
    }
    districts = []
    for pcode, name in region_names.items():
        r = rows.get(pcode)
        districts.append(
            DistrictOutcome(pcode=pcode, name=name)
            if r is None
            else DistrictOutcome(
                pcode=pcode,
                name=name,
                deaths=r["deaths"],
                missing=r["missing"],
                affected=r["affected"],
                houses_destroyed=r["houses_destroyed"],
                displaced=r["displaced"],
                incident_count=r["record_count"],
                has_data=True,
            )
        )
    first = next(iter(rows.values()), None)
    return RecordedOutcomes(
        districts,
        first["source"] if first else None,
        first["source_url"] if first else None,
    )


def predictions_from_inputs(inputs: ScoringInputs) -> list[RegionPrediction]:
    """The per-district view Praxis planned on."""
    return [
        RegionPrediction(
            pcode=r.pcode,
            name=r.name,
            at_risk_population=round(r.at_risk_population),
            flood_exposed=round(r.flood_exposed),
            is_priority=r.is_priority,
        )
        for r in inputs.regions
    ]
