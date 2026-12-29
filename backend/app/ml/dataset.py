"""Packaged training data: daily district rainfall, loss records, terrain.

The files under ``data/`` are small, derived from open sources by
``python -m app.cli ml build-data``, and committed so that training and the
historical replay work from a fresh clone without re-downloading anything.
"""

from __future__ import annotations

import csv
import gzip
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).parent / "data"
RAINFALL_FILE = DATA_DIR / "rainfall_chirps.npz"
IMPACTS_FILE = DATA_DIR / "impacts_desinventar.csv.gz"
DISTRICTS_FILE = DATA_DIR / "districts.csv"
RAIN_POINTS_FILE = DATA_DIR / "rain_points.csv"

FLOOD_TYPES = frozenset({"flood", "flash_flood", "urban_flood", "heavy_rain", "cyclone"})
LANDSLIDE_TYPES = frozenset({"landslide"})


@dataclass(frozen=True)
class District:
    """Static facts about one district used as model inputs."""

    pcode: str
    name: str
    lon: float
    lat: float
    elevation_m: float
    slope_deg: float
    landslide_prone_share: float
    density: float
    coast_km: float


@dataclass(frozen=True)
class Rainfall:
    """Daily rainfall per district: area mean and wettest grid cell (mm)."""

    dates: np.ndarray  # datetime64[D], shape (T,)
    mean: np.ndarray  # (T, D)
    peak: np.ndarray  # (T, D)

    def index_of(self, day: date) -> int:
        """Row of ``day``; raises ``KeyError`` outside the record."""
        i = (np.datetime64(day, "D") - self.dates[0]).astype(int)
        if not 0 <= i < len(self.dates):
            raise KeyError(day)
        return int(i)


@dataclass(frozen=True)
class Impact:
    """One day's recorded losses in one district, by hazard family."""

    day: date
    pcode: str
    hazard: str  # "flood" | "landslide" | "wind"
    deaths: int
    missing: int
    affected: int
    houses: int


@lru_cache(maxsize=1)
def load_districts() -> tuple[District, ...]:
    """All 25 districts in P-code order, the column order of every matrix."""
    with DISTRICTS_FILE.open(newline="", encoding="utf-8") as fh:
        return tuple(
            District(
                pcode=r["pcode"],
                name=r["name"],
                **{
                    k: float(r[k])
                    for k in (
                        "lon", "lat", "elevation_m", "slope_deg",
                        "landslide_prone_share", "density", "coast_km",
                    )
                },
            )
            for r in csv.DictReader(fh)
        )  # fmt: skip


@lru_cache(maxsize=1)
def load_rainfall() -> Rainfall:
    """The CHIRPS record, stored as tenths of a millimetre."""
    with np.load(RAINFALL_FILE) as z:
        start = date.fromisoformat(str(z["start"]))
        mean = z["mean"].astype("float32") / 10
        peak = z["peak"].astype("float32") / 10
    return Rainfall(day_axis(start, len(mean)), mean, peak)


@lru_cache(maxsize=1)
def load_impacts() -> tuple[Impact, ...]:
    """Loss records aggregated to district-day-hazard."""
    with gzip.open(IMPACTS_FILE, "rt", newline="", encoding="utf-8") as fh:
        return tuple(
            Impact(
                date.fromisoformat(r["date"]), r["pcode"], r["hazard"],
                *(int(r[k]) for k in ("deaths", "missing", "affected", "houses")),
            )
            for r in csv.DictReader(fh)
        )  # fmt: skip


def is_material(impact: Impact) -> bool:
    """Whether a district-day counts as a positive label.

    Thresholds drop nuisance reports: a flood needs a death, 500 people affected
    or 50 damaged houses; a landslide, which is far more local, needs a death, 20
    people or 2 houses.
    """
    if impact.hazard == "flood":
        return impact.deaths > 0 or impact.affected >= 500 or impact.houses >= 50
    if impact.hazard == "landslide":
        return impact.deaths > 0 or impact.affected >= 20 or impact.houses >= 2
    return False


HORIZON_DAYS = 2  # a label covers the day itself and the two days after


def build_labels(rain: Rainfall, hazard: str) -> np.ndarray:
    """(T, D) labels: a material impact on day t, t+1 or t+2.

    The window absorbs the lag between rain, onset and the reported date.
    """
    column = {d.pcode: j for j, d in enumerate(load_districts())}
    hits = np.zeros(rain.mean.shape, dtype=bool)
    first, last = rain.dates[0].astype(date), rain.dates[-1].astype(date)
    for impact in load_impacts():
        if impact.hazard == hazard and first <= impact.day <= last and is_material(impact):
            hits[rain.index_of(impact.day), column[impact.pcode]] = True
    labels = hits.copy()
    for lead in range(1, HORIZON_DAYS + 1):
        labels[:-lead] |= hits[lead:]
    return labels


def year_slice(rain: Rainfall, first: int, last: int) -> slice:
    """Rows from 1 January ``first`` to 31 December ``last`` inclusive."""
    lo = (np.datetime64(f"{first}-01-01") - rain.dates[0]).astype(int)
    hi = (np.datetime64(f"{last + 1}-01-01") - rain.dates[0]).astype(int)
    return slice(max(0, int(lo)), min(len(rain.dates), int(hi)))


def day_axis(start: date, days: int) -> np.ndarray:
    """``days`` consecutive ``datetime64[D]`` values from ``start``."""
    return np.datetime64(start, "D") + np.arange(days).astype("timedelta64[D]")
