"""The xQBR port reproduces sdv-py's shipped NFL QBR booster within training-seed noise (ACC-2026-0238).

Fixture ``espn_qbr_2023_slice.parquet``: 573 NFL 2023 quarterback-games carrying the six xQBR features and ESPN's
``qbr_total``, copied byte for byte from sdv-py ``tests/nfl/fixtures/`` (sdv-py 64a85dcde35, 2026-10-11; provenance
in that folder's README). The shipped booster is pinned by sha256 (sdv-py #795, unchanged at the locked 37cdc64).

What guards what. Ten seeds of the port (2026-12-14) scored, against the shipped booster on this slice, r
0.9932-0.9946, MAE 1.41-1.66, p95 |diff| 3.76-4.42 QBR points, and Spearman vs ESPN 0.829-0.836 (shipped 0.834); two
seeds differ from each other by r 0.9954, MAE 1.41. The prediction bounds sit just outside that noise and catch a
wrong feature mapping and gross errors (depth 6, eta 0.3) but not a wrong round count (25 and 60 pass), depth 3, eta
0.1, subsample or min_child_weight. So the structural check pins the port to the shipped booster's own structure,
as literals, never to qbr.py's constants: 45 trees, every tree depth 4, base_score 0.5, and the first tree's largest
leaf within 30% of the shipped 17.35 (it scales with eta: 0.1 gives 9.0, 0.3 gives 26.9; eta 0.25 gives 22.4 and
still passes). subsample, colsample_bytree and min_child_weight stay unguarded. Never widen these bounds to make a
port pass.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from functools import cache
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from model_training import qbr

SLICE = Path(__file__).parent / "fixtures" / "espn_qbr_2023_slice.parquet"
SLICE_SHA256 = "9567ee80525f9eb9c0ded7401eba33acc655c01f83c140cd35329a1cbbc559a3"
SHIPPED_QBR_SHA256 = "25bfb25d58d0f2e6437fda667f91c1b17fb9f2ed37b9a5a0ce1dba80ea37d9f1"
MIN_R, MAX_MAE, MAX_P95, MAX_SPEARMAN_GAP = 0.99, 2.0, 5.0, 0.01
#: The shipped booster's structure, as literals (test_shipped_booster_structure_is_what_the_port_targets checks them).
SHIPPED_TREES, SHIPPED_DEPTHS, SHIPPED_BASE_SCORE, SHIPPED_TREE0_MAX_LEAF = 45, {4}, 0.5, 17.35


@cache
def _shipped():
    from xgboost import Booster

    spec = importlib.util.find_spec("sportsdataverse.nfl")
    assert spec is not None, (
        "sportsdataverse (a project dependency) ships the QBR booster under test; install it"
    )
    path = Path(spec.origin).parent / "models" / "qbr_model.ubj"
    # A changed hash means sdv-py refit or replaced the booster: re-derive these bounds and the "never refit" lineage.
    assert hashlib.sha256(path.read_bytes()).hexdigest() == SHIPPED_QBR_SHA256, (
        "the shipped QBR booster changed"
    )
    b = Booster()
    b.load_model(str(path))
    return b


@cache
def _port(seed: int):
    return qbr.train_qbr(seed=seed)


@cache
def _slice() -> pl.DataFrame:
    assert hashlib.sha256(SLICE.read_bytes()).hexdigest() == SLICE_SHA256
    df = pl.read_parquet(SLICE)
    assert df.height == 573
    return df


def _predict(booster, df: pl.DataFrame) -> np.ndarray:
    from xgboost import DMatrix

    return booster.predict(
        DMatrix(df.select(qbr.QBR_FEATURES).to_numpy(), feature_names=qbr.QBR_FEATURES)
    )


def _spearman(pred: np.ndarray, truth: pl.Series) -> float:
    return pl.DataFrame({"p": pred, "q": truth}).select(pl.corr("p", "q", method="spearman")).item()


def _within_tolerance(port) -> bool:
    nfl = _slice()
    a, b = _predict(port, nfl), _predict(_shipped(), nfl)
    d = np.abs(a - b)
    return bool(
        np.corrcoef(a, b)[0, 1] >= MIN_R
        and d.mean() <= MAX_MAE
        and np.quantile(d, 0.95) <= MAX_P95
        and abs(_spearman(a, nfl["qbr_total"]) - _spearman(b, nfl["qbr_total"])) <= MAX_SPEARMAN_GAP
    )


def _structure(booster) -> tuple[int, set[int], float, float]:
    def depth(n):
        return 0 if "leaf" in n else 1 + max(depth(c) for c in n["children"])

    def leaves(n):
        return [n["leaf"]] if "leaf" in n else [x for c in n["children"] for x in leaves(c)]

    trees = [json.loads(t) for t in booster.get_dump(dump_format="json")]
    base = float(
        json.loads(booster.save_config())["learner"]["learner_model_param"]["base_score"].strip(
            "[]"
        )
    )
    return len(trees), {depth(t) for t in trees}, base, max(leaves(trees[0]))


def _matches_shipped_structure(booster) -> bool:
    n, depths, base, leaf = _structure(booster)
    return (
        n == SHIPPED_TREES
        and depths == SHIPPED_DEPTHS
        and base == SHIPPED_BASE_SCORE
        and (0.7 * SHIPPED_TREE0_MAX_LEAF <= leaf <= 1.3 * SHIPPED_TREE0_MAX_LEAF)
    )


def test_training_frame_is_intact():
    df = qbr.read_training_frame()
    assert df.height == 10_172
    assert df.columns == ["season", "week", *qbr.QBR_FEATURES, qbr.QBR_LABEL]
    assert df.null_count().sum_horizontal().item() == 0
    assert (df["season"].min(), df["season"].max()) == (2014, 2021)


def test_shipped_booster_structure_is_what_the_port_targets():
    shipped = _shipped()
    assert shipped.feature_names == qbr.QBR_FEATURES
    n, depths, base, leaf = _structure(shipped)
    assert (n, depths, base) == (SHIPPED_TREES, SHIPPED_DEPTHS, SHIPPED_BASE_SCORE) and leaf == pytest.approx(
        SHIPPED_TREE0_MAX_LEAF, abs=0.01
    )


@pytest.mark.parametrize("seed", [0, 1])
def test_port_matches_the_shipped_booster(seed):
    port = _port(seed)
    assert port.feature_names == qbr.QBR_FEATURES
    assert _matches_shipped_structure(port)
    assert _within_tolerance(port)


def test_a_port_on_scrambled_features_is_caught():
    # Same names, columns rotated by one: the prediction bounds have to tell a wrong feature mapping apart.
    df = qbr.read_training_frame()
    rotated = qbr.QBR_FEATURES[1:] + qbr.QBR_FEATURES[:1]
    scrambled = df.with_columns(
        [pl.col(src).alias(dst) for src, dst in zip(rotated, qbr.QBR_FEATURES, strict=True)]
    )
    assert not _within_tolerance(qbr.train_qbr(scrambled))


@pytest.mark.parametrize(
    "override", [{"eta": 0.1}, {"eta": 0.3}, {"max_depth": 3}, {"QBR_ROUNDS": 25}, {"QBR_ROUNDS": 60}]
)
def test_a_wrong_constant_in_qbr_py_is_caught(monkeypatch, override):
    # Edit qbr.py's constants the way a bad commit would, and leave them edited while checking.
    rounds = override.pop("QBR_ROUNDS", None)
    if rounds is not None:
        monkeypatch.setattr(qbr, "QBR_ROUNDS", rounds)
    monkeypatch.setattr(qbr, "QBR_PARAMS", {**qbr.QBR_PARAMS, **override})
    assert not _matches_shipped_structure(qbr.train_qbr())
