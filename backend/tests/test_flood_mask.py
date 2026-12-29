"""Exposure is measured from the raw mask; the map layer is allowed to differ."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pytest
from rasterio.transform import from_origin
from shapely.geometry import MultiPolygon, Polygon, box

from app.etl.flood_mask import clean_parts, display_extent, district_exposure

_CELL = 0.01
_TRANSFORM = from_origin(80.0, 7.1, _CELL, _CELL)  # 10 x 10 cells
_WEST, _EAST = box(80.0, 7.0, 80.05, 7.1), box(80.05, 7.0, 80.1, 7.1)


def test_exposure_counts_people_under_water() -> None:
    population = np.full((10, 10), 100.0)
    flood = np.array([box(80.0, 7.0, 80.025, 7.1)], dtype=object)  # half of the west district
    west, east = district_exposure(
        flood, [("W", _WEST, None), ("E", _EAST, None)], population, _TRANSFORM
    )
    assert west.exposed_population == pytest.approx(2_500, rel=0.02)
    assert east.exposed_population == 0
    cell_km2 = (_CELL * 111.32) ** 2 * np.cos(np.radians(7.05))
    assert west.flooded_km2 == pytest.approx(25 * cell_km2, rel=0.02)


def test_exposure_follows_people_not_area() -> None:
    population = np.zeros((10, 10))
    population[0, 0] = 1_000.0  # everyone lives in one dry corner
    flood = np.array([box(80.02, 7.0, 80.05, 7.1)], dtype=object)
    (west,) = district_exposure(flood, [("W", _WEST, None)], population, _TRANSFORM)
    assert west.flooded_km2 > 0
    assert west.exposed_population == 0


def test_exposure_rescales_to_census() -> None:
    population = np.full((10, 10), 1.0)
    flood = np.array([_WEST], dtype=object)
    (west,) = district_exposure(flood, [("W", _WEST, 5_000)], population, _TRANSFORM)
    assert west.exposed_population == pytest.approx(5_000)


def test_display_extent_bridges_gaps_and_drops_specks() -> None:
    a, b = box(80.0, 7.0, 80.01, 7.01), box(80.0115, 7.0, 80.02, 7.01)
    speck = box(80.5, 7.5, 80.5001, 7.5001)
    out = display_extent(np.array([a, b, speck], dtype=object))
    assert isinstance(out, MultiPolygon)
    assert out.is_valid
    assert len(out.geoms) == 1


def test_clean_parts_repairs_and_explodes() -> None:
    bowtie = Polygon([(0, 0), (1, 1), (1, 0), (0, 1)])
    parts = clean_parts(gpd.GeoDataFrame(geometry=[bowtie, MultiPolygon([box(2, 2, 3, 3)])]))
    assert len(parts) == 3
    assert all(p.is_valid and p.geom_type == "Polygon" for p in parts)
