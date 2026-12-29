"""The stress-test engine: seeded Monte Carlo over the scoring formulas.

Draws N joint samples of the uncertain inputs, scores the plan under each, and
summarises the spread into confidence bands and a robustness measure. Pure and
deterministic given a seed.
"""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field

from app.services.scoring.batch import METRIC_KEYS, score_batch
from app.services.scoring.core import score
from app.services.scoring.models import ScoringInputs
from app.services.scoring.uncertainty import UncertaintyConfig, as_plan, draw_samples

STRESS_SCHEMA_VERSION = 2
_HISTOGRAM_BINS = 20  # over the 0..100 score range


class HistogramBin(BaseModel):
    start: float
    end: float
    count: int


class DistributionSummary(BaseModel):
    """Summary statistics for one distribution of scores (0..100)."""

    mean: float
    median: float
    std: float
    p05: float
    p25: float
    p75: float
    p95: float
    min: float
    max: float
    histogram: list[HistogramBin] = Field(default_factory=list)


class Robustness(BaseModel):
    """Downside-focused robustness of the overall score under uncertainty."""

    worst_plausible: float  # p05 — "at least this in 95% of modeled conditions"
    probability_meets_target: float  # share of iterations with overall >= target
    target_score: float
    median: float


class StressResult(BaseModel):
    """Aggregated Monte Carlo result for one playbook."""

    version: int = STRESS_SCHEMA_VERSION
    seed: int
    n_iterations: int
    point_overall: float  # deterministic score (all params at point values)
    overall: DistributionSummary
    metrics: dict[str, DistributionSummary]
    robustness: Robustness
    config: UncertaintyConfig
    uses_synthetic_data: bool
    epistemic_note: str


def _summarize(values: np.ndarray, *, with_histogram: bool = False) -> DistributionSummary:
    p05, p25, median, p75, p95 = np.percentile(values, [5, 25, 50, 75, 95])
    histogram = []
    if with_histogram:
        counts, edges = np.histogram(values, bins=_HISTOGRAM_BINS, range=(0.0, 100.0))
        histogram = [
            HistogramBin(start=float(lo), end=float(hi), count=int(c))
            for lo, hi, c in zip(edges[:-1], edges[1:], counts, strict=True)
        ]
    return DistributionSummary(
        mean=round(float(values.mean()), 2),
        median=round(float(median), 2),
        std=round(float(values.std()), 2),
        p05=round(float(p05), 2),
        p25=round(float(p25), 2),
        p75=round(float(p75), 2),
        p95=round(float(p95), 2),
        min=round(float(values.min()), 2),
        max=round(float(values.max()), 2),
        histogram=histogram,
    )


_EPISTEMIC_NOTE = (
    "Modeled (epistemic) uncertainty: Monte Carlo over documented parameter "
    "distributions, not measured forecast spread. See docs/UNCERTAINTY.md."
)


def run_stress_test(
    base: ScoringInputs,
    config: UncertaintyConfig,
    *,
    n_iterations: int,
    seed: int,
) -> StressResult:
    """Run the seeded Monte Carlo and summarise the distribution of scores."""
    samples = draw_samples(base, config, n=n_iterations, seed=seed)
    overall, metrics = score_batch(
        as_plan(base),
        samples,
        shelter_factor=base.assumptions.evacuation_shelter_factor,
        rescue_factor=base.assumptions.evacuation_rescue_factor,
    )
    summary = _summarize(overall[:, 0], with_histogram=True)
    target = config.target_score
    return StressResult(
        seed=seed,
        n_iterations=n_iterations,
        point_overall=score(base).overall,
        overall=summary,
        metrics={k: _summarize(100.0 * metrics[k][:, 0]) for k in METRIC_KEYS},
        robustness=Robustness(
            worst_plausible=summary.p05,
            probability_meets_target=round(float((overall[:, 0] >= target).mean()), 4),
            target_score=target,
            median=summary.median,
        ),
        config=config,
        uses_synthetic_data=True,
        epistemic_note=_EPISTEMIC_NOTE,
    )
