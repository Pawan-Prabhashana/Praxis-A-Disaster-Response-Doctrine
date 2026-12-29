"""Read COD-AB boundary files, whichever P-code scheme they were published with.

The December 2026 edition on HDX moved from the codes everything else uses (LK11)
to ISO3 dotted ones (LKA.001.001) and kept the old codes as ``adm*_srcid``. The
population tables, the loss record and the model all speak the old codes, so both
editions are read into those.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd

from app.etl.crosswalk import all_pcodes
from app.etl.pcodes import normalize_pcode

COUNTRY_PCODE = "LK"


class BoundaryFormatError(RuntimeError):
    """The boundary file no longer carries the district codes Praxis relies on."""


def use_stable_pcodes(frame: pd.DataFrame, level: int) -> pd.DataFrame:
    """Put the LK-style code of every level up to ``level`` into ``adm*_pcode``."""
    out = frame.copy()
    for i in range(level + 1):
        source = f"adm{i}_srcid" if f"adm{i}_srcid" in out.columns else f"adm{i}_pcode"
        out[f"adm{i}_pcode"] = COUNTRY_PCODE if i == 0 else out[source].map(normalize_pcode)
    if level >= 2:
        missing = sorted(set(all_pcodes()) - set(out["adm2_pcode"]))
        if missing:
            raise BoundaryFormatError(
                f"The boundary file is missing districts {', '.join(missing)}. HDX may have "
                "changed its codes again; see app/etl/boundaries.py."
            )
    return out


def read_boundaries(zip_path: Path | str, level: int) -> gpd.GeoDataFrame:
    """One administrative level, with LK-style codes."""
    raw = gpd.read_file(f"/vsizip/{zip_path}/lka_admin{level}.shp")
    return gpd.GeoDataFrame(use_stable_pcodes(raw, level), geometry="geometry", crs=raw.crs)
