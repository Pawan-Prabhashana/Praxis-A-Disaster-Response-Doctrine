"""The deterministic scoring core: exact values, lever effects, and invariants."""

from __future__ import annotations

import pytest

from app.services.scoring.core import WEIGHTS, score
from app.services.scoring.models import Provenance, RegionInput, ResourceInputs, ScoringInputs


def region(pcode: str, at_risk: float, **kwargs: object) -> RegionInput:
    """A district with flood exposure only, unless told otherwise."""
    return RegionInput(
        **{
            "pcode": pcode,
            "name": pcode,
            "population": 1_000_000,
            "flood_exposed": at_risk,
            "landslide_exposed": 0.0,
            "is_priority": True,
            **kwargs,
        }
    )


def plan(regions: list[RegionInput], **kwargs: object) -> ScoringInputs:
    resources = ResourceInputs(
        response_teams=kwargs.pop("teams", 0),  # type: ignore[arg-type]
        boats=kwargs.pop("boats", 0),  # type: ignore[arg-type]
        allocation=str(kwargs.pop("allocation", "proportional_to_need")),
    )
    return ScoringInputs(regions=regions, resources=resources, **kwargs)  # type: ignore[arg-type]


def metric(inputs: ScoringInputs, key: str) -> float:
    return next(m.score for m in score(inputs).metrics if m.key == key)


def test_weights_sum_to_one() -> None:
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)


def test_exact_values() -> None:
    inputs = plan(
        [
            region("A", 80_000, shelters_reachable=10, capacity_reachable=6_000,
                   shelters_cut_off=2, capacity_cut_off=1_000),
            region("B", 20_000, is_priority=False),
        ],
        teams=12,
        avoid_cut_off_shelters=False,
    )  # fmt: skip
    result = score(inputs)
    by_key = {m.key: m.score for m in result.metrics}
    # Need: 15% of 100,000 = 15,000 beds and people to serve, B included.
    assert by_key["population_coverage"] == pytest.approx(0.8)
    assert by_key["shelter_adequacy"] == pytest.approx(6_000 / 15_000)
    assert by_key["accessibility"] == pytest.approx(10 / 12)
    assert by_key["resource_adequacy"] == pytest.approx(12 * 500 / 15_000)
    expected = 100 * 0.8**0.35 * 0.4**0.30 * (10 / 12) ** 0.15 * 0.4**0.20
    assert result.overall == pytest.approx(expected, abs=0.05)


def test_helping_nobody_scores_zero() -> None:
    assert score(plan([region("A", 50_000, is_priority=False)], teams=5_000)).overall == 0.0


def test_shelters_without_responders_score_zero() -> None:
    opened = region("A", 10_000, shelters_reachable=50, capacity_reachable=25_000)
    assert score(plan([opened], teams=0)).overall == 0.0


def test_beds_in_one_district_do_not_shelter_another() -> None:
    here = region("A", 100_000, shelters_reachable=100, capacity_reachable=50_000)
    there = region("B", 100_000)
    # A needs 15,000 of its 50,000 beds; B needs 15,000 and has none.
    assert metric(plan([here, there]), "shelter_adequacy") == pytest.approx(0.5)


def test_dropping_a_hard_hit_district_never_helps() -> None:
    def total(include_b: bool) -> float:
        return score(
            plan(
                [
                    region("A", 90_000, shelters_reachable=20, capacity_reachable=9_000),
                    region("B", 80_000, is_priority=include_b, shelters_reachable=5,
                           capacity_reachable=2_000),
                ],
                teams=10,
            )
        ).overall  # fmt: skip

    assert total(include_b=True) > total(include_b=False)


def test_even_allocation_wastes_capacity_on_uneven_need() -> None:
    regions = [region("A", 100_000), region("B", 10_000)]
    proportional = metric(plan(regions, teams=20), "resource_adequacy")
    even = metric(plan(regions, teams=20, allocation="even"), "resource_adequacy")
    # 10,000 people served proportionally; evenly, B can only use 1,500 of its 5,000.
    assert proportional == pytest.approx(10_000 / 16_500)
    assert even == pytest.approx(6_500 / 16_500)


def test_evacuation_trades_rescue_need_for_shelter_need() -> None:
    def pair(evacuated: bool) -> tuple[float, float]:
        inputs = plan(
            [region("A", 100_000, is_evacuated=evacuated, shelters_reachable=10,
                    capacity_reachable=6_000)],
            teams=10,
        )  # fmt: skip
        return metric(inputs, "shelter_adequacy"), metric(inputs, "resource_adequacy")

    stay_shelter, stay_rescue = pair(False)
    go_shelter, go_rescue = pair(True)
    assert go_shelter == pytest.approx(stay_shelter / 2)
    assert go_rescue == pytest.approx(stay_rescue * 2)


def test_opening_cut_off_shelters_is_a_hedge() -> None:
    a = region("A", 200_000, shelters_reachable=10, capacity_reachable=5_000,
               shelters_cut_off=10, capacity_cut_off=5_000)  # fmt: skip

    def beds(avoid: bool, severity: float) -> float:
        inputs = plan([a], avoid_cut_off_shelters=avoid, closure_severity=severity)
        return metric(inputs, "shelter_adequacy") * 30_000

    # As inferred, both plans have the same usable beds.
    assert beds(True, 1.0) == pytest.approx(5_000)
    assert beds(False, 1.0) == pytest.approx(5_000)
    # If closures turn out half as bad, only the hedge gains.
    assert beds(True, 0.5) == pytest.approx(5_000)
    assert beds(False, 0.5) == pytest.approx(7_500)
    # If they turn out worse, both lose the same shelters.
    assert beds(True, 1.5) == pytest.approx(beds(False, 1.5)) == pytest.approx(2_500)


def test_provenance_is_carried_through() -> None:
    flood = plan([region("A", 1_000, capacity_assumed_count=3)])
    slide = plan([region("A", 1_000, landslide_exposed=500.0)])
    by_key = {m.key: m.provenance for m in score(flood).metrics}
    assert by_key == {
        "population_coverage": Provenance.REAL,
        "shelter_adequacy": Provenance.ASSUMPTION,
        "accessibility": Provenance.SYNTHETIC,
        "resource_adequacy": Provenance.ASSUMPTION,
    }
    assert score(slide).metrics[0].provenance is Provenance.MODELLED


def test_coverage_gaps_are_worst_first() -> None:
    result = score(
        plan([region("A", 10), region("B", 20, is_priority=False),
              region("C", 900, is_priority=False)])
    )  # fmt: skip
    assert [g.pcode for g in result.coverage_gaps] == ["C", "B"]
    assert result.totals["uncovered_at_risk"] == 920
