"""xQBR: the recovered trainer of sdv-py's NFL QBR booster (ACC-2026-0238).

The booster sdv-py ships as ``sportsdataverse/nfl/models/qbr_model.ubj`` is Akshay Easwaran's 2021 *college* xQBR:
an XGBoost regression of ESPN's college Total QBR (``TQBR``, renamed ``adj_qbr``) on six per-QB-game EPA aggregates,
applied unchanged to NFL quarterbacks. It has never been refit on NFL data.

Where it comes from (``models/qbr/README.md`` has the evidence):

- Its blob (git ``eac4ba3b``) first appears in akeaswaran/game-on-paper-app ef4fadba6, "updating model and stuff",
  2021-09-19 15:48:57 -04:00. That is 84 minutes after akeaswaran/cfb_qbr 9ef6010 (14:25:16), whose
  ``qbr_xgb.R`` fits six features on FBS 2014-2021 at 25 rounds and writes ``xqbr_xgb.csv``. Game on Paper had
  taken that 25-round model 33 seconds earlier (a9b5a5c8). The 45-round booster then reached
  saiemgilani/cfbfastR-py (a3b9afde, 2021-09-30) and sdv-py (2021-10-12 CFB, 2021-10-13 NFL), all the same blob.
- The booster's trees confirm that recipe (:mod:`model_training.qbr.lineage`). Every split point is an exact-greedy
  midpoint of values in 9ef6010's ``xqbr_xgb.csv`` (``models/qbr/xqbr_cfb_2014_2021.parquet``), and no season-level
  subset of it gives that. The mean root cover is 0.8 x its 10,172 rows. Every leaf is 0.2 x its base weight, and
  the trees have 45 rounds, depth 4 and at most 4 features each. The trees cannot separate the frame from
  subsample, or pin colsample beyond [2/3, 5/6); the script supplies subsample and colsample_bytree 0.8.

So this is a recovery of the recipe, not a port: 9ef6010's script, frame and parameters at 45 rounds, grown with the
exact greedy method R xgboost 1.4 used on a frame this size. The one thing not recoverable is the random stream: the
script sets no seed, and R xgboost draws subsample and colsample from R's session RNG. A rebuild therefore matches
the shipped booster's structure exactly and its predictions within seed noise, never byte for byte
(``models/qbr/qbr_rebuild.json``, written by stage 12, ``python/nfl_model_12_qbr.py``).

Stage 12 is a frozen stage: it rebuilds and gates, and nothing publishes the rebuild (the booster ships as sdv-py
package data, not in the ``nfl_model_artifacts`` bundle). It trains on the CPU: the shipped booster was grown on the
CPU with the exact greedy method, which has no GPU implementation. ``device="cuda"`` exists for exploratory fits.
"""

from __future__ import annotations

import argparse
import hashlib
import io
from pathlib import Path

import polars as pl

QBR_FEATURES = ["qbr_epa", "pass_epa", "rush_epa", "sack_epa", "pen_epa", "spread"]
QBR_LABEL = "adj_qbr"
#: ``qbr_xgb.R``'s parameters, identical at every cfb_qbr commit from 1501e38 to HEAD (``eval_metric`` only logs).
#: ``base_score`` 0.5 is the 2021 xgboost default the shipped booster records; xgboost >= 2 would otherwise estimate it
#: from the label. ``tree_method`` "exact" is what R xgboost 1.4's "auto" chose for 10,172 rows: every one of the
#: shipped booster's split points is the midpoint of two frame values, which ``hist`` cut points are not. The shipped
#: booster's own config reports eta 0.3 and depth 6: defaults the legacy conversion left, not its training values
#: (its leaves are exactly 0.2 times their base weights, and all 45 trees have depth 4).
QBR_PARAMS = {
    "booster": "gbtree",
    "objective": "reg:squarederror",
    "eval_metric": "mae",
    "eta": 0.2,
    "gamma": 0,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "max_depth": 4,
    "min_child_weight": 1,
    "base_score": 0.5,
    "tree_method": "exact",
}
#: The shipped booster's tree count. ``qbr_xgb.R`` committed 25 at 9ef6010 and 45 only at a050718 (2021-10-05);
#: the 45-round fit on 9ef6010's frame was made on 2021-09-19 from an uncommitted edit.
QBR_ROUNDS = 45
QBR_DIR = Path(__file__).resolve().parents[3] / "models" / "qbr"
TRAINING_FRAME = QBR_DIR / "xqbr_cfb_2014_2021.parquet"
TRAINING_FRAME_SHA256 = "2054b9c4bb3721f03dfd6a4b52877b82a6ce742ab320d1082a44990354a63173"


def read_training_frame() -> pl.DataFrame:
    """Read the committed CFB training frame, refusing a file whose sha256 changed."""
    raw = TRAINING_FRAME.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TRAINING_FRAME_SHA256:
        raise ValueError(
            f"{TRAINING_FRAME.name} changed; its provenance is in models/qbr/README.md"
        )
    return pl.read_parquet(io.BytesIO(raw))


def train_qbr(frame: pl.DataFrame | None = None, *, seed: int = 0, device: str = "cpu"):
    """Fit xQBR on ``frame`` (default: the committed CFB frame) and return the XGBoost Booster.

    ``device`` defaults to the CPU, the only device that grows the recovered recipe: the exact greedy method has no
    GPU implementation. ``device="cuda"`` is for exploratory fits only; it swaps in ``hist``, so its boosters fail
    :func:`model_training.qbr.lineage.recipe_checks` and are never a rebuild of the shipped booster.
    """
    import xgboost as xgb

    df = read_training_frame() if frame is None else frame
    dtrain = xgb.DMatrix(
        df.select(QBR_FEATURES).to_numpy(),
        label=df[QBR_LABEL].to_numpy(),
        feature_names=QBR_FEATURES,
    )
    params = {**QBR_PARAMS, "seed": seed, "device": device}
    if device != "cpu":
        params["tree_method"] = "hist"
    return xgb.train(params, dtrain, num_boost_round=QBR_ROUNDS)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        prog="python -m model_training.qbr",
        description="Fit xQBR on the committed CFB frame; writes a booster, publishes nothing.",
    )
    p.add_argument("--out", type=Path, required=True, help="Where to write the booster (.ubj).")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--device",
        default="cpu",
        help="cpu (default; the only device that reproduces the shipped recipe) or cuda (exploratory fits, hist)",
    )
    args = p.parse_args(argv)
    train_qbr(seed=args.seed, device=args.device).save_model(str(args.out))
    print(f"[qbr] wrote {args.out}")
