"""Lane B item 3: can an honest xpass / fd refit clear the stage 06/07 corr-vs-oracle gate (>= 0.99)?

For each training window (always excluding the 2022-2023 holdout), fit with the pipeline's trainer and score on
the holdout: (a) the stage gate, corr vs the nfl4th_oracle booster (validate_xpass / validate_fd), and (b) outcome
non-inferiority vs the shipped booster: game-clustered paired bootstrap of Brier and calibration error
(refit_gate.paired / decide, PREREG_fd_wp_refit_r1 margins). Run with NFL_XGB_DEVICE=cuda; writes JSON.

Usage (from the repo root): NFL_XGB_DEVICE=cuda PYTHONPATH=python python -m model_training.decision_models.xpass_fd_windows
    models/fourth_down/xpass_fd_window_r0.json [xpass|fd ...]

This produced the window-selection record PREREG_xpass_fd_refit_r3.md discloses (2026-12-15, cuda, xgboost 3.2.0).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl
import xgboost as xgb
from model_training.decision_models import refit_gate as RG
from model_training.decision_models import validate as V
from model_training.decision_models.constants import FD_FEATURES, XPASS_FEATURES
from model_training.decision_models.features import (
    make_model_mutations,
    prepare_fd_data,
    prepare_xpass_data,
)
from model_training.decision_models.ingest import load_training_pbp
from model_training.decision_models.trainer import train_fd, train_xpass
from model_training.docs_release import release_asset
from model_training.xgb_device import xgb_device

HOLDOUT = [2022, 2023]
CACHE = Path(__file__).resolve().parents[2] / ".cache" / "xpass_fd_windows"
CACHE.mkdir(exist_ok=True)


def frames(seasons, prep, keep_extra):
    parts = []
    for s in seasons:
        raw = make_model_mutations(load_training_pbp([s]))
        if prep is prepare_xpass_data:
            # prepare_xpass_data keeps only features + label: carry game_id through the same filter
            g = raw.with_row_index("_r")
            out = prep(g)  # same filter, same order
            gid = g.filter(
                ((pl.col("rush") == 1) | (pl.col("pass") == 1))
                & (pl.col("qb_kneel") == 0)
                & pl.col("posteam").is_not_null()
                & pl.col("down").is_not_null()
                & pl.col("defteam_timeouts_remaining").is_not_null()
                & pl.col("posteam_timeouts_remaining").is_not_null()
                & pl.col("yardline_100").is_not_null()
                & pl.col("score_differential").is_not_null()
                & (pl.col("aborted_play").fill_null(0) == 0)
                & (pl.col("week") <= 17)
            ).select("game_id")
            assert gid.height == out.height, (s, gid.height, out.height)
            parts.append(out.with_columns(gid["game_id"], pl.lit(s).alias("season")))
        else:
            parts.append(prep(raw, keep=("game_id", "season")))
    return pl.concat(parts, how="diagonal_relaxed")


def shipped(name: str) -> xgb.Booster:
    path, stamp = release_asset("nfl_model_artifacts", name, CACHE)
    b = xgb.Booster()
    b.load_model(str(path))
    return b


def score_xpass(model, hold, base):
    X = hold.select(XPASS_FEATURES).to_numpy()
    y = hold["label"].to_numpy().astype(float)
    p = model.predict(xgb.DMatrix(X, feature_names=XPASS_FEATURES))
    q = base.predict(xgb.DMatrix(X, feature_names=XPASS_FEATURES))
    pair = RG.paired(y, p, q, hold["game_id"].to_numpy())
    return {
        "oracle": V.validate_xpass(model, hold),
        "vs_shipped": pair,
        "non_inferior": RG.decide(pair),
        "brier": float(np.mean((p - y) ** 2)),
        "brier_shipped": float(np.mean((q - y) ** 2)),
    }


def score_fd(model, hold, base):
    X = hold.select(FD_FEATURES).to_numpy()
    ytg = hold["ydstogo"].to_numpy()
    y = RG.first_down_event(hold["label"].to_numpy(), ytg)
    pp = model.predict(xgb.DMatrix(X, feature_names=FD_FEATURES)).reshape(len(hold), -1)
    qq = base.predict(xgb.DMatrix(X, feature_names=FD_FEATURES)).reshape(len(hold), -1)
    p, q = RG.p_first_down(pp, ytg), RG.p_first_down(qq, ytg)
    pair = RG.paired(y, p, q, hold["game_id"].to_numpy())
    return {
        "oracle": V.validate_fd(model, hold),
        "vs_shipped": pair,
        "non_inferior": RG.decide(pair),
        "brier": float(np.mean((p - y) ** 2)),
        "brier_shipped": float(np.mean((q - y) ** 2)),
    }


ARMS = {
    "xpass": {
        "full_1999_2025": (1999, 2025),
        "nflverse_2006_2025": (2006, 2025),
        "2006_2021": (2006, 2021),
        "2010_2025": (2010, 2025),
    },
    "fd": {
        "full_1999_2025": (1999, 2025),
        "2014_2025": (2014, 2025),
        "nfl4th_2014_2019": (2014, 2019),
        "2010_2025": (2010, 2025),
    },
}


def main() -> None:
    out_path = Path(sys.argv[1])
    models = sys.argv[2:] or ["xpass", "fd"]
    res = {
        "device": xgb_device(),
        "xgboost": xgb.__version__,
        "holdout": HOLDOUT,
        "results": {},
    }
    for m in models:
        prep, train, scorer, booster = (
            (prepare_xpass_data, train_xpass, score_xpass, "xpass_model.ubj")
            if m == "xpass"
            else (prepare_fd_data, train_fd, score_fd, "fd_model.ubj")
        )
        base = shipped(booster)
        allf = frames(range(1999, 2026), prep, None)
        hold = allf.filter(pl.col("season").is_in(HOLDOUT))
        res["results"][m] = {
            "shipped_oracle": (V.validate_xpass if m == "xpass" else V.validate_fd)(
                base, hold
            )
        }
        for arm, (lo, hi) in ARMS[m].items():
            tr = allf.filter(
                pl.col("season").is_between(lo, hi) & ~pl.col("season").is_in(HOLDOUT)
            )
            t0 = time.time()
            smoke = int(__import__("os").environ.get("SMOKE_ROUNDS", "0")) or None
            model = train(tr.drop("game_id", "season"), nrounds=smoke)
            r = scorer(model, hold, base)
            r.update(
                {"train_rows": tr.height, "fit_seconds": round(time.time() - t0, 1)}
            )
            res["results"][m][arm] = r
            print(
                m,
                arm,
                json.dumps(
                    {k: r[k] for k in ("brier", "brier_shipped", "non_inferior")}
                ),
                "corr",
                r["oracle"]["correlation"],
                flush=True,
            )
            out_path.write_text(
                json.dumps(res, indent=1, default=str), encoding="utf-8"
            )


if __name__ == "__main__":
    main()
