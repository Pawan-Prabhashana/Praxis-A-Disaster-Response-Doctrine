"""The vectorised scorer must agree with the readable one, everywhere."""

from __future__ import annotations

import numpy as np
import pytest

from app.services.scoring.batch import METRIC_KEYS, score_batch
from app.services.scoring.core import score
from app.services.scoring.models import Assumptions, RegionInput, ResourceInputs, ScoringInputs
from app.services.scoring.uncertainty import (
    Samples,
    as_plan,
    default_uncertainty_config,
    draw_samples,
)


def random_inputs(rng: np.random.Generator) -> ScoringInputs:
    """An arbitrary plan, including empty districts and plans that do nothing."""
    regions = []
    for i in range(int(rng.integers(1, 9))):
        reachable, cut_off = (int(v) for v in rng.integers(0, 40, 2) * (rng.random(2) > 0.2))
        regions.append(
            RegionInput(
                pcode=f"R{i}",
                name=f"R{i}",
                population=500_000,
                flood_exposed=float(rng.uniform(0, 80_000) * (rng.random() > 0.15)),
                landslide_exposed=float(rng.uniform(0, 80_000) * (rng.random() > 0.5)),
                is_priority=bool(rng.random() > 0.35),
                is_evacuated=bool(rng.random() > 0.7),
                shelters_reachable=reachable,
                shelters_cut_off=cut_off,
                capacity_reachable=reachable * float(rng.uniform(200, 800)),
                capacity_cut_off=cut_off * float(rng.uniform(200, 800)),
            )
        )
    return ScoringInputs(
        regions=regions,
        resources=ResourceInputs(
            response_teams=int(rng.integers(0, 150)),
            boats=int(rng.integers(0, 80)),
            allocation=str(rng.choice(["even", "proportional_to_need"])),
        ),
        avoid_cut_off_shelters=bool(rng.random() > 0.5),
        closure_severity=float(rng.uniform(0.3, 1.8)),
    )


@pytest.mark.parametrize("seed", range(300))
def test_batch_matches_core(seed: int) -> None:
    rng = np.random.default_rng(seed)
    base = random_inputs(rng)
    a = Assumptions(
        displacement_rate=float(rng.uniform(0.05, 0.4)),
        team_capacity=float(rng.uniform(200, 700)),
        boat_capacity=float(rng.uniform(100, 300)),
    )
    inputs = base.model_copy(update={"assumptions": a})
    samples = Samples(
        displacement_rate=np.array([a.displacement_rate]),
        team_capacity=np.array([a.team_capacity]),
        boat_capacity=np.array([a.boat_capacity]),
        shelter_capacity_factor=np.array([1.0]),
        closure_severity=np.array([inputs.closure_severity]),
        at_risk=np.array([[r.at_risk_population for r in inputs.regions]]),
    )
    overall, metrics = score_batch(
        as_plan(inputs),
        samples,
        shelter_factor=a.evacuation_shelter_factor,
        rescue_factor=a.evacuation_rescue_factor,
    )
    expected = score(inputs)
    assert overall[0, 0] == pytest.approx(expected.overall, abs=0.051)
    for m in expected.metrics:
        assert metrics[m.key][0, 0] == pytest.approx(m.score, abs=1e-9), m.key


def test_samples_collapse_when_everything_is_off() -> None:
    inputs = random_inputs(np.random.default_rng(1))
    config = default_uncertainty_config()
    for p in config.params:
        p.enabled = False
    samples = draw_samples(inputs, config, n=5, seed=9)
    assert np.ptp(samples.at_risk, axis=0).max() == 0
    assert set(samples.closure_severity) == {inputs.closure_severity}


def test_toggling_one_parameter_leaves_other_draws_unchanged() -> None:
    inputs = random_inputs(np.random.default_rng(2))
    full, partial = default_uncertainty_config(), default_uncertainty_config()
    partial.params[0].enabled = False
    a, b = (draw_samples(inputs, c, n=50, seed=4) for c in (full, partial))
    assert not np.array_equal(a.displacement_rate, b.displacement_rate)
    assert np.array_equal(a.closure_severity, b.closure_severity)
    assert np.array_equal(a.at_risk, b.at_risk)


def test_metric_keys_cover_the_scorecard() -> None:
    inputs = random_inputs(np.random.default_rng(3))
    assert tuple(m.key for m in score(inputs).metrics) == METRIC_KEYS
