"""Daily per-district precipitation (ERA5-Land), a raw fact table (leak-safe).

One row per (district, day): area-weighted mean precipitation across several
ERA5-Land grid points inside the district (ERA5-Land is ~9 km, so a single
centroid misrepresents a district). Raw daily values only — no rolling sums,
antecedent indices, or other time-aggregated features; Phase 12 derives those
with an explicit cutoff.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import PrimaryKeyMixin, TimestampMixin


class DistrictDailyWeather(Base, PrimaryKeyMixin, TimestampMixin):
    """Area-weighted daily precipitation for one district on one day."""

    __tablename__ = "district_daily_weather"
    __table_args__ = (
        UniqueConstraint("district_pcode", "obs_date", name="uq_district_daily_weather_pcode_date"),
    )

    district_pcode: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    obs_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    precipitation_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Number of ERA5-Land grid points averaged for this district (sampling trace).
    grid_points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Weather model + version string (e.g. "ERA5-Land").
    weather_model: Mapped[str] = mapped_column(String(40), nullable=False)

    source_id: Mapped[int] = mapped_column(
        ForeignKey("data_source.id", ondelete="RESTRICT"), nullable=False
    )
