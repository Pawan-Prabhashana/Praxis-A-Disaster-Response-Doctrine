"""Score past days from the packaged rainfall record.

Days in the validation span use the stored out-of-fold probabilities, because the
shipped model was refitted on those years and would be grading its own homework.
Later days are scored live by the shipped model, which never saw them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

import numpy as np

from app.ml.dataset import load_rainfall
from app.ml.features import WARMUP_DAYS
from app.ml.model import HAZARDS, OOF_FILE, HazardScore, load_model


class OutsideRecordError(ValueError):
    """The requested day has no unbiased score."""


@dataclass(frozen=True)
class Replay:
    """Probabilities for consecutive past days."""

    dates: list[date]
    rain: np.ndarray  # (T, D) district-mean mm
    scores: dict[str, HazardScore]
    out_of_fold: bool


@lru_cache(maxsize=1)
def _out_of_fold() -> tuple[date, dict[str, np.ndarray]]:
    with np.load(OOF_FILE) as z:
        return date.fromisoformat(str(z["start"])), {h: z[h].astype("float64") for h in HAZARDS}


def replay_bounds() -> tuple[date, date]:
    """First and last day that can be replayed."""
    return _out_of_fold()[0], load_rainfall().dates[-1].astype(date)


def replay(start: date, end: date) -> Replay:
    """Scores for ``start`` to ``end`` inclusive, never from an in-sample model."""
    first, last = replay_bounds()
    if start > end or start < first or end > last:
        raise OutsideRecordError(f"Replay covers {first} to {last}")
    oof_start, oof = _out_of_fold()
    oof_end = oof_start + timedelta(days=len(oof["flood"]) - 1)
    rain = load_rainfall()
    lo, hi = rain.index_of(start), rain.index_of(end) + 1
    dates = [d.astype(date) for d in rain.dates[lo:hi]]

    if end <= oof_end:
        rows = slice((start - oof_start).days, (end - oof_start).days + 1)
        scores = {h: HazardScore(oof[h][rows], {}) for h in HAZARDS}
        return Replay(dates, rain.mean[lo:hi], scores, out_of_fold=True)
    if start <= oof_end:
        raise OutsideRecordError(f"A replay window cannot span {oof_end}")
    window = slice(lo - WARMUP_DAYS, hi)
    scores = load_model().score(rain.dates[window], rain.mean[window], rain.peak[window])
    return Replay(dates, rain.mean[lo:hi], scores, out_of_fold=False)


def event_risk(start: date, end: date) -> dict[str, dict[str, float]]:
    """Each district's peak daily probability per hazard over an event window."""
    scores = replay(start, end).scores
    return {
        d.pcode: {h: float(scores[h].probability[:, j].max()) for h in HAZARDS}
        for j, d in enumerate(load_model().districts)
    }
