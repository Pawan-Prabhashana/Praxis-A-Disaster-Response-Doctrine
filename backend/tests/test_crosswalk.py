"""Crosswalk: DesInventar district → COD-AB P-code (codes, names, variants)."""

from __future__ import annotations

from app.etl.crosswalk import CROSSWALK_VERSION, all_pcodes, resolve_district


def test_resolve_by_discode() -> None:
    r = resolve_district("lka001001", "Colombo")
    assert r.pcode == "LK11"
    assert r.method == "discode"


def test_discode_wins_over_name() -> None:
    # Even with a mismatched/typo name, the stable area code resolves correctly.
    r = resolve_district("lka009001", "Rathnapura")
    assert r.pcode == "LK91"
    assert r.method == "discode"


def test_name_variant_moneragala() -> None:
    # DesInventar "Moneragala" vs COD "Monaragala".
    assert resolve_district(None, "Moneragala").pcode == "LK82"
    assert resolve_district(None, "Monaragala").pcode == "LK82"


def test_name_variant_mullaitivu_spellings() -> None:
    for name in ("Mullaitivu", "Mulativu", "Mullativu"):
        assert resolve_district(None, name).pcode == "LK44", name


def test_name_case_and_punctuation_insensitive() -> None:
    assert resolve_district(None, "  nuwara-eliya ").pcode == "LK23"


def test_unmatched_is_flagged_not_guessed() -> None:
    r = resolve_district("lka999999", "Atlantis")
    assert r.pcode is None
    assert r.method == "unmatched"


def test_all_pcodes_covers_25_districts() -> None:
    pcodes = all_pcodes()
    assert len(pcodes) == 25
    assert len(set(pcodes)) == 25
    assert "LK11" in pcodes and "LK92" in pcodes


def test_version_is_pinned() -> None:
    assert CROSSWALK_VERSION
