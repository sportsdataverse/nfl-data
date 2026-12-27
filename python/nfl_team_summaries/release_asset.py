"""Read a parquet asset off a GitHub release that another workflow may be replacing right now.

Replacing an asset (``gh release upload --clobber``) deletes it before the new file is
up, so for up to a few minutes its URL answers 404 although the asset is not gone. The
model job read ``espn_nfl_pbp`` inside that gap on 2026-12-17 and took it for a season
without an ESPN file. A caller that knows the asset has another writer passes
``missing_waits``; without it a 404 is final at once.
"""

from __future__ import annotations

import contextlib
import io
import logging
import time
from collections.abc import Sequence

import polars as pl

#: seconds between looks at an asset that answers 404 while its own workflow may be replacing
#: it: 3m45s in all, enough for an upload that ``nfl_model_publish.artifacts.gh_retry`` repeats
#: (90 s of waits), not for one that pauses for a rate limit
REPLACING_WAITS = (15, 30, 60, 120)
#: the longest ``Retry-After`` (seconds) worth waiting for; a longer one fails at once
MAX_RETRY_AFTER = 300


class AssetMissing(FileNotFoundError):
    """The release has no asset at that URL (HTTP 404)."""


def read_url(
    url: str,
    tries: int = 3,
    *,
    columns: list[str] | None = None,
    missing_waits: Sequence[float] = (),
) -> pl.DataFrame:
    """The parquet release asset at ``url``.

    A dropped connection, a 5xx or a rate limit (403, 429) is retried, ``tries`` requests in
    all, after the response's ``Retry-After`` if it has one. A 404 is looked at
    again after each of ``missing_waits`` (seconds); those looks do not use up ``tries``.

    Raises:
        AssetMissing: still a 404 after the last wait.
        requests.RequestException: the last try failed, any other 4xx, or a ``Retry-After``
            over :data:`MAX_RETRY_AFTER`.
    """
    import requests
    from urllib3.exceptions import InvalidHeader
    from urllib3.util.retry import Retry

    waits = iter(missing_waits)
    failures = 0
    while True:
        asked = None
        try:
            resp = requests.get(url, timeout=300)
        except requests.RequestException:
            failures += 1
            if failures >= tries:
                raise
        else:
            if resp.status_code == 404:
                wait = next(waits, None)
                if wait is None:
                    raise AssetMissing(url)
                logging.warning("%s answers 404; looking again in %ss", url, wait)
                time.sleep(wait)
                continue
            if resp.status_code < 500 and resp.status_code not in (403, 429):
                resp.raise_for_status()
                return pl.read_parquet(io.BytesIO(resp.content), columns=columns)
            failures += 1
            with contextlib.suppress(InvalidHeader):  # unreadable: the normal wait
                asked = Retry().get_retry_after(resp)
            if failures >= tries or (asked or 0) > MAX_RETRY_AFTER:
                resp.raise_for_status()
        time.sleep(asked or 10 * 2 ** (failures - 1))
