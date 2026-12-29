"""Raster zonal statistics for district static features.

Two layers: a thin rasterio reader that masks a raster to a polygon, and pure
NumPy summarisers (elevation/slope, susceptibility) that operate on arrays so
they can be unit-tested on tiny synthetic rasters with no file I/O.

Slope is computed from the DEM with a metric pixel size (derived from the raster
transform and latitude) so the > 25° share is physically meaningful.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

_EARTH_M_PER_DEG = 111_320.0  # metres per degree of latitude (WGS84 approx)


@dataclass(frozen=True)
class TerrainStats:
    """Elevation + slope zonal summary for one polygon."""

    elev_mean_m: float | None
    elev_p90_m: float | None
    slope_mean_deg: float | None
    slope_p90_deg: float | None
    slope_gt25_share: float | None


def _finite(a: np.ndarray) -> np.ndarray:
    return a[np.isfinite(a)]


def slope_degrees(dem: np.ndarray, px_m: float, py_m: float) -> np.ndarray:
    """Per-pixel slope in degrees from a DEM window (NaN = nodata).

    Uses a central-difference gradient with metric pixel spacing. NaNs propagate
    to their neighbours' gradients; those pixels become NaN in the result.
    """
    dem = dem.astype("float64")
    dzdy, dzdx = np.gradient(dem, py_m, px_m)
    grade = np.sqrt(dzdx**2 + dzdy**2)
    return np.degrees(np.arctan(grade))


def metric_pixel_size(transform, lat_deg: float) -> tuple[float, float]:
    """Pixel (width, height) in metres for a geographic raster transform."""
    px_deg = abs(transform.a)
    py_deg = abs(transform.e)
    px_m = px_deg * _EARTH_M_PER_DEG * math.cos(math.radians(lat_deg))
    py_m = py_deg * _EARTH_M_PER_DEG
    return px_m, py_m


def summarize_terrain(dem: np.ndarray, px_m: float, py_m: float) -> TerrainStats:
    """Elevation + slope stats over a DEM window (NaN outside the polygon)."""
    elev = _finite(dem)
    if elev.size == 0:
        return TerrainStats(None, None, None, None, None)
    slope = slope_degrees(dem, px_m, py_m)
    slp = _finite(slope)
    if slp.size == 0:
        return TerrainStats(
            float(elev.mean()), float(np.percentile(elev, 90)), None, None, None
        )
    return TerrainStats(
        elev_mean_m=float(elev.mean()),
        elev_p90_m=float(np.percentile(elev, 90)),
        slope_mean_deg=float(slp.mean()),
        slope_p90_deg=float(np.percentile(slp, 90)),
        slope_gt25_share=float((slp > 25.0).mean()),
    )


def summarize_susceptibility(
    values: np.ndarray, *, high_threshold: float
) -> tuple[float | None, float | None]:
    """Mean susceptibility and the share of pixels at/above ``high_threshold``.

    Returns ``(mean, high_share)``; both ``None`` when the window is all nodata.
    """
    vals = _finite(values)
    if vals.size == 0:
        return None, None
    return float(vals.mean()), float((vals >= high_threshold).mean())


def read_masked(
    raster_path: str, geom_wgs84, all_touched: bool = True
) -> tuple[np.ndarray, object]:
    """Mask a raster to one WGS84 polygon; return (2D float array with NaN
    outside/nodata, transform). Imported lazily so the module loads without
    rasterio where only the pure summarisers are used (e.g. unit tests)."""
    import rasterio
    from rasterio.mask import mask as rio_mask
    from rasterio.warp import transform_geom

    with rasterio.open(raster_path) as src:
        geom = geom_wgs84.__geo_interface__
        if src.crs and src.crs.to_epsg() != 4326:
            geom = transform_geom("EPSG:4326", src.crs, geom)
        out, out_transform = rio_mask(src, [geom], crop=True, filled=True, all_touched=all_touched)
        band = out[0].astype("float64")
        nodata = src.nodata
    if nodata is not None:
        band[band == nodata] = np.nan
    return band, out_transform
