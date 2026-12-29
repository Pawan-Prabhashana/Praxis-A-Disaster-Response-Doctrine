"""Build the packaged training data from its open sources (ETL extra only).

  * CHIRPS v2.0 daily rainfall, 0.25 degrees, 1981 onwards (UC Santa Barbara
    Climate Hazards Center, served by the IRI Data Library)
  * DesInventar Sri Lanka loss records
  * Copernicus DEM GLO-90, NASA landslide susceptibility, COD-AB/COD-PS

Rainfall comes from CHIRPS rather than the Open-Meteo archive because the archive
bills long ranges by the fortnight: 45 years for the island would take weeks of
its free daily quota, against about 20 MB and a few minutes here.
"""

from __future__ import annotations

import csv
import gzip
from collections import defaultdict
from datetime import date

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.io import netcdf_file

from app.core.logging import get_logger
from app.etl.boundaries import read_boundaries
from app.etl.desinventar_cards import iter_cards
from app.etl.hdx import get_dataset
from app.etl.http import CACHE_DIR, download_file
from app.etl.impact_build import build_impact
from app.etl.rasters import PRONE_CLASS, ensure_dem, ensure_susceptibility
from app.etl.zonal import (
    metric_pixel_size,
    read_masked,
    summarize_susceptibility,
    summarize_terrain,
)
from app.ml.dataset import (
    DATA_DIR,
    DISTRICTS_FILE,
    FLOOD_TYPES,
    IMPACTS_FILE,
    LANDSLIDE_TYPES,
    RAIN_POINTS_FILE,
    RAINFALL_FILE,
)

_log = get_logger("praxis.ml.build_data")

FIRST_YEAR, LAST_YEAR = 1981, 2025
CELL_DEG = 0.25
_CHIRPS_URL = (
    "https://iridl.ldeo.columbia.edu/SOURCES/.UCSB/.CHIRPS/.v2p0/.daily-improved/.global/"
    ".0p25/.prcp/X/79/82.5/RANGEEDGES/Y/5.5/10.25/RANGEEDGES/"
    "T/%281%20Jan%20{year}%29%2831%20Dec%20{year}%29RANGEEDGES/data.nc"
)
_DESINVENTAR_URL = "https://www.desinventar.net/DesInventar/download/DI_export_lka.zip"
_UTM = 32644
# A cell only counts towards a district's peak if this share of it is inside.
_PEAK_MIN_OVERLAP = 0.1
_POINTS_PER_DISTRICT = 3


def _boundaries(level: int) -> gpd.GeoDataFrame:
    resource = get_dataset("cod-ab-lka").find(name_contains="admin_boundaries", fmt="SHP")
    path = download_file(resource.url, "lka_admin_boundaries.shp.zip")
    return read_boundaries(path, level).to_crs(4326)


def _read_chirps() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ``(rain[T, Y, X], lats, lons)``; sea cells are NaN."""
    (CACHE_DIR / "chirps").mkdir(parents=True, exist_ok=True)
    grids = []
    lats = lons = np.empty(0)
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        path = download_file(
            _CHIRPS_URL.format(year=year), f"chirps/chirps_{year}.nc", timeout=600.0
        )
        with netcdf_file(path, mmap=False) as nc:
            grid = np.array(nc.variables["prcp"][:], dtype="float32")
            lats, lons = np.array(nc.variables["Y"][:]), np.array(nc.variables["X"][:])
        expected = (date(year + 1, 1, 1) - date(year, 1, 1)).days
        if len(grid) != expected:
            raise ValueError(f"CHIRPS {year} has {len(grid)} days, expected {expected}")
        grids.append(grid)
    rain = np.concatenate(grids)
    return np.where((rain < 0) | (rain > 2000), np.nan, rain), lats, lons


def cell_overlap(districts: gpd.GeoDataFrame, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """(D, Y, X) share of each grid cell lying inside each district."""
    half = CELL_DEG / 2
    x, y = np.meshgrid(lons, lats)
    cells = shapely.box(x - half, y - half, x + half, y + half)
    return np.stack(
        [shapely.area(shapely.intersection(cells, g)) / CELL_DEG**2 for g in districts.geometry]
    )


def build_rainfall(districts: gpd.GeoDataFrame) -> None:
    """Area-weighted mean and wettest-cell rainfall per district per day."""
    rain, lats, lons = _read_chirps()
    overlap = cell_overlap(districts, lats, lons)
    overlap[:, np.isnan(rain).all(axis=0)] = 0
    rain = np.nan_to_num(rain)
    weights = overlap / overlap.sum(axis=(1, 2), keepdims=True)
    mean = np.einsum("tyx,dyx->td", rain, weights)
    peak = np.stack([rain[:, o >= _PEAK_MIN_OVERLAP].max(axis=1) for o in overlap], axis=1)
    peak = np.maximum(peak, mean)  # slivers count in the mean but not in the peak
    np.savez_compressed(
        RAINFALL_FILE,
        start=f"{FIRST_YEAR}-01-01",
        mean=np.rint(mean * 10).astype("uint16"),
        peak=np.rint(peak * 10).astype("uint16"),
    )
    _log.info("ml.rainfall_built", days=len(mean), districts=mean.shape[1])


def build_rain_points(districts: gpd.GeoDataFrame) -> None:
    """Pick the grid cells that stand in for each district in live forecasts.

    A forecast API charges per location, so each district is sampled at the
    centres of its (up to) three best-overlapping training cells.
    """
    _, lats, lons = _read_chirps()
    overlap = cell_overlap(districts, lats, lons)
    with RAIN_POINTS_FILE.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["pcode", "lat", "lon", "weight"])
        for pcode, shares in zip(districts["adm2_pcode"], overlap, strict=True):
            order = np.argsort(-shares.ravel(), kind="stable")[:_POINTS_PER_DISTRICT]
            order = [i for i in order if shares.ravel()[i] >= _PEAK_MIN_OVERLAP]
            total = shares.ravel()[order].sum()
            for i in order:
                y, x = np.unravel_index(i, shares.shape)
                writer.writerow(
                    [pcode, float(lats[y]), float(lons[x]), round(shares[y, x] / total, 4)]
                )


def _hazard(event_type: object) -> str:
    if event_type in FLOOD_TYPES:
        return "flood"
    return "landslide" if event_type in LANDSLIDE_TYPES else "wind"


def build_impacts() -> None:
    """Aggregate loss cards to district-day-hazard rows."""
    path = download_file(_DESINVENTAR_URL, "DI_export_lka.zip", timeout=600.0)
    totals: dict[tuple[str, str, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    skipped = 0
    for card in iter_cards(str(path)):
        built = build_impact(card, {})
        if built is None:
            continue
        row = built.row
        if row["district_pcode"] is None or row["event_date"] is None:
            skipped += 1
            continue
        key = (str(row["event_date"]), str(row["district_pcode"]), _hazard(row["event_type"]))
        for i, columns in enumerate(
            (("deaths",), ("missing",), ("affected",), ("houses_destroyed", "houses_damaged"))
        ):
            totals[key][i] += sum(int(row[c] or 0) for c in columns)  # type: ignore[call-overload]
    with gzip.GzipFile(IMPACTS_FILE, "wb", mtime=0) as raw:
        lines = ["date,pcode,hazard,deaths,missing,affected,houses"]
        lines += [",".join(map(str, (*key, *totals[key]))) for key in sorted(totals)]
        raw.write(("\n".join(lines) + "\n").encode())
    _log.info("ml.impacts_built", rows=len(totals), skipped=skipped)


def build_districts(districts: gpd.GeoDataFrame) -> None:
    """Terrain, landslide-prone share, density and distance to coast."""
    dem, susceptibility = str(ensure_dem()), str(ensure_susceptibility())
    coast = _boundaries(0).to_crs(_UTM).geometry.union_all().boundary
    resource = get_dataset("cod-ps-lka").find(name_contains="adm2_2023", fmt="CSV")
    census = pd.read_csv(
        download_file(resource.url, "lka_admpop_adm2_2023.csv"), encoding="utf-8-sig"
    ).set_index("ADM2_PCODE")["T_TL"]

    projected = districts.to_crs(_UTM)
    with DISTRICTS_FILE.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(
            ["pcode", "name", "lon", "lat", "elevation_m", "slope_deg",
             "landslide_prone_share", "density", "coast_km"]
        )  # fmt: skip
        for row, geom_m in zip(districts.itertuples(), projected.geometry, strict=True):
            center = row.geometry.centroid
            elevation, transform = read_masked(dem, row.geometry)
            terrain = summarize_terrain(elevation, *metric_pixel_size(transform, center.y))
            classes, _ = read_masked(susceptibility, row.geometry)
            _, prone = summarize_susceptibility(classes, high_threshold=PRONE_CLASS)
            writer.writerow(
                [
                    row.adm2_pcode,
                    row.adm2_name,
                    round(center.x, 4),
                    round(center.y, 4),
                    round(terrain.elev_mean_m or 0, 1),
                    round(terrain.slope_mean_deg or 0, 2),
                    round(prone or 0, 4),
                    round(census[row.adm2_pcode] / (geom_m.area / 1e6), 1),
                    round(geom_m.centroid.distance(coast) / 1000, 1),
                ]
            )
    _log.info("ml.districts_built", districts=len(districts))


def build_all() -> dict[str, object]:
    """Rebuild every packaged data file."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    districts = _boundaries(2).sort_values("adm2_pcode").reset_index(drop=True)
    build_districts(districts)
    build_rainfall(districts)
    build_rain_points(districts)
    build_impacts()
    return {
        f.name: f"{f.stat().st_size / 1024:,.0f} KB"
        for f in (DISTRICTS_FILE, RAINFALL_FILE, RAIN_POINTS_FILE, IMPACTS_FILE)
    }
