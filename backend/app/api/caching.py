"""Cache rules for a CDN in front of the API.

Only a CDN reads ``CDN-Cache-Control``, so browsers behave the same with or
without one. FastAPI drops these headers when a route raises, so errors are never
cached. Plans, briefs and reviews carry no rule and always reach the API.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, Response

_DAY = 24 * 3600


def _cdn_cache(fresh_s: int, stale_s: int) -> Any:
    value = f"max-age={fresh_s}, stale-while-revalidate={stale_s}"

    def set_header(response: Response) -> None:
        response.headers["CDN-Cache-Control"] = value

    return Depends(set_header)


# Changes only when data is loaded again; a new deployment starts a new cache.
REFERENCE = _cdn_cache(_DAY, 7 * _DAY)
# The ensemble updates every six hours and the API refreshes every three.
FORECAST = _cdn_cache(15 * 60, 3600)
