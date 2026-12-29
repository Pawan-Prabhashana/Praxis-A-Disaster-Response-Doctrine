"""Versioned crosswalk: DesInventar districts → COD-AB P-codes.

DesInventar Sri Lanka uses its own area codes (``lkaNNNNNN`` for districts,
``lkaNNNNNNNNN`` for DS divisions) and free-text names with spelling variants.
Phase-12 district features join on COD-AB P-codes, so every impact record must
carry a COD P-code. This module is the single, explicit, versioned source of
truth for that mapping.

The district mapping was derived once (2026-11-02) by a spatial join of the
export's bundled ``ditric`` layer against COD-AB admin level 2 — all 25
DesInventar districts matched exactly one COD district (0 unmatched). It is
baked in here (not recomputed at load time) so the crosswalk is deterministic,
reviewable, and version-pinned. DS-division P-codes are resolved separately, at
load time, by point-in-polygon against COD admin level 3 (there are 300+ and
their boundaries have shifted over time), and may be NULL when unresolvable.

Spelling variants are handled by normalising the name (lowercasing, stripping
punctuation/whitespace) and by an explicit alias table — e.g. DesInventar
"Moneragala" vs COD "Monaragala"; "Mulativu"/"Mullativu" vs "Mullaitivu".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Bump when the mapping below changes; recorded in provenance + dataset-report.
CROSSWALK_VERSION = "2026-11-02"

# DesInventar district area code (``level1`` on a card) → COD-AB adm2 P-code.
# Derived by spatial join of the export's ``ditric`` layer vs COD-AB level 2.
DI_DISCODE_TO_PCODE: dict[str, str] = {
    "lka001001": "LK11",  # Colombo
    "lka001002": "LK12",  # Gampaha
    "lka001003": "LK13",  # Kalutara
    "lka002001": "LK21",  # Kandy
    "lka002002": "LK22",  # Matale
    "lka002003": "LK23",  # Nuwara Eliya
    "lka003001": "LK31",  # Galle
    "lka003002": "LK32",  # Matara
    "lka003003": "LK33",  # Hambantota
    "lka004001": "LK41",  # Jaffna
    "lka004002": "LK42",  # Mannar
    "lka004003": "LK43",  # Vavuniya
    "lka004004": "LK44",  # Mullaitivu
    "lka004005": "LK45",  # Kilinochchi
    "lka005001": "LK51",  # Batticaloa
    "lka005002": "LK52",  # Ampara
    "lka005003": "LK53",  # Trincomalee
    "lka006001": "LK61",  # Kurunegala
    "lka006002": "LK62",  # Puttalam
    "lka007001": "LK71",  # Anuradhapura
    "lka007002": "LK72",  # Polonnaruwa
    "lka008001": "LK81",  # Badulla
    "lka008002": "LK82",  # Monaragala (DesInventar: "Moneragala")
    "lka009001": "LK91",  # Ratnapura
    "lka009002": "LK92",  # Kegalle
}

# Canonical COD-AB district names (adm2_name), normalised → P-code. Built from
# the COD names plus the DesInventar spelling variants seen in the cards.
_NAME_TO_PCODE: dict[str, str] = {}


def _norm(name: str | None) -> str:
    """Normalise a district name for matching: lowercase, drop non-letters."""
    if not name:
        return ""
    return re.sub(r"[^a-z]", "", name.lower())


# COD canonical names (one per P-code), keyed to each district's pcode.
_COD_NAMES = {
    "LK11": "Colombo", "LK12": "Gampaha", "LK13": "Kalutara", "LK21": "Kandy",
    "LK22": "Matale", "LK23": "Nuwara Eliya", "LK31": "Galle", "LK32": "Matara",
    "LK33": "Hambantota", "LK41": "Jaffna", "LK42": "Mannar", "LK43": "Vavuniya",
    "LK44": "Mullaitivu", "LK45": "Kilinochchi", "LK51": "Batticaloa",
    "LK52": "Ampara", "LK53": "Trincomalee", "LK61": "Kurunegala",
    "LK62": "Puttalam", "LK71": "Anuradhapura", "LK72": "Polonnaruwa",
    "LK81": "Badulla", "LK82": "Monaragala", "LK91": "Ratnapura", "LK92": "Kegalle",
}  # fmt: skip

# Explicit DesInventar spelling variants (normalised) → P-code.
_NAME_VARIANTS = {
    "moneragala": "LK82",  # DesInventar spelling of Monaragala
    "mulativu": "LK44",  # Mullaitivu variants
    "mullativu": "LK44",
    "mullaitivu": "LK44",
    "ampara": "LK52",
    "amparai": "LK52",  # older spelling
    "nuwaraeliya": "LK23",
}

for _pc, _nm in _COD_NAMES.items():
    _NAME_TO_PCODE[_norm(_nm)] = _pc
_NAME_TO_PCODE.update(_NAME_VARIANTS)


@dataclass(frozen=True)
class CrosswalkResult:
    """The outcome of resolving one card's district."""

    pcode: str | None
    method: str  # "discode" | "name" | "unmatched"


def resolve_district(di_level1_code: str | None, di_name: str | None) -> CrosswalkResult:
    """Resolve a DesInventar district to a COD-AB P-code.

    Prefers the stable area code (``level1``); falls back to a normalised name
    match (handling spelling variants). Never guesses — returns ``unmatched``
    with ``pcode=None`` when neither resolves, so callers can count and report
    rather than silently drop.
    """
    if di_level1_code:
        pcode = DI_DISCODE_TO_PCODE.get(di_level1_code.strip().lower())
        if pcode:
            return CrosswalkResult(pcode, "discode")
    pcode = _NAME_TO_PCODE.get(_norm(di_name))
    if pcode:
        return CrosswalkResult(pcode, "name")
    return CrosswalkResult(None, "unmatched")


DISTRICT_NAMES: tuple[str, ...] = tuple(_COD_NAMES.values())


def all_pcodes() -> tuple[str, ...]:
    """Every COD district P-code the crosswalk can produce (the 25 districts)."""
    return tuple(_COD_NAMES)
