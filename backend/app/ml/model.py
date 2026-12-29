"""Inference: load the trained artefacts, score rainfall, explain the score.

Two hazards, two models. Floods use gradient-boosted trees; landslides use a
regularised logistic regression, which beat the trees in rolling-origin
validation. Both are Platt-calibrated on out-of-fold predictions and both give
exact additive log-odds contributions (TreeSHAP and linear terms).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import lightgbm as lgb
import numpy as np

from app.ml.dataset import District, load_districts
from app.ml.features import (
    DRIVER_GROUPS,
    FLOOD_FEATURES,
    LANDSLIDE_FEATURES,
    WARMUP_DAYS,
    Normals,
    build_features,
    stack,
)

ARTIFACT_DIR = Path(__file__).parent / "artifacts"
MODEL_FILE = ARTIFACT_DIR / "model.json"
FLOOD_TREES_FILE = ARTIFACT_DIR / "flood_lightgbm.txt"
OOF_FILE = ARTIFACT_DIR / "out_of_fold.npz"

HAZARDS = ("flood", "landslide")
TIERS = ("low", "elevated", "high", "extreme")


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(z, -60, 60)))


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


@dataclass(frozen=True)
class HazardScore:
    """One hazard's (T, D) probabilities and per-driver log-odds contributions."""

    probability: np.ndarray
    drivers: dict[str, np.ndarray]


class RiskModel:
    """The packaged model. Construct once; every method is read-only."""

    def __init__(self, spec: dict, trees: lgb.Booster, districts: tuple[District, ...]) -> None:
        self.spec = spec
        self.districts = districts
        self._trees = trees
        self._normals = Normals(**{k: np.array(v) for k, v in spec["normals"].items()})
        linear = spec["landslide"]["linear"]
        self._center = np.array(linear["center"])
        self._scale = np.array(linear["scale"])
        self._coef = np.array(linear["coef"])
        self._intercept = float(linear["intercept"])

    @property
    def version(self) -> str:
        return str(self.spec["version"])

    def score(
        self, dates: np.ndarray, mean: np.ndarray, peak: np.ndarray, *, explain: bool = True
    ) -> dict[str, HazardScore]:
        """Score every day after the warm-up period.

        ``dates`` must be consecutive; the result has ``len(dates) - WARMUP_DAYS``
        rows. ``mean`` and ``peak`` are (T, 25) in P-code order.
        """
        if len(dates) <= WARMUP_DAYS:
            raise ValueError(f"Need more than {WARMUP_DAYS} days of rainfall, got {len(dates)}")
        if mean.shape != (len(dates), len(self.districts)) or peak.shape != mean.shape:
            raise ValueError(f"Rainfall must be (days, {len(self.districts)}), got {mean.shape}")
        features = build_features(dates, mean, peak, self.districts, self._normals)
        rows = slice(WARMUP_DAYS, len(dates))
        shape = (len(dates) - WARMUP_DAYS, len(self.districts))
        return {
            "flood": self._score_flood(stack(features, FLOOD_FEATURES, rows), shape, explain),
            "landslide": self._score_landslide(
                stack(features, LANDSLIDE_FEATURES, rows), shape, explain
            ),
        }

    def _score_flood(self, x: np.ndarray, shape: tuple[int, int], explain: bool) -> HazardScore:
        raw = self._trees.predict(x, raw_score=True)
        contributions = self._trees.predict(x, pred_contrib=True)[:, :-1] if explain else None
        return self._calibrated("flood", raw, contributions, FLOOD_FEATURES, shape)

    def _score_landslide(self, x: np.ndarray, shape: tuple[int, int], explain: bool) -> HazardScore:
        terms = (x - self._center) / self._scale * self._coef
        raw = terms.sum(axis=1) + self._intercept
        return self._calibrated(
            "landslide", raw, terms if explain else None, LANDSLIDE_FEATURES, shape
        )

    def _calibrated(
        self,
        hazard: str,
        raw: np.ndarray,
        contributions: np.ndarray | None,
        names: tuple[str, ...],
        shape: tuple[int, int],
    ) -> HazardScore:
        slope = self.spec[hazard]["platt"]["slope"]
        offset = self.spec[hazard]["platt"]["intercept"]
        probability = sigmoid(slope * raw + offset).reshape(shape)
        if contributions is None:
            return HazardScore(probability, {})
        index = {n: i for i, n in enumerate(names)}
        drivers = {
            group: (
                slope * contributions[:, [index[n] for n in members if n in index]].sum(axis=1)
            ).reshape(shape)
            for group, members in DRIVER_GROUPS.items()
        }
        return HazardScore(probability, drivers)

    def tier(self, hazard: str, probability: float) -> str:
        """Alert tier; thresholds are out-of-fold quantiles (see the model card)."""
        level = sum(probability >= t for t in self.spec[hazard]["tier_thresholds"])
        return TIERS[level]


@lru_cache(maxsize=1)
def load_model() -> RiskModel:
    """Load the packaged artefacts (cached for the process)."""
    spec = json.loads(MODEL_FILE.read_text(encoding="utf-8"))
    return RiskModel(spec, lgb.Booster(model_file=str(FLOOD_TREES_FILE)), load_districts())
