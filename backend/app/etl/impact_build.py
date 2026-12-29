"""Pure builder: a DesInventar card → an ``impact_record`` row dict.

No I/O and no DB, so it is unit-tested directly against synthetic cards. The
orchestrator (``app.ingest.impact``) streams cards, calls this, and bulk-loads
the result. DS-division P-codes are resolved later in-DB (point-in-polygon), so
this builder only sets geometry.
"""

from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import Point

from app.etl.crosswalk import resolve_district
from app.etl.desinventar_cards import (
    HYDROMET_TYPES,
    QUANTITY_FLAGS,
    card_coordinate,
    card_date,
    normalize_event_type,
    parse_quantity,
)

# Builder quantity field -> impact_record column.
_QUANTITY_COLUMNS: dict[str, str] = {
    "muertos": "deaths",
    "heridos": "injured",
    "desaparece": "missing",
    "afectados": "affected",
    "vivdest": "houses_destroyed",
    "vivafec": "houses_damaged",
}


@dataclass(frozen=True)
class BuiltImpact:
    """A built row plus the crosswalk method used (for match-rate reporting)."""

    row: dict[str, object]
    crosswalk_method: str  # "discode" | "name" | "unmatched"


def _external_uid(card: dict[str, str]) -> str:
    """Stable idempotency key: the card UUID, else a composite of its codes."""
    uid = (card.get("uu_id") or "").strip()
    if uid:
        return uid
    parts = [card.get("serial", ""), card.get("level1", ""), card.get("level2", ""),
             card.get("evento", "")]  # fmt: skip
    return "di:" + ":".join(p.strip() for p in parts)


def build_impact(
    card: dict[str, str], ds_centroids: dict[str, tuple[float, float]]
) -> BuiltImpact | None:
    """Build one ``impact_record`` row from a card, or None if not hydromet.

    ``ds_centroids`` maps a DesInventar DS-division code (``level2``) to a
    representative ``(lon, lat)`` from the export's bundled ``dsdivi`` layer.
    Geometry preference: the card's own coordinate, else the DS centroid, else
    NULL. P-codes come from the versioned crosswalk; DS P-code is left NULL here.
    """
    event_type = normalize_event_type(card.get("evento"))
    if event_type not in HYDROMET_TYPES:
        return None

    xwalk = resolve_district(card.get("level1"), card.get("name1"))

    coord = card_coordinate(card)
    if coord is not None:
        geom: Point | None = Point(coord.lon, coord.lat)
    else:
        centroid = ds_centroids.get((card.get("level2") or "").strip())
        geom = Point(centroid[0], centroid[1]) if centroid else None

    row: dict[str, object] = {
        "external_uid": _external_uid(card),
        "serial": (card.get("serial") or "").strip(),
        "event_type": event_type,
        "event_type_raw": (card.get("evento") or "").strip(),
        "event_date": card_date(card),
        "district_pcode": xwalk.pcode,
        "di_district_code": (card.get("level1") or "").strip() or None,
        "ds_code": (card.get("level2") or "").strip() or None,
        "ds_pcode": None,
        "geometry": geom,
    }
    for di_field, column in _QUANTITY_COLUMNS.items():
        row[column] = parse_quantity(card, di_field)
    assert set(QUANTITY_FLAGS) == set(_QUANTITY_COLUMNS)  # keep the two maps in lockstep
    return BuiltImpact(row=row, crosswalk_method=xwalk.method)
