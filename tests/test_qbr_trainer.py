"""The recovered xQBR trainer rebuilds sdv-py's shipped NFL QBR booster (ACC-2026-0238).

Two kinds of evidence, both on real inputs: the shipped booster (sha256-pinned), the committed CFB frame it was fit on,
and 573 NFL 2023 quarterback-games with ESPN's ``qbr_total`` (``models/qbr/espn_qbr_nfl_2023_slice.parquet``).

- Recipe: :func:`model_training.qbr.lineage.recipe_checks` reads frame x subsample, eta, the colsample range,
  rounds, depth and base_score off a booster. The shipped booster passes them against ``model_training.qbr``'s
  constants, so a wrong eta, depth, round count, base_score, subsample or tree method fails on the shipped booster
  itself or on the rebuild. The parameters the trees cannot pin are pinned to the 2021 script as literals.
- Predictions: a CPU rebuild agrees with the shipped booster on the NFL slice within seed noise (bounds in
  ``lineage``; never widen them to make a rebuild pass). A wrong feature mapping fails them.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import polars as pl
import pytest
from model_training import qbr
from model_training.qbr import lineage

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "models" / "qbr" / "qbr_rebuild.json"


@cache
def _shipped():
    return lineage.load_shipped()


@cache
def _rebuild(seed: int):
    return qbr.train_qbr(seed=seed)


def _failed(booster, frame: pl.DataFrame | None = None) -> set[str]:
    fp = lineage.fingerprint(booster, qbr.read_training_frame() if frame is None else frame)
    return {k for k, ok in lineage.recipe_checks(fp).items() if not ok}


def test_training_frame_is_intact():
    df = qbr.read_training_frame()
    assert df.height == 10_172
    assert df.columns == ["season", "week", *qbr.QBR_FEATURES, qbr.QBR_LABEL]
    assert df.null_count().sum_horizontal().item() == 0
    assert (df["season"].min(), df["season"].max()) == (2014, 2021)


def test_trainer_and_sdv_py_applier_read_the_same_columns_in_order():
    from sportsdataverse.nfl.model_vars import qbr_vars

    assert qbr.QBR_FEATURES == qbr_vars == _shipped().feature_names


def test_the_shipped_booster_carries_the_recipe_on_the_committed_frame():
    """The lineage claim: frame, rows, subsample, eta, colsample, rounds, depth and base_score read off the trees."""
    assert _failed(_shipped()) == set()
    fp = lineage.fingerprint(_shipped(), qbr.read_training_frame())
    assert fp["split_points_at_frame_midpoints"] == fp["split_points"] == 620


@pytest.mark.parametrize("frame", ["without 2021", "2014-2019"])
def test_the_frame_check_tells_a_smaller_frame_apart(frame):
    df = qbr.read_training_frame()
    smaller = df.filter(pl.col("season") < (2021 if frame == "without 2021" else 2020))
    assert {"exact_splits_on_frame", "subsample_rows"} <= _failed(_shipped(), smaller)


@pytest.mark.parametrize("seed", [0, 1])
def test_a_cpu_rebuild_passes_the_gate(seed):
    gate = lineage.rebuild_gate(_rebuild(seed), shipped=_shipped())
    assert gate["recipe_checks"]["rebuild"] == dict.fromkeys(gate["recipe_checks"]["rebuild"], True)
    assert gate["nfl_2023"]["pass"] and gate["gate_pass"]


@pytest.mark.parametrize(
    ("override", "caught_by"),
    [
        ({"tree_method": "hist"}, "exact_splits_on_frame"),
        ({"eta": 0.25}, "eta"),
        ({"colsample_bytree": 1.0}, "colsample_bytree"),
        ({"subsample": 1.0}, "subsample_rows"),
        ({"subsample": 0.7}, "subsample_rows"),
        ({"max_depth": 5}, "max_depth"),
        ({"QBR_ROUNDS": 44}, "rounds"),
    ],
)
def test_a_wrong_constant_in_qbr_py_is_caught(monkeypatch, override, caught_by):
    # Edit model_training.qbr's constants the way a bad commit would. The shipped booster read against the edited constants
    # fails, so the gate fails: the constants are pinned by the shipped trees, not by literals in this test.
    override = dict(override)
    rounds = override.pop("QBR_ROUNDS", None)
    if rounds is not None:
        monkeypatch.setattr(qbr, "QBR_ROUNDS", rounds)
        monkeypatch.setattr(lineage, "QBR_ROUNDS", rounds)
    params = {**qbr.QBR_PARAMS, **override}
    monkeypatch.setattr(qbr, "QBR_PARAMS", params)
    monkeypatch.setattr(lineage, "QBR_PARAMS", params)
    rebuild = qbr.train_qbr()
    if "tree_method" in override:  # the recipe's algorithm: a hist rebuild's split points are not frame midpoints
        assert caught_by in _failed(rebuild)
    else:  # the shipped trees disagree with the edited constant
        assert caught_by in _failed(_shipped())
    assert not lineage.rebuild_gate(rebuild, shipped=_shipped())["gate_pass"]


def test_a_rebuild_on_scrambled_features_is_caught():
    # Same names, columns rotated by one: the prediction bounds have to tell a wrong feature mapping apart.
    df = qbr.read_training_frame()
    rotated = qbr.QBR_FEATURES[1:] + qbr.QBR_FEATURES[:1]
    scrambled = df.with_columns(
        [pl.col(src).alias(dst) for src, dst in zip(rotated, qbr.QBR_FEATURES, strict=True)]
    )
    cmp = lineage.compare_predictions(
        qbr.train_qbr(scrambled), _shipped(), lineage.read_nfl_slice(), "qbr_total"
    )
    assert not lineage.nfl_within_bounds(cmp)


def test_stage_12_rebuilds_gates_and_records(tmp_path, monkeypatch):
    import nfl_model_12_qbr
    from model_training import _stage

    monkeypatch.setattr(_stage, "LEDGER", tmp_path / "ledger.jsonl")
    assert nfl_model_12_qbr.main(["--out-dir", str(tmp_path), "--force"]) == 0
    rec = json.loads((tmp_path / "qbr" / "qbr_rebuild.json").read_text(encoding="utf-8"))
    assert rec["verdict"] == "PASS" and rec["recipe"]["device"] == "cpu"
    assert (tmp_path / "qbr" / "qbr_rebuild.ubj").is_file()
    ledger = json.loads((tmp_path / "ledger.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert ledger["model"] == "qbr" and ledger["status"] == "PASS"


#: qbr_xgb.R at akeaswaran/cfb_qbr 9ef6010, lines 98-110 (the same at every commit from 1501e38 on). The trees pin eta,
#: depth and base_score themselves; subsample and colsample_bytree they identify only with the frame or to a range,
#: and gamma, lambda and min_child_weight not at all (lineage's docstring), so the script's values are pinned here.
SCRIPT_9EF6010 = {
    "booster": "gbtree",
    "objective": "reg:squarederror",
    "eta": 0.2,
    "gamma": 0,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "max_depth": 4,
    "min_child_weight": 1,
}


def test_the_parameters_the_trees_cannot_pin_are_the_scripts():
    assert {k: qbr.QBR_PARAMS[k] for k in SCRIPT_9EF6010} == SCRIPT_9EF6010
    assert "lambda" not in qbr.QBR_PARAMS and "reg_lambda" not in qbr.QBR_PARAMS  # xgboost's default 1, as in 2021


def test_the_committed_gate_record_is_todays_recipe_and_passes():
    """``models/qbr/qbr_rebuild.json`` is stage 12's output for today's code; rerun stage 12 when either moves.

    Every pass flag is recomputed from the recorded numbers, never read from the record.
    """
    rec = json.loads(RECORD.read_text(encoding="utf-8"))
    assert rec["code"]["qbr_code_digest"] == lineage.code_digest(), "model_training/qbr changed: rerun stage 12"
    assert not rec["code"]["qbr_dirty"]
    assert rec["recipe"]["params"] == qbr.QBR_PARAMS and rec["recipe"]["nrounds"] == qbr.QBR_ROUNDS
    assert rec["recipe"]["device"] == "cpu" and {"seed", "xgboost", "sportsdataverse"} <= set(rec["recipe"])
    assert rec["inputs_sha256"] == {
        "shipped_qbr": lineage.SHIPPED_SHA256,
        "training_frame": qbr.TRAINING_FRAME_SHA256,
        "nfl_slice": lineage.NFL_SLICE_SHA256,
    }
    for who in ("shipped", "rebuild"):
        assert lineage.recipe_checks(rec["fingerprints"][who]) == dict.fromkeys(rec["recipe_checks"][who], True)
    assert lineage.nfl_within_bounds(rec["nfl_2023"])
    sweep = rec["seed_sweep"]
    assert len(sweep["seeds"]) >= 10
    assert sweep["r"][0] >= lineage.MIN_R and sweep["mae"][1] <= lineage.MAX_MAE
    assert sweep["p95_abs_diff"][1] <= lineage.MAX_P95 and sweep["spearman_gap"][1] <= lineage.MAX_SPEARMAN_GAP
    assert rec["rebuild"]["matches_shipped"] is False and rec["byte_identity"] == lineage.BYTE_IDENTITY
    assert rec["verdict"] == "PASS"


def test_a_cpu_rebuild_is_the_recorded_rebuild_byte_for_byte():
    """The stage-12 rebuild is deterministic on the CPU (1, 4 and all threads give the same bytes, 2026-12-15): a
    rebuild on the record's xgboost reproduces the recorded sha256, as stage 10's rebuild does for the decision WP."""
    import hashlib

    import xgboost as xgb

    rec = json.loads(RECORD.read_text(encoding="utf-8"))
    assert xgb.__version__ == rec["recipe"]["xgboost"], (
        f"record written on xgboost {rec['recipe']['xgboost']}, this is {xgb.__version__}: rerun stage 12 "
        "(python -m nfl_model_12_qbr --force --seed-sweep 10 --record ../models/qbr/qbr_rebuild.json)"
    )
    raw = bytes(qbr.train_qbr(seed=rec["recipe"]["seed"]).save_raw("ubj"))
    assert hashlib.sha256(raw).hexdigest() == rec["rebuild"]["sha256"]
