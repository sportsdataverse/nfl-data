"""Train / plan / sdv-py copy path for the self-trained decision_models NFL model suite.

Release uploads moved to ``python -m nfl_model_publish bundle``: every NFL model, these included,
publishes to the one ``nfl_model_artifacts`` bundle with its MANIFEST.json. This command uploads
NOTHING -- a side upload would put a booster on the tag that the bundle's MANIFEST does not describe,
and fd / wp used to go to ``nfl_4th_down_models``, which is now frozen. It still:

- trains the suite into ``--out-dir`` (``--train``) and reports each artifact's digest;
- copies ``two_pt_model.ubj``, ``fg_model.ubj`` and ``punt_data.parquet`` to ``--bundle-dir`` for
  sdv-py to commit under ``sportsdataverse/nfl/models/`` (they are in the release bundle too).

``--dry-run`` plans the copy without touching the bundle dir.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Callable, Dict, List, Optional

from model_training.decision_models.acceptance import failed_gates, require_accepted

__all__ = [
    "DECISION_MODELS_RELEASE_MAP",
    "DECISION_MODELS_BUNDLE_ARTIFACTS",
    "artifact_digest",
    "plan_decision_models_artifacts",
    "publish_decision_models_artifacts",
]

# Released artifacts: {filename: release tag}. All of them publish through the nfl_model_artifacts
# bundle (``nfl_model_publish bundle``); fd + wp used to go to nfl_4th_down_models, now frozen.
DECISION_MODELS_RELEASE_MAP: Dict[str, str] = {
    "xpass_model.ubj": "nfl_model_artifacts",
    "fd_model.ubj": "nfl_model_artifacts",
    "wp_model.ubj": "nfl_model_artifacts",
}

# Bundled-in-sdv-py artifacts: copied to the bundle dir, never uploaded. sdv-py
# ships these under ``sportsdataverse/nfl/models/`` (package-data) and commits
# them directly.
DECISION_MODELS_BUNDLE_ARTIFACTS: tuple[str, ...] = (
    "two_pt_model.ubj",
    "fg_model.ubj",
    "punt_data.parquet",
)

def artifact_digest(path: Path) -> Dict[str, object]:
    """Return ``{name, path, size_bytes, sha256}`` for an artifact file.

    Args:
        path: Path to the artifact.

    Returns:
        Dict with the file name, absolute path, byte size, and SHA-256 hex digest.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
    """
    p = Path(path)
    data = p.read_bytes()
    return {
        "name": p.name,
        "path": str(p.resolve()),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _ensure_out_dir(
    out_dir: Path,
    *,
    train: bool,
    nrounds_override: Optional[int],
    source: str,
) -> None:
    """Train the suite into ``out_dir`` when ``train`` (else assume it exists)."""
    if not train:
        return
    from model_training.decision_models.pipeline import train_all

    results = train_all(
        out_dir=out_dir,
        nrounds_override=nrounds_override,
        source=source,
    )
    if nrounds_override is None and (failures := failed_gates(results)):
        raise ValueError(f"Decision models failed validation: {failures}")


def plan_decision_models_artifacts(out_dir) -> Dict[str, List[Dict[str, object]]]:
    """Classify the decision_models artifacts in ``out_dir`` into upload + bundle sets.

    Args:
        out_dir: Directory holding the trained decision_models ``.ubj`` / ``.parquet``.

    Returns:
        ``{"uploads": [{...release...}], "bundle": [{...}], "missing": [str]}``
        where each artifact entry carries its digest (name/path/size/sha256) plus
        — for uploads — the destination ``tag``.
    """
    out_dir = Path(out_dir)
    uploads: List[Dict[str, object]] = []
    bundle: List[Dict[str, object]] = []
    missing: List[str] = []

    for fname, tag in DECISION_MODELS_RELEASE_MAP.items():
        path = out_dir / fname
        if not path.exists():
            missing.append(fname)
            continue
        entry = artifact_digest(path)
        entry["tag"] = tag
        uploads.append(entry)

    for fname in DECISION_MODELS_BUNDLE_ARTIFACTS:
        path = out_dir / fname
        if not path.exists():
            missing.append(fname)
            continue
        bundle.append(artifact_digest(path))

    return {"uploads": uploads, "bundle": bundle, "missing": missing}


def publish_decision_models_artifacts(
    out_dir,
    repo: str,
    *,
    train: bool = False,
    nrounds_override: Optional[int] = None,
    source: str = "nflverse",
    bundle_dir: Optional[str] = None,
    dry_run: bool = False,
    runner: Optional[Callable[[list], None]] = None,
    exists_check: Optional[Callable[[str, str], bool]] = None,
) -> Dict[str, object]:
    """Train (optionally) + route the decision_models artifacts to release + bundle.

    A real copy requires the full suite's passing validation record and matching
    SHA-256 digests. Dry runs can inspect older outputs. Nothing uploads here.

    Args:
        out_dir: Directory holding (or to receive) the trained artifacts.
        repo: GitHub repo slug for uploads.
        train: When True, run ``train_all`` into ``out_dir`` first.
        nrounds_override: Passed through to ``train_all`` (smoke runs).
        source: PBP source for ``train_all``.
        bundle_dir: Where to copy the sdv-py bundle artifacts (skipped if None).
        dry_run: Plan without uploading, creating releases, or copying.
        runner: ``gh`` sub-command executor (defaults to :func:`_gh_runner`).
        exists_check: Release-existence check (defaults to
            :func:`_gh_release_exists`).

    Returns:
        Dict with ``uploads`` (per-artifact digests + tag + uploaded flag),
        ``bundle`` (per-artifact digests + copied-to path), ``missing``,
        ``created_releases`` (list of tags), and ``dry_run``.

    Raises:
        FileNotFoundError: If ``train`` is False and required artifacts are absent.
    """
    out_dir = Path(out_dir)
    del runner, exists_check  # kept in the signature for old callers; nothing calls gh here

    _ensure_out_dir(
        out_dir,
        train=train,
        nrounds_override=nrounds_override,
        source=source,
    )

    plan = plan_decision_models_artifacts(out_dir)
    uploads = plan["uploads"]
    bundle = plan["bundle"]
    missing = plan["missing"]

    if missing:
        raise FileNotFoundError(
            f"decision_models artifacts missing from {out_dir}: {missing}. "
            f"Pass train=True (--train) to build them first."
        )

    # Nothing uploads from here: `nfl_model_publish bundle` publishes these with the MANIFEST.
    created_releases: List[str] = []
    for u in uploads:
        u["uploaded"] = False
    if uploads:
        print("release uploads: none from here -- publish with `python -m nfl_model_publish bundle`")

    if bundle_dir is not None and not dry_run:
        digests = {str(a["name"]): str(a["sha256"]) for a in uploads + bundle}
        require_accepted(out_dir, digests)
        _copy_bundle(bundle, Path(bundle_dir))
    else:
        for b in bundle:
            b["copied_to"] = None
            if bundle_dir is not None:
                dest = Path(bundle_dir) / str(b["name"])
                print(f"[dry-run] would copy {b['name']} -> {dest}")
                b["copied_to"] = str(dest)

    return {
        "uploads": uploads,
        "bundle": bundle,
        "missing": missing,
        "created_releases": created_releases,
        "dry_run": dry_run,
    }

def _copy_bundle(bundle: List[Dict[str, object]], dest_dir: Path) -> None:
    """Check every planned digest before writing any bytes to the destination."""
    payload = {}
    for entry in bundle:
        name = str(entry["name"])
        payload[name] = Path(str(entry["path"])).read_bytes()
        if hashlib.sha256(payload[name]).hexdigest() != entry["sha256"]:
            raise ValueError(f"Artifact changed during packaging: {name}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    for entry in bundle:
        name = str(entry["name"])
        dest = dest_dir / name
        dest.write_bytes(payload[name])
        entry["copied_to"] = str(dest.resolve())
