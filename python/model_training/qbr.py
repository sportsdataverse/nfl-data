"""xQBR: a Python port of the trainer behind sdv-py's NFL QBR booster (ACC-2026-0238).

The booster sdv-py ships as ``sportsdataverse/nfl/models/qbr_model.ubj`` is Akshay Easwaran's 2021 *college* xQBR
from akeaswaran/cfb_qbr ``qbr_xgb.R``: an XGBoost regression of ESPN's college Total QBR (``TQBR``, renamed
``adj_qbr``) on six per-QB-game EPA aggregates, applied unchanged to NFL quarterbacks. The same blob as sdv-py's CFB
QBR model, it entered sdv-py as ``nfl/models/qbr_model.model`` on 2021-10-13, was converted to UBJ on 2026-05-07 and
re-saved with feature names in sdv-py #795 (2026-10-11, same trees). It has never been refit on NFL data.

Its exact training state is unknown. It has 45 trees on six features. ``qbr_xgb.R`` reached ``nrounds <- 45`` in
cfb_qbr a050718 (2021-10-05), but that script trains on CFB 2004-2020 and its saved final fit adds opponent and era
one-hots; every XGBoost model committed to cfb_qbr has 25 trees. No committed state produces a six-feature, 45-round booster,
so this module is a port, not a recovery: ``qbr_xgb.R``'s parameters at 45 rounds, fit on the 2014-2021 frame the
25-round script wrote at 9ef6010 (committed here as ``models/qbr/xqbr_cfb_2014_2021.parquet``). It reproduces the
shipped booster's predictions within training-seed noise (``tests/test_qbr_trainer.py``).

This is not a manifest stage: the annual pipeline never refits QBR, and :func:`main` writes a booster to a path and
publishes nothing. Provenance: ``models/qbr/README.md``.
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
#: from the label. The shipped booster's own config reports eta 0.3 and depth 6: defaults the legacy conversion left,
#: not its training values (all 45 of its trees have depth 4).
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
}
#: ``qbr_xgb.R``'s ``nrounds`` from cfb_qbr a050718 ("adjust rounds", 2021-10-05) and the shipped booster's tree count;
#: earlier commits, including 9ef6010, used 25.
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
    return pl.read_parquet(io.BytesIO(raw))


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
