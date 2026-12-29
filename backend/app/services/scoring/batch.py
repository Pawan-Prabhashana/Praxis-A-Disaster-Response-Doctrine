"""Vectorised scoring: the formulas in ``core.py`` over many plans and samples.

Shapes: S samples, C candidate plans, R districts. The stress test uses one plan
and many samples; the optimiser uses many plans against shared samples.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.services.scoring.core import WEIGHTS

METRIC_KEYS = tuple(WEIGHTS)


@dataclass(frozen=True)
class Samples:
    """Uncertain quantities, one row per sample (or per sample and district)."""

    displacement_rate: np.ndarray  # (S,)
    team_capacity: np.ndarray  # (S,)
    boat_capacity: np.ndarray  # (S,)
    shelter_capacity_factor: np.ndarray  # (S,)
    closure_severity: np.ndarray  # (S,)
    at_risk: np.ndarray  # (S, R)


@dataclass(frozen=True)
class Plans:
    """Candidate plans, one row per plan."""

    priority: np.ndarray  # (C, R) bool
    evacuated: np.ndarray  # (C, R) bool
    shelters_reachable: np.ndarray  # (C, R)
    shelters_cut_off: np.ndarray  # (C, R)
    capacity_reachable: np.ndarray  # (C, R)
    capacity_cut_off: np.ndarray  # (C, R)
    teams: np.ndarray  # (C,)
    boats: np.ndarray  # (C,)
    even_allocation: np.ndarray  # (C,) bool
    avoid_cut_off: np.ndarray  # (C,) bool


def _ratio(numerator: np.ndarray, denominator: np.ndarray) -> np.ndarray:
    """Elementwise clamp of a ratio to [0, 1]; 0 where the denominator is 0."""
    safe = np.where(denominator > 0, denominator, 1.0)
    return np.where(denominator > 0, np.clip(numerator / safe, 0.0, 1.0), 0.0)


def score_batch(
    plans: Plans, samples: Samples, *, shelter_factor: float, rescue_factor: float
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Return overall scores (S, C) on 0..100 and each metric (S, C) on 0..1."""
    s = (slice(None), None, None)  # broadcast (S,) to (S, 1, 1)
    priority = plans.priority[None]
    at_risk = samples.at_risk[:, None, :]
    covered = np.where(priority, at_risk, 0.0)

    displaced = samples.displacement_rate[s] * covered
    evacuated = plans.evacuated[None]
    shelter_need = displaced * np.where(evacuated, shelter_factor, 1.0)
    rescue_need = displaced * np.where(evacuated, rescue_factor, 1.0)

    severity = samples.closure_severity[s]
    reachable = np.where(plans.priority, plans.shelters_reachable, 0.0)[None]
    cut_named = np.where(plans.priority, plans.shelters_cut_off, 0.0)[None]
    beds_reachable = np.where(plans.priority, plans.capacity_reachable, 0.0)[None]
    beds_cut_off = np.where(plans.priority, plans.capacity_cut_off, 0.0)[None]
    named = reachable + cut_named
    cut_off = np.minimum(named, cut_named * severity)

    kept = reachable - np.minimum(reachable, np.maximum(0.0, cut_off - cut_named))
    capacity_avoid = beds_reachable * _ratio(kept, reachable)
    capacity_hedge = np.where(
        severity <= 1.0,
        beds_reachable + beds_cut_off * _ratio(cut_named - cut_off, cut_named),
        beds_reachable * _ratio(named - cut_off, reachable),
    )
    avoid = plans.avoid_cut_off[None, :, None]
    opened = np.where(avoid, reachable, named)
    usable = np.where(avoid, kept, named - cut_off)
    capacity = np.where(avoid, capacity_avoid, capacity_hedge)
    capacity = capacity * samples.shelter_capacity_factor[s]

    total_rescue = rescue_need.sum(-1)
    left_out = samples.displacement_rate[:, None] * np.where(priority, 0.0, at_risk).sum(-1)
    supply = (
        samples.team_capacity[:, None] * plans.teams[None]
        + samples.boat_capacity[:, None] * plans.boats[None]
    )
    share = supply / np.maximum(plans.priority.sum(-1), 1)[None]
    served = np.where(
        plans.even_allocation[None],
        np.minimum(share[..., None], rescue_need).sum(-1),
        np.minimum(supply, total_rescue),
    )

    metrics = {
        "population_coverage": _ratio(covered.sum(-1), at_risk.sum(-1)),
        "shelter_adequacy": _ratio(
            np.minimum(capacity, shelter_need).sum(-1), shelter_need.sum(-1) + left_out
        ),
        "accessibility": np.broadcast_to(
            _ratio(usable.sum(-1), opened.sum(-1)), total_rescue.shape
        ),
        "resource_adequacy": _ratio(served, total_rescue + left_out),
    }
    overall: np.ndarray | float = 100.0
    for key in METRIC_KEYS:
        overall = overall * metrics[key] ** WEIGHTS[key]
    return overall, metrics
