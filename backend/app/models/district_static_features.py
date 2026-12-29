"""Static, time-invariant per-district terrain/exposure features (leak-safe).

One row per district. Every field is a STATIC property (terrain, susceptibility,
demography, geography) from a real open source — never derived from outcome data
or from an event-specific flood extent. Phase 12 may use these as model features
directly because they carry no temporal leakage.

Per-field provenance is documented in docs/DATASET.md; each contributing source
also has its own ``data_source`` row.
"""

from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import PrimaryKeyMixin, TimestampMixin


class DistrictStaticFeatures(Base, PrimaryKeyMixin, TimestampMixin):
    """Static terrain/exposure features for one district."""

    __tablename__ = "district_static_features"

    district_pcode: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)

    # Copernicus DEM GLO-90 (elevation + slope), zonal stats over the district.
    elev_mean_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    elev_p90_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    slope_mean_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    slope_p90_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    slope_gt25_share: Mapped[float | None] = mapped_column(Float, nullable=True)

    # NASA Global Landslide Susceptibility (Stanley & Kirschbaum), zonal stats.
    landslide_susc_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    landslide_susc_high_share: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Demography / geography (COD-AB/COD-PS + coastline distance).
    population: Mapped[int | None] = mapped_column(Integer, nullable=True)
    area_km2: Mapped[float | None] = mapped_column(Float, nullable=True)
    population_density: Mapped[float | None] = mapped_column(Float, nullable=True)
    dist_to_coast_km: Mapped[float | None] = mapped_column(Float, nullable=True)

    source_id: Mapped[int] = mapped_column(
        ForeignKey("data_source.id", ondelete="RESTRICT"), nullable=False
    )
