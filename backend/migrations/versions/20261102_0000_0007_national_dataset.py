"""national training dataset (impact_record, district_daily_weather, district_static_features)

Revision ID: 0007_national_dataset
Revises: 0006_after_action
Create Date: 2026-11-02 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_national_dataset"
down_revision: str | None = "0006_after_action"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- impact_record: national DesInventar hydromet loss cards -------------
    op.create_table(
        "impact_record",
        sa.Column("external_uid", sa.String(length=64), nullable=False),
        sa.Column("serial", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=24), nullable=False),
        sa.Column("event_type_raw", sa.String(length=80), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=True),
        sa.Column("district_pcode", sa.String(length=12), nullable=True),
        sa.Column("di_district_code", sa.String(length=16), nullable=True),
        sa.Column("ds_code", sa.String(length=16), nullable=True),
        sa.Column("ds_pcode", sa.String(length=16), nullable=True),
        sa.Column("deaths", sa.Integer(), nullable=True),
        sa.Column("missing", sa.Integer(), nullable=True),
        sa.Column("injured", sa.Integer(), nullable=True),
        sa.Column("affected", sa.Integer(), nullable=True),
        sa.Column("houses_destroyed", sa.Integer(), nullable=True),
        sa.Column("houses_damaged", sa.Integer(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column(
            "geom",
            geoalchemy2.Geometry(
                geometry_type="POINT", srid=4326, spatial_index=False, from_text="ST_GeomFromEWKT"
            ),
            nullable=True,
        ),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_source.id"],
            name=op.f("fk_impact_record_source_id_data_source"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impact_record")),
        sa.UniqueConstraint("external_uid", name=op.f("uq_impact_record_external_uid")),
    )
    op.create_index(op.f("ix_impact_record_serial"), "impact_record", ["serial"], unique=False)
    op.create_index(
        op.f("ix_impact_record_event_type"), "impact_record", ["event_type"], unique=False
    )
    op.create_index(
        op.f("ix_impact_record_event_date"), "impact_record", ["event_date"], unique=False
    )
    op.create_index(
        op.f("ix_impact_record_district_pcode"), "impact_record", ["district_pcode"], unique=False
    )
    op.create_index(
        "ix_impact_record_geom", "impact_record", ["geom"], unique=False, postgresql_using="gist"
    )

    # --- district_daily_weather: ERA5-Land area-weighted daily precip --------
    op.create_table(
        "district_daily_weather",
        sa.Column("district_pcode", sa.String(length=12), nullable=False),
        sa.Column("obs_date", sa.Date(), nullable=False),
        sa.Column("precipitation_mm", sa.Float(), nullable=True),
        sa.Column("grid_points", sa.Integer(), nullable=True),
        sa.Column("weather_model", sa.String(length=40), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
        unique=False,
    )
    op.create_index(
        op.f("ix_district_daily_weather_obs_date"),
        "district_daily_weather",
        ["obs_date"],
        unique=False,
    )

    # --- district_static_features: terrain/exposure, one row per district ----
    op.create_table(
        "district_static_features",
        sa.Column("district_pcode", sa.String(length=12), nullable=False),
        sa.Column("elev_mean_m", sa.Float(), nullable=True),
        sa.Column("elev_p90_m", sa.Float(), nullable=True),
        sa.Column("slope_mean_deg", sa.Float(), nullable=True),
        sa.Column("slope_p90_deg", sa.Float(), nullable=True),
        sa.Column("slope_gt25_share", sa.Float(), nullable=True),
        sa.Column("landslide_susc_mean", sa.Float(), nullable=True),
        sa.Column("landslide_susc_high_share", sa.Float(), nullable=True),
        sa.Column("population", sa.Integer(), nullable=True),
        sa.Column("area_km2", sa.Float(), nullable=True),
        sa.Column("population_density", sa.Float(), nullable=True),
        sa.Column("dist_to_coast_km", sa.Float(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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


def downgrade() -> None:
    op.drop_table("district_static_features")
    op.drop_index(op.f("ix_district_daily_weather_obs_date"), table_name="district_daily_weather")
    op.drop_index(
        op.f("ix_district_daily_weather_district_pcode"), table_name="district_daily_weather"
    )
    op.drop_table("district_daily_weather")
    op.drop_index("ix_impact_record_geom", table_name="impact_record")
    op.drop_index(op.f("ix_impact_record_district_pcode"), table_name="impact_record")
    op.drop_index(op.f("ix_impact_record_event_date"), table_name="impact_record")
    op.drop_index(op.f("ix_impact_record_event_type"), table_name="impact_record")
    op.drop_index(op.f("ix_impact_record_serial"), table_name="impact_record")
    op.drop_table("impact_record")
