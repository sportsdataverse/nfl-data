"""The ``nfl_model_artifacts`` bundle: every NFL model on one tag, the ``cfb_model_artifacts`` format.

One ``<model>.ubj`` + ``<model>.card.json`` per model (``punt_data.parquet`` is a distribution, no
card), and a ``MANIFEST.json`` whose every asset entry is read from the file itself (sha256, bytes,
and for a booster its features, objective, num_class and base_score), uploaded LAST so it never
advertises a hash that is not up yet; then the ``timestamp`` / ``package_function`` sidecars.

The model list is ``models/manifest.yaml``: the play-level artifacts come from ``--models`` (the
play_level trainers' output, cards as ``<model>.json``), the decision models from ``--decision-out``.
Every trainer writes a ``<model>.json`` card beside its booster; a booster staged without one (an
artifact trained before the decision trainers wrote cards) gets a card derived from it here that says
so. ``nfl_4th_down_models`` is frozen as it is: sdv-py reads the fourth-down pair from this bundle since
sportsdataverse-py#1469, and the frozen tag stays up unchanged for older installs.

``--stages`` names the pipeline stages that ran (the ``nfl_model_pipeline.yml`` selectors: a number,
a model name or a stage name; ``""`` is every stage): each one's artifact must be staged, so a stage
that wrote nothing fails the publish instead of silently keeping the old MANIFEST entry. A trainer's
card must record ``booster_sha256`` (every trainer writes it after saving the booster) and it must be
the booster's: a card without it, or with another booster's, is from another run and is refused. A
model whose ``models/manifest.yaml`` entry names ``gate_seasons`` (EP) ships only with a passing ``gate``
stamp in that card: stage 01 runs the EP gate and stamps it when it trains the full window, as ``ep_refit``
does; a partial-window (dry) run is unstamped.

Recovery from a publish that died part way. Changed files upload in staging order and MANIFEST.json
last, so a run that stopped after uploading some models leaves the tag holding them while the
published MANIFEST still lists their old sha256; every later run that does not stage them is refused
by the drift check ("MANIFEST entries kept from the last publish no longer match"). Re-run the failed
publish job (its ``nfl-model-*`` artifacts are kept 30 days): it re-stages exactly the same files, the
ones already up are skipped, and MANIFEST.json lands last and matches the tag. Locally, stage the same
set (every artifact the failed run had) with ``bundle --models ... --decision-out ... --publish``. Do
not delete an uploaded model from the tag: a kept entry whose asset is gone is refused as well. If the
run died while replacing MANIFEST.json itself (``--clobber`` deletes the old asset first), the tag has
no MANIFEST: put back the last published one (save a copy before every publish) and re-run the failed
job. With no copy, every model must be staged (no ``--stages``), which works only while each registered
model on the tag is the registered booster (``registered_sha256``) and passes its gate stamp. Today it does
not for EP: the tag holds the June 2026 fit, and the registered one has no passing gate card, so no EP file
can be published until the gate or the registration changes. Once it can: download the tag's
``<model>.ubj`` (into ``--models`` for
play_level, ``--decision-out`` for decision models, with ``punt_data.parquet``) and each
``<model>.card.json`` beside it renamed ``<model>.json`` (leave out a card with no ``booster_sha256``:
the bundle derived it, and derives it again), then publish. A card refused as stale there was left
behind when the run died between its booster's upload and its own: take that one from the failed
run's artifacts.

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


def _gated(manifest: Path = MODEL_MANIFEST) -> dict[str, dict]:
    """``{artifact: manifest entry}`` for each model whose entry names ``gate_seasons``: it ships only with a PASS stamp."""
    suites = yaml.safe_load(manifest.read_text(encoding="utf-8"))["suites"]
    return {m["artifact"]: m for s in suites.values() for m in s["models"].values() if m.get("gate_seasons")}


def _registered(manifest: Path = MODEL_MANIFEST) -> dict[str, str]:
    """``{artifact: sha256}`` for each model whose entry names ``registered_sha256``: only that booster ships."""
    suites = yaml.safe_load(manifest.read_text(encoding="utf-8"))["suites"]
    return {
        m["artifact"]: m["registered_sha256"]
        for s in suites.values()
        for m in s["models"].values()
        if m.get("registered_sha256")
    }


def check_registered(name: str, sha: str, registered: dict[str, str]) -> None:
    """Refuse ``name`` unless it is the booster its manifest entry registers (a refit ships only through a
    registration: a new look, then a new ``registered_sha256``).

    :func:`stage_bundle` calls it for a registered artifact this run must ship (``required``); one it
    only finds in the source dir is left out with a warning and the published entry kept.

    Raises:
        ValueError: ``name`` is registered and ``sha`` is another booster.
    """
    want = registered.get(name)
    if want and sha != want:
        raise ValueError(
            f"{name} is {sha[:12]}, not its registered booster {want[:12]} (models/manifest.yaml): a refit ships "
            "only through a registration"
        )


def check_gated(name: str, card: dict | None, spec: dict) -> None:
    """Refuse ``name`` unless its trainer card's ``gate`` stamp is a pass of today's gate (``validate.stamp_ep_card``).

    ``spec`` is the model's ``models/manifest.yaml`` entry. :func:`stage_bundle` checks the card's ``booster_sha256``
    against the booster first, so the stamp is its own. It must PASS, on the card's ``training_seasons`` equal to
    the manifest's, scoring every ``gate_seasons`` season, against today's oracle, oracle pin and ceilings. EP is the
    only gated model, so the oracle, pin and ceilings are the EP gate's.

    Raises:
        ValueError: no trainer card, no stamp, or a stamp that did not pass or is not today's gate.
    """
    from model_training.play_level.validate import (
        EP_ORACLE_PIN_SHA256,
        EP_ORACLE_SHA256,
        ep_gate_ceilings,
    )

    card = card or {}
    gate = card.get("gate") or {}
    why = [
        gate.get("verdict") != "PASS" and f"verdict {gate.get('verdict') or 'none'}",
        card.get("training_seasons") != spec["training_seasons"] and f"trained on {card.get('training_seasons')}",
        not {str(s) for s in spec["gate_seasons"]} <= set(gate.get("seasons") or {}) and "a gate season not scored",
        gate.get("oracle_sha256") != EP_ORACLE_SHA256 and "another oracle",
        gate.get("oracle_pin_sha256") != EP_ORACLE_PIN_SHA256 and "another oracle pin",
        gate.get("ceilings") != ep_gate_ceilings() and "other ceilings",
    ]
    why = [w for w in why if w]
    if why:
        raise ValueError(
            f"{name} has no passing gate stamp of today's gate in its card ({'; '.join(why)}): train it with its "
            "stage on the full window (nfl_model_01_ep gates and stamps it) or with model_training.play_level.ep_refit"
        )


def stage_artifacts(selectors, manifest: Path = MODEL_MANIFEST) -> list[str]:
    """The artifacts of the stages ``selectors`` names, matched as the pipeline's matrix matches them.

    A selector is a stage number (``01``), a model name (``fg``) or a stage name
    (``nfl_model_09_fg``); an empty list is every stage. A frozen model's stage (``models/manifest.yaml``
    ``frozen_models``) matches and contributes no artifact.

    Raises:
        ValueError: a selector names no stage.
    """
    doc = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    stages = {
        Path(m["stage"]).stem: m["artifact"] for s in doc["suites"].values() for m in s["models"].values()
    }
    # frozen models (stage 12, QBR) are valid selectors that ship nothing from this bundle
    frozen = {Path(m["stage"]).stem for m in (doc.get("frozen_models") or {}).values()}
    if not selectors:
        return list(stages.values())

    def hit(sel: str, stem: str) -> bool:  # nfl_model_09_fg: "nfl_model_09_fg", "09" or "fg"
        return sel in (stem, stem[10:12], stem[13:])

    unknown = [sel for sel in selectors if not any(hit(sel, st) for st in (*stages, *frozen))]
    if unknown:
        raise ValueError(f"no model stage matches {unknown}")
    return [art for st, art in stages.items() if any(hit(sel, st) for sel in selectors)]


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
    models_dir, decision_dir, out_dir, prior: dict | None = None, required=()
) -> tuple[list[Path], list[str]]:
    """Copy every model in ``models/manifest.yaml`` into ``out_dir`` and write MANIFEST.json.

    ``prior`` is the published MANIFEST (or ``None``): entries for assets this run did not stage
    are kept as they are, and ``generated`` / ``model_version`` move only when an asset entry did,
    so an unchanged bundle stages a byte-identical MANIFEST. A prior entry for a model no longer
    in ``models/manifest.yaml`` is dropped. ``required`` lists artifacts this run must have
    produced (:func:`stage_artifacts` of the stages that ran), and then only those are staged; with
    none, everything found is. Returns ``(files to upload, MANIFEST
    last; artifacts not found)``.

    Raises:
        FileNotFoundError: a model is neither in this run nor in the published MANIFEST, so the
            bundle would not carry it; or a ``required`` artifact was not found.
        ValueError: a trainer's card belongs to another booster (features or ``booster_sha256``), or a
            gated model's card carries no passing gate stamp (:func:`check_gated`).
    """
    src = {"play_level": Path(models_dir), "decision_models": Path(decision_dir)}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    prior = prior or {}
    models = bundle_models()
    gated = _gated()
    registered = _registered()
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
            if required and name not in required:  # another stage's file in the same folder was not asked for
                print(f"[bundle] {name} is not from a selected stage: not staged; its published entry, if any, is kept")
                missing.append(name)
                continue
            if name in registered and sha256(f).removeprefix("sha256:") != registered[name]:
                if name in required:  # the run that trained it asked to ship it: refuse, loudly
                    check_registered(name, sha256(f).removeprefix("sha256:"), registered)
                print(
                    f"[bundle] WARNING: {f} is not the registered {name} "
                    f"({registered[name][:12]}): not staged; its published entry, if any, is kept"
                )
                missing.append(name)  # with no published entry to keep, the bundle would lose the model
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
                    card_json = json.loads(trainer_card.read_text(encoding="utf-8"))
                    card_feats = card_json.get("features")
                    if card_feats and entry["features"] and card_feats != entry["features"]:
                        raise ValueError(
                            f"{trainer_card.name} lists features {card_feats}, but {name} was fit on "
                            f"{entry['features']}: a stale card from another run"
                        )
                    card_sha = card_json.get("booster_sha256") or ""
                    if card_sha != entry["sha256"]:
                        raise ValueError(
                            f"{trainer_card.name} records booster sha256 {card_sha[:12] or 'none'}, but "
                            f"{name} is {entry['sha256'][:12]}: a stale card from another run (retrain, "
                            "or delete the card to ship one derived from the booster)"
                        )
                    if name in gated:
                        check_gated(name, card_json, gated[name])
                    shutil.copyfile(trainer_card, card)
                else:
                    if name in gated:
                        check_gated(name, None, gated[name])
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
    unbuilt = [n for n in required if n in missing]
    if unbuilt:  # a selected stage that wrote nothing must not ship the old entry as if it had
        raise FileNotFoundError(
            f"the stages that ran produced no {unbuilt} under {models_dir} or {decision_dir}"
        )
    if not staged:  # e.g. artifacts unpacked one level too deep: nothing to publish is an error
        raise FileNotFoundError(f"no model found under {models_dir} or {decision_dir}")
    absent = [n for n in missing if n not in assets]
    if absent:
        raise FileNotFoundError(
            "not staged (absent, not the registered booster, or not from a selected stage) and not in the published MANIFEST, so the "
            f"bundle would lack them: {absent}"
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
    required = stage_artifacts(args.stages.split()) if args.stages is not None else ()
    if args.stages and args.stages.split() and not required:
        print(f"bundle: nothing to publish: the selected stages ({args.stages}) are frozen models")
        return 0
    prior = fetch_manifest(args.tag, args.repo) if (args.publish or args.dry_run) else None
    files, missing = stage_bundle(args.models, args.decision_out, args.stage_dir, prior, required)
    for name in missing:
        print(f"  missing {name} (absent from this run or not the registered booster; its MANIFEST entry, if any, is kept)")
    print(f"bundle: {len(files)} file(s) staged in {args.stage_dir}")
    if args.publish or args.dry_run:
        moved = publish_bundle(files, tag=args.tag, repo=args.repo, dry_run=args.dry_run)
        print(f"bundle: {len(moved)} to upload{' (dry-run)' if args.dry_run else ''}")
    return 0
