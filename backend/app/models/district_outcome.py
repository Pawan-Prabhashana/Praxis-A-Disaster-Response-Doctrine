"""Recorded losses per district for one scenario's event window."""

from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import PrimaryKeyMixin, TimestampMixin


class DistrictOutcome(Base, PrimaryKeyMixin, TimestampMixin):
    """What actually happened, from DesInventar or an official situation report."""

    __tablename__ = "district_outcome"
    __table_args__ = (
        UniqueConstraint(
            "scenario_id", "district_pcode", name="uq_district_outcome_scenario_district"
        ),
    )

    scenario_id: Mapped[int] = mapped_column(
        ForeignKey("scenario.id", ondelete="CASCADE"), nullable=False
    )
    district_pcode: Mapped[str] = mapped_column(String(20), nullable=False)
    deaths: Mapped[int] = mapped_column(Integer, nullable=False)
    missing: Mapped[int] = mapped_column(Integer, nullable=False)
    affected: Mapped[int] = mapped_column(Integer, nullable=False)
    houses_destroyed: Mapped[int] = mapped_column(Integer, nullable=False)
    houses_damaged: Mapped[int] = mapped_column(Integer, nullable=False)
    displaced: Mapped[int | None] = mapped_column(Integer, nullable=True)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("data_source.id", ondelete="RESTRICT"), nullable=False
    )
