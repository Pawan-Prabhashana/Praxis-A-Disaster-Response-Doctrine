"""Who was in harm's way in each district during a scenario."""

from __future__ import annotations

from sqlalchemy import Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import PrimaryKeyMixin, TimestampMixin


class DistrictExposure(Base, PrimaryKeyMixin, TimestampMixin):
    """Measured flood exposure, landslide-prone population and modelled risk.

    ``exposed_population`` is measured from the satellite mask. The probabilities
    are the risk model's peak daily values over the event window, always from a
    model that did not train on that window.
    """

    __tablename__ = "district_exposure"
    __table_args__ = (
        UniqueConstraint(
            "scenario_id", "district_pcode", name="uq_district_exposure_scenario_district"
        ),
    )

    scenario_id: Mapped[int] = mapped_column(
        ForeignKey("scenario.id", ondelete="CASCADE"), nullable=False
    )
    district_pcode: Mapped[str] = mapped_column(String(20), nullable=False)
    flooded_km2: Mapped[float] = mapped_column(Float, nullable=False)
    exposed_population: Mapped[float] = mapped_column(Float, nullable=False)
    landslide_prone_population: Mapped[float] = mapped_column(Float, nullable=False)
    flood_probability: Mapped[float] = mapped_column(Float, nullable=False)
    landslide_probability: Mapped[float] = mapped_column(Float, nullable=False)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("data_source.id", ondelete="RESTRICT"), nullable=False
    )
