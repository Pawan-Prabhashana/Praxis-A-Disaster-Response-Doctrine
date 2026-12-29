"""Fetch the open national rasters used for terrain and landslide features.

Copernicus DEM GLO-90 (AWS Open Data) and NASA's global landslide susceptibility
map, both public and key-free. Prepared files are cached under ``data/manual``
so an operator can also drop in a better local product under the same name.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import shapes
from rasterio.merge import merge
from rasterio.windows import from_bounds
from shapely.geometry import shape

from app.core.logging import get_logger
from app.etl.http import FetchError, download_file

_log = get_logger("praxis.etl.rasters")

MANUAL_DIR = Path(__file__).resolve().parents[2] / "data" / "manual"
DEM_FILE = MANUAL_DIR / "copernicus_dem_glo90_lka.tif"
SUSCEPTIBILITY_FILE = MANUAL_DIR / "nasa_landslide_susceptibility_lka.tif"

# NASA classes run 1 (very low) to 5 (very high). "Prone" means moderate or above,
# the same cut NASA's LHASA uses before it will issue a landslide nowcast.
PRONE_CLASS = 3

# west, south, east, north
_LKA_BOUNDS = (79.4, 5.8, 82.0, 10.0)
_DEM_URL = "https://copernicus-dem-90m.s3.amazonaws.com/{name}/{name}.tif"
_SUSCEPTIBILITY_URL = (
    "https://gpm.nasa.gov/sites/default/files/downloads/"
    "global-landslide-susceptibility-map-2-27-23.tif"
)
# Tiles that are entirely ocean are not published.
_OCEAN_TILES = frozenset({(5, 79), (5, 81), (9, 81)})


def ensure_dem() -> Path:
    """Return the national DEM mosaic, building it from public tiles if absent."""
    if DEM_FILE.exists():
        return DEM_FILE
    paths = []
    for lat in range(5, 10):
        for lon in range(79, 82):
            if (lat, lon) in _OCEAN_TILES:
                continue
            name = f"Copernicus_DSM_COG_30_N{lat:02d}_00_E{lon:03d}_00_DEM"
            paths.append(download_file(_DEM_URL.format(name=name), f"{name}.tif"))
    sources = [rasterio.open(p) for p in paths]
    try:
        mosaic, transform = merge(sources, nodata=-32768.0)
        profile = sources[0].profile
    finally:
        for src in sources:
            src.close()
    profile.update(
        driver="GTiff", height=mosaic.shape[1], width=mosaic.shape[2], transform=transform,
        nodata=-32768.0, compress="deflate",
    )  # fmt: skip
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    with rasterio.open(DEM_FILE, "w", **profile) as dst:
        dst.write(mosaic)
    _log.info("rasters.dem_ready", tiles=len(paths))
    return DEM_FILE


def ensure_susceptibility() -> Path:
    """Return NASA susceptibility clipped to Sri Lanka, downloading it if absent."""
    if SUSCEPTIBILITY_FILE.exists():
        return SUSCEPTIBILITY_FILE
    path = download_file(_SUSCEPTIBILITY_URL, "nasa_landslide_susceptibility_global.tif")
    with rasterio.open(path) as src:
        window = from_bounds(*_LKA_BOUNDS, src.transform).round_offsets().round_lengths()
        data = src.read(1, window=window)
        profile = src.profile
        profile.update(
            height=data.shape[0],
            width=data.shape[1],
            transform=src.window_transform(window),
            nodata=0,  # 0 marks water, not a susceptibility class
        )
    if not np.any((data >= 1) & (data <= 5)):
        raise FetchError("NASA susceptibility raster has no valid classes over Sri Lanka")
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    with rasterio.open(SUSCEPTIBILITY_FILE, "w", **profile) as dst:
        dst.write(data, 1)
    _log.info("rasters.susceptibility_ready")
    return SUSCEPTIBILITY_FILE


def prone_polygons() -> np.ndarray:
    """Polygons (EPSG:4326) of moderate-or-higher landslide susceptibility."""
    with rasterio.open(ensure_susceptibility()) as src:
        band = src.read(1)
        mask = (band >= PRONE_CLASS) & (band <= 5)
        return np.array(
            [
                shape(geom)
                for geom, _ in shapes(mask.astype("uint8"), mask=mask, transform=src.transform)
            ],
            dtype=object,
        )
