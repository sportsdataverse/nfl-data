"""NFL_XGB_DEVICE routes every NFL fit; the NFL4TH_ORACLE_DIR guard refuses a missing directory (ACC-2026-0309)."""

from __future__ import annotations

import json

import numpy as np
import polars as pl
import pytest

from model_training import xgb_device as XD
from model_training.decision_models import trainer as DT
from model_training.decision_models import validate as V
from model_training.decision_models.constants import XPASS_FEATURES


def test_unset_and_cpu_leave_params_untouched(monkeypatch):
    params = {"eta": 0.1}
    monkeypatch.delenv(XD.ENV_VAR, raising=False)
    assert XD.xgb_device() == "cpu" and XD.with_device(params) is params
    monkeypatch.setenv(XD.ENV_VAR, " CPU ")
    assert XD.with_device(params) is params


@pytest.mark.parametrize("bad", ["gpu", "cuda0", "cuda:x", "tpu"])
def test_a_bad_device_is_refused(monkeypatch, bad):
    monkeypatch.setenv(XD.ENV_VAR, bad)
    with pytest.raises(ValueError, match="cpu, cuda or cuda:<n>"):
        XD.xgb_device()


def test_cuda_adds_the_device_or_refuses_a_cpu_build(monkeypatch):
    import xgboost as xgb

    monkeypatch.setenv(XD.ENV_VAR, "cuda:0")
    if xgb.build_info().get("USE_CUDA"):
        assert XD.with_device({"eta": 0.1}) == {"eta": 0.1, "device": "cuda:0"}
    else:
        with pytest.raises(RuntimeError, match="has no CUDA"):
            XD.with_device({"eta": 0.1})


def _xpass_frame(n: int = 400) -> pl.DataFrame:
    rng = np.random.default_rng(0)
    cols = {f: rng.random(n) for f in XPASS_FEATURES}
    cols["label"] = (rng.random(n) < 0.5).astype(np.int32)
    return pl.DataFrame(cols)


def test_the_trainer_hands_the_device_to_xgboost_and_the_card(monkeypatch, tmp_path):
    seen = []
    real = DT.xgb_train
    monkeypatch.setattr(
        DT, "xgb_train", lambda p, d, **kw: seen.append(p) or real({**p, "device": "cpu"}, d, **kw)
    )
    monkeypatch.setattr(XD, "with_device", lambda p: {**p, "device": "cuda"})
    monkeypatch.setattr(DT, "with_device", XD.with_device)
    monkeypatch.setenv(XD.ENV_VAR, "cuda")
    out = tmp_path / "xpass_model.ubj"
    DT.train_xpass(_xpass_frame(), nrounds=2, output_path=out, seasons=[2020], source="test")
    assert seen[-1]["device"] == "cuda"
    assert json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["xgb_device"] == "cuda"


def test_the_card_records_cpu_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv(XD.ENV_VAR, raising=False)
    out = tmp_path / "xpass_model.ubj"
    DT.train_xpass(_xpass_frame(), nrounds=2, output_path=out, seasons=[2020], source="test")
    assert json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["xgb_device"] == "cpu"


def test_a_missing_oracle_dir_fails_loudly(monkeypatch, tmp_path):
    monkeypatch.setenv("NFL4TH_ORACLE_DIR", str(tmp_path / "C:/Users/nobody/nfl4th_artifacts"))
    monkeypatch.setattr(V, "ORACLE_DIR", tmp_path / "C:/Users/nobody/nfl4th_artifacts")
    with pytest.raises(FileNotFoundError, match="is not a directory"):
        V.oracle_path("punt_data.parquet")
    with pytest.raises(FileNotFoundError, match="is not a directory"):
        V.load_wp_oracle()


def test_no_oracle_dir_reads_the_release_cache(monkeypatch, tmp_path):
    monkeypatch.delenv("NFL4TH_ORACLE_DIR", raising=False)
    monkeypatch.setattr(V, "ORACLE_DIR", None)
    monkeypatch.setattr(V, "NFL4TH_ORACLE_CACHE", tmp_path)
    monkeypatch.setitem(
        V.NFL4TH_ORACLE_SHA256,
        "punt_data.parquet",
        V._sha256(_write(tmp_path / "punt_data.parquet")),
    )
    assert V.oracle_path("punt_data.parquet") == tmp_path / "punt_data.parquet"
    assert V._wp_oracle_path() == V.WP_ORACLE_CACHE


def _write(p):
    p.write_bytes(b"pinned")
    return p
