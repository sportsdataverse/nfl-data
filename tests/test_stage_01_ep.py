"""Stage 01 gates the EP booster it trains on the full window and stamps the card the bundle checks."""

import json
from pathlib import Path

import nfl_model_01_ep
from model_training import _stage
from model_training.play_level import pipeline, validate

ROW = {"n_plays": 40_000, "correlation": 0.99, "mae": 0.05, "bias": -0.01, "gate_pass": True}


def _run(monkeypatch, tmp_path, seasons):
    gated = []

    def fake_pipeline(seasons, *, data_dir, models_dir, download, source="nflverse"):
        ep = Path(models_dir) / "ep_model.ubj"
        ep.write_bytes(b"booster")
        ep.with_suffix(".json").write_text(json.dumps({"booster_sha256": "x"}), encoding="utf-8")
        return ep

    def fake_gate(ep, **kw):
        gated.append(ep)
        return {**ROW, "by_season": {2022: ROW}, "era": {1999: ROW}, "r_min": 0.98}

    monkeypatch.setattr(_stage, "run_stage", lambda *, train, **kw: train())
    monkeypatch.setattr(pipeline, "run_ep_pipeline", fake_pipeline)
    monkeypatch.setattr(validate, "run_ep_gate", fake_gate)
    out = nfl_model_01_ep.main(["--seasons", *seasons, "--models-dir", str(tmp_path)])
    return out, gated, json.loads((tmp_path / "ep_model.json").read_text(encoding="utf-8"))


def test_a_full_window_run_is_gated_and_stamped(monkeypatch, tmp_path):
    out, gated, card = _run(monkeypatch, tmp_path, ["1999", "2025"])
    assert gated == [tmp_path / "ep_model.ubj"] and out["gate_pass"] is True  # the booster it just trained
    assert card["gate"]["verdict"] == "PASS" and card["booster_sha256"] == "x"


def test_a_partial_window_run_is_gated_for_information_but_not_stamped(monkeypatch, tmp_path):
    out, gated, card = _run(monkeypatch, tmp_path, ["2018", "2019"])
    assert out is None and gated == [tmp_path / "ep_model.ubj"] and "gate" not in card
