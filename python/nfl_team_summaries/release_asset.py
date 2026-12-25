"""Read a parquet asset off a GitHub release that another workflow may be replacing right now.

Replacing an asset (``gh release upload --clobber``) deletes it before the new file is
up, so for up to a few minutes its URL answers 404 although the asset is not gone. The
model job read ``espn_nfl_pbp`` inside that gap on 2026-12-17 and took it for a season
without an ESPN file. A caller that knows the asset has another writer passes
``missing_waits``; without it a 404 is final at once.
"""

from __future__ import annotations

import io
import logging
import time
from collections.abc import Sequence

import polars as pl

#: seconds between looks at an asset that answers 404 while its own workflow may be replacing
#: it: longer in total than an upload with all its retries (``nfl_model_publish.artifacts.gh_retry``)
REPLACING_WAITS = (15, 30, 60, 120)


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

    A dropped connection or a 5xx is retried, ``tries`` requests in all. A 404 is looked at
    again after each of ``missing_waits`` (seconds); those looks do not use up ``tries``.

    Raises:
        AssetMissing: still a 404 after the last wait.
        requests.RequestException: the last try failed, or any other 4xx.
    """
    import requests

    waits = iter(missing_waits)
    failures = 0
    while True:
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
            if resp.status_code < 500:
                resp.raise_for_status()
                return pl.read_parquet(io.BytesIO(resp.content), columns=columns)
            failures += 1
            if failures >= tries:
                resp.raise_for_status()
        time.sleep(10 * 2 ** (failures - 1))
