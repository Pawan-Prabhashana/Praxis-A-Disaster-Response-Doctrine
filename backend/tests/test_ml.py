"""Risk model: leak-safety, feature correctness, calibration, and honest replay."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from app.ml.dataset import (
    Impact,
    build_labels,
    day_axis,
    is_material,
    load_districts,
    load_rainfall,
)
from app.ml.features import (
    DRIVER_GROUPS,
    FLOOD_FEATURES,
    LANDSLIDE_FEATURES,
    WARMUP_DAYS,
    antecedent_index,
    build_features,
    fit_normals,
    neighbour_weights,
    rolling_max,
    rolling_sum,
)
from app.ml.metrics import (
    average_precision,
    block_bootstrap_gain,
    brier_skill,
    fit_platt,
    roc_auc,
    spearman,
)
from app.ml.model import HAZARDS, TIERS, load_model, logit, sigmoid
from app.ml.replay import OutsideRecordError, event_risk, replay, replay_bounds


def test_packaged_rainfall_is_complete_and_plausible() -> None:
    rain = load_rainfall()
    assert rain.mean.shape == (16_436, 25)
    assert str(rain.dates[0]) == "1981-01-01"
    assert str(rain.dates[-1]) == "2025-12-31"
    assert (rain.peak >= rain.mean - 0.051).all()
    annual = rain.mean.mean(axis=0) * 365.25
    names = [d.name for d in load_districts()]
    # Wet-zone Kalutara against dry-zone Mannar: the climate has to look like Sri Lanka.
    assert annual[names.index("Kalutara")] > 2.3 * annual[names.index("Mannar")]


def test_rolling_windows_look_backwards_only() -> None:
    x = np.array([[1.0], [2.0], [4.0], [0.0]])
    assert rolling_sum(x, 2)[:, 0].tolist() == [1, 3, 6, 4]
    assert rolling_max(x, 2)[:, 0].tolist() == [1, 2, 4, 4]
    pulse = np.zeros((WARMUP_DAYS + 5, 1))
    pulse[2] = 10.0
    index = antecedent_index(pulse)[:, 0]
    assert index[1] == 0
    assert index[2] == pytest.approx(10)
    assert index[4] == pytest.approx(10 * 0.9**2)
    assert index[2 + WARMUP_DAYS] == 0


def test_no_feature_sees_the_future() -> None:
    rain = load_rainfall()
    districts = load_districts()
    normals = fit_normals(rain.mean[:10_000])
    window = slice(9_000, 9_100)
    dates, mean, peak = rain.dates[window], rain.mean[window].copy(), rain.peak[window].copy()
    before = build_features(dates, mean, peak, districts, normals)
    mean[60:], peak[60:] = 999.0, 999.0
    after = build_features(dates, mean, peak, districts, normals)
    for name in {*FLOOD_FEATURES, *LANDSLIDE_FEATURES}:
        np.testing.assert_array_equal(before[name][:60], after[name][:60], err_msg=name)


def test_every_feature_belongs_to_exactly_one_driver() -> None:
    members = [f for group in DRIVER_GROUPS.values() for f in group]
    assert len(members) == len(set(members))
    assert {*FLOOD_FEATURES, *LANDSLIDE_FEATURES} <= set(members)


def test_neighbour_weights_exclude_self() -> None:
    weights = neighbour_weights(load_districts())
    assert np.allclose(weights.sum(axis=1), 1)
    assert (np.diag(weights) == 0).all()


def test_labels_cover_the_day_and_two_after() -> None:
    rain = load_rainfall()
    labels = build_labels(rain, "landslide")
    ratnapura = [d.pcode for d in load_districts()].index("LK91")
    t = rain.index_of(date(2017, 5, 26))
    assert labels[t - 2 : t + 1, ratnapura].all()


def test_material_impact_thresholds() -> None:
    def impact(hazard: str, deaths: int = 0, affected: int = 0, houses: int = 0) -> Impact:
        return Impact(date(2010, 1, 1), "LK11", hazard, deaths, 0, affected, houses)

    assert is_material(impact("flood", affected=500))
    assert not is_material(impact("flood", affected=499))
    assert is_material(impact("landslide", houses=2))
    assert not is_material(impact("wind", deaths=5))


def test_metrics_match_hand_calculations() -> None:
    y = np.array([1, 0, 1, 0])
    score = np.array([0.9, 0.8, 0.7, 0.1])
    assert average_precision(y, score) == pytest.approx((1 + 2 / 3) / 2)
    assert roc_auc(y, score) == pytest.approx(0.75)
    assert average_precision(y, np.ones(4)) == pytest.approx(0.5)
    assert roc_auc(y, np.ones(4)) == pytest.approx(0.5)
    assert spearman(np.array([1, 2, 3]), np.array([3, 2, 1])) == pytest.approx(-1)
    assert spearman(np.array([1, 1]), np.array([1, 2])) == 0
    assert brier_skill(y, y.astype(float), 0.5) == pytest.approx(1)


def test_platt_recovers_a_known_distortion() -> None:
    rng = np.random.default_rng(0)
    truth = rng.uniform(-4, 2, 40_000)
    y = (rng.random(truth.size) < sigmoid(truth)).astype(float)
    slope, intercept = fit_platt(truth * 2 - 1, y)
    assert slope == pytest.approx(0.5, abs=0.03)
    assert intercept == pytest.approx(0.5, abs=0.06)
    assert logit(sigmoid(np.array([1.5])))[0] == pytest.approx(1.5)


def test_bootstrap_interval_brackets_zero_for_identical_models() -> None:
    rng = np.random.default_rng(1)
    y, s = (rng.random(600) < 0.1).astype(float), rng.random(600)
    blocks = np.repeat(np.arange(20), 30)
    gain = block_bootstrap_gain(y, s, s, blocks, draws=50, seed=1)
    assert gain == {"gain": 0.0, "ci_low": 0.0, "ci_high": 0.0}


def test_contributions_add_up_to_the_score() -> None:
    model, rain = load_model(), load_rainfall()
    window = slice(-WARMUP_DAYS - 10, None)
    scores = model.score(rain.dates[window], rain.mean[window], rain.peak[window])
    for hazard in HAZARDS:
        total = sum(scores[hazard].drivers.values())
        offset = logit(scores[hazard].probability) - total
        # What is left over is one constant: the model's base rate.
        assert np.ptp(offset) < 1e-6, hazard


def test_more_rain_raises_landslide_risk_in_the_hills() -> None:
    model = load_model()
    kandy = [d.name for d in model.districts].index("Kandy")
    dates = day_axis(date(2030, 10, 1), WARMUP_DAYS + 1)

    def risk(mm: float) -> float:
        rain = np.full((len(dates), 25), 5.0)
        rain[-3:] = mm
        return float(model.score(dates, rain, rain)["landslide"].probability[0, kandy])

    assert risk(5) < risk(40) < risk(100)


def test_score_rejects_bad_input() -> None:
    model = load_model()
    dates = day_axis(date(2030, 1, 1), WARMUP_DAYS)
    with pytest.raises(ValueError, match="more than"):
        model.score(dates, np.zeros((WARMUP_DAYS, 25)), np.zeros((WARMUP_DAYS, 25)))


def test_tiers_are_ordered() -> None:
    model = load_model()
    for hazard in HAZARDS:
        thresholds = model.spec[hazard]["tier_thresholds"]
        assert thresholds == sorted(thresholds)
        probes = [0.0, *thresholds]
        assert [model.tier(hazard, p) for p in probes] == list(TIERS)


def test_replay_never_uses_an_in_sample_model() -> None:
    first, last = replay_bounds()
    assert replay(date(2017, 5, 20), date(2017, 5, 30)).out_of_fold
    assert not replay(date(2025, 11, 25), date(2025, 11, 30)).out_of_fold
    with pytest.raises(OutsideRecordError):
        replay(date(2019, 12, 30), date(2020, 1, 2))
    with pytest.raises(OutsideRecordError):
        replay(first - timedelta(days=1), first)
    with pytest.raises(OutsideRecordError):
        replay(last, last + timedelta(days=1))


def test_ditwah_result_reproduces() -> None:
    """The headline claim, recomputed from the shipped artefacts."""
    risk = event_risk(date(2025, 11, 25), date(2025, 11, 30))
    top = sorted(risk, key=lambda p: -risk[p]["landslide"])[:4]
    names = {d.pcode: d.name for d in load_districts()}
    assert {names[p] for p in top} == {"Nuwara Eliya", "Kandy", "Kegalle", "Badulla"}


def test_published_evaluation_beats_the_baselines() -> None:
    evaluation = load_model().spec["evaluation"]
    for hazard in HAZARDS:
        report = evaluation[hazard]
        chosen = report["candidates"][report["chosen"]]["average_precision"]
        for baseline in ("climatology", "rain_threshold"):
            assert chosen > report["candidates"][baseline]["average_precision"]
        assert report["gain_over_rain_threshold"]["ci_low"] > 0
        assert report["brier_skill"] > 0
