"""Evaluation metrics for rare-event probability forecasts."""

from __future__ import annotations

import numpy as np

from app.ml.model import logit, sigmoid


def average_precision(y: np.ndarray, score: np.ndarray) -> float:
    """Area under the precision-recall curve (step interpolation, tie-aware)."""
    order = np.argsort(-score, kind="stable")
    y, score = y[order].astype("float64"), score[order]
    if y.sum() == 0:
        return 0.0
    last_of_tie = np.append(np.flatnonzero(np.diff(score)), len(y) - 1)
    hits = np.cumsum(y)[last_of_tie]
    precision = hits / (last_of_tie + 1)
    recall = hits / y.sum()
    return float(np.sum(np.diff(recall, prepend=0.0) * precision))


def _average_ranks(x: np.ndarray) -> np.ndarray:
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    return ((ends - counts + 1 + ends) / 2)[inverse]


def roc_auc(y: np.ndarray, score: np.ndarray) -> float:
    """Probability that a random positive outranks a random negative."""
    positives = int(y.sum())
    negatives = len(y) - positives
    if positives == 0 or negatives == 0:
        return float("nan")
    rank_sum = _average_ranks(score)[y.astype(bool)].sum()
    return float((rank_sum - positives * (positives + 1) / 2) / (positives * negatives))


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    """Rank correlation with average ranks for ties; 0 if either is constant."""
    ra, rb = _average_ranks(np.asarray(a)), _average_ranks(np.asarray(b))
    if ra.std() == 0 or rb.std() == 0:
        return 0.0
    return float(np.corrcoef(ra, rb)[0, 1])


def brier_skill(y: np.ndarray, p: np.ndarray, reference: float) -> float:
    """1 - Brier / Brier of always forecasting ``reference``. Positive is better."""
    return float(1 - np.mean((p - y) ** 2) / np.mean((reference - y) ** 2))


def fit_platt(raw: np.ndarray, y: np.ndarray, iterations: int = 100) -> tuple[float, float]:
    """Maximum-likelihood fit of ``P = sigmoid(slope * raw + intercept)``.

    Newton's method with step halving, since a full step can overshoot when the
    starting guess saturates the sigmoid.
    """
    x = np.column_stack([raw, np.ones_like(raw)])

    def loss(beta: np.ndarray) -> float:
        z = x @ beta
        return float(np.mean(np.logaddexp(0, z) - y * z))

    beta = np.array([0.0, float(logit(np.array(y.mean())))])
    current = loss(beta)
    for _ in range(iterations):
        p = sigmoid(x @ beta)
        hessian = x.T @ (x * (p * (1 - p))[:, None]) + 1e-9 * len(y) * np.eye(2)
        step = np.linalg.solve(hessian, x.T @ (y - p))
        while (proposed := loss(beta + step)) > current and np.abs(step).max() > 1e-10:
            step /= 2
        beta, current = beta + step, proposed
        if np.abs(step).max() < 1e-9:
            break
    return float(beta[0]), float(beta[1])


def reliability(y: np.ndarray, p: np.ndarray, edges: tuple[float, ...]) -> list[dict[str, float]]:
    """Forecast vs observed frequency inside fixed probability bins."""
    bins = np.clip(np.digitize(p, edges) - 1, 0, len(edges) - 2)
    out = []
    for i in range(len(edges) - 1):
        mask = bins == i
        if mask.sum() >= 20:
            out.append(
                {
                    "forecast": round(float(p[mask].mean()), 4),
                    "observed": round(float(y[mask].mean()), 4),
                    "count": int(mask.sum()),
                }
            )
    return out


def block_bootstrap_gain(
    y: np.ndarray, new: np.ndarray, old: np.ndarray, blocks: np.ndarray, *, draws: int, seed: int
) -> dict[str, float]:
    """95% interval for AP(new) - AP(old), resampling whole blocks (months).

    District-days in the same storm are not independent, so resampling rows
    would give a falsely tight interval.
    """
    rng = np.random.default_rng(seed)
    unique = np.unique(blocks)
    rows = [np.flatnonzero(blocks == b) for b in unique]
    gains = []
    for _ in range(draws):
        pick = np.concatenate([rows[i] for i in rng.integers(0, len(unique), len(unique))])
        gains.append(average_precision(y[pick], new[pick]) - average_precision(y[pick], old[pick]))
    low, high = np.quantile(gains, [0.025, 0.975])
    return {
        "gain": round(average_precision(y, new) - average_precision(y, old), 4),
        "ci_low": round(float(low), 4),
        "ci_high": round(float(high), 4),
    }


__all__ = [
    "average_precision",
    "block_bootstrap_gain",
    "brier_skill",
    "fit_platt",
    "logit",
    "reliability",
    "roc_auc",
    "spearman",
]
