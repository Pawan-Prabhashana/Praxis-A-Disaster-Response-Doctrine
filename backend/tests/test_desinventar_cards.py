"""DesInventar card parsing: event-type normalisation, NULL-aware quantities."""

from __future__ import annotations

from datetime import date

from app.etl.desinventar_cards import (
    HYDROMET_TYPES,
    card_coordinate,
    card_date,
    normalize_event_type,
    parse_quantity,
)


def test_event_type_normalization() -> None:
    cases = {
        "FLOOD": "flood",
        "Floods": "flood",
        "Flash Flood": "flash_flood",
        "URBAN FLOOD": "urban_flood",
        "CYCLONE": "cyclone",
        "CYCLONE & FLOOD": "cyclone",  # driver wins over flood
        "LANDSLIDE": "landslide",
        "Mass Movement": "landslide",
        "HEAVY RAINS": "heavy_rain",
        "STRONG WIND": "storm",
        "Storm Surge": "storm",
        "DROUGHT": "other",
        "EPIDEMIC": "other",
        "": "other",
    }
    for raw, expected in cases.items():
        assert normalize_event_type(raw) == expected, raw


def test_hydromet_membership() -> None:
    assert normalize_event_type("FLOOD") in HYDROMET_TYPES
    assert normalize_event_type("DROUGHT") not in HYDROMET_TYPES


def test_parse_quantity_null_when_flag_absent() -> None:
    # hay_* == 0 → not recorded → None (never 0).
    card = {"afectados": "500", "hay_afectados": "0"}
    assert parse_quantity(card, "afectados") is None


def test_parse_quantity_real_zero_is_preserved() -> None:
    card = {"muertos": "0", "hay_muertos": "-1"}
    assert parse_quantity(card, "muertos") == 0


def test_parse_quantity_real_value() -> None:
    card = {"vivdest": "12", "hay_vivdest": "-1"}
    assert parse_quantity(card, "vivdest") == 12


def test_parse_quantity_uses_misspelled_missing_flag() -> None:
    # DesInventar misspells the "missing" flag as hay_deasparece.
    card = {"desaparece": "3", "hay_deasparece": "-1"}
    assert parse_quantity(card, "desaparece") == 3
    card2 = {"desaparece": "3", "hay_deasparece": "0"}
    assert parse_quantity(card2, "desaparece") is None


def test_card_date_day_precision() -> None:
    assert card_date({"fechano": "2016", "fechames": "5", "fechadia": "17"}) == date(2016, 5, 17)


def test_card_date_clamps_and_rejects() -> None:
    assert card_date({"fechano": "0"}) is None
    assert card_date({"fechano": "2010", "fechames": "13", "fechadia": "40"}) == date(2010, 12, 31)
    assert card_date({"fechano": "2017", "fechames": "2", "fechadia": "31"}) == date(2017, 2, 28)


def test_card_coordinate_within_sri_lanka() -> None:
    c = card_coordinate({"latitude": "6.9", "longitude": "79.9"})
    assert c is not None and c.lon == 79.9
    assert card_coordinate({"latitude": "0", "longitude": "0"}) is None
    assert card_coordinate({"latitude": "x", "longitude": "y"}) is None
