"""Train and evaluate the risk model; write the packaged artefacts.

Evaluation is rolling-origin: each two-year block of 2010-2019 is scored by a
model fitted only on earlier years. Those out-of-fold scores drive everything
reported (metrics, calibration, alert tiers, the 2016 and 2017 replays). The
shipped model is then refitted on all labelled years, so any day after 2019,
Cyclone Ditwah included, is genuinely unseen.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date

import lightgbm as lgb
import numpy as np
from sklearn.linear_model import LogisticRegression

from app.core.logging import get_logger
from app.ml.dataset import (
    HORIZON_DAYS,
    Rainfall,
    build_labels,
    load_districts,
    load_impacts,
    load_rainfall,
    year_slice,
)
from app.ml.features import (
    FLOOD_FEATURES,
    LANDSLIDE_FEATURES,
    build_features,
    fit_normals,
    stack,
)
from app.ml.metrics import (
    average_precision,
    block_bootstrap_gain,
    brier_skill,
    fit_platt,
    reliability,
    roc_auc,
    spearman,
)
from app.ml.model import (
    ARTIFACT_DIR,
    FLOOD_TREES_FILE,
    HAZARDS,
    MODEL_FILE,
    OOF_FILE,
    load_model,
    logit,
    sigmoid,
)

_log = get_logger("praxis.ml.train")

MODEL_VERSION = "2026.12"
SEED = 7
TRAIN_START, LABEL_END = 1990, 2019
FOLDS = ((2010, 2011), (2012, 2013), (2014, 2015), (2016, 2017), (2018, 2019))
NORMALS_PERIOD = (1981, 2010)
# DesInventar coverage jumped in 2005; earlier "no event" days are often just
# unreported, so they count for less.
FULL_REPORTING_FROM, EARLY_WEIGHT = 2005, 0.4
# Share of district-days above each tier: elevated 5%, high 1%, extreme 0.2%.
TIER_QUANTILES = (0.95, 0.99, 0.998)
ALERT_BUDGETS = (0.002, 0.01, 0.02, 0.05, 0.10)
RELIABILITY_EDGES = (0.0, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.35, 1.0)

_TREE_PARAMS = {
    "objective": "binary",
    "learning_rate": 0.03,
    "num_leaves": 8,
    "min_data_in_leaf": 300,
    "feature_fraction": 0.5,
    "bagging_fraction": 0.7,
    "bagging_freq": 1,
    "lambda_l2": 10.0,
    "seed": SEED,
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 1,
    "verbose": -1,
}
_TREE_ROUNDS = 200
_LOGISTIC_C = 0.003

Scorer = Callable[[np.ndarray], np.ndarray]


def fit_trees(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> lgb.Booster:
    return lgb.train(_TREE_PARAMS, lgb.Dataset(x, y, weight=w), _TREE_ROUNDS)


def fit_linear(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> dict[str, object]:
    center, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1
    fitted = LogisticRegression(C=_LOGISTIC_C, max_iter=1000).fit(
        (x - center) / scale, y, sample_weight=w
    )
    return {
        "center": center.tolist(),
        "scale": scale.tolist(),
        "coef": fitted.coef_[0].tolist(),
        "intercept": float(fitted.intercept_[0]),
    }


def _linear_scorer(m: dict) -> Scorer:
    center, scale, coef = (np.array(m[k]) for k in ("center", "scale", "coef"))
    return lambda x: ((x - center) / scale) @ coef + m["intercept"]


def _trees_scorer(booster: lgb.Booster) -> Scorer:
    return lambda x: booster.predict(x, raw_score=True)


class _Data:
    """Design matrices and labels, indexed by calendar year."""

    def __init__(self) -> None:
        self.rain: Rainfall = load_rainfall()
        self.districts = load_districts()
        self.normals = fit_normals(self.rain.mean[year_slice(self.rain, *NORMALS_PERIOD)])
        self.features = build_features(
            self.rain.dates, self.rain.mean, self.rain.peak, self.districts, self.normals
        )
        self.labels = {h: build_labels(self.rain, h) for h in HAZARDS}

    def x(self, names: tuple[str, ...], first: int, last: int) -> np.ndarray:
        return stack(self.features, names, year_slice(self.rain, first, last))

    def y(self, hazard: str, first: int, last: int) -> np.ndarray:
        return self.labels[hazard][year_slice(self.rain, first, last)].ravel().astype("float64")

    def years(self, first: int, last: int) -> np.ndarray:
        """Calendar year of every flattened district-day row."""
        days = self.rain.dates[year_slice(self.rain, first, last)]
        return np.repeat(days.astype("datetime64[Y]").astype(int) + 1970, len(self.districts))

    def months(self, first: int, last: int) -> np.ndarray:
        days = self.rain.dates[year_slice(self.rain, first, last)]
        return np.repeat(days.astype("datetime64[M]").astype(int), len(self.districts))

    def weights(self, first: int, last: int) -> np.ndarray:
        return np.where(self.years(first, last) < FULL_REPORTING_FROM, EARLY_WEIGHT, 1.0)

    def climatology(self, hazard: str, last_train: int, first: int, last: int) -> np.ndarray:
        """Baseline: how often this district has an impact in this month."""
        n = len(self.districts)
        month = self.months(FULL_REPORTING_FROM, last_train) % 12
        district = np.tile(np.arange(n), len(month) // n)
        y = self.y(hazard, FULL_REPORTING_FROM, last_train)
        cell = month * n + district
        rate = np.bincount(cell, y, 12 * n) / np.maximum(np.bincount(cell, minlength=12 * n), 1)
        test_month = self.months(first, last) % 12
        return rate[test_month * n + np.tile(np.arange(n), len(test_month) // n)]


def _cross_validate(data: _Data, hazard: str) -> dict[str, np.ndarray]:
    """Out-of-fold raw scores (log-odds) for every candidate, 2010-2019."""
    names = {"trees": FLOOD_FEATURES, "logistic": LANDSLIDE_FEATURES}
    out: dict[str, list[np.ndarray]] = {
        k: [] for k in ("climatology", "rain_threshold", "logistic", "trees")
    }
    for first, last in FOLDS:
        until = first - 1
        y, w = data.y(hazard, TRAIN_START, until), data.weights(TRAIN_START, until)
        trees = fit_trees(data.x(names["trees"], TRAIN_START, until), y, w)
        linear = fit_linear(data.x(names["logistic"], TRAIN_START, until), y, w)
        out["trees"].append(_trees_scorer(trees)(data.x(names["trees"], first, last)))
        out["logistic"].append(_linear_scorer(linear)(data.x(names["logistic"], first, last)))
        out["rain_threshold"].append(data.x(("rain_3d_rel",), first, last)[:, 0])
        out["climatology"].append(data.climatology(hazard, until, first, last))
        _log.info("ml.fold_done", hazard=hazard, test=f"{first}-{last}")
    return {k: np.concatenate(v) for k, v in out.items()}


def _forward_calibrated(raw: np.ndarray, y: np.ndarray, years: np.ndarray) -> np.ndarray:
    """Calibrate each fold with a Platt fit on earlier folds only.

    The first fold has nothing before it, so it stays NaN and is left out of the
    calibration metrics.
    """
    p = np.full(len(raw), np.nan)
    for first, last in FOLDS[1:]:
        test, past = (years >= first) & (years <= last), years < first
        slope, intercept = fit_platt(raw[past], y[past])
        p[test] = sigmoid(slope * raw[test] + intercept)
    return p


def _deaths_matrix(rain: Rainfall, hazard: str) -> np.ndarray:
    column = {d.pcode: j for j, d in enumerate(load_districts())}
    deaths = np.zeros(rain.mean.shape)
    first, last = rain.dates[0].astype(date), rain.dates[-1].astype(date)
    for i in load_impacts():
        if i.hazard == hazard and first <= i.day <= last:
            deaths[rain.index_of(i.day), column[i.pcode]] += i.deaths + i.missing
    return deaths


def _alert_table(
    data: _Data, hazard: str, score: np.ndarray, baseline: np.ndarray
) -> list[dict[str, float]]:
    """What a fixed alert budget would have caught in 2010-2019, against the same
    number of alerts issued by the rainfall rule."""
    span = (FOLDS[0][0], FOLDS[-1][1])
    y = data.y(hazard, *span).astype(bool)
    deaths = _deaths_matrix(data.rain, hazard)[year_slice(data.rain, *span)]
    shape = deaths.shape

    def caught(ranking: np.ndarray, budget: float) -> tuple[float, float, float]:
        flagged = ranking >= np.quantile(ranking, 1 - budget)
        # A death on day t is caught if its district was flagged on t, t-1 or t-2.
        f = flagged.reshape(shape)
        warned = f.copy()
        for lead in range(1, HORIZON_DAYS + 1):
            warned[lead:] |= f[:-lead]
        return (
            float(y[flagged].mean()),
            float(flagged[y].mean()),
            float(deaths[warned].sum() / deaths.sum()),
        )

    table = []
    for budget in ALERT_BUDGETS:
        hit_rate, impacts, toll = caught(score, budget)
        base_hit_rate, base_impacts, base_toll = caught(baseline, budget)
        table.append(
            {
                "budget": budget,
                "alerts_per_district_year": round(budget * 365.25, 1),
                "hit_rate": round(hit_rate, 3),
                "impacts_caught": round(impacts, 3),
                "deaths_caught": round(toll, 3),
                "baseline_hit_rate": round(base_hit_rate, 3),
                "baseline_impacts_caught": round(base_impacts, 3),
                "baseline_deaths_caught": round(base_toll, 3),
            }
        )
    return table


def _evaluate(data: _Data, hazard: str, chosen: str) -> tuple[dict, np.ndarray, dict]:
    span = (FOLDS[0][0], FOLDS[-1][1])
    y, years = data.y(hazard, *span), data.years(*span)
    raw = _cross_validate(data, hazard)
    candidates = {}
    for name, score in raw.items():
        per_fold = [
            average_precision(y[m], score[m])
            for m in ((years >= a) & (years <= b) for a, b in FOLDS)
        ]
        candidates[name] = {
            "average_precision": round(average_precision(y, score), 4),
            "roc_auc": round(roc_auc(y, score), 4),
            "per_fold_ap": [round(v, 3) for v in per_fold],
        }

    calibrated = _forward_calibrated(raw[chosen], y, years)
    scored = ~np.isnan(calibrated)
    slope, intercept = fit_platt(raw[chosen], y)
    shipped = sigmoid(slope * raw[chosen] + intercept)
    report = {
        "chosen": chosen,
        "positives": int(y.sum()),
        "district_days": len(y),
        "base_rate": round(float(y.mean()), 5),
        "candidates": candidates,
        "lift_over_chance": round(average_precision(y, raw[chosen]) / float(y.mean()), 1),
        "gain_over_rain_threshold": block_bootstrap_gain(
            y, raw[chosen], raw["rain_threshold"], data.months(*span), draws=400, seed=SEED
        ),
        "brier_skill": round(
            brier_skill(y[scored], calibrated[scored], float(y[~scored].mean())), 4
        ),
        "reliability": reliability(y[scored], calibrated[scored], RELIABILITY_EDGES),
        "alert_budget": _alert_table(data, hazard, raw[chosen], raw["rain_threshold"]),
    }
    parameters = {
        "platt": {"slope": slope, "intercept": intercept},
        "tier_thresholds": [round(float(np.quantile(shipped, q)), 5) for q in TIER_QUANTILES],
    }
    return report, shipped.reshape(-1, len(data.districts)), parameters


def event_probability(probability: np.ndarray) -> np.ndarray:
    """A district's peak daily probability over an event window."""
    return probability.max(axis=0)


def _case_study_ditwah() -> dict[str, object]:
    """Score Cyclone Ditwah with the shipped model and the official toll."""
    from app.ingest.reference import read_report

    model, rain = load_model(), load_rainfall()
    lo, hi = rain.index_of(date(2025, 9, 1)), rain.index_of(date(2025, 11, 30)) + 1
    scores = model.score(rain.dates[lo:hi], rain.mean[lo:hi], rain.peak[lo:hi], explain=False)
    window = slice(-6, None)  # 25 to 30 November
    slide = event_probability(scores["landslide"].probability[window])
    flood = event_probability(scores["flood"].probability[window])
    rows = {r["pcode"]: r for r in read_report("ditwah_2025_dmc_sitrep.csv")}
    pcodes = [d.pcode for d in model.districts]
    toll = np.array([rows[p]["deaths"] + rows[p]["missing"] for p in pcodes], dtype=float)
    houses = np.array([rows[p]["houses_destroyed"] for p in pcodes], dtype=float)
    top = np.argsort(-slide)[:4]
    either = 1 - (1 - slide) * (1 - flood)
    return {
        "event": "Cyclone Ditwah, November 2025",
        "note": "Scored from observed satellite rainfall, not a forecast, by a model "
        "whose newest training label is from 2019.",
        "top_landslide_districts": [
            {
                "name": model.districts[i].name,
                "probability": round(float(slide[i]), 3),
                "deaths_and_missing": int(toll[i]),
            }
            for i in top
        ],
        "toll_share_in_top_4": round(float(toll[top].sum() / toll.sum()), 3),
        "spearman_toll": round(spearman(either, toll), 2),
        "spearman_houses_destroyed": round(spearman(either, houses), 2),
    }


def train() -> dict[str, object]:
    """Run evaluation, refit on all labels, write artefacts, return the card."""
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    data = _Data()
    evaluation, parameters, oof = {}, {}, {}
    for hazard, chosen in (("flood", "trees"), ("landslide", "logistic")):
        evaluation[hazard], oof[hazard], parameters[hazard] = _evaluate(data, hazard, chosen)

    span = (TRAIN_START, LABEL_END)
    weights = data.weights(*span)
    trees = fit_trees(data.x(FLOOD_FEATURES, *span), data.y("flood", *span), weights)
    trees.save_model(str(FLOOD_TREES_FILE))
    parameters["landslide"]["linear"] = fit_linear(
        data.x(LANDSLIDE_FEATURES, *span), data.y("landslide", *span), weights
    )
    np.savez_compressed(
        OOF_FILE,
        start=f"{FOLDS[0][0]}-01-01",
        **{h: oof[h].astype("float16") for h in HAZARDS},
    )
    spec: dict[str, object] = {
        "version": MODEL_VERSION,
        "trained_on": list(span),
        "horizon_days": HORIZON_DAYS,
        "normals": {k: np.round(v, 4).tolist() for k, v in vars(data.normals).items()},
        **parameters,
        "evaluation": {
            "protocol": "Rolling origin: each two-year block of 2010-2019 is scored by a "
            "model fitted only on earlier years.",
            "folds": [f"{a}-{b}" for a, b in FOLDS],
            **evaluation,
        },
    }
    MODEL_FILE.write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    load_model.cache_clear()
    spec["evaluation"]["case_study"] = _case_study_ditwah()  # type: ignore[index]
    MODEL_FILE.write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    load_model.cache_clear()
    _log.info("ml.trained", version=MODEL_VERSION)
    return spec["evaluation"]  # type: ignore[return-value]


__all__ = ["event_probability", "logit", "train"]
