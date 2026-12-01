"""The ``nfl_model_artifacts`` bundle: every NFL model on one tag, the ``cfb_model_artifacts`` format.

One ``<model>.ubj`` + ``<model>.card.json`` per model (``punt_data.parquet`` is a distribution, no
card), and a ``MANIFEST.json`` whose every asset entry is read from the file itself (sha256, bytes,
and for a booster its features, objective, num_class and base_score), uploaded LAST so it never
advertises a hash that is not up yet; then the ``timestamp`` / ``package_function`` sidecars.

The model list is ``models/manifest.yaml``: the play-level artifacts come from ``--models`` (the
play_level trainers' output, cards as ``<model>.json``), the decision models from ``--decision-out``.
Every trainer writes a ``<model>.json`` card beside its booster; a booster staged without one (an
artifact trained before the decision trainers wrote cards) gets a card derived from it here that says
so. ``nfl_4th_down_models`` is frozen as it is until sdv-py's loaders read this bundle.

    python -m nfl_model_publish bundle --models models --decision-out out --dry-run
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from datetime import date
from pathlib import Path

import yaml

from .artifacts import _RELEASE_BODY, PKG_FUNCTION
from .seasons import gh_retry, release_digests, sha256

BUNDLE_TAG = "nfl_model_artifacts"
MODEL_MANIFEST = Path(__file__).resolve().parents[2] / "models" / "manifest.yaml"
_BASE = {
    "bundle": BUNDLE_TAG,
    "source_package": "nfl-data (python/model_training)",
    "consumers": ["sportsdataverse-py (Python)"],
}


def bundle_models(manifest: Path = MODEL_MANIFEST) -> dict[str, list[str]]:
    """``{suite: [artifact, ...]}`` from ``models/manifest.yaml`` -- every model the bundle carries."""
    suites = yaml.safe_load(manifest.read_text(encoding="utf-8"))["suites"]
    return {s: [m["artifact"] for m in spec["models"].values()] for s, spec in suites.items()}


def _ep_class_contract() -> dict:
    from model_training.play_level.constants import EP_CLASS_ORDER, EP_LABEL_TO_SCORE

    return {
        "class_order": EP_CLASS_ORDER,
        "point_values": [EP_LABEL_TO_SCORE[c] for c in EP_CLASS_ORDER],
        "note": "Column i of the ep_model softmax output is class_order[i] worth point_values[i]. "
        "EP = sum(prob * point_value).",
    }


def booster_entry(path: Path) -> dict:
    """The MANIFEST fields of a booster, read from the file itself (as cfbfastR-cfb-data's MANIFEST.R does)."""
    import xgboost as xgb

    bst = xgb.Booster()
    bst.load_model(str(path))
    learner = json.loads(bst.save_config())["learner"]
    feats = list(bst.feature_names or [])
    return {
        "features": feats,
        "n_features": len(feats) or int(bst.num_features()),
        "num_class": int(learner["learner_model_param"].get("num_class", 0)),
        "objective": learner["objective"]["name"],
        "base_score": learner["learner_model_param"]["base_score"],
    }


def _derived_card(path: Path, entry: dict) -> dict:
    import xgboost as xgb

    return {
        "model_type": path.stem,
        "xgboost_version": xgb.__version__,
        **{k: entry[k] for k in ("objective", "features", "n_features", "num_class")},
        "card_source": "derived from the booster at bundle time: its trainer wrote no card",
    }


def stage_bundle(
    models_dir, decision_dir, out_dir, prior: dict | None = None
) -> tuple[list[Path], list[str]]:
    """Copy every model in ``models/manifest.yaml`` into ``out_dir`` and write MANIFEST.json.

    ``prior`` is the published MANIFEST (or ``None``): entries for assets this run did not stage
    are kept as they are, and ``generated`` / ``model_version`` move only when an asset entry did,
    so an unchanged bundle stages a byte-identical MANIFEST. A prior entry for a model no longer
    in ``models/manifest.yaml`` is dropped. Returns ``(files to upload, MANIFEST last; artifacts
    not found)``.

    Raises:
        FileNotFoundError: a model is neither in this run nor in the published MANIFEST, so the
            bundle would not carry it.
    """
    src = {"play_level": Path(models_dir), "decision_models": Path(decision_dir)}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    prior = prior or {}
    models = bundle_models()
    names_all = [n for ns in models.values() for n in ns]
    keep = {*names_all, *(f"{Path(n).stem}.card.json" for n in names_all if n.endswith(".ubj"))}
    assets = {k: v for k, v in prior.get("assets", {}).items() if k in keep}
    staged: list[Path] = []
    missing: list[str] = []
    for suite, names in models.items():
        for name in names:
            f = src[suite] / name
            if not f.is_file():
                missing.append(name)
                continue
            dst = out / name
            shutil.copyfile(f, dst)
            entry = {"sha256": sha256(dst).removeprefix("sha256:"), "bytes": dst.stat().st_size}
            if dst.suffix == ".ubj":
                card = out / f"{dst.stem}.card.json"
                entry |= booster_entry(dst) | {"card": card.name}
                trainer_card = f.with_suffix(".json")
                if trainer_card.is_file():
                    # a card left over from an earlier run must not ship beside a new booster
                    card_feats = json.loads(trainer_card.read_text(encoding="utf-8")).get(
                        "features"
                    )
                    if card_feats and entry["features"] and card_feats != entry["features"]:
                        raise ValueError(
                            f"{trainer_card.name} lists features {card_feats}, but {name} was fit on "
                            f"{entry['features']}: a stale card from another run"
                        )
                    shutil.copyfile(trainer_card, card)
                else:
                    card.write_text(
                        json.dumps(_derived_card(dst, entry), indent=2) + "\n", encoding="utf-8"
                    )
                assets[card.name] = {
                    "sha256": sha256(card).removeprefix("sha256:"),
                    "bytes": card.stat().st_size,
                }
                staged += [dst, card]
            else:
                staged.append(dst)
            assets[name] = entry
    if not staged:  # e.g. artifacts unpacked one level too deep: nothing to publish is an error
        raise FileNotFoundError(f"no model found under {models_dir} or {decision_dir}")
    absent = [n for n in missing if n not in assets]
    if absent:
        raise FileNotFoundError(
            f"not in this run and not in the published MANIFEST, so the bundle would lack them: {absent}"
        )
    manifest = {**_BASE, **{k: prior[k] for k in ("generated", "model_version") if k in prior}}
    if assets != prior.get("assets") or "generated" not in manifest:
        today = date.today().isoformat()
        manifest |= {"generated": today, "model_version": today.replace("-", ".")}
    manifest |= {
        "ep_class_contract": _ep_class_contract(),
        "notes": [
            "wp_model is nfl4th's home-perspective decision WP (fourth-down decisions), not wp_spread / "
            "wp_naive; fd_model is the fourth-down yards-gained model.",
            "Cards named <model>.card.json, copied from the trainer's <model>.json; a booster staged "
            "without one gets a card derived from it, which says so in card_source.",
        ],
        "assets": dict(sorted(assets.items())),
    }
    mpath = out / "MANIFEST.json"
    mpath.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return [*staged, mpath], missing


def fetch_manifest(tag: str, repo: str) -> dict | None:
    """The published MANIFEST.json, or ``None`` when the tag has none."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            gh_retry(["release", "download", tag, "--repo", repo, "-p", "MANIFEST.json", "-D", tmp])
        except subprocess.CalledProcessError as e:
            if "no assets" in (e.stderr or "").lower() or "not found" in (e.stderr or "").lower():
                return None
            raise
        return json.loads((Path(tmp) / "MANIFEST.json").read_text(encoding="utf-8"))


def publish_bundle(
    files: list[Path],
    *,
    tag: str = BUNDLE_TAG,
    repo: str = "sportsdataverse/sportsdataverse-data",
    dry_run: bool = False,
    run=gh_retry,
    digests=release_digests,
) -> list[str]:
    """Upload the staged files whose sha256 differs from the release's (MANIFEST.json last); the names.

    A missing release is created first (a dry run only says it would be).
    """
    assert files[-1].name == "MANIFEST.json", "MANIFEST.json must upload last"
    remote = digests(tag, repo)
    if remote is None:
        print(f"{'[dry-run] would create' if dry_run else 'creating'} release {repo}:{tag}")
        if not dry_run:
            run(
                [
                    "release",
                    "create",
                    tag,
                    "--repo",
                    repo,
                    "--title",
                    tag,
                    "--notes",
                    _RELEASE_BODY.get(tag, tag),
                ]
            )
        remote = {}
    # an entry carried from the published MANIFEST must still describe the file on the tag (another
    # writer may have replaced it); otherwise the MANIFEST would advertise a hash the tag does not hold
    staged = {f.name for f in files}
    kept = json.loads(files[-1].read_text(encoding="utf-8"))["assets"]
    drift = [
        n for n, e in kept.items() if n not in staged and remote.get(n) != "sha256:" + e["sha256"]
    ]
    if drift:
        raise RuntimeError(
            f"MANIFEST entries kept from the last publish no longer match {tag}: {drift}"
        )
    todo = [f for f in files if remote.get(f.name) != sha256(f)]
    for f in files:
        verb = ("would upload" if dry_run else "upload") if f in todo else "skip   "
        print(
            f"  {verb}  {f.name:28s} {f.stat().st_size:>12,} B  {sha256(f)[7:19]}  -> {repo}:{tag}"
        )
        if f in todo and not dry_run:
            run(["release", "upload", tag, str(f), "--repo", repo, "--clobber"])
    # stamp last, only when something moved -- or when a stamp is missing (a failed earlier stamp)
    if (todo or "timestamp.json" not in remote) and not dry_run:
        from sportsdataverse.release import upload_release_sidecars

        upload_release_sidecars(tag, runner=run, pkg_function=PKG_FUNCTION.get(tag), repo=repo)
    return [f.name for f in todo]


def main(args) -> int:
    """``nfl_model_publish bundle``: stage the bundle, then (``--publish`` / ``--dry-run``) upload it."""
    prior = fetch_manifest(args.tag, args.repo) if (args.publish or args.dry_run) else None
    files, missing = stage_bundle(args.models, args.decision_out, args.stage_dir, prior)
    for name in missing:
        print(f"  missing {name} (not trained in this run; its MANIFEST entry, if any, is kept)")
    print(f"bundle: {len(files)} file(s) staged in {args.stage_dir}")
    if args.publish or args.dry_run:
        moved = publish_bundle(files, tag=args.tag, repo=args.repo, dry_run=args.dry_run)
        print(f"bundle: {len(moved)} to upload{' (dry-run)' if args.dry_run else ''}")
    return 0
