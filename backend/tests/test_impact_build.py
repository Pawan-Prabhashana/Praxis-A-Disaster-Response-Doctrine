"""The pure DesInventar card → impact_record row builder."""

from __future__ import annotations

from datetime import date

from app.etl.impact_build import build_impact

_DS = {"lka001001001": (79.86, 6.92)}


def _card(**over: str) -> dict[str, str]:
    base = {
        "serial": "FL1", "uu_id": "uuid-1", "level1": "lka001001", "name1": "Colombo",
        "level2": "lka001001001", "evento": "FLOOD",
        "fechano": "2010", "fechames": "5", "fechadia": "17",
        "muertos": "2", "hay_muertos": "-1", "afectados": "500", "hay_afectados": "0",
        "vivdest": "0", "hay_vivdest": "-1", "latitude": "0", "longitude": "0",
    }  # fmt: skip
    base.update(over)
    return base


def test_non_hydromet_is_dropped() -> None:
    assert build_impact(_card(evento="DROUGHT"), _DS) is None
    assert build_impact(_card(evento="EPIDEMIC"), _DS) is None


def test_hydromet_row_fields_and_nulls() -> None:
    built = build_impact(_card(), _DS)
    assert built is not None
    row = built.row
    assert row["event_type"] == "flood"
    assert row["event_type_raw"] == "FLOOD"
    assert row["event_date"] == date(2010, 5, 17)
    assert row["district_pcode"] == "LK11"
    assert built.crosswalk_method == "discode"
    assert row["deaths"] == 2
    assert row["houses_destroyed"] == 0  # real recorded zero preserved
    assert row["affected"] is None  # hay flag 0 → NULL
    assert row["external_uid"] == "uuid-1"


def test_geometry_prefers_card_coordinate_then_ds_centroid() -> None:
    # No valid card coord → DS centroid used.
    g1 = build_impact(_card(), _DS).row["geometry"]
    assert g1 is not None and abs(g1.x - 79.86) < 1e-6
    # Valid card coord → that wins.
    g2 = build_impact(_card(latitude="6.5", longitude="80.1"), _DS).row["geometry"]
    assert abs(g2.x - 80.1) < 1e-6
    # Neither → NULL geometry.
    g3 = build_impact(_card(level2="unknown"), {}).row["geometry"]
    assert g3 is None


def test_external_uid_falls_back_without_uuid() -> None:
    row = build_impact(_card(uu_id=""), _DS).row
    assert row["external_uid"].startswith("di:FL1:")


def test_unmatched_district_kept_with_null_pcode() -> None:
    built = build_impact(_card(level1="lka999999", name1="Nowhere"), _DS)
    assert built is not None
    assert built.row["district_pcode"] is None
    assert built.crosswalk_method == "unmatched"
