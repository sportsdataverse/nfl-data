"""Record how the punt surface's training window scores on the stage 11 gates: ``models/fourth_down/punt_window.json``.

For each window it builds ``punt_data`` (:func:`trainer.build_punt_data`) and scores it two ways:

- **oracle**: freq-weighted TV vs release ``nfl4th_oracle`` ``punt_data.parquet`` (:func:`validate.validate_punt`, the
  stage 11 gate, <= 0.10), under the window's own punt counts (what stage 11 does) and under one fixed weight vector
  (the 2010-2025 punt counts) for every window, so a window's surface and its weights are not confounded.
- **selection holdout**: each window cut at 2022 and scored on the 2023-2025 punts
  (:func:`validate.validate_punt_holdout`). These seasons chose the window, so they are validation data, not a
  clean test set.

Usage::

    PYTHONPATH=python python -m model_training.decision_models.punt_window [--out models/fourth_down/punt_window.json]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

from . import validate as V
from .ingest import load_training_pbp
from .trainer import build_punt_data

WINDOWS = {
    "1999_2025": (1999, 2025),
    "2006_2025": (2006, 2025),
    "2010_2025": (2010, 2025),
    "nfl4th_2010_2019": (2010, 2019),
}
SELECTION_HOLDOUT = [2023, 2024, 2025]
FIXED_WEIGHT_WINDOW = (2010, 2025)
HOLDOUT_COLUMNS = ["desc", "play_type", "yardline_100", "kick_distance", "return_yards"]


def _weights(punts: pl.DataFrame) -> dict[float, float]:
    counts = punts.group_by(pl.col("yardline_100").cast(pl.Float64)).agg(pl.len().alias("n"))
    return {float(r["yardline_100"]): float(r["n"]) for r in counts.iter_rows(named=True)}


def _digest(punts: pl.DataFrame) -> str:
    cols = ["game_id", "play_id", "season", *HOLDOUT_COLUMNS]
    buf = io.BytesIO()
    punts.select(cols).sort("game_id", "play_id").write_parquet(buf)
    return hashlib.sha256(buf.getvalue()).hexdigest()


def _scalars(d: dict) -> dict:
    return {k: v for k, v in d.items() if not isinstance(v, (list, dict))}


def run() -> dict:
    punts = load_training_pbp(list(range(1999, 2026))).filter(pl.col("play_type_nfl") == "PUNT")
    fixed = _weights(punts.filter(pl.col("season").is_between(*FIXED_WEIGHT_WINDOW)))
    holdout = punts.filter(pl.col("season").is_in(SELECTION_HOLDOUT)).select(HOLDOUT_COLUMNS)
    out: dict = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_commit": subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip(),
        "input": {
            "source": "nflverse pbp via sdv-py load_nfl_pbp (decision_models.ingest.load_training_pbp)",
            "punt_rows_sha256": _digest(punts),
            "punts_by_season": dict(punts.group_by("season").len().sort("season").iter_rows()),
        },
        "gate": "validate.validate_punt freq-weighted TV <= 0.10 (unchanged)",
        "fixed_weights": f"punt counts by yardline, {FIXED_WEIGHT_WINDOW[0]}-{FIXED_WEIGHT_WINDOW[1]}",
        "selection_holdout_seasons": SELECTION_HOLDOUT,
        "selection_holdout_punts": holdout.height,
        "windows": {},
    }
    for name, (lo, hi) in WINDOWS.items():
        sub = punts.filter(pl.col("season").is_between(lo, hi))
        surf = build_punt_data(sub)
        cut = punts.filter(pl.col("season").is_between(lo, min(hi, SELECTION_HOLDOUT[0] - 1)))
        surf_cut = build_punt_data(cut)
        out["windows"][name] = {
            "n_punts": sub.height,
            "oracle_own_weights": _scalars(V.validate_punt(surf, punt_weights=_weights(sub))),
            "oracle_fixed_weights": _scalars(V.validate_punt(surf, punt_weights=fixed)),
            "selection_holdout": {
                "trained_through": min(hi, SELECTION_HOLDOUT[0] - 1),
                "n_train_punts": cut.height,
                "oracle_own_weights": _scalars(
                    V.validate_punt(surf_cut, punt_weights=_weights(cut))
                ),
                "oracle_fixed_weights": _scalars(V.validate_punt(surf_cut, punt_weights=fixed)),
                "holdout": _scalars(V.validate_punt_holdout(surf_cut, holdout)),
            },
        }
        print(
            name,
            json.dumps(
                {
                    k: out["windows"][name][k]["weighted_mean_total_variation"]
                    for k in ("oracle_own_weights", "oracle_fixed_weights")
                }
            ),
            flush=True,
        )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m model_training.decision_models.punt_window")
    ap.add_argument("--out", default="models/fourth_down/punt_window.json")
    args = ap.parse_args(argv)
    Path(args.out).write_text(json.dumps(run(), indent=1, default=str) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
