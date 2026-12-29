"""Zonal statistics core on tiny synthetic rasters (no file I/O)."""

from __future__ import annotations

import numpy as np

from app.etl.zonal import (
    metric_pixel_size,
    slope_degrees,
    summarize_susceptibility,
    summarize_terrain,
)


def test_slope_of_flat_is_zero() -> None:
    dem = np.full((5, 5), 100.0)
    slope = slope_degrees(dem, px_m=90.0, py_m=90.0)
    assert np.allclose(slope, 0.0)


def test_slope_of_known_ramp() -> None:
    # A 1 m rise per 1 m east → 45°.
    dem = np.tile(np.arange(5, dtype="float64"), (5, 1))  # increases by 1 per column
    slope = slope_degrees(dem, px_m=1.0, py_m=1.0)
    assert np.allclose(slope, 45.0, atol=1e-6)


def test_summarize_terrain_elevation_and_steepshare() -> None:
    # Left half flat (0°), right half a steep ramp (> 25°).
    dem = np.zeros((4, 8), dtype="float64")
    dem[:, 4:] = np.tile(np.arange(4) * 100.0, (4, 1))  # steep on the right
    stats = summarize_terrain(dem, px_m=90.0, py_m=90.0)
    assert stats.elev_mean_m is not None
    assert stats.slope_gt25_share is not None
    assert 0.0 < stats.slope_gt25_share < 1.0


def test_summarize_terrain_all_nodata() -> None:
    dem = np.full((3, 3), np.nan)
    stats = summarize_terrain(dem, px_m=90.0, py_m=90.0)
    assert stats.elev_mean_m is None
    assert stats.slope_gt25_share is None


def test_summarize_susceptibility_mean_and_high_share() -> None:
    vals = np.array([[1.0, 2.0], [4.0, 5.0]])
    mean, high = summarize_susceptibility(vals, high_threshold=4.0)
    assert mean == 3.0
    assert high == 0.5  # two of four pixels >= 4
    assert summarize_susceptibility(np.full((2, 2), np.nan), high_threshold=4.0) == (None, None)


def test_metric_pixel_size_shrinks_with_latitude() -> None:
    from affine import Affine

    tr = Affine(0.00083, 0, 79.0, 0, -0.00083, 7.0)
    px_eq, _ = metric_pixel_size(tr, lat_deg=0.0)
    px_lk, _ = metric_pixel_size(tr, lat_deg=7.0)
    assert px_lk < px_eq  # longitude metres shrink away from the equator
