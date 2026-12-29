"""Pure geometry/raster work on a satellite flood mask.

Two different products come out of the same raw polygons, and they must not be
confused:

* the **display extent**, closed and simplified so a pixelated mask reads as
  contiguous water on the map. Closing inflates the area, so it is never used in
  a calculation;
* the **exposure**, measured from the untouched mask against a 100 m population
  grid, which is what scoring uses.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import shapely
from rasterio.features import rasterize, shapes
from rasterio.transform import Affine, from_origin
from scipy import ndimage
from shapely.geometry import MultiPolygon, shape

_DISPLAY_CELL_DEG = 0.0008  # ~90 m working grid for the map layer
_CLOSE_CELLS = 2  # bridges gaps up to ~350 m between neighbouring cells
_MIN_DISPLAY_CELLS = 3  # drop isolated specks below ~2.5 ha
_SIMPLIFY_DEG = 0.0005  # ~50 m
_SUPERSAMPLE = 4  # sub-cells per population pixel side
_M_PER_DEG = 111_320.0


@dataclass(frozen=True)
class DistrictExposure:
    """Flooded area and exposed population of one district."""

    pcode: str
    flooded_km2: float
    exposed_population: float


def clean_parts(gdf: gpd.GeoDataFrame) -> np.ndarray:
    """Explode a mask to valid single polygons."""
    parts = shapely.make_valid(shapely.get_parts(gdf.geometry.values))
    parts = shapely.get_parts(parts)
    return parts[shapely.get_type_id(parts) == shapely.GeometryType.POLYGON]


def display_extent(parts: np.ndarray) -> MultiPolygon:
    """Close, despeckle and simplify a mask for the map.

    Works on a raster because vector buffering is super-linear in vertices: one
    2025 polygon alone has 245,000, and buffering it took minutes.
    """
    west, south, east, north = shapely.total_bounds(parts)
    pad = (_CLOSE_CELLS + 1) * _DISPLAY_CELL_DEG
    transform = from_origin(west - pad, north + pad, _DISPLAY_CELL_DEG, _DISPLAY_CELL_DEG)
    shape_ = (
        int(np.ceil((north - south + 2 * pad) / _DISPLAY_CELL_DEG)) + 1,
        int(np.ceil((east - west + 2 * pad) / _DISPLAY_CELL_DEG)) + 1,
    )
    grid = rasterize(
        ((geom, 1) for geom in parts), out_shape=shape_, transform=transform, dtype="uint8",
        all_touched=True,
    ).astype(bool)  # fmt: skip
    closed = ndimage.binary_closing(grid, structure=np.ones((3, 3)), iterations=_CLOSE_CELLS)
    labels, count = ndimage.label(closed)
    sizes = np.bincount(labels.ravel(), minlength=count + 1)
    keep = sizes >= _MIN_DISPLAY_CELLS
    keep[0] = False
    if not keep.any():
        keep[1:] = True
    closed = keep[labels]
    outlines = [
        shape(geom) for geom, _ in shapes(closed.astype("uint8"), mask=closed, transform=transform)
    ]
    simplified = shapely.make_valid(
        shapely.simplify(np.array(outlines, dtype=object), _SIMPLIFY_DEG, preserve_topology=True)
    )
    pieces = shapely.get_parts(simplified)
    return MultiPolygon(list(pieces[shapely.get_type_id(pieces) == shapely.GeometryType.POLYGON]))


def district_exposure(
    parts: np.ndarray,
    districts: Sequence[tuple[str, object, int | None]],
    population: np.ndarray,
    transform: Affine,
) -> list[DistrictExposure]:
    """Population inside the mask for each ``(pcode, geometry, census total)``.

    Each population cell is split into ``_SUPERSAMPLE``² sub-cells to get the
    flooded fraction, then grid counts are rescaled so every district sums to its
    census population.
    """
    height, width = population.shape
    k = _SUPERSAMPLE
    fine = rasterize(
        ((geom, 1) for geom in parts),
        out_shape=(height * k, width * k),
        transform=transform * Affine.scale(1 / k),
        dtype="uint8",
    )
    fraction = fine.reshape(height, k, width, k).mean(axis=(1, 3), dtype="float32")
    zones = rasterize(
        ((geom, i + 1) for i, (_, geom, _) in enumerate(districts)),
        out_shape=population.shape,
        transform=transform,
        dtype="uint8",
    ).ravel()

    rows = np.arange(height) + 0.5
    lat = transform.f + rows * transform.e
    cell_km2 = abs(transform.a * transform.e) * (_M_PER_DEG / 1000) ** 2 * np.cos(np.radians(lat))
    n = len(districts) + 1
    flooded = np.bincount(zones, (fraction * cell_km2[:, None]).ravel(), n)
    exposed = np.bincount(zones, (fraction * population).ravel(), n)
    totals = np.bincount(zones, population.ravel(), n)

    out = []
    for i, (pcode, _, census) in enumerate(districts, start=1):
        scale = census / totals[i] if census and totals[i] > 0 else 1.0
        out.append(DistrictExposure(pcode, float(flooded[i]), float(exposed[i] * scale)))
    return out
