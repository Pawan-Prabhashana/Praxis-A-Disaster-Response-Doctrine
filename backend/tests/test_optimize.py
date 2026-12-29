"""Playbook search: budget limits, Pareto validity, and usefulness."""

from __future__ import annotations

import numpy as np
import pytest

from app.schemas.playbook import LeverSet
from app.services.scoring.core import score
from app.services.scoring.defaults import default_levers
from app.services.scoring.gather import (
    RegionFact,
    ScenarioFacts,
    ShelterFact,
    build_inputs,
    choose_shelters,
)
from app.services.scoring.optimize import (
    Budget,
    OptimizeRequest,
    non_dominated_rank,
    optimize,
)
from app.services.scoring.uncertainty import default_uncertainty_config


def _facts() -> ScenarioFacts:
    exposure = [90_000, 60_000, 30_000, 8_000, 0]
    regions = [
        RegionFact(f"D{i}", f"District {i}", 500_000, 10.0, e * 0.6, e * 0.4, 0.2, 0.3, False)
        for i, e in enumerate(exposure)
    ]
    shelters = {}
    for i in range(len(exposure)):
        for k in range(40):
            sid = i * 100 + k
            shelters[sid] = ShelterFact(sid, f"D{i}", 300.0 + k, True, reachable=k % 5 != 0)
    return ScenarioFacts(regions, shelters)


@pytest.fixture(scope="module")
def result():
    facts = _facts()
    request = OptimizeRequest(
        budget=Budget(response_teams=60, boats=20, shelters=100, priority_districts=3)
    )
    return (
        facts,
        request,
        optimize(facts, request, default_uncertainty_config(), default_levers(facts)),
    )


def test_every_option_respects_the_budget(result) -> None:
    facts, request, found = result
    assert 2 <= len(found.options) <= 6
    for option in found.options:
        levers = option.levers
        assert levers.resources.response_teams <= request.budget.response_teams
        assert levers.resources.boats <= request.budget.boats
        assert len(levers.activated_shelter_ids) <= request.budget.shelters
        assert len(levers.priority_region_pcodes) <= request.budget.priority_districts
        chosen = {facts.shelters[s] for s in levers.activated_shelter_ids}
        assert all(s.reachable and s.pcode in levers.priority_region_pcodes for s in chosen)


def test_options_form_a_pareto_front(result) -> None:
    _, _, found = result
    robust = np.array([o.worst_plausible for o in found.options])
    effort = np.array([o.effort for o in found.options])
    assert (non_dominated_rank(robust, effort) == 0).all()


def test_search_beats_the_suggested_plan_and_the_worst_district_is_covered(result) -> None:
    _, _, found = result
    best = next(o for o in found.options if o.role == "most_robust")
    assert best.worst_plausible > found.baseline.worst_plausible
    assert "D0" in best.levers.priority_region_pcodes
    assert all(o.levers.resources.response_teams > 0 for o in found.options)


def test_reported_scores_come_from_the_real_scorer(result) -> None:
    facts, _, found = result
    for option in found.options:
        assert option.point_score == score(build_inputs(facts, option.levers)).overall


def test_search_is_deterministic(result) -> None:
    facts, request, found = result
    again = optimize(facts, request, default_uncertainty_config(), default_levers(facts))
    assert again == found


def test_non_dominated_rank_orders_fronts() -> None:
    robust = np.array([90, 60, 60, 30])
    effort = np.array([0.9, 0.5, 0.6, 0.1])
    assert non_dominated_rank(robust, effort).tolist() == [0, 0, 1, 0]


def test_shelters_are_shared_by_need_and_prefer_reachable() -> None:
    facts = _facts()
    ids = choose_shelters(facts, ["D0", "D2"], 40)
    counts = {p: sum(facts.shelters[i].pcode == p for i in ids) for p in ("D0", "D2")}
    assert counts == {"D0": 30, "D2": 10}
    assert all(facts.shelters[i].reachable for i in ids)
    # A district that runs out passes its share on.
    assert len(choose_shelters(facts, ["D0", "D2"], 70)) == 70
    assert choose_shelters(facts, ["nowhere"], 10) == []


def test_unknown_shelters_are_ignored() -> None:
    inputs = build_inputs(
        _facts(), LeverSet(priority_region_pcodes=["D0"], activated_shelter_ids=[1, 999_999])
    )
    assert inputs.regions[0].shelters_reachable == 1


def test_evacuation_threshold_selects_districts() -> None:
    levers = LeverSet(priority_region_pcodes=["D0", "D2"], evacuation={"at_risk_threshold": 50_000})
    evacuated = [r.pcode for r in build_inputs(_facts(), levers).regions if r.is_evacuated]
    assert evacuated == ["D0"]
