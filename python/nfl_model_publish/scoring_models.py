"""The downloaded models a build scores with must be the ones the release publishes.

``enrich_nfl_pbp`` takes most models from the installed sportsdataverse and downloads three
(xYAC and the fourth-down pair, ~104 MB) from the ``nfl_model_artifacts`` release into
``~/.cache/sportsdataverse``. It reuses whatever file is there, so a cached copy outlives a
retrain. :func:`refresh` compares each copy's sha256 with the release's ``MANIFEST.json`` and
downloads again when they differ; :func:`cache_key` names a CI cache after those digests, so a
retrain starts a new cache by itself.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from nfl_data_ingest.fetch import _make_session
from sportsdataverse.nfl import ep_wp

from .seasons import sha256

MANIFEST_URL = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    f"{ep_wp._MODEL_TAG}/MANIFEST.json"
)


def fetch_manifest() -> dict:
    """The release's ``MANIFEST.json``; raises when it cannot be read."""
    with _make_session() as session:
        resp = session.get(MANIFEST_URL, timeout=60)
        resp.raise_for_status()
        return resp.json()


def published_digests(manifest: dict) -> dict[str, str]:
    """``{file: "sha256:<hex>"}`` for each model the build downloads.

    Raises ``ValueError`` when the manifest has no sha256 for one of them: a model that cannot be
    checked must not pass as checked.
    """
    assets = manifest.get("assets") or {}
    out = {name: (assets.get(name) or {}).get("sha256") for name in sorted(ep_wp._MODEL_URLS)}
    missing = [name for name, digest in out.items() if not digest]
    if missing:
        raise ValueError(f"{MANIFEST_URL} has no sha256 for {', '.join(missing)}")
    return {name: "sha256:" + digest.removeprefix("sha256:") for name, digest in out.items()}


def cache_key(digests: dict[str, str]) -> str:
    """A cache key that changes when any downloaded model's bytes do."""
    lines = "\n".join(f"{name} {digest}" for name, digest in sorted(digests.items()))
    return f"sdv-nfl-models-{hashlib.sha256(lines.encode()).hexdigest()[:16]}"


def refresh(digests: dict[str, str]) -> list[str]:
    """Make every cached copy match ``digests``; return the files downloaded.

    A copy that differs is deleted and downloaded once. Raises ``ValueError`` when the download
    differs too (a publish in progress, or an asset replaced without its manifest entry) and
    ``FileNotFoundError`` when it fails; either way the bad copy is not left behind.
    """
    fetched = []
    for name, want in digests.items():
        path = Path(ep_wp._model_cache_path(name))
        if path.exists() and sha256(path) == want:
            continue
        path.unlink(missing_ok=True)
        ep_wp._load_model.cache_clear()  # or a model loaded earlier in this process skips the download
        try:
            ep_wp._load_model(name)
        except FileNotFoundError:  # also raised when the bytes were saved but are not a model
            path.unlink(missing_ok=True)
            raise
        got = sha256(path)
        if got != want:
            path.unlink()
            raise ValueError(f"{name}: downloaded {got}, but the release manifest says {want}")
        fetched.append(name)
    return fetched
