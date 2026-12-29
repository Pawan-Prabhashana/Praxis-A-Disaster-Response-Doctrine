"""Shared DesInventar card parsing: streaming, event-type normalisation, and
NULL-aware quantity extraction.

Reused by the scenario incident ingest and the national ``impact_record`` loader
so both read the export identically. Field names are the real DesInventar schema
verified against the export XML (``muertos`` deaths, ``heridos`` injured,
``desaparece`` missing, ``afectados`` affected, ``vivdest`` houses destroyed,
``vivafec`` houses damaged), including the misspelled ``hay_deasparece`` flag.

A ``hay_<x>`` flag of ``0`` means the figure was NOT recorded → the quantity is
returned as ``None`` (never 0; a recorded 0 keeps its 0).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

XML_MEMBER = "DI_export_lka.xml"

# All fields the loaders read from a card. Quantities pair with their hay_* flag.
CARD_FIELDS: tuple[str, ...] = (
    "serial", "uu_id", "level0", "level1", "level2", "name0", "name1", "name2",
    "evento", "lugar", "fechano", "fechames", "fechadia",
    "muertos", "heridos", "desaparece", "afectados", "vivdest", "vivafec",
    "hay_muertos", "hay_heridos", "hay_deasparece", "hay_afectados",
    "hay_vivdest", "hay_vivafec",
    "latitude", "longitude",
)  # fmt: skip

# Quantity field -> its hay_* presence flag (note DesInventar's misspelling).
QUANTITY_FLAGS: dict[str, str] = {
    "muertos": "hay_muertos",
    "heridos": "hay_heridos",
    "desaparece": "hay_deasparece",
    "afectados": "hay_afectados",
    "vivdest": "hay_vivdest",
    "vivafec": "hay_vivafec",
}

# Normalised hydromet event types (the universe we keep for the risk dataset).
HYDROMET_TYPES: frozenset[str] = frozenset(
    {"flood", "flash_flood", "urban_flood", "heavy_rain", "landslide", "cyclone", "storm"}
)


def normalize_event_type(evento: str | None) -> str:
    """Map a raw DesInventar ``evento`` to a normalised type.

    Order matters: more specific labels win (flash/urban/cyclone before plain
    flood; landslide before flood). Non-hydromet events return ``other``.
    """
    s = (evento or "").strip().lower()
    if not s:
        return "other"
    if "flash" in s:
        return "flash_flood"
    if "urban" in s and "flood" in s:
        return "urban_flood"
    if "cyclone" in s:
        return "cyclone"
    if "landslide" in s or "land slide" in s or "mass movement" in s:
        return "landslide"
    if "flood" in s:
        return "flood"
    if "rain" in s:
        return "heavy_rain"
    if any(k in s for k in ("storm", "wind", "surge", "gale", "tornado")):
        return "storm"
    return "other"


def parse_quantity(card: dict[str, str], value_field: str) -> int | None:
    """Return a loss quantity, or ``None`` when the card marks it not recorded.

    DesInventar's ``hay_<x>`` flag is ``0`` when the figure is absent; any other
    value (``-1``/``1``) means it is real. A real 0 is preserved as 0.
    """
    flag = (card.get(QUANTITY_FLAGS[value_field]) or "").strip()
    if flag in ("", "0"):
        return None
    raw = (card.get(value_field) or "").strip()
    if raw == "":
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def card_date(card: dict[str, str]) -> date | None:
    """Day-precision event date from ``fechano``/``fechames``/``fechadia``.

    A missing month or day becomes the 1st; a day past the end of its month is
    clamped to the last valid day.
    """

    def _i(key: str) -> int:
        try:
            return int(float(card.get(key) or 0))
        except (TypeError, ValueError):
            return 0

    year = _i("fechano")
    if year <= 0:
        return None
    month = min(max(_i("fechames") or 1, 1), 12)
    day = min(max(_i("fechadia") or 1, 1), monthrange(year, month)[1])
    return date(year, month, day)


@dataclass(frozen=True)
class CardCoord:
    """A card's own coordinate when present and within Sri Lanka's bbox."""

    lon: float
    lat: float


def card_coordinate(card: dict[str, str]) -> CardCoord | None:
    """Return the card's explicit coordinate if plausible (within LK), else None."""
    try:
        lat, lon = float(card["latitude"]), float(card["longitude"])
    except (TypeError, ValueError, KeyError):
        return None
    if 5.0 <= lat <= 10.5 and 79.0 <= lon <= 82.5:
        return CardCoord(lon=lon, lat=lat)
    return None


def iter_cards(zip_path: str, fields: tuple[str, ...] = CARD_FIELDS) -> Iterator[dict[str, str]]:
    """Stream DesInventar loss cards (``<fichas>`` ``<TR>`` rows) as field dicts.

    Uses ``iterparse`` and clears each element so the 1.2 GB export streams in
    constant memory. Only rows that carry an ``evento`` (loss cards, not the
    event-type dictionary) with a serial are yielded.
    """
    with zipfile.ZipFile(zip_path) as zf, zf.open(XML_MEMBER) as fh:
        for _, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "TR" or el.find("evento") is None:
                continue
            card = {f: (el.findtext(f) or "").strip() for f in fields}
            el.clear()
            if card.get("serial"):
                yield card
