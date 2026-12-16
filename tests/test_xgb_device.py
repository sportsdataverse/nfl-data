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


@pytest.mark.parametrize("bad", ["gpu", "cuda0", "cuda:x", "cuda:00", "tpu"])
def test_a_bad_device_is_refused(monkeypatch, bad):
    monkeypatch.setenv(XD.ENV_VAR, bad)
    with pytest.raises(ValueError, match="cpu, cuda or cuda:<n>"):
        XD.xgb_device()


def test_cuda_adds_the_device_or_refuses_a_cpu_build(monkeypatch):
    import xgboost as xgb

    monkeypatch.setenv(XD.ENV_VAR, "cuda:0")
    if not xgb.build_info().get("USE_CUDA"):
        with pytest.raises(RuntimeError, match="has no CUDA"):
            XD.with_device({"eta": 0.1})
    elif XD._device_used("cuda:0") == "cuda:0":
        assert XD.with_device({"eta": 0.1}) == {"eta": 0.1, "device": "cuda:0"}
    else:  # a CUDA wheel on a runner with no GPU
        with pytest.raises(RuntimeError, match="trains on"):
            XD.with_device({"eta": 0.1})


def test_a_cuda_build_with_no_visible_gpu_is_refused(monkeypatch):
    """xgboost would move the fit to CPU with a warning, and the card would claim a GPU fit."""
    import xgboost as xgb

    monkeypatch.setenv(XD.ENV_VAR, "cuda")
    monkeypatch.setattr(xgb, "build_info", lambda: {"USE_CUDA": True})
    monkeypatch.setattr(XD, "_device_used", lambda dev: "cpu")
    with pytest.raises(RuntimeError, match="trains on cpu"):
        XD.with_device({"eta": 0.1})


def test_a_gpu_ordinal_xgboost_does_not_use_is_refused(monkeypatch):
    """cuda:7 on a one-GPU box trains on cuda:0; the card would name a device that never ran."""
    import xgboost as xgb

    monkeypatch.setenv(XD.ENV_VAR, "cuda:7")
    monkeypatch.setattr(xgb, "build_info", lambda: {"USE_CUDA": True})
    monkeypatch.setattr(XD, "_device_used", lambda dev: "cuda:0")
    with pytest.raises(RuntimeError, match="trains on cuda:0"):
        XD.with_device({"eta": 0.1})


def test_the_probe_sees_xgboost_fall_back_to_cpu():
    """With every GPU hidden, a cuda fit runs on CPU and the probe says so (a real xgboost, not a mock)."""
    import os
    import subprocess
    import sys

    import xgboost as xgb

    if not xgb.build_info().get("USE_CUDA"):
        pytest.skip("xgboost built without CUDA: with_device refuses before probing")
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "-1", "PYTHONPATH": os.pathsep.join(sys.path)}
    code = "from model_training import xgb_device as XD; print(XD._device_used('cuda'))"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "cpu"


def test_an_explicit_card_device_does_not_read_the_environment(monkeypatch, tmp_path):
    """train_wp's card says cpu even when NFL_XGB_DEVICE holds a value xgb_device() would refuse."""
    from model_training.play_level.model_card import write_model_card

    monkeypatch.setenv(XD.ENV_VAR, "gpu")
    card = write_model_card(
        tmp_path / "wp_model.ubj", model_type="wp", features=["a"], label="label", seasons=[2020],
        n_rows=1, hyperparams={}, source="test", extra={"xgb_device": "cpu"},
    )
    assert json.loads(card.read_text(encoding="utf-8"))["xgb_device"] == "cpu"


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


def test_every_trainer_fit_routes_through_with_device():
    """Each xgb_train / xgb_cv call in both trainers wraps its params in with_device, except train_wp (CPU only)."""
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "python" / "model_training"
    seen = 0
    for rel in ("decision_models/trainer.py", "play_level/trainer.py"):
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call)):
                if isinstance(call.func, ast.Name) and call.func.id in ("xgb_train", "xgb_cv"):
                    seen += 1
                    first = call.args[0]
                    routed = isinstance(first, ast.Call) and getattr(first.func, "id", None) == "with_device"
                    assert routed == (fn.name != "train_wp"), (rel, fn.name, call.func.id)
    assert seen == 11  # 5 decision fits + fg's cv + 5 play-level fits


def test_the_punt_surface_records_its_training_window(tmp_path):
    import pyarrow.parquet as pq
    from model_training.decision_models.trainer import build_punt_data

    rng = np.random.default_rng(1)
    n = 400
    raw = pl.DataFrame(
        {
            "season": rng.integers(2010, 2026, n),
            "play_type_nfl": ["PUNT"] * n,
            "desc": ["punts"] * n,
            "yardline_100": rng.integers(31, 80, n).astype(float),
            "kick_distance": rng.integers(30, 55, n).astype(float),
            "return_yards": rng.integers(0, 15, n).astype(float),
            "fumble_lost": [0] * n,
        }
    )
    plays = pl.concat([raw, raw.head(50).with_columns(pl.lit("PASS").alias("play_type_nfl"))])
    build_punt_data(plays, output_path=tmp_path / "punt_data.parquet")
    meta = pq.read_metadata(tmp_path / "punt_data.parquet").metadata
    assert meta[b"training_seasons"] == b"2010-2025" and meta[b"n_punts"] == b"400"  # punts, not plays


def test_plain_cuda_accepts_whichever_gpu_xgboost_picks(monkeypatch):
    import xgboost as xgb

    monkeypatch.setenv(XD.ENV_VAR, "cuda")
    monkeypatch.setattr(xgb, "build_info", lambda: {"USE_CUDA": True})
    monkeypatch.setattr(XD, "_device_used", lambda dev: "cuda:1")
    assert XD.with_device({"eta": 0.1})["device"] == "cuda"
