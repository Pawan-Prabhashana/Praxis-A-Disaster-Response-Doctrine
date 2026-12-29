"""district exposure, district outcomes, scenario event windows, risk snapshots

``district_exposure`` stores the population inside a scenario's observed flood
mask (WorldPop 100 m grid) and on landslide-prone slopes, replacing a runtime
polygon intersection that assumed people are spread evenly over a district.

``district_outcome`` stores recorded losses per district for an event window, so
Learn reads typed columns instead of parsing numbers out of free text, and so an
event outside the DesInventar record can use an official situation report.

``risk_snapshot`` keeps each issued risk outlook, so the last good one survives a
restart when the weather provider is unavailable.

``district_daily_weather``, ``district_static_features`` and ``weather_reading``
are dropped: nothing read them, and rainfall now comes from ``app/ml/data``.

Revision ID: 0008_exposure_outcomes
Revises: 0007_national_dataset
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision: str = "0008_exposure_outcomes"
down_revision: str | None = "0007_national_dataset"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_LAYER_TYPES = ("flood_extent", "landslide_susceptibility", "cyclone_track", "storm_surge")


def _set_layer_types(values: tuple[str, ...]) -> None:
    name = op.f("ck_hazard_layer_layer_type")
    op.drop_constraint(name, "hazard_layer", type_="check")
    op.create_check_constraint(name, "hazard_layer", sa.column("layer_type").in_(values))


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    _set_layer_types((*_LAYER_TYPES, "landslide_observed"))
    op.add_column("scenario", sa.Column("event_start", sa.Date(), nullable=True))
    op.add_column("scenario", sa.Column("event_end", sa.Date(), nullable=True))

    op.create_table(
        "district_exposure",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scenario_id", sa.Integer(), nullable=False),
        sa.Column("district_pcode", sa.String(length=20), nullable=False),
        sa.Column("flooded_km2", sa.Float(), nullable=False),
        sa.Column("exposed_population", sa.Float(), nullable=False),
        sa.Column("landslide_prone_population", sa.Float(), nullable=False),
        sa.Column("flood_probability", sa.Float(), nullable=False),
        sa.Column("landslide_probability", sa.Float(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenario.id"],
            name=op.f("fk_district_exposure_scenario_id_scenario"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_source.id"],
            name=op.f("fk_district_exposure_source_id_data_source"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_district_exposure")),
        sa.UniqueConstraint(
            "scenario_id", "district_pcode", name="uq_district_exposure_scenario_district"
        ),
    )

    op.create_table(
        "district_outcome",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scenario_id", sa.Integer(), nullable=False),
        sa.Column("district_pcode", sa.String(length=20), nullable=False),
        sa.Column("deaths", sa.Integer(), nullable=False),
        sa.Column("missing", sa.Integer(), nullable=False),
        sa.Column("affected", sa.Integer(), nullable=False),
        sa.Column("houses_destroyed", sa.Integer(), nullable=False),
        sa.Column("houses_damaged", sa.Integer(), nullable=False),
        sa.Column("displaced", sa.Integer(), nullable=True),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenario.id"],
            name=op.f("fk_district_outcome_scenario_id_scenario"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_source.id"],
            name=op.f("fk_district_outcome_source_id_data_source"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_district_outcome")),
        sa.UniqueConstraint(
            "scenario_id", "district_pcode", name="uq_district_outcome_scenario_district"
        ),
    )

    op.create_table(
        "risk_snapshot",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_snapshot")),
    )
    op.create_index("ix_risk_snapshot_issued_at", "risk_snapshot", ["issued_at"])

    op.drop_table("district_daily_weather")
    op.drop_table("district_static_features")
    op.drop_table("weather_reading")


def downgrade() -> None:
    op.execute("DELETE FROM hazard_layer WHERE layer_type = 'landslide_observed'")
    _set_layer_types(_LAYER_TYPES)
    op.create_table(
        "weather_reading",
        sa.Column("location_key", sa.String(length=80), nullable=False),
        sa.Column("valid_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("precipitation_mm", sa.Float(), nullable=True),
        sa.Column("temperature_c", sa.Float(), nullable=True),
        sa.Column("wind_speed_ms", sa.Float(), nullable=True),
        sa.Column("admin_region_id", sa.Integer(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("geom", Geometry("POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["admin_region_id"],
            ["admin_region.id"],
            name=op.f("fk_weather_reading_admin_region_id_admin_region"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_source.id"],
            name=op.f("fk_weather_reading_source_id_data_source"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_weather_reading")),
    )
    op.create_index(
        op.f("ix_weather_reading_admin_region_id"), "weather_reading", ["admin_region_id"]
    )
    op.create_index(op.f("ix_weather_reading_location_key"), "weather_reading", ["location_key"])
    op.create_index(
        "ix_weather_reading_geom_gist", "weather_reading", ["geom"], postgresql_using="gist"
    )
    op.create_table(
        "district_static_features",
        sa.Column("district_pcode", sa.String(length=12), nullable=False),
        *(
            sa.Column(name, sa.Integer() if name == "population" else sa.Float(), nullable=True)
            for name in (
                "elev_mean_m",
                "elev_p90_m",
                "slope_mean_deg",
                "slope_p90_deg",
                "slope_gt25_share",
                "landslide_susc_mean",
                "landslide_susc_high_share",
                "population",
                "area_km2",
                "population_density",
                "dist_to_coast_km",
            )
        ),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_source.id"],
            name=op.f("fk_district_static_features_source_id_data_source"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_district_static_features")),
        sa.UniqueConstraint(
            "district_pcode", name=op.f("uq_district_static_features_district_pcode")
        ),
    )
    op.create_table(
        "district_daily_weather",
        sa.Column("district_pcode", sa.String(length=12), nullable=False),
        sa.Column("obs_date", sa.Date(), nullable=False),
        sa.Column("precip_mm", sa.Float(), nullable=True),
        sa.Column("grid_points", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_source.id"],
            name=op.f("fk_district_daily_weather_source_id_data_source"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_district_daily_weather")),
        sa.UniqueConstraint(
            "district_pcode", "obs_date", name="uq_district_daily_weather_pcode_date"
        ),
    )
    op.create_index(
        op.f("ix_district_daily_weather_district_pcode"),
        "district_daily_weather",
        ["district_pcode"],
    )
    op.create_index(
        op.f("ix_district_daily_weather_obs_date"), "district_daily_weather", ["obs_date"]
    )
    op.drop_index("ix_risk_snapshot_issued_at", table_name="risk_snapshot")
    op.drop_table("risk_snapshot")
    op.drop_table("district_outcome")
    op.drop_table("district_exposure")
    op.drop_column("scenario", "event_end")
    op.drop_column("scenario", "event_start")
