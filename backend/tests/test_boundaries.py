"""Boundary files in both published P-code schemes end up with the same codes."""

from __future__ import annotations

import pandas as pd
import pytest

from app.etl.boundaries import BoundaryFormatError, use_stable_pcodes
from app.etl.crosswalk import all_pcodes

CODES = list(all_pcodes())


def _old_edition() -> pd.DataFrame:
    return pd.DataFrame(
        {"adm0_pcode": "LK", "adm1_pcode": [c[:3] for c in CODES], "adm2_pcode": CODES}
    )


def _new_edition() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "adm0_pcode": "LKA",
            "adm0_srcid": "271",
            "adm1_pcode": [f"LKA.{i:03}" for i in range(len(CODES))],
            "adm1_srcid": [c[:3] for c in CODES],
            "adm2_pcode": [f"LKA.001.{i:03}" for i in range(len(CODES))],
            "adm2_srcid": CODES,
        }
    )


@pytest.mark.parametrize("edition", [_old_edition, _new_edition])
def test_both_editions_give_the_codes_the_other_datasets_use(edition):
    out = use_stable_pcodes(edition(), 2)
    assert list(out["adm2_pcode"]) == CODES
    assert list(out["adm1_pcode"]) == [c[:3] for c in CODES]
    assert set(out["adm0_pcode"]) == {"LK"}


def test_an_unknown_scheme_fails_with_the_reason_not_an_empty_map():
    unknown = _new_edition().drop(columns="adm2_srcid")
    with pytest.raises(BoundaryFormatError, match="missing districts"):
        use_stable_pcodes(unknown, 2)
