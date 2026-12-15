"""xQBR: a Python port of the trainer behind sdv-py's NFL QBR booster (ACC-2026-0238).

The booster sdv-py ships as ``sportsdataverse/nfl/models/qbr_model.ubj`` is Akshay Easwaran's 2021 *college* xQBR: an
XGBoost regression of ESPN's opponent-adjusted college Total QBR (``adj_qbr``) on six per-QB-game EPA aggregates,
fit in R by ``qbr_xgb.R`` in akeaswaran/cfb_qbr and applied unchanged to NFL quarterbacks. It entered sdv-py on
2021-10-12 as the same blob as the CFB model and was re-saved with feature names in sdv-py #795 (2026-10-11, same
trees). It has never been refit on NFL data.

No committed cfb_qbr state reproduces it exactly: every committed model there has 25 rounds, and from 7f2fceb on the
final fit adds opponent and era one-hots. So this module is a port, not a recovery: ``qbr_xgb.R``'s parameters, the
shipped booster's 45 rounds and six features, and the training frame ``xqbr_xgb.csv`` at cfb_qbr 9ef6010 (10,172 CFB
QB-games, 2014-2021), committed here as ``models/qbr/xqbr_cfb_2014_2021.parquet``. ``tests/test_qbr_trainer.py``
holds a fit to the shipped booster's NFL predictions within training-seed noise.

This is not a manifest stage: the annual pipeline never refits QBR, and :func:`main` writes a booster to a path and
publishes nothing. Provenance: ``models/qbr/README.md``.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import polars as pl

QBR_FEATURES = ["qbr_epa", "pass_epa", "rush_epa", "sack_epa", "pen_epa", "spread"]
QBR_LABEL = "adj_qbr"
#: ``qbr_xgb.R`` (cfb_qbr 9ef6010) verbatim; ``eval_metric`` only affects logging.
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
}
#: The shipped booster's ``num_boosted_rounds``; the committed R models have 25.
QBR_ROUNDS = 45
TRAINING_FRAME = (
    Path(__file__).resolve().parents[2] / "models" / "qbr" / "xqbr_cfb_2014_2021.parquet"
)
TRAINING_FRAME_SHA256 = "2054b9c4bb3721f03dfd6a4b52877b82a6ce742ab320d1082a44990354a63173"


def read_training_frame() -> pl.DataFrame:
    """Read the committed CFB training frame, refusing a file whose sha256 changed."""
    raw = TRAINING_FRAME.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TRAINING_FRAME_SHA256:
        raise ValueError(
            f"{TRAINING_FRAME.name} changed; its provenance is in models/qbr/README.md"
        )
    return pl.read_parquet(TRAINING_FRAME)


def train_qbr(frame: pl.DataFrame | None = None, *, seed: int = 0):
    """Fit xQBR on ``frame`` (default: the committed CFB frame) and return the XGBoost Booster."""
    import xgboost as xgb

    df = read_training_frame() if frame is None else frame
    dtrain = xgb.DMatrix(
        df.select(QBR_FEATURES).to_numpy(),
        label=df[QBR_LABEL].to_numpy(),
        feature_names=QBR_FEATURES,
    )
    return xgb.train({**QBR_PARAMS, "seed": seed}, dtrain, num_boost_round=QBR_ROUNDS)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        description="Fit xQBR on the committed CFB frame; writes a booster, publishes nothing."
    )
    p.add_argument("--out", type=Path, required=True, help="Where to write the booster (.ubj).")
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args(argv)
    train_qbr(seed=args.seed).save_model(str(args.out))
    print(f"[qbr] wrote {args.out}")


if __name__ == "__main__":
    main()
