"""Tests for pipeline.py — training orchestrator.

All heavy work (download, label, train) is mocked so tests run instantly.
"""
from unittest.mock import MagicMock

import model_training.play_level.pipeline as pipeline_mod
import polars as pl
from model_training.play_level.constants import (
    CP_FEATURES,
    EP_FEATURES,
    WP_SPREAD_FEATURES,
)
from model_training.play_level.pipeline import (
    run_cp_pipeline,
    run_ep_pipeline,
    run_full_pipeline,
    run_wp_pipeline,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ep_frame(n: int = 10) -> pl.DataFrame:
    """Minimal EP training frame with all EP_FEATURES + next_score_class."""
    import numpy as np
    rng = np.random.default_rng(0)
    data = {c: rng.uniform(0, 1, n).tolist() for c in EP_FEATURES}
    data["next_score_class"] = rng.integers(0, 7, n).tolist()
    return pl.DataFrame(data)


def _wp_frame(n: int = 10) -> pl.DataFrame:
    """Minimal WP training frame with WP_SPREAD_FEATURES + label."""
    import numpy as np
    rng = np.random.default_rng(0)
    data = {c: rng.uniform(0, 1, n).tolist() for c in WP_SPREAD_FEATURES}
    data["label"] = rng.integers(0, 2, n).astype(float).tolist()
    return pl.DataFrame(data)


def _cp_frame(n: int = 10) -> pl.DataFrame:
    """Minimal CP training frame with CP_FEATURES + complete_pass."""
    import numpy as np
    rng = np.random.default_rng(0)
    data = {c: rng.uniform(0, 1, n).tolist() for c in CP_FEATURES}
    data["complete_pass"] = rng.integers(0, 2, n).astype(float).tolist()
    return pl.DataFrame(data)


def _raw_pbp() -> pl.DataFrame:
    """Tiny synthetic raw PBP frame with all required columns."""
    from tests.test_ingest import _minimal_pbp
    return _minimal_pbp(n=20)


def _mock_booster():
    b = MagicMock()
    b.feature_names = EP_FEATURES
    return b


# ---------------------------------------------------------------------------
# run_ep_pipeline
# ---------------------------------------------------------------------------

class TestRunEpPipeline:
    def test_calls_load_local_pbp_when_no_download(self, tmp_path, monkeypatch):
        called = {}
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: (called.update({"seasons": seasons}) or _raw_pbp()))
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_train_ep", lambda df, output_path: _mock_booster())

        run_ep_pipeline([2019], data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert called["seasons"] == [2019]

    def test_loads_only_the_ep_training_window_and_records_it_in_the_card(self, tmp_path, monkeypatch):
        import json

        called = {}
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: (called.update({"seasons": seasons}) or _raw_pbp()))
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_train_ep", lambda df, output_path: _mock_booster())

        run_ep_pipeline(list(range(2017, 2026)), data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert called["seasons"] == [2017, 2018, 2019]  # 2020-2025 are the gate's holdout
        card = json.loads((tmp_path / "ep_model.json").read_text(encoding="utf-8"))
        assert card["training_seasons"] == [2017, 2019]
        assert card["roof_mapping"] == "nflfastr" and card["gate_seasons"] == [2022, 2023, 2024, 2025]

    def test_refuses_seasons_all_outside_the_ep_window(self, tmp_path, monkeypatch):
        import pytest

        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        with pytest.raises(ValueError, match="EP trains on 1999-2019"):
            run_ep_pipeline([2024], data_dir=tmp_path, models_dir=tmp_path, download=False)

    def test_calls_download_when_download_true(self, tmp_path, monkeypatch):
        called = {}
        monkeypatch.setattr(pipeline_mod, "_download_pbp", lambda seasons, data_dir: called.update({"downloaded": True}) or [])
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_train_ep", lambda df, output_path: _mock_booster())

        run_ep_pipeline([2019], data_dir=tmp_path, models_dir=tmp_path, download=True)
        assert called.get("downloaded")

    def test_model_saved_to_models_dir(self, tmp_path, monkeypatch):
        saved = {}
        def fake_train(df, output_path):
            saved["path"] = output_path
            return _mock_booster()

        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_train_ep", fake_train)

        run_ep_pipeline([2019], data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert saved["path"] == tmp_path / "ep_model.ubj"

    def test_returns_booster_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_train_ep", lambda df, output_path: _mock_booster())

        result = run_ep_pipeline([2019], data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert result == tmp_path / "ep_model.ubj"


# ---------------------------------------------------------------------------
# run_wp_pipeline
# ---------------------------------------------------------------------------

class TestRunWpPipeline:
    def test_spread_variant_saves_wp_spread_ubj(self, tmp_path, monkeypatch):
        saved = {}
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_wp", lambda df, variant: _wp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_wp_spread", lambda df, output_path: saved.update({"path": output_path}) or _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_wp_naive", lambda df, output_path: _mock_booster())

        run_wp_pipeline([2024], variant="spread", data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert saved["path"] == tmp_path / "wp_spread.ubj"

    def test_naive_variant_saves_wp_naive_ubj(self, tmp_path, monkeypatch):
        saved = {}
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_wp", lambda df, variant: _wp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_wp_spread", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_wp_naive", lambda df, output_path: saved.update({"path": output_path}) or _mock_booster())

        run_wp_pipeline([2024], variant="naive", data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert saved["path"] == tmp_path / "wp_naive.ubj"

    def test_returns_correct_path_for_each_variant(self, tmp_path, monkeypatch):
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_wp", lambda df, variant: _wp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_wp_spread", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_wp_naive", lambda df, output_path: _mock_booster())

        assert run_wp_pipeline([2024], variant="spread", data_dir=tmp_path, models_dir=tmp_path, download=False) == tmp_path / "wp_spread.ubj"
        assert run_wp_pipeline([2024], variant="naive", data_dir=tmp_path, models_dir=tmp_path, download=False) == tmp_path / "wp_naive.ubj"


# ---------------------------------------------------------------------------
# run_cp_pipeline
# ---------------------------------------------------------------------------

class TestRunCpPipeline:
    def test_saves_cp_model_ubj(self, tmp_path, monkeypatch):
        saved = {}
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_cp", lambda df: _cp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_cp", lambda df, output_path: saved.update({"path": output_path}) or _mock_booster())

        run_cp_pipeline([2024], data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert saved["path"] == tmp_path / "cp_model.ubj"

    def test_returns_model_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_cp", lambda df: _cp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_cp", lambda df, output_path: _mock_booster())

        result = run_cp_pipeline([2024], data_dir=tmp_path, models_dir=tmp_path, download=False)
        assert result == tmp_path / "cp_model.ubj"

    def test_writes_its_card_with_the_booster_sha(self, tmp_path, monkeypatch):
        """Stage 04 runs run_cp_pipeline alone: it must write cp_model.json, or a card left by another run
        (another booster's sha256) sits beside the new booster and the bundle refuses it."""
        import hashlib
        import json

        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_cp", lambda df: _cp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_cp", lambda df, output_path: output_path.write_bytes(b"booster"))
        (tmp_path / "cp_model.json").write_text('{"booster_sha256": "stale"}', encoding="utf-8")

        run_cp_pipeline([2005, 2024], data_dir=tmp_path, models_dir=tmp_path, download=False)
        card = json.loads((tmp_path / "cp_model.json").read_text(encoding="utf-8"))
        assert card["model_type"] == "cp" and card["label"] == "complete_pass"
        assert card["booster_sha256"] == hashlib.sha256(b"booster").hexdigest()
        assert card["training_seasons"] == [2024, 2024]  # the CP_FIRST_SEASON (2009) floor applies


# ---------------------------------------------------------------------------
# run_full_pipeline
# ---------------------------------------------------------------------------

class TestRunFullPipeline:
    def _patch_all(self, monkeypatch, tmp_path):
        monkeypatch.setattr(pipeline_mod, "_download_pbp", lambda seasons, data_dir: [])
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_build_wp", lambda df, variant: _wp_frame())
        monkeypatch.setattr(pipeline_mod, "_build_cp", lambda df: _cp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_ep", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_wp_spread", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_wp_naive", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_cp", lambda df, output_path: _mock_booster())

    def test_returns_all_four_paths(self, tmp_path, monkeypatch):
        self._patch_all(monkeypatch, tmp_path)
        result = run_full_pipeline([2019, 2024], data_dir=tmp_path, models_dir=tmp_path)
        assert set(result.keys()) == {"ep", "wp_spread", "wp_naive", "cp"}

    def test_ep_path_points_to_models_dir(self, tmp_path, monkeypatch):
        self._patch_all(monkeypatch, tmp_path)
        result = run_full_pipeline([2019, 2024], data_dir=tmp_path, models_dir=tmp_path)
        assert result["ep"] == tmp_path / "ep_model.ubj"
        assert result["wp_spread"] == tmp_path / "wp_spread.ubj"
        assert result["wp_naive"] == tmp_path / "wp_naive.ubj"
        assert result["cp"] == tmp_path / "cp_model.ubj"

    def test_pbp_downloaded_once(self, tmp_path, monkeypatch):
        """PBP should be downloaded once and reused for all models."""
        download_calls = []
        monkeypatch.setattr(pipeline_mod, "_download_pbp", lambda seasons, data_dir: download_calls.append(seasons) or [])
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: _raw_pbp())
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_build_wp", lambda df, variant: _wp_frame())
        monkeypatch.setattr(pipeline_mod, "_build_cp", lambda df: _cp_frame())
        monkeypatch.setattr(pipeline_mod, "_train_ep", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_wp_spread", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_wp_naive", lambda df, output_path: _mock_booster())
        monkeypatch.setattr(pipeline_mod, "_train_cp", lambda df, output_path: _mock_booster())

        run_full_pipeline([2019, 2024], data_dir=tmp_path, models_dir=tmp_path, download=True)
        assert len(download_calls) == 1

    def test_models_dir_created_if_missing(self, tmp_path, monkeypatch):
        self._patch_all(monkeypatch, tmp_path)
        new_models = tmp_path / "new_models"
        run_full_pipeline([2019, 2024], data_dir=tmp_path, models_dir=new_models)
        assert new_models.is_dir()

    def test_ep_trains_on_its_window_while_the_others_take_every_season(self, tmp_path, monkeypatch):
        import json

        self._patch_all(monkeypatch, tmp_path)
        raw = _raw_pbp()
        raw = raw.with_columns(season=pl.Series([2019 if i % 2 else 2024 for i in range(raw.height)]))
        monkeypatch.setattr(pipeline_mod, "_load_pbp", lambda seasons, data_dir: raw)
        seen = {}
        monkeypatch.setattr(pipeline_mod, "_build_ep", lambda df: seen.update(ep=df) or _ep_frame())
        monkeypatch.setattr(pipeline_mod, "_build_wp", lambda df, variant: seen.update(wp=df) or _wp_frame())
        run_full_pipeline([2019, 2024], data_dir=tmp_path, models_dir=tmp_path)
        assert seen["ep"]["season"].unique().to_list() == [2019]
        assert sorted(seen["wp"]["season"].unique().to_list()) == [2019, 2024]
        card = json.loads((tmp_path / "ep_model.json").read_text(encoding="utf-8"))
        assert card["training_seasons"] == [2019, 2019] and card["gate_seasons"] == [2022, 2023, 2024, 2025]
