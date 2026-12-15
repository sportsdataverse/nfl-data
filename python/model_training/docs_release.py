"""Release-asset fetch for the model cards under ``docs/models``.

A card that caches ``model_pbp_2025.parquet`` under a fixed name reads a stale copy forever once the
asset is republished (#119). Keying the cache file on the asset's GitHub ``updated_at`` makes a
republish a cache miss, so every card re-fetches exactly when the release changes.
"""

from __future__ import annotations

import os
import warnings
from functools import lru_cache
from pathlib import Path

import requests

REPO = "sportsdataverse/sportsdataverse-data"


# ponytail: one lookup per tag per process; fg.qmd reads 27 seasons of one tag, and unauthenticated
# GitHub allows 60 API calls an hour. A render is one process, so a republish mid-render is not seen.
@lru_cache(maxsize=None)
def _release_assets(tag: str) -> dict[str, dict]:
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = requests.get(
        f"https://api.github.com/repos/{REPO}/releases/tags/{tag}", headers=headers, timeout=60
    )
    r.raise_for_status()
    return {a["name"]: a for a in r.json()["assets"]}


def release_asset(tag: str, name: str, cache: Path, timeout: int = 600) -> tuple[Path, str]:
    """Download (or reuse) a sportsdataverse-data release asset, cached under its upload time.

    Args:
        tag: Release tag, e.g. ``"nfl_model_pbp"``.
        name: Asset file name, e.g. ``"model_pbp_2025.parquet"``.
        cache: Directory the keyed copy is written to.
        timeout: Download timeout in seconds.

    Returns:
        ``(path, updated_at)``: the cached file and the asset's GitHub ``updated_at`` stamp.

    Raises:
        KeyError: The release has no asset called ``name``.
        requests.HTTPError: The release lookup or the download returned a non-2xx status.
    """
    stem, suffix = Path(name).stem, Path(name).suffix
    try:
        assets = _release_assets(tag)
    except requests.RequestException as exc:
        # offline, or the API refused (rate limit): the newest keyed copy, if any, with a warning
        cached = sorted(Path(cache).glob(f"{stem}_*{suffix}"))
        if not cached:
            raise
        warnings.warn(f"release lookup for {tag} failed ({exc}); using the cached {cached[-1].name}", stacklevel=2)
        return cached[-1], cached[-1].stem[len(stem) + 1 :]
    if name not in assets:
        raise KeyError(f"release {tag!r} has no asset {name!r} ({len(assets)} assets)")
    asset = assets[name]
    stamp = asset["updated_at"]
    path = Path(cache) / f"{stem}_{stamp.replace(':', '')}{suffix}"
    if not path.exists():
        r = requests.get(asset["browser_download_url"], timeout=timeout)
        r.raise_for_status()
        # a torn write must never sit at the final path: a later run trusts any file that exists there
        part = path.with_name(path.name + ".part")
        part.write_bytes(r.content)
        part.replace(path)
    return path, stamp
