"""Read a QBR booster's training recipe back out of its trees, and gate a rebuild against the shipped booster.

Each check below reads one fact off a booster, then checks it against the recipe in :mod:`model_training.qbr`
(``QBR_PARAMS``, ``QBR_ROUNDS``) and the committed frame:

- **frame**: exact greedy splits fall at ``float32((a + b) * 0.5)`` for two values ``a < b`` of the column it
  grew on, so every split point of a booster fit on the frame is such a midpoint. Jittered thresholds hit 187 of
  620; the shipped booster hits 620 of 620. Read against the frame without the 227 rows of 2021 it hits 597, and
  against 2014-2019 alone 545, so no season-level subset of the frame was the training frame.
- **rows x subsample**: with squared error each row adds 1 to a node's cover, so a root's cover counts the rows
  that tree sampled. Their mean over the trees is ``subsample * n_rows`` within binomial noise (``COVER_Z``
  standard errors).
- **eta**: a leaf's value is ``eta`` times its base weight, exactly.
- **colsample_bytree**: each tree samples ``int(colsample_bytree * 6)`` features, so the most any tree splits on
  is exactly that (4; 33 of the shipped 45 trees use all four).
- **rounds, depth, base_score**: read directly.

What the trees cannot tell apart (round-1 review, 2026-12-15): frame and subsample are identified only together.
A booster fit on a random 9,000 of the 10,172 rows with subsample 0.904 passes every check, because its split
points are still frame midpoints and its covers still average 0.8 x 10,172. colsample_bytree is pinned only to
[2/3, 5/6): 0.7 passes. So the trees confirm the recipe, and qbr_xgb.R at 9ef6010 supplies subsample 0.8 and
colsample_bytree 0.8 (tests/test_qbr_trainer.py pins those to the script as cited literals). Given subsample 0.8,
the frame is all 10,172 rows. lambda, gamma and min_child_weight are not identified either (lambda 2, gamma 1 and
min_child_weight 5 each pass). 9ef6010's script sets none of the three, and the uncommitted 45-round edit is
assumed to have left them unchanged, so they are taken as xgboost defaults; the tests pin the parameter set.

Positive control (one-off, 2026-12-15): cfb_qbr 9ef6010's own 25-round booster (git blob 39ba8b28), converted with xgboost 2.1.4,
predicts the csv's ``exp_qbr`` to 6e-14. It passes every check at 25 rounds: 364 of 364 midpoints, mean root
cover 8,140.9. Mutations seen red: ``hist`` (frame and eta), eta 0.25, colsample 1.0, subsample 1.0 and 0.7,
44 rounds, depth 5, and the shipped booster read against a season-level subset of the frame.

The shipped booster passes every check. The rebuild has to pass them too, and its NFL predictions have to stay
within the seed-noise bounds below. Those bounds are a seed-noise check, not a recipe check: hist and the random
subset both pass them.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import platform
import sys
from pathlib import Path

import numpy as np
import polars as pl
from model_training.qbr import (
    QBR_DIR,
    QBR_FEATURES,
    QBR_PARAMS,
    QBR_ROUNDS,
    TRAINING_FRAME_SHA256,
    read_training_frame,
)

#: sdv-py's NFL QBR booster (sdv-py #795; same trees as git blob eac4ba3b of 2021-09-19). A new hash means sdv-py
#: refit or replaced it: re-derive the lineage and the bounds before changing this.
SHIPPED_SHA256 = "25bfb25d58d0f2e6437fda667f91c1b17fb9f2ed37b9a5a0ce1dba80ea37d9f1"
#: 573 NFL 2023 quarterback-games with the six xQBR features and ESPN's ``qbr_total``, copied byte for byte from
#: sdv-py ``tests/nfl/fixtures/`` (sdv-py 64a85dcde35, 2026-10-11).
NFL_SLICE = QBR_DIR / "espn_qbr_nfl_2023_slice.parquet"
NFL_SLICE_SHA256 = "9567ee80525f9eb9c0ded7401eba33acc655c01f83c140cd35329a1cbbc559a3"
NFL_SLICE_ROWS = 573
#: Rebuild vs shipped on the NFL slice. Ten seeds of the hist port scored r 0.9932-0.9946, MAE 1.41-1.66, p95
#: 3.76-4.42 and Spearman gap within 0.01 (2026-12-14); ten exact seeds r 0.9928-0.9945, MAE 1.44-1.68, p95 3.74-4.64
#: and Spearman gap 0.0017-0.0076 (2026-12-15, models/qbr/qbr_rebuild.json). Never widen these to make a rebuild pass.
MIN_R, MAX_MAE, MAX_P95, MAX_SPEARMAN_GAP = 0.99, 2.0, 5.0, 0.01
#: The seed-0 CPU rebuild's bytes, per xgboost version and platform. Each is stable across thread counts (1, 4 and
#: all), but xgboost's row and column sampling draws a different stream from the same seed on Windows (MSVC) and Linux
#: (libstdc++), so each platform has its own. Linux measured from the CI wheel (manylinux_2_28) under WSL Ubuntu
#: 22.04 and in tests.yml (2026-12-15). Rerun stage 12 on each platform when the recipe or xgboost moves.
REBUILD_SHA256 = {
    "3.2.0/win32-AMD64": "8c3f0261d19df2785504abf49ee605d0c1c4978410eaf24824045a6c7e6620ca",
    "3.2.0/linux-x86_64": "d8d057d6986605b115b82f0c460ce34122f3aaba0808465bdd2e0e7d91651d4c",
}
#: Standard errors the mean root cover may sit from ``subsample * n_rows``. The shipped booster sits 0.7 away.
COVER_Z = 4.0
#: Leaf value / base weight is eta up to float32 rounding.
ETA_RTOL = 1e-5


def shipped_booster_path() -> Path:
    spec = importlib.util.find_spec("sportsdataverse.nfl")
    if spec is None or spec.origin is None:
        raise ImportError(
            "sportsdataverse (a project dependency) ships the QBR booster; install it"
        )
    return Path(spec.origin).parent / "models" / "qbr_model.ubj"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_shipped():
    """The shipped booster, refused when its sha256 is not :data:`SHIPPED_SHA256`."""
    import xgboost as xgb

    path = shipped_booster_path()
    if _sha256(path) != SHIPPED_SHA256:
        raise ValueError(
            f"the shipped QBR booster changed ({path}); re-derive models/qbr/README.md first"
        )
    b = xgb.Booster()
    b.load_model(str(path))
    return b


def read_nfl_slice() -> pl.DataFrame:
    if _sha256(NFL_SLICE) != NFL_SLICE_SHA256:
        raise ValueError(f"{NFL_SLICE.name} changed; its provenance is in models/qbr/README.md")
    df = pl.read_parquet(NFL_SLICE)
    if df.height != NFL_SLICE_ROWS:
        raise ValueError(f"{NFL_SLICE.name} has {df.height} rows, not {NFL_SLICE_ROWS}")
    return df


def _trees(booster) -> list[dict]:
    return json.loads(booster.save_raw("json"))["learner"]["gradient_booster"]["model"]["trees"]


def _depths(tree: dict) -> int:
    left, right = tree["left_children"], tree["right_children"]

    def depth(n: int) -> int:
        return 0 if left[n] == -1 else 1 + max(depth(left[n]), depth(right[n]))

    return depth(0)


def _is_midpoint(values: np.ndarray, thr: np.float32) -> bool:
    """Whether ``thr`` is ``float32((a + b) * 0.5)`` for two sorted unique float32 ``values`` a < thr < b."""
    lo, hi = values[values < thr], values[values > thr]
    if not len(lo) or not len(hi):
        return False
    idx = np.searchsorted(hi, (np.float32(2) * thr - lo).astype(np.float32))
    for k in (-1, 0, 1):
        j = np.clip(idx + k, 0, len(hi) - 1)
        if np.any(((lo + hi[j]) * np.float32(0.5)).astype(np.float32) == thr):
            return True
    return False


def fingerprint(booster, frame: pl.DataFrame) -> dict:
    """The recipe facts one booster carries, measured against ``frame`` (see the module docstring)."""
    trees = _trees(booster)
    cfg = json.loads(booster.save_raw("json"))["learner"]["learner_model_param"]
    values = {f: np.unique(frame[f].cast(pl.Float32).to_numpy()) for f in QBR_FEATURES}
    ratios, hits, splits, feats_per_tree = [], 0, 0, []
    for t in trees:
        used = set()
        for i, left in enumerate(t["left_children"]):
            if left == -1:
                if abs(t["base_weights"][i]) > 1e-6:
                    ratios.append(t["split_conditions"][i] / t["base_weights"][i])
                continue
            f = t["split_indices"][i]
            used.add(f)
            splits += 1
            hits += _is_midpoint(values[QBR_FEATURES[f]], np.float32(t["split_conditions"][i]))
        feats_per_tree.append(len(used))
    return {
        "feature_names": list(booster.feature_names or []),
        "n_trees": len(trees),
        "depths": sorted({_depths(t) for t in trees}),
        "base_score": float(str(cfg["base_score"]).strip("[]")),
        "leaf_over_base_weight": [float(min(ratios)), float(max(ratios))] if ratios else [],
        "max_features_per_tree": max(feats_per_tree),
        "root_cover_mean": float(np.mean([t["sum_hessian"][0] for t in trees])),
        "frame_rows": frame.height,
        "split_points": splits,
        "split_points_at_frame_midpoints": int(hits),
    }


def recipe_checks(fp: dict) -> dict[str, bool]:
    """Each fact of :func:`fingerprint` against the recipe in :mod:`model_training.qbr`."""
    eta, sub = QBR_PARAMS["eta"], QBR_PARAMS["subsample"]
    n, trees = fp["frame_rows"], fp["n_trees"]
    se = math.sqrt(n * sub * (1 - sub) / trees) if trees else math.inf
    return {
        "feature_names": fp["feature_names"] == QBR_FEATURES,
        "rounds": trees == QBR_ROUNDS,
        "max_depth": fp["depths"] == [QBR_PARAMS["max_depth"]],
        "base_score": fp["base_score"] == QBR_PARAMS["base_score"],
        "eta": bool(fp["leaf_over_base_weight"])
        and all(abs(r - eta) <= ETA_RTOL * eta for r in fp["leaf_over_base_weight"]),
        "colsample_bytree": fp["max_features_per_tree"]
        == int(QBR_PARAMS["colsample_bytree"] * len(QBR_FEATURES)),
        "subsample_rows": abs(fp["root_cover_mean"] - sub * n) <= COVER_Z * se,
        "exact_splits_on_frame": fp["split_points"] > 0
        and fp["split_points_at_frame_midpoints"] == fp["split_points"],
    }


def _predict(booster, df: pl.DataFrame) -> np.ndarray:
    import xgboost as xgb

    return booster.predict(
        xgb.DMatrix(df.select(QBR_FEATURES).to_numpy(), feature_names=QBR_FEATURES)
    )


def _spearman(a: np.ndarray, b) -> float:
    return pl.DataFrame({"a": a, "b": b}).select(pl.corr("a", "b", method="spearman")).item()


def compare_predictions(candidate, reference, df: pl.DataFrame, truth: str | None = None) -> dict:
    """r, MAE and p95 |diff| of ``candidate`` vs ``reference`` on ``df``; Spearman of each vs ``df[truth]``."""
    a, b = _predict(candidate, df), _predict(reference, df)
    d = np.abs(a - b)
    out = {
        "n": df.height,
        "r": float(np.corrcoef(a, b)[0, 1]),
        "mae": float(d.mean()),
        "p95_abs_diff": float(np.quantile(d, 0.95)),
        "max_abs_diff": float(d.max()),
    }
    if truth is not None:
        out["spearman_vs_truth"] = {
            "candidate": _spearman(a, df[truth]),
            "reference": _spearman(b, df[truth]),
        }
        out["spearman_gap"] = abs(
            out["spearman_vs_truth"]["candidate"] - out["spearman_vs_truth"]["reference"]
        )
    return out


def nfl_within_bounds(cmp: dict) -> bool:
    return bool(
        cmp["r"] >= MIN_R
        and cmp["mae"] <= MAX_MAE
        and cmp["p95_abs_diff"] <= MAX_P95
        and cmp["spearman_gap"] <= MAX_SPEARMAN_GAP
    )


def rebuild_gate(
    rebuild, *, shipped=None, frame: pl.DataFrame | None = None, nfl: pl.DataFrame | None = None
) -> dict:
    """Gate ``rebuild`` against the shipped booster: both carry the recipe, and NFL predictions agree within noise.

    The shipped booster is checked too: if it stopped carrying the recipe, the lineage this gate rests on is wrong.
    """
    shipped = load_shipped() if shipped is None else shipped
    frame = read_training_frame() if frame is None else frame
    nfl = read_nfl_slice() if nfl is None else nfl
    fps = {"shipped": fingerprint(shipped, frame), "rebuild": fingerprint(rebuild, frame)}
    checks = {k: recipe_checks(v) for k, v in fps.items()}
    nfl_cmp = compare_predictions(rebuild, shipped, nfl, truth="qbr_total")
    nfl_cmp["bounds"] = {
        "min_r": MIN_R,
        "max_mae": MAX_MAE,
        "max_p95": MAX_P95,
        "max_spearman_gap": MAX_SPEARMAN_GAP,
    }
    nfl_cmp["pass"] = nfl_within_bounds(nfl_cmp)
    cfb_cmp = compare_predictions(
        rebuild, shipped, frame, truth="adj_qbr"
    )  # in-sample: reported, not gated
    return {
        "fingerprints": fps,
        "recipe_checks": checks,
        "nfl_2023": nfl_cmp,
        "cfb_training_frame": cfb_cmp,
        "gate_pass": all(all(c.values()) for c in checks.values()) and nfl_cmp["pass"],
    }


def platform_key() -> str:
    """``<xgboost version>/<sys.platform>-<machine>``: the key of :data:`REBUILD_SHA256`."""
    import xgboost as xgb

    return f"{xgb.__version__}/{sys.platform}-{platform.machine()}"


def code_digest() -> str:
    """sha256 over model_training/qbr's .py files and the stage-12 entry: the record is stale when either moves."""
    from model_training import fingerprint

    h = hashlib.sha256(fingerprint.code_digest(Path(__file__).resolve().parent).encode())
    h.update((QBR_DIR.parents[1] / "python" / "nfl_model_12_qbr.py").read_bytes())
    return h.hexdigest()


def input_hashes() -> dict[str, str]:
    return {
        "shipped_qbr": _sha256(shipped_booster_path()),
        "training_frame": TRAINING_FRAME_SHA256,
        "nfl_slice": _sha256(NFL_SLICE),
    }


#: Where the shipped booster came from (models/qbr/README.md has the evidence). Facts, not inputs: nothing reads them.
SOURCE = {
    "first_commit_of_the_blob": "akeaswaran/game-on-paper-app ef4fadba6 2021-09-19T15:48:57-04:00 (git blob eac4ba3b)",
    "recipe": "akeaswaran/cfb_qbr 9ef6010 qbr_xgb.R (2021-09-19T14:25:16-04:00) with nrounds 25 -> 45, uncommitted",
    "frame": "akeaswaran/cfb_qbr 9ef6010 xqbr_xgb.csv, all 10,172 rows (models/qbr/xqbr_cfb_2014_2021.parquet)",
    "trained_with": "R xgboost (1.4 era), CPU, exact greedy, session RNG with no set.seed",
}
BYTE_IDENTITY = (
    "not attainable: qbr_xgb.R sets no seed and R xgboost draws subsample and colsample from R's session RNG, so the "
    "2021 random stream is unknown; the shipped file is also a 2026 UBJ re-save of the 2021 binary (sdv-py #795). "
    "The gate holds the rebuild to the recovered recipe exactly and to the shipped predictions within seed noise."
)


def _head(repo: Path) -> dict:
    import subprocess

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False).stdout.strip()

    return {
        "head": git("rev-parse", "HEAD"),
        "qbr_dirty": bool(
            git(
                "status",
                "--porcelain",
                "--",
                "python/model_training/qbr",
                "python/nfl_model_12_qbr.py",
                "models/qbr",
                ":(exclude)models/qbr/qbr_rebuild.json",
            )
        ),
    }


def seed_sweep(seeds: int, *, shipped=None, nfl: pl.DataFrame | None = None) -> dict:
    """NFL-slice agreement of ``seeds`` CPU rebuilds with the shipped booster: the noise the bounds sit outside."""
    from model_training.qbr import train_qbr

    shipped = load_shipped() if shipped is None else shipped
    nfl = read_nfl_slice() if nfl is None else nfl
    rows = [compare_predictions(train_qbr(seed=s), shipped, nfl, truth="qbr_total") for s in range(seeds)]
    span = {k: [min(r[k] for r in rows), max(r[k] for r in rows)] for k in ("r", "mae", "p95_abs_diff", "spearman_gap")}
    return {"seeds": list(range(seeds)), **span, "all_within_bounds": all(nfl_within_bounds(r) for r in rows)}


def gate_record(rebuild_path: Path, gate: dict, *, seed: int, sweep: dict | None) -> dict:
    """The committed record (``models/qbr/qbr_rebuild.json``) of one stage-12 run."""
    from datetime import datetime, timezone
    from importlib.metadata import version

    import xgboost as xgb

    rebuild_sha = _sha256(rebuild_path)
    return {
        "what": "stage 12 (nfl_model_12_qbr -> model_training.qbr) CPU rebuild of sdv-py's NFL QBR booster vs the shipped one",
        "run_utc": datetime.now(timezone.utc).isoformat(),
        "code": {**_head(QBR_DIR.parents[1]), "qbr_code_digest": code_digest()},
        "inputs_sha256": input_hashes(),
        "source": SOURCE,
        "recipe": {
            "frame": "models/qbr/xqbr_cfb_2014_2021.parquet",
            "params": QBR_PARAMS,
            "nrounds": QBR_ROUNDS,
            "seed": seed,
            "device": "cpu",
            "xgboost": xgb.__version__,
            "polars": pl.__version__,
            "sportsdataverse": version("sportsdataverse"),
        },
        "rebuild": {
            "sha256": rebuild_sha,
            "platform": platform_key(),
            "matches_pin": rebuild_sha == REBUILD_SHA256.get(platform_key()),
            "matches_shipped": rebuild_sha == SHIPPED_SHA256,
        },
        "byte_identity": BYTE_IDENTITY,
        **{k: gate[k] for k in ("fingerprints", "recipe_checks", "nfl_2023", "cfb_training_frame")},
        "seed_sweep": sweep,
        "verdict": "PASS" if gate["gate_pass"] else "FAIL",
    }
