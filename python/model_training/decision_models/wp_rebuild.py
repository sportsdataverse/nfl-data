"""Stage 10's decision-WP recipe, checked against the shipped booster and the nfl4th oracle.

The shipped decision WP (``nfl_model_artifacts`` ``wp_model.ubj``, sha256 ``912dacb9…``) was fit by
nfl-data#110's ``refit_gate`` on sha256-pinned nflverse pbp. Stage 10 now fits the same recipe
(``pipeline.fit_wp``: ``refit_gate.wp_rows``, every season but 2022-2023, ``train_wp`` on CPU).
nflverse has rebuilt its pbp files since #110 pinned them; this script fits the stage's recipe on
today's files and writes
``models/fourth_down/wp_stage10_rebuild.json``:

* whether the rebuild is the shipped booster (sha256), and the two on the 2022-2023 holdout
  (correlation, max and mean absolute difference, Brier and log loss of each);
* P(win) correlation of both against the official nfl4th WP, pooled and per holdout season, and the
  floor derived from them (the worst season rounded down to 0.01, never below the floor in force);
* a one-season CPU-vs-GPU fit of the same recipe (``gpu_check``), the evidence that it stays CPU only.

Usage::

    PYTHONPATH=python python -m model_training.decision_models.wp_rebuild --shipped-wp <wp_model.ubj>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from datetime import datetime, timezone
from importlib.metadata import version as _pkg_version
from pathlib import Path
from typing import Any, Dict

import numpy as np
import polars as pl
import xgboost as xgb

from . import validate as V
from .constants import WP_FEATURES, WP_HYPERPARAMS
from .pipeline import WP_HOLDOUT_SEASONS, WP_SEASONS, fit_wp, wp_frame
from .refit_gate import _code_commit

__all__ = [
    "RECORD",
    "SHIPPED_WP_SHA256",
    "GPU_CHECK_SEASON",
    "derive_ceilings",
    "derive_floor",
    "gpu_check",
    "run",
]

RECORD = "wp_stage10_rebuild.json"
SHIPPED_WP_SHA256 = "912dacb9d8c106faac271d600c42d8dc08014561599ee3ed0fc7b66c4b9de21c"
GPU_CHECK_SEASON = 2024
FLOOR_IN_FORCE = 0.99  # validate_wp's floor before this record
CEILINGS_IN_FORCE = {"mae": 0.03, "bias": 0.02}  # set by the 0badd7a9 record; never raised


def _version(pkg: str) -> str | None:
    try:
        return _pkg_version(pkg)
    except Exception:  # noqa: BLE001 -- not installed
        return None


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _predict(b: xgb.Booster, X: np.ndarray, named: bool = True) -> np.ndarray:
    return b.predict(xgb.DMatrix(X, feature_names=WP_FEATURES if named else None))


def _fit_metrics(p: np.ndarray, y: np.ndarray) -> Dict[str, float]:
    q = np.clip(p, 1e-15, 1 - 1e-15)
    return {
        "brier": float(np.mean((p - y) ** 2)),
        "logloss": float(-np.mean(y * np.log(q) + (1 - y) * np.log(1 - q))),
        "mean_p": float(np.mean(p)),
    }


def _diff(a: np.ndarray, b: np.ndarray) -> Dict[str, float]:
    d = np.abs(a - b)
    return {
        "corr": float(np.corrcoef(a, b)[0, 1]),
        "max_abs": float(d.max()),
        "mean_abs": float(d.mean()),
        "p99_abs": float(np.quantile(d, 0.99)),
    }


def _oracle_corr(p: np.ndarray, ref: np.ndarray, seasons: np.ndarray) -> Dict[str, Any]:
    by = {
        str(int(s)): float(np.corrcoef(p[seasons == s], ref[seasons == s])[0, 1])
        for s in sorted(set(seasons.tolist()))
    }
    return {"pooled": float(np.corrcoef(p, ref)[0, 1]), "by_season": by}


def derive_floor(corrs: Dict[str, Dict[str, Any]], in_force: float = FLOOR_IN_FORCE) -> float:
    """The worst per-season oracle corr of every arm, rounded down to 0.01; never below ``in_force``."""
    vals = [v for c in corrs.values() for v in c["by_season"].values()]
    if any(math.isnan(v) for v in vals):
        raise ValueError("a NaN correlation cannot set a floor")
    worst = min(vals)
    return max(in_force, math.floor(round(worst * 100, 9)) / 100)


def derive_ceilings(levels: Dict[str, Dict[str, Any]], in_force: Dict[str, float] | None = None) -> Dict[str, float]:
    """The worst per-season level gap of every arm, rounded up to 0.01 (at least 0.01); never above ``in_force``."""
    out = {}
    for k in ("mae", "bias"):
        vals = [abs(v[k]) for lv in levels.values() for v in lv["by_season"].values()]
        if any(math.isnan(x) for x in vals):
            raise ValueError(f"a NaN {k} cannot set a ceiling")
        c = max(0.01, math.ceil(round(max(vals) * 100, 9)) / 100)
        out[k] = c if in_force is None else min(in_force[k], c)
    return out


def _oracle_level(p: np.ndarray, ref: np.ndarray, seasons: np.ndarray) -> Dict[str, Any]:
    by = {str(int(s)): V._level(p[seasons == s], ref[seasons == s]) for s in sorted(set(seasons.tolist()))}
    return {"pooled": V._level(p, ref), "by_season": by}


def _gpu_name() -> str | None:
    import subprocess

    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip().splitlines()[0] if out.stdout.strip() else None


def gpu_check(frame: pl.DataFrame) -> Dict[str, Any]:
    """Fit the recipe on ``frame`` on CPU and on GPU (both ``hist``), score both on CPU, and compare.

    Returns ``{"run": False, ...}`` when this xgboost has no CUDA or the GPU fit fails.
    """
    X = frame.select(WP_FEATURES).to_numpy().astype(np.float32)
    y = frame["label"].to_numpy()
    base = {k: v for k, v in WP_HYPERPARAMS.items() if k != "nrounds"} | {"tree_method": "hist"}
    if not xgb.build_info().get("USE_CUDA"):
        return {"run": False, "reason": "this xgboost build has no CUDA"}
    out: Dict[str, Any] = {
        "run": True,
        "gpu": _gpu_name(),
        "rows": int(len(y)),
        "tree_method": "hist",
        "xgboost": xgb.__version__,
    }
    preds = {}
    for dev in ("cpu", "cuda"):
        t = datetime.now(timezone.utc)
        try:
            b = xgb.train(
                base | {"device": dev},
                xgb.DMatrix(X, label=y),
                num_boost_round=WP_HYPERPARAMS["nrounds"],
            )
        except xgb.core.XGBoostError as exc:  # no usable GPU
            return {"run": False, "reason": f"{dev} fit failed: {exc}"[:300]}
        out[f"{dev}_fit_seconds"] = round((datetime.now(timezone.utc) - t).total_seconds(), 2)
        b.set_param({"device": "cpu"})
        preds[dev] = _predict(b, X)
        out[dev] = _fit_metrics(preds[dev], y)
    out["cpu_vs_gpu"] = _diff(preds["cpu"], preds["cuda"])
    return out


def run(shipped_wp: Path, out_dir: Path, *, source: str = "nflverse") -> Dict[str, Any]:
    """Fit stage 10's recipe, compare it with the shipped booster and the oracle, write the record."""
    shipped_sha = _sha(shipped_wp)
    if shipped_sha != SHIPPED_WP_SHA256:
        raise ValueError(f"{shipped_wp} is not the shipped decision WP: sha256 {shipped_sha[:12]}")
    code = _code_commit()
    with tempfile.TemporaryDirectory() as tmp:
        stage_result, path = fit_wp(Path(tmp), None, source=source)
        rebuild_sha = _sha(path)
        card = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        rebuild = xgb.Booster()
        rebuild.load_model(str(path))
    shipped = xgb.Booster()
    shipped.load_model(str(shipped_wp))

    hold = wp_frame(WP_HOLDOUT_SEASONS, source=source)
    X = hold.select(WP_FEATURES).to_numpy().astype(np.float32)
    y, seasons = hold["label"].to_numpy(), hold["season"].to_numpy()
    p_rebuild, p_shipped = _predict(rebuild, X), _predict(shipped, X)
    ref = _predict(V.load_wp_oracle(), X, named=False)
    corrs = {
        "rebuild": _oracle_corr(p_rebuild, ref, seasons),
        "shipped": _oracle_corr(p_shipped, ref, seasons),
    }
    levels = {
        "rebuild": _oracle_level(p_rebuild, ref, seasons),
        "shipped": _oracle_level(p_shipped, ref, seasons),
    }
    train = wp_frame([GPU_CHECK_SEASON], source=source)

    record = {
        "what": "stage 10 (nfl_model_10_wp -> pipeline.fit_wp) refit on today's nflverse pbp vs the shipped decision WP",
        "run_utc": datetime.now(timezone.utc).isoformat(),
        "code": code,
        "inputs_sha256": {"shipped_wp": shipped_sha, "oracle_wp": V.WP_ORACLE_SHA256},
        "recipe": {
            "frame": "refit_gate.wp_rows",
            "source": source,
            "train_seasons": WP_SEASONS,
            "holdout_seasons": WP_HOLDOUT_SEASONS,
            "hyperparams": dict(WP_HYPERPARAMS),
            "device": "cpu",
            "nthread": WP_HYPERPARAMS.get("nthread", f"xgboost default ({os.cpu_count()} logical CPUs)"),
            "sportsdataverse": _version("sportsdataverse"),
            "xgboost": xgb.__version__,
            "polars": pl.__version__,
        },
        "rebuild": {
            "sha256": rebuild_sha,
            "n_rows": card.get("n_training_rows"),
            "matches_shipped": rebuild_sha == shipped_sha,
        },
        "holdout": {
            "n_plays": int(len(y)),
            "plays_by_season": {
                str(int(s)): int((seasons == s).sum()) for s in sorted(set(seasons.tolist()))
            },
            "event_rate": float(np.mean(y)),
            "rebuild": _fit_metrics(p_rebuild, y),
            "shipped": _fit_metrics(p_shipped, y),
            "rebuild_vs_shipped": _diff(p_rebuild, p_shipped),
        },
        "oracle_corr": corrs,
        "oracle_level": levels,
        "floor": {
            "in_force": FLOOR_IN_FORCE,
            "derived": derive_floor(corrs),
            "rule": "worst per-season oracle corr of the rebuild and the shipped booster, rounded down to 0.01; never lowered",
        },
        "ceilings": {
            "in_force": CEILINGS_IN_FORCE,
            "derived": derive_ceilings(levels, CEILINGS_IN_FORCE),
            "rule": "worst per-season mean |p - oracle| and |mean(p - oracle)| of the rebuild and the shipped "
            "booster, rounded up to 0.01; never raised",
        },
        "stage_gate": {
            "gate_pass": bool(stage_result["gate_pass"]),
            "threshold": stage_result["threshold"],
            "ceilings": stage_result["ceilings"],
            "by_season": {str(k): v for k, v in stage_result["by_season"].items()},
            "level_by_season": {str(k): v for k, v in stage_result["level_by_season"].items()},
        },
        "gpu_check": {"season": GPU_CHECK_SEASON, **gpu_check(train)},
        "inputs_note": (
            "the shipped booster was fit on nflverse pbp pinned by sha256 in refit_gate.PBP_SHA256 (downloaded "
            "2026-12-02). nflverse has rebuilt its pbp files since, so the rebuild reads files whose bytes differ "
            "from the pins; rebuild.matches_shipped says whether the WP frame built from them still fits the "
            "same booster"
        ),
    }
    out = Path(out_dir) / RECORD
    out.write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    print(f"[wp_rebuild] wrote {out}")
    return record


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[3]
    ap = argparse.ArgumentParser(prog="wp_rebuild")
    ap.add_argument(
        "--shipped-wp", type=Path, required=True, help="nfl_model_artifacts wp_model.ubj"
    )
    ap.add_argument("--out-dir", type=Path, default=root / "models" / "fourth_down")
    ap.add_argument("--source", default="nflverse")
    a = ap.parse_args(argv)
    rec = run(a.shipped_wp, a.out_dir, source=a.source)
    print(
        json.dumps({k: rec[k] for k in ("rebuild", "oracle_corr", "floor", "stage_gate")}, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
