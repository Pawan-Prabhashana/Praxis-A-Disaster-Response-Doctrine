"""Small transcribed reference tables committed under ``app/etl/reference``."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

REFERENCE_DIR = Path(__file__).resolve().parents[1] / "etl" / "reference"


def read_report(filename: str) -> list[dict[str, Any]]:
    """Parse a situation-report CSV; a blank cell means not reported."""
    with (REFERENCE_DIR / filename).open(newline="", encoding="utf-8") as fh:
        return [
            {
                key: (value if key in ("pcode", "district") else int(value) if value else None)
                for key, value in row.items()
            }
            for row in csv.DictReader(fh)
        ]
