"""Stage 10 fits the decision WP on nfl-data#110's frame, on CPU, gated per season against the nfl4th oracle.

Offline: tiny synthetic boosters, and the committed record ``models/fourth_down/wp_stage10_rebuild.json``
that ``model_training.decision_models.wp_rebuild`` writes from the real pbp.
"""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from model_training.decision_models import pipeline, trainer
from model_training.decision_models import refit_gate as G
from model_training.decision_models import validate as V
from model_training.decision_models import wp_rebuild as R
from model_training.decision_models.constants import WP_FEATURES, WP_HYPERPARAMS

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "models" / "fourth_down" / R.RECORD


def _frame(n: int = 400, seasons=(2022, 2023), seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    cols = {f: rng.normal(size=n) for f in WP_FEATURES}
    return pl.DataFrame(cols).with_columns(
        label=pl.Series(rng.integers(0, 2, n)), season=pl.Series(np.resize(list(seasons), n))
    )


# --- the recipe ---------------------------------------------------------------------------------


def test_the_stage_trains_on_the_shipped_boosters_seasons():
    """The shipped booster (refit_gate R1) trained on every season but 2022-2023; the stage does too."""
    assert pipeline.WP_SEASONS == list(G.TRAIN_SEASONS)
    assert pipeline.WP_HOLDOUT_SEASONS == list(G.HOLDOUT_SEASONS) == [2022, 2023]


def test_wp_frame_builds_season_by_season_through_wp_rows(monkeypatch):
    asked = []

    def fake_load(seasons, *, source):
        asked.append((list(seasons), source))
        return pl.DataFrame({"season": seasons})

    monkeypatch.setattr(pipeline, "load_training_pbp", fake_load)
    monkeypatch.setattr(G, "wp_rows", lambda pbp: pbp.with_columns(rows=pl.lit(1)))
    out = pipeline.wp_frame([2001, 1999], source="nflverse")
    assert asked == [
        ([2001], "nflverse"),
        ([1999], "nflverse"),
    ]  # one season at a time, in the order given
    assert out["season"].to_list() == [2001, 1999]


def test_stage_10_fits_with_fit_wp(monkeypatch, tmp_path):
    import nfl_model_10_wp
    from model_training import _stage

    calls = []

    def fake_fit(out_dir, nrounds, *, source):
        calls.append((Path(out_dir), nrounds, source))
        return {"correlation": 0.995, "gate_pass": True}, Path(out_dir) / "wp_model.ubj"

    monkeypatch.setattr(pipeline, "fit_wp", fake_fit)
    monkeypatch.setattr(_stage, "run_stage", lambda *, train, config, **kw: (train(), config)[1])
    config = nfl_model_10_wp.main(["--out-dir", str(tmp_path), "--nrounds", "5"])
    assert calls == [(tmp_path, 5, "nflverse")]
    assert config["seasons"] == pipeline.WP_SEASONS and config["frame"] == "refit_gate.wp_rows"


def test_derive_ceilings_rounds_the_worst_season_up_and_never_raises():
    levels = {
        "a": {"by_season": {"2022": {"mae": 0.0223, "bias": -0.0104}, "2023": {"mae": 0.0209, "bias": -0.0095}}},
        "b": {"by_season": {"2022": {"mae": 0.02, "bias": 0.0}}},
    }
    assert R.derive_ceilings(levels) == {"mae": 0.03, "bias": 0.02}
    assert R.derive_ceilings(levels, {"mae": 0.025, "bias": 0.05}) == {"mae": 0.025, "bias": 0.02}
    zero = {"a": {"by_season": {"2022": {"mae": 0.0, "bias": 0.0}}}}
    assert R.derive_ceilings(zero) == {"mae": 0.01, "bias": 0.01}  # never a 0.0 ceiling
    with pytest.raises(ValueError, match="NaN"):
        R.derive_ceilings({"a": {"by_season": {"2022": {"mae": float("nan"), "bias": 0.0}}}})
    with pytest.raises(ValueError, match="NaN"):
        R.derive_floor({"a": {"by_season": {"2022": float("nan")}}})


def test_the_decision_wp_trains_on_cpu_only(monkeypatch):
    monkeypatch.setattr(trainer, "WP_HYPERPARAMS", WP_HYPERPARAMS | {"device": "cuda"})
    with pytest.raises(ValueError, match="CPU only"):
        trainer.train_wp(_frame(), nrounds=2)
    monkeypatch.setattr(trainer, "WP_HYPERPARAMS", WP_HYPERPARAMS | {"tree_method": "gpu_hist"})
    with pytest.raises(ValueError, match="CPU only"):
        trainer.train_wp(_frame(), nrounds=2)
    assert "device" not in WP_HYPERPARAMS


# --- the gate -----------------------------------------------------------------------------------


def test_the_oracle_must_be_the_pinned_nfl4th_booster(monkeypatch, tmp_path):
    fake = tmp_path / "wp_model.ubj"
    trainer.train_wp(_frame(), nrounds=2).save_model(str(fake))
    monkeypatch.setattr(V, "_wp_oracle_path", lambda: fake)
    with pytest.raises(ValueError, match="not the pinned nfl4th WP oracle"):
        V.load_wp_oracle()


def _rds(payload: bytes, *, rtype: int = 24, version: int = 3) -> bytes:
    import gzip
    import struct

    head = b"X\n" + struct.pack(">iii", version, 0x040600, 0x030500)
    if version == 3:
        head += struct.pack(">i", 5) + b"UTF-8"
    return gzip.compress(head + struct.pack(">ii", rtype, len(payload)) + payload)


def test_rds_raw_vector_reads_saverds_of_a_raw_vector():
    assert V.rds_raw_vector(_rds(b"{booster}")) == b"{booster}"
    assert V.rds_raw_vector(_rds(b"abc", version=2)) == b"abc"
    with pytest.raises(ValueError, match="not a raw vector"):
        V.rds_raw_vector(_rds(b"abc", rtype=16))
    with pytest.raises(ValueError, match="format 4"):
        V.rds_raw_vector(_rds(b"abc", version=4))
    with pytest.raises(ValueError, match="truncated"):
        V.rds_raw_vector(b"X\n\x00\x00")
    with pytest.raises(ValueError, match="does not fit"):  # declares 6 bytes, holds 3
        V.rds_raw_vector(gzip.compress(gzip.decompress(_rds(b"abcdef"))[:-3]))


def test_the_oracle_is_fetched_into_the_cache_when_its_sha_is_the_pin(monkeypatch, tmp_path):
    import hashlib

    import requests

    payload = b"{the oracle}"
    monkeypatch.setattr(V, "WP_ORACLE_SHA256", hashlib.sha256(payload).hexdigest())
    monkeypatch.setattr(V, "WP_ORACLE_CACHE", tmp_path / "cache" / "wp_model.ubj")

    class Resp:
        content = _rds(payload)

        def raise_for_status(self):
            return None

    monkeypatch.setattr(requests, "get", lambda url, timeout: Resp())
    assert V.fetch_wp_oracle() == tmp_path / "cache" / "wp_model.ubj"  # the default resolves at call time
    assert (tmp_path / "cache" / "wp_model.ubj").read_bytes() == payload


def test_the_oracle_is_fetched_and_pinned_when_oracle_dir_has_none(monkeypatch, tmp_path):
    import requests

    monkeypatch.setattr(V, "_wp_oracle_path", lambda: tmp_path / "missing.ubj")
    monkeypatch.setattr(V, "WP_ORACLE_CACHE", tmp_path / "cache" / "wp_model.ubj")

    class Resp:
        content = _rds(b"not the oracle")

        def raise_for_status(self):
            return None

    monkeypatch.setattr(requests, "get", lambda url, timeout: Resp())
    with pytest.raises(ValueError, match="not the pinned"):
        V.load_wp_oracle()
    assert not (tmp_path / "cache" / "wp_model.ubj").exists()


def _gate_with(monkeypatch, df, model, ref, **kw):
    class Oracle:
        def predict(self, _dm):
            return ref

    monkeypatch.setattr(V, "load_wp_oracle", lambda: Oracle())
    return V.validate_wp(model, df, **kw)


def _ours(model, df):
    import xgboost as xgb

    return model.predict(xgb.DMatrix(df.select(WP_FEATURES).to_numpy(), feature_names=WP_FEATURES))


def test_validate_wp_gates_each_seasons_correlation_not_only_the_pool(monkeypatch):
    df = _frame(4000)
    model = trainer.train_wp(df, nrounds=5)
    p = _ours(model, df)
    in_2023 = df["season"].to_numpy() == 2023
    # the oracle tracks the model exactly in 2022 and with noise as wide as the model's spread in 2023
    ref = p + np.where(in_2023, np.random.default_rng(1).normal(scale=p.std(), size=df.height), 0.0)
    loose = {"mae": 1.0, "bias": 1.0}
    res = _gate_with(monkeypatch, df, model, ref, threshold=0.78, ceilings=loose)
    assert res["correlation"] >= 0.78 > res["by_season"][2023]  # the pool passes; 2023 alone does not
    assert res["gate_pass"] is False
    assert _gate_with(monkeypatch, df.filter(~pl.Series(in_2023)), model, ref[~in_2023], threshold=0.78,
                      ceilings=loose)["gate_pass"] is True


def test_validate_wp_gates_each_seasons_level_not_only_the_correlation(monkeypatch):
    df = _frame(4000)
    model = trainer.train_wp(df, nrounds=5)
    p = _ours(model, df)
    in_2023 = df["season"].to_numpy() == 2023
    ref = p - np.where(in_2023, 0.03, 0.0)  # 2023 shifted: perfect correlation, a 0.03 bias
    # corr off (threshold -1): the level alone decides; the pool's bias (0.015) passes, 2023's (0.03) does not
    res = _gate_with(monkeypatch, df, model, ref, threshold=-1.0, ceilings={"mae": 1.0, "bias": 0.02})
    assert res["by_season"][2023] > 0.999 and abs(res["level"]["bias"]) <= 0.02
    assert res["level_by_season"][2023]["bias"] == pytest.approx(0.03, abs=1e-6)
    assert res["gate_pass"] is False
    assert _gate_with(monkeypatch, df, model, p, threshold=0.5)["gate_pass"] is True


def test_fit_wp_refuses_a_gate_that_did_not_score_each_holdout_season(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "wp_frame", lambda seasons, source: _frame(200, seasons=tuple(seasons)))
    monkeypatch.setattr(V, "validate_wp", lambda model, df: {"by_season": {2022: 0.995}, "gate_pass": True})
    with pytest.raises(ValueError, match="not \\[2022, 2023\\]"):
        pipeline.fit_wp(tmp_path, 2)


def test_the_default_threshold_is_the_floor(monkeypatch):
    df = _frame()
    model = trainer.train_wp(df, nrounds=2)

    class Oracle:
        def predict(self, dm):
            return model.predict(dm)

    monkeypatch.setattr(V, "load_wp_oracle", lambda: Oracle())
    monkeypatch.setattr(
        V,
        "_predict",
        lambda m, X, names: m.predict(__import__("xgboost").DMatrix(X, feature_names=WP_FEATURES)),
    )
    assert V.validate_wp(model, df)["threshold"] == V.WP_PARITY_FLOOR


def test_derive_floor_rounds_the_worst_season_down_and_never_lowers():
    corrs = {
        "a": {"by_season": {"2022": 0.9971, "2023": 0.9964}},
        "b": {"by_season": {"2022": 0.9958}},
    }
    assert R.derive_floor(corrs, in_force=0.98) == 0.99
    assert R.derive_floor({"a": {"by_season": {"2022": 0.99}}}, in_force=0.98) == 0.99  # not 0.98
    assert R.derive_floor({"a": {"by_season": {"2022": 0.985}}}, in_force=0.99) == 0.99


# --- the record ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def rec():
    return json.loads(RECORD.read_text(encoding="utf-8"))


def test_the_record_is_of_this_recipe_and_this_oracle(rec):
    assert rec["inputs_sha256"] == {
        "shipped_wp": R.SHIPPED_WP_SHA256,
        "oracle_wp": V.WP_ORACLE_SHA256,
    }
    assert rec["recipe"]["train_seasons"] == pipeline.WP_SEASONS
    assert rec["recipe"]["holdout_seasons"] == pipeline.WP_HOLDOUT_SEASONS
    assert rec["recipe"]["hyperparams"] == WP_HYPERPARAMS and rec["recipe"]["device"] == "cpu"
    assert (
        re.fullmatch(r"[0-9a-f]{40}", rec["code"]["head"])
        and rec["code"]["decision_models_dirty"] is False
    )


def test_the_stage_recipe_rebuilds_the_shipped_booster(rec):
    """Stage 10's recipe on the record's pbp is the shipped booster, byte for byte."""
    assert rec["rebuild"]["sha256"] == R.SHIPPED_WP_SHA256 and rec["rebuild"]["matches_shipped"] is True
    assert rec["holdout"]["rebuild_vs_shipped"]["max_abs"] == 0.0


def test_the_floor_in_code_is_the_one_the_record_derived(rec):
    assert (
        V.WP_PARITY_FLOOR == rec["floor"]["derived"] >= rec["floor"]["in_force"] == R.FLOOR_IN_FORCE
    )
    for arm in ("rebuild", "shipped"):
        corr = rec["oracle_corr"][arm]
        assert corr["pooled"] >= V.WP_PARITY_FLOOR
        assert set(corr["by_season"]) == {str(s) for s in pipeline.WP_HOLDOUT_SEASONS}
        assert min(corr["by_season"].values()) >= V.WP_PARITY_FLOOR
    assert V.WP_LEVEL_CEILINGS == rec["ceilings"]["derived"]
    gate = rec["stage_gate"]
    assert gate["gate_pass"] is True and gate["threshold"] == V.WP_PARITY_FLOOR
    assert gate["ceilings"] == V.WP_LEVEL_CEILINGS
    assert set(gate["by_season"]) == set(gate["level_by_season"]) == {str(s) for s in pipeline.WP_HOLDOUT_SEASONS}
    for arm in ("rebuild", "shipped"):
        for lv in rec["oracle_level"][arm]["by_season"].values():
            assert lv["mae"] <= V.WP_LEVEL_CEILINGS["mae"] and abs(lv["bias"]) <= V.WP_LEVEL_CEILINGS["bias"]


def test_the_record_carries_the_gpu_evidence(rec):
    gpu = rec["gpu_check"]
    assert gpu["run"] is True and gpu["season"] == R.GPU_CHECK_SEASON
    assert (
        gpu["cpu_vs_gpu"]["max_abs"] > 0.01
    )  # the GPU fit is another booster: the stage stays CPU only


def test_the_registry_names_the_shipped_booster_and_the_record():
    reg = (ROOT / "models" / "REGISTRY.md").read_text(encoding="utf-8")
    row = next(line for line in reg.splitlines() if line.startswith("| nfl4th Decision WP"))
    from nfl_model_publish import bundle

    assert bundle._registered()["wp_model.ubj"] == R.SHIPPED_WP_SHA256  # the bundle ships this booster only
    assert "only through a registration" in row
    index = (ROOT / "docs" / "models" / "index.qmd").read_text(encoding="utf-8")
    pooled = json.loads(RECORD.read_text(encoding="utf-8"))["oracle_corr"]["shipped"]["pooled"]
    assert f"P(win) **r {pooled:.4f}**" in index
    assert (
        R.SHIPPED_WP_SHA256[:8] in row and R.RECORD in row and "1999–2025 without the 2022–2023 holdout" in row.split("|")[4]
    )
