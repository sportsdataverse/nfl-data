"""The xQBR port reproduces sdv-py's shipped NFL QBR booster within training-seed noise (ACC-2026-0238).

Fixture ``espn_qbr_2023_slice.parquet``: 573 NFL 2023 quarterback-games carrying the six xQBR features and ESPN's
``qbr_total``, copied from sdv-py ``tests/nfl/fixtures/`` (sdv-py 64a85dcde35, 2026-10-11; provenance in that folder's
README). The shipped booster comes from the installed ``sportsdataverse`` package.

Tolerance, from 5 seeds of the port at 45 rounds (2026-12-14): against the shipped booster on this slice the port
scored r 0.9929-0.9937, MAE 1.56-1.68, p95 |diff| 3.98-4.43 QBR points, and Spearman vs ESPN 0.828-0.835 (shipped
0.834); two seeds of the port differ from each other by r 0.9942, MAE 1.58, p95 3.96. The bounds below sit just
outside that seed noise, and a port trained on scrambled features misses them.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from model_training import qbr

SLICE = Path(__file__).parent / "fixtures" / "espn_qbr_2023_slice.parquet"
MIN_R, MAX_MAE, MAX_P95, MAX_SPEARMAN_GAP = 0.99, 2.0, 5.0, 0.01


def _shipped():
    from xgboost import Booster

    spec = importlib.util.find_spec("sportsdataverse.nfl")
    assert spec is not None, (
        "sportsdataverse (a project dependency) ships the QBR booster under test; install it"
    )
    b = Booster()
    b.load_model(str(Path(spec.origin).parent / "models" / "qbr_model.ubj"))
    return b


def _predict(booster, df: pl.DataFrame) -> np.ndarray:
    from xgboost import DMatrix

    return booster.predict(
        DMatrix(df.select(qbr.QBR_FEATURES).to_numpy(), feature_names=qbr.QBR_FEATURES)
    )


def _spearman(pred: np.ndarray, truth: pl.Series) -> float:
    return pl.DataFrame({"p": pred, "q": truth}).select(pl.corr("p", "q", method="spearman")).item()


def _within_tolerance(port, shipped, nfl: pl.DataFrame) -> bool:
    a, b = _predict(port, nfl), _predict(shipped, nfl)
    d = np.abs(a - b)
    return bool(
        np.corrcoef(a, b)[0, 1] >= MIN_R
        and d.mean() <= MAX_MAE
        and np.quantile(d, 0.95) <= MAX_P95
        and abs(_spearman(a, nfl["qbr_total"]) - _spearman(b, nfl["qbr_total"])) <= MAX_SPEARMAN_GAP
    )


def test_training_frame_is_intact():
    df = qbr.read_training_frame()
    assert hashlib.sha256(qbr.TRAINING_FRAME.read_bytes()).hexdigest() == qbr.TRAINING_FRAME_SHA256
    assert df.height == 10_172
    assert df.columns == ["season", "week", *qbr.QBR_FEATURES, qbr.QBR_LABEL]
    assert df.null_count().sum_horizontal().item() == 0
    assert (df["season"].min(), df["season"].max()) == (2014, 2021)


def test_port_matches_the_shipped_booster_shape():
    shipped, port = _shipped(), qbr.train_qbr()
    assert shipped.num_boosted_rounds() == port.num_boosted_rounds() == qbr.QBR_ROUNDS
    assert shipped.feature_names == port.feature_names == qbr.QBR_FEATURES


@pytest.mark.parametrize("seed", [0, 1])
def test_port_reproduces_the_shipped_predictions(seed):
    nfl = pl.read_parquet(SLICE)
    assert _within_tolerance(qbr.train_qbr(seed=seed), _shipped(), nfl)


def test_a_port_on_scrambled_features_is_caught():
    # Same names, columns rotated by one: the tolerance has to tell a wrong feature mapping apart.
    df = qbr.read_training_frame()
    rotated = qbr.QBR_FEATURES[1:] + qbr.QBR_FEATURES[:1]
    scrambled = df.with_columns(
        [pl.col(src).alias(dst) for src, dst in zip(rotated, qbr.QBR_FEATURES, strict=True)]
    )
    assert not _within_tolerance(qbr.train_qbr(scrambled), _shipped(), pl.read_parquet(SLICE))
