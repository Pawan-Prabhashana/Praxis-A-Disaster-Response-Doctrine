"""Rainfall and terrain features, shared by training and live inference.

One function builds features for both, so a forecast is scored exactly the way
the training data was. Every value for day t uses rain up to and including t.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.ml.dataset import District

# Longest look-back any feature needs. Live callers must supply at least this
# much history before the first day they want scored.
WARMUP_DAYS = 45
_RECESSION = 0.9  # daily retention of the antecedent-precipitation index
_NEIGHBOURS = 4

FLOOD_FEATURES = (
    "rain_1d", "rain_2d", "rain_3d", "rain_5d", "rain_7d", "rain_14d", "rain_30d",
    "peak_1d", "peak_3d", "antecedent", "rain_1d_rel", "rain_3d_rel", "rain_7d_rel",
    "rain_30d_rel", "season_sin", "season_cos", "prone_share", "slope", "neighbours_3d",
    "island_3d",
)  # fmt: skip
LANDSLIDE_FEATURES = (
    "rain_1d_rel", "rain_3d_rel", "rain_7d_rel", "rain_30d_rel", "log_rain_3d", "log_rain_7d",
    "log_peak_3d", "log_antecedent", "log_rain_3d_x_prone", "log_rain_7d_x_prone",
    "season_sin", "season_cos", "prone_share", "slope", "coast_km", "density",
    "neighbours_3d", "island_3d",
)  # fmt: skip

# How raw features roll up into the drivers shown to a person.
DRIVER_GROUPS: dict[str, tuple[str, ...]] = {
    "recent_rain": (
        "rain_1d", "rain_2d", "rain_3d", "rain_1d_rel", "rain_3d_rel", "log_rain_3d",
    ),
    "peak_rain": ("peak_1d", "peak_3d", "log_peak_3d"),
    "wet_ground": (
        "rain_5d", "rain_7d", "rain_14d", "rain_30d", "antecedent", "rain_7d_rel",
        "rain_30d_rel", "log_rain_7d", "log_antecedent",
    ),
    "terrain": (
        "prone_share", "slope", "coast_km", "density", "log_rain_3d_x_prone",
        "log_rain_7d_x_prone",
    ),
    "regional_rain": ("neighbours_3d", "island_3d"),
    "season": ("season_sin", "season_cos"),
}  # fmt: skip


@dataclass(frozen=True)
class Normals:
    """Per-district rainfall normals, fitted on 1981-2010 and then frozen."""

    p99_1d: np.ndarray
    p99_3d: np.ndarray
    p99_7d: np.ndarray
    annual: np.ndarray


def rolling_sum(x: np.ndarray, window: int) -> np.ndarray:
    """Trailing sum over axis 0; early rows sum what is available."""
    total = np.cumsum(x, axis=0, dtype="float64")
    out = total.copy()
    out[window:] -= total[:-window]
    return out


def rolling_max(x: np.ndarray, window: int) -> np.ndarray:
    """Trailing maximum over axis 0."""
    out = x.copy()
    for lag in range(1, window):
        out[lag:] = np.maximum(out[lag:], x[:-lag])
    return out


def antecedent_index(rain: np.ndarray) -> np.ndarray:
    """Decayed sum of the last ``WARMUP_DAYS`` days, a proxy for soil wetness."""
    out = np.zeros_like(rain, dtype="float64")
    for lag in range(WARMUP_DAYS):
        out[lag:] += _RECESSION**lag * (rain if lag == 0 else rain[:-lag])
    return out


def fit_normals(rain: np.ndarray) -> Normals:
    """Compute normals from a reference period (rows are days)."""
    return Normals(
        p99_1d=np.quantile(rain, 0.99, axis=0),
        p99_3d=np.quantile(rolling_sum(rain, 3), 0.99, axis=0),
        p99_7d=np.quantile(rolling_sum(rain, 7), 0.99, axis=0),
        annual=rain.mean(axis=0) * 365.25,
    )


def neighbour_weights(districts: tuple[District, ...]) -> np.ndarray:
    """(D, D) row-stochastic weights over each district's nearest neighbours."""
    xy = np.array([[d.lon, d.lat] for d in districts])
    distance = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1))
    np.fill_diagonal(distance, np.inf)
    weights = np.zeros_like(distance)
    nearest = np.argsort(distance, axis=1)[:, :_NEIGHBOURS]
    np.put_along_axis(weights, nearest, 1 / _NEIGHBOURS, axis=1)
    return weights


def build_features(
    dates: np.ndarray,
    mean: np.ndarray,
    peak: np.ndarray,
    districts: tuple[District, ...],
    normals: Normals,
) -> dict[str, np.ndarray]:
    """Named (T, D) feature matrices."""
    shape = mean.shape
    sums = {n: rolling_sum(mean, n) for n in (1, 2, 3, 5, 7, 14, 30)}
    peak_3d = rolling_max(peak, 3)
    antecedent = antecedent_index(mean)

    def per_district(values: list[float]) -> np.ndarray:
        return np.broadcast_to(np.array(values, dtype="float64"), shape)

    prone = per_district([d.landslide_prone_share for d in districts])
    day_of_year = (dates - dates.astype("datetime64[Y]")).astype(int) + 1
    angle = 2 * np.pi * day_of_year / 365.25
    log_3d, log_7d = np.log1p(sums[3]), np.log1p(sums[7])

    features = {f"rain_{n}d": v for n, v in sums.items()}
    features |= {
        "peak_1d": peak,
        "peak_3d": peak_3d,
        "antecedent": antecedent,
        "rain_1d_rel": mean / normals.p99_1d,
        "rain_3d_rel": sums[3] / normals.p99_3d,
        "rain_7d_rel": sums[7] / normals.p99_7d,
        "rain_30d_rel": sums[30] / normals.annual,
        "log_rain_3d": log_3d,
        "log_rain_7d": log_7d,
        "log_peak_3d": np.log1p(peak_3d),
        "log_antecedent": np.log1p(antecedent),
        "log_rain_3d_x_prone": log_3d * prone,
        "log_rain_7d_x_prone": log_7d * prone,
        "season_sin": np.broadcast_to(np.sin(angle)[:, None], shape),
        "season_cos": np.broadcast_to(np.cos(angle)[:, None], shape),
        "prone_share": prone,
        "slope": per_district([d.slope_deg for d in districts]),
        "coast_km": per_district([d.coast_km for d in districts]),
        "density": per_district([d.density for d in districts]),
        "neighbours_3d": sums[3] @ neighbour_weights(districts).T,
        "island_3d": np.broadcast_to(sums[3].mean(axis=1, keepdims=True), shape),
    }
    return features


def stack(features: dict[str, np.ndarray], names: tuple[str, ...], rows: slice) -> np.ndarray:
    """(rows * D, F) design matrix in district-within-day order."""
    return np.stack([features[n][rows] for n in names], axis=-1).reshape(-1, len(names))
