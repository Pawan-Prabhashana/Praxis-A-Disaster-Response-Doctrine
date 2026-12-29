"""National DesInventar impact records — raw dated loss facts (leak-safe).

Every national hydromet DesInventar card (flood / flash flood / urban flood /
heavy rain / landslide / cyclone / storm). This table stores RAW FACTS ONLY —
one dated, district-located record per card — with NO time-aggregated features
(historical frequencies, base rates, etc.). Phase 12 computes any such feature
with an explicit training cutoff, so nothing here leaks future information.

Quantities are NULL when the card's ``hay_*`` flag says the figure is unknown —
never stored as 0 (0 is a real recorded zero; NULL is "not recorded").
"""

from __future__ import annotations

from datetime import date

from geoalchemy2 import Geometry
from sqlalchemy import Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import PrimaryKeyMixin, TimestampMixin


class ImpactRecord(Base, PrimaryKeyMixin, TimestampMixin):
    """One DesInventar loss card (national, hydromet only)."""

    __tablename__ = "impact_record"

    # DesInventar's per-row UUID — stable idempotency key for upserts.
    external_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # Card serial (groups rows of one event across districts); kept for tracing.
    serial: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    # Normalised event type (flood|flash_flood|urban_flood|heavy_rain|landslide|
    # cyclone|storm|other) plus the verbatim source value.
    event_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    event_type_raw: Mapped[str] = mapped_column(String(80), nullable=False)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)

    # COD-AB adm2 P-code (via the versioned crosswalk) + the raw DesInventar codes.
    district_pcode: Mapped[str | None] = mapped_column(String(12), nullable=True, index=True)
    di_district_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ds_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # COD-AB adm3 P-code, resolved best-effort at load time; NULL when unresolved.
    ds_pcode: Mapped[str | None] = mapped_column(String(16), nullable=True)

    # Loss quantities — NULL means "not recorded" (never defaulted to 0).
    deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    missing: Mapped[int | None] = mapped_column(Integer, nullable=True)
    injured: Mapped[int | None] = mapped_column(Integer, nullable=True)
    affected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    houses_destroyed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    houses_damaged: Mapped[int | None] = mapped_column(Integer, nullable=True)

    source_id: Mapped[int] = mapped_column(
        ForeignKey("data_source.id", ondelete="RESTRICT"), nullable=False
    )

    # Representative point (DS-division centroid or card coordinate); may be NULL
    # for a card that is national-level only with no locatable area.
    geom: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False), nullable=True
    )
