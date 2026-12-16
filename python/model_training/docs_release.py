"""Release-asset fetch for the model cards under ``docs/models``.

A card that caches ``model_pbp_2025.parquet`` under a fixed name reads a stale copy forever once the
asset is republished (#119). Keying the cache file on the asset's GitHub ``updated_at`` makes a
republish a cache miss, so every card re-fetches exactly when the release changes.
"""

from __future__ import annotations

import os
import re
import tempfile
import warnings
from functools import lru_cache
from pathlib import Path

import requests

REPO = "sportsdataverse/sportsdataverse-data"
#: tags whose lookup failed in this process: later assets go straight to the cache instead of waiting out
#: another timeout (fg.qmd reads ~40 assets of one tag)
_FAILED: dict[str, requests.RequestException] = {}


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
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    try:
        if tag in _FAILED:
            raise _FAILED[tag]
        assets = _release_assets(tag)
    except requests.RequestException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if isinstance(exc, requests.HTTPError) and status not in (403, 429):
            raise  # a 404 or 401 is a wrong tag or token, not "offline": never answer it from the cache
        _FAILED[tag] = exc
        # offline, or the API refused (rate limit): the newest keyed copy, if any, with a warning
        # only this asset's keyed copies: a longer asset name sharing the stem must not match
        keyed = re.compile(rf"{re.escape(stem)}_\d{{4}}-\d{{2}}-\d{{2}}T\d{{6}}Z{re.escape(suffix)}")
        cached = sorted(q for q in cache.glob(f"{stem}_*{suffix}") if keyed.fullmatch(q.name))
        if not cached:
            raise
        warnings.warn(f"release lookup for {tag} failed ({exc}); using the cached {cached[-1].name}", stacklevel=2)
        key = cached[-1].stem[len(stem) + 1 :]  # 2026-12-13T150120Z, the stamp with its colons dropped
        return cached[-1], re.sub(r"T(\d{2})(\d{2})(\d{2})Z$", r"T\1:\2:\3Z", key)
    if name not in assets:
        raise KeyError(f"release {tag!r} has no asset {name!r} ({len(assets)} assets)")
    asset = assets[name]
    stamp = asset["updated_at"]
    path = cache / f"{stem}_{stamp.replace(':', '')}{suffix}"
    if not path.exists():
        r = requests.get(asset["browser_download_url"], timeout=timeout)
        r.raise_for_status()
        if asset.get("size") is not None and len(r.content) != asset["size"]:
            raise OSError(f"{name}: downloaded {len(r.content)} bytes, the release lists {asset['size']}")
        # a torn write must never sit at the final path: a later run trusts any file that exists there. The
        # temporary file is this writer's own, so two renders missing the same asset never share one.
        with tempfile.NamedTemporaryFile(dir=cache, prefix=path.name, suffix=".part", delete=False) as fh:
            part = Path(fh.name)
        try:
            part.write_bytes(r.content)
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)
    return path, stamp
