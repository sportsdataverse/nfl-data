"""Tests for validate.py — EP/WP parity gate.

Uses deterministic synthetic data so no real models or nflverse data required.
"""

from unittest.mock import MagicMock

import model_training.play_level.validate as val_mod
import numpy as np
import polars as pl
import pytest
from model_training.play_level.constants import (
    EP_ERA_SEASONS,
    EP_FEATURES,
    EP_GATE_SEASONS,
    EP_TRAINING_SEASONS,
    WP_SPREAD_FEATURES,
)
from model_training.play_level.validate import (
    brier_score,
    pearson_correlation,
    run_parity_gate,
    validate_ep,
    validate_wp,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ep_frame(n: int = 100) -> pl.DataFrame:
    rng = np.random.default_rng(42)
    data = {c: rng.uniform(0, 1, n).tolist() for c in EP_FEATURES}
    # nflfastR reference EP values in [-10, 10]
    data["ep"] = rng.uniform(-10, 10, n).tolist()
    data["season"] = [2022 + i % 2 for i in range(n)]  # _ep_oracle_frame carries it; the gate reports each season
    return pl.DataFrame(data)


def _wp_frame(n: int = 100) -> pl.DataFrame:
    rng = np.random.default_rng(42)
    data = {c: rng.uniform(0, 1, n).tolist() for c in WP_SPREAD_FEATURES}
    data["wp"] = rng.uniform(0, 1, n).tolist()
    data["label"] = rng.integers(0, 2, n).astype(float).tolist()
    return pl.DataFrame(data)


def _mock_ep_model(predictions: np.ndarray):
    """Booster mock whose predict() returns a flat probability array."""
    m = MagicMock()
    # EP predict returns (N, 7) probabilities; we return a fixed array
    m.predict.return_value = predictions
    m.feature_names = list(EP_FEATURES)
    return m


def _mock_wp_model(predictions: np.ndarray):
    m = MagicMock()
    m.predict.return_value = predictions
    m.feature_names = list(WP_SPREAD_FEATURES)
    return m


# ---------------------------------------------------------------------------
# pearson_correlation
# ---------------------------------------------------------------------------


class TestPearsonCorrelation:
    def test_perfect_correlation(self):
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        assert abs(pearson_correlation(x, x) - 1.0) < 1e-9

    def test_perfect_negative_correlation(self):
        x = np.array([1.0, 2.0, 3.0])
        y = np.array([3.0, 2.0, 1.0])
        assert abs(pearson_correlation(x, y) - (-1.0)) < 1e-9

    def test_zero_correlation_returns_near_zero(self):
        rng = np.random.default_rng(0)
        x = rng.uniform(0, 1, 10_000)
        y = rng.uniform(0, 1, 10_000)
        assert abs(pearson_correlation(x, y)) < 0.05

    def test_returns_float_in_minus_one_to_one(self):
        rng = np.random.default_rng(1)
        x, y = rng.uniform(0, 1, 100), rng.uniform(0, 1, 100)
        r = pearson_correlation(x, y)
        assert -1.0 <= r <= 1.0


# ---------------------------------------------------------------------------
# brier_score
# ---------------------------------------------------------------------------


class TestBrierScore:
    def test_perfect_predictions_score_zero(self):
        y_true = np.array([1.0, 0.0, 1.0, 0.0])
        y_pred = np.array([1.0, 0.0, 1.0, 0.0])
        assert abs(brier_score(y_true, y_pred)) < 1e-9

    def test_worst_predictions_score_one(self):
        y_true = np.array([1.0, 0.0])
        y_pred = np.array([0.0, 1.0])
        assert abs(brier_score(y_true, y_pred) - 1.0) < 1e-9

    def test_all_half_predictions_score_quarter(self):
        y_true = np.array([1.0, 0.0, 1.0, 0.0])
        y_pred = np.full(4, 0.5)
        assert abs(brier_score(y_true, y_pred) - 0.25) < 1e-9

    def test_returns_value_in_zero_one(self):
        rng = np.random.default_rng(0)
        y_true = rng.integers(0, 2, 100).astype(float)
        y_pred = rng.uniform(0, 1, 100)
        bs = brier_score(y_true, y_pred)
        assert 0.0 <= bs <= 1.0


# ---------------------------------------------------------------------------
# validate_ep
# ---------------------------------------------------------------------------


class TestValidateEp:
    def test_returns_correlation_key(self, monkeypatch):
        df = _ep_frame()
        # Return perfect predictions (prob matrix N×7, argmax gives class)
        preds = np.zeros((len(df), 7))
        preds[:, 3] = 1.0  # all predict Field_Goal
        model = _mock_ep_model(preds)
        monkeypatch.setattr(val_mod, "_ep_expected_points", lambda probs: np.zeros(len(df)))
        result = validate_ep(model, df)
        assert "correlation" in result
        assert "n_plays" in result
        assert result["n_plays"] == len(df)

    def test_correlation_near_one_for_matching_predictions(self, monkeypatch):
        """When our EP matches nflfastR ep, correlation should be ~1."""
        df = _ep_frame(n=500)
        ref_ep = np.array(df["ep"].to_list())
        model = _mock_ep_model(np.zeros((len(df), 7)))  # raw probs (unused, we mock _ep_expected_points)
        monkeypatch.setattr(val_mod, "_ep_expected_points", lambda probs: ref_ep)

        result = validate_ep(model, df)
        assert result["correlation"] > 0.999

    def test_gate_pass_when_correlation_above_threshold(self, monkeypatch):
        df = _ep_frame(n=200)
        ref_ep = np.array(df["ep"].to_list())
        model = _mock_ep_model(np.zeros((len(df), 7)))
        monkeypatch.setattr(val_mod, "_ep_expected_points", lambda probs: ref_ep)

        result = validate_ep(model, df, correlation_threshold=0.98, min_plays=100)
        assert result["gate_pass"] is True

    def test_gate_fails_on_a_shifted_ep_that_correlates_perfectly(self, monkeypatch):
        """Pearson r is blind to a shift: the MAE / bias ceilings are not."""
        df = _ep_frame(n=200)
        ref_ep = np.array(df["ep"].to_list())
        model = _mock_ep_model(np.zeros((len(df), 7)))
        monkeypatch.setattr(val_mod, "_ep_expected_points", lambda probs: ref_ep + 0.5)
        result = validate_ep(model, df, min_plays=100)
        assert result["correlation"] > 0.999 and result["gate_pass"] is False

    def test_gate_fails_on_too_few_plays(self, monkeypatch):
        df = _ep_frame(n=200)
        ref_ep = np.array(df["ep"].to_list())
        model = _mock_ep_model(np.zeros((len(df), 7)))
        monkeypatch.setattr(val_mod, "_ep_expected_points", lambda probs: ref_ep)
        assert validate_ep(model, df)["gate_pass"] is False  # 200 < EP_MIN_PLAYS

    def test_gate_fail_when_correlation_below_threshold(self, monkeypatch):
        df = _ep_frame(n=200)
        rng = np.random.default_rng(99)
        model = _mock_ep_model(np.zeros((len(df), 7)))
        monkeypatch.setattr(val_mod, "_ep_expected_points", lambda probs: rng.uniform(-5, 5, len(df)))

        result = validate_ep(model, df, correlation_threshold=0.98)
        assert result["gate_pass"] is False


# ---------------------------------------------------------------------------
# validate_wp
# ---------------------------------------------------------------------------


class TestValidateWp:
    def test_returns_brier_and_gate(self):
        df = _wp_frame(n=200)
        rng = np.random.default_rng(0)
        y_true = np.array(df["label"].to_list())
        y_pred = y_true + rng.normal(0, 0.05, len(y_true))
        y_pred = np.clip(y_pred, 0, 1)
        model = _mock_wp_model(y_pred)
        result = validate_wp(model, df)
        assert "brier_score" in result
        assert "gate_pass" in result
        assert "n_plays" in result
        assert 0.0 <= result["brier_score"] <= 1.0

    def test_gate_pass_when_brier_below_threshold(self):
        df = _wp_frame(n=200)
        y_true = np.array(df["label"].to_list())
        # Near-perfect predictions → low Brier
        model = _mock_wp_model(y_true)
        result = validate_wp(model, df, brier_threshold=0.20)
        assert result["gate_pass"] is True

    def test_gate_fail_when_brier_above_threshold(self):
        df = _wp_frame(n=200)
        rng = np.random.default_rng(7)
        # Random predictions → Brier ~0.25
        model = _mock_wp_model(rng.uniform(0, 1, len(df)))
        result = validate_wp(model, df, brier_threshold=0.20)
        assert result["gate_pass"] is False


# ---------------------------------------------------------------------------
# run_parity_gate
# ---------------------------------------------------------------------------


def _write_booster_and_card(ubj, **card):
    """A stand-in booster file and a card that names its sha256, as model_card.write_model_card does."""
    import hashlib
    import json

    ubj.write_bytes(b"booster")
    card["booster_sha256"] = hashlib.sha256(b"booster").hexdigest()
    ubj.with_suffix(".json").write_text(json.dumps(card), encoding="utf-8")


class TestRunParityGate:
    def _setup(self, monkeypatch, ep_corr: float = 0.99, wp_brier: float = 0.15, tmp_path=None):
        if tmp_path is not None:  # the EP booster and its card, as model_training.play_level writes them
            _write_booster_and_card(tmp_path / "ep.ubj", roof_mapping="nflfastr", training_seasons=[1999, 2019])
        monkeypatch.setattr(val_mod, "_load_model", lambda path: MagicMock())
        monkeypatch.setattr(val_mod, "_load_pbp_for_validation", lambda seasons, data_dir: (_ep_frame(), _wp_frame()))
        monkeypatch.setattr(
            val_mod,
            "validate_ep",
            lambda model, df, **kw: {
                "correlation": ep_corr,
                "mae": 0.09,
                "bias": 0.02,
                "gate_pass": ep_corr >= 0.98,
                "n_plays": 100,
            },
        )
        monkeypatch.setattr(
            val_mod,
            "validate_wp",
            lambda model, df, **kw: {"brier_score": wp_brier, "gate_pass": wp_brier <= 0.20, "n_plays": 100},
        )

    def test_returns_overall_pass_when_both_gates_pass(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, ep_corr=0.99, wp_brier=0.15, tmp_path=tmp_path)
        result = run_parity_gate(
            ep_model_path=tmp_path / "ep.ubj",
            wp_model_path=tmp_path / "wp.ubj",
        )
        assert result["overall_pass"] is True

    def test_reports_each_season_beside_the_pooled_verdict(self, tmp_path, monkeypatch, capsys):
        self._setup(monkeypatch, tmp_path=tmp_path)
        run_parity_gate(
            ep_model_path=tmp_path / "ep.ubj",
            wp_model_path=tmp_path / "wp.ubj",
        )
        out = capsys.readouterr().out
        assert "EP 2022:" in out and "EP 2023:" in out

    def test_returns_overall_fail_when_ep_gate_fails(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, ep_corr=0.95, wp_brier=0.15, tmp_path=tmp_path)
        result = run_parity_gate(
            ep_model_path=tmp_path / "ep.ubj",
            wp_model_path=tmp_path / "wp.ubj",
        )
        assert result["overall_pass"] is False
        assert result["ep"]["gate_pass"] is False

    def test_returns_overall_fail_when_wp_gate_fails(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, ep_corr=0.99, wp_brier=0.25, tmp_path=tmp_path)
        result = run_parity_gate(
            ep_model_path=tmp_path / "ep.ubj",
            wp_model_path=tmp_path / "wp.ubj",
        )
        assert result["overall_pass"] is False
        assert result["wp"]["gate_pass"] is False

    def test_one_failing_season_fails_the_gate_even_when_the_pool_passes(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, tmp_path=tmp_path)

        def ep(model, df, **kw):  # 2023 alone misses a floor; the pooled frame (both seasons) passes
            fails = set(df["season"].unique().to_list()) == {2023}
            return {"correlation": 0.99, "mae": 0.09, "bias": 0.05 if fails else 0.02,
                    "gate_pass": not fails, "n_plays": df.height}

        monkeypatch.setattr(val_mod, "validate_ep", ep)
        result = run_parity_gate(
            ep_model_path=tmp_path / "ep.ubj",
            wp_model_path=tmp_path / "wp.ubj",
        )
        assert result["ep"]["pooled_pass"] is True
        assert result["ep"]["by_season"][2022]["gate_pass"] is True
        assert result["ep"]["by_season"][2023]["gate_pass"] is False
        assert result["ep"]["gate_pass"] is False and result["overall_pass"] is False

    def test_defaults_to_the_held_out_gate_seasons_and_the_era_seasons(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, tmp_path=tmp_path)
        loads = []
        monkeypatch.setattr(
            val_mod, "_load_pbp_for_validation",
            lambda seasons, data_dir: (loads.append(seasons) or _ep_frame(), _wp_frame()),
        )
        result = run_parity_gate(ep_model_path=tmp_path / "ep.ubj", wp_model_path=tmp_path / "wp.ubj")
        assert loads == [EP_GATE_SEASONS, EP_ERA_SEASONS, EP_GATE_SEASONS]  # EP, era, then the WP frame
        assert EP_GATE_SEASONS == [2022, 2023, 2024, 2025] and EP_ERA_SEASONS == [1999, 2005, 2012, 2016, 2019]
        assert sorted(result["ep"]["by_season"]) == EP_GATE_SEASONS
        assert sorted(result["ep"]["era"]) == EP_ERA_SEASONS

    def test_a_failing_era_season_fails_the_gate(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, tmp_path=tmp_path)
        seen = []

        def ep(model, df, **kw):  # the era seasons are scored against their own ceilings; 2005 misses them
            seen.append((df["season"].to_list(), kw))
            fails = kw.get("mae_threshold") == val_mod.EP_ERA_MAE_THRESHOLD and "2005" in str(df["season"].to_list())
            return {"correlation": 0.99, "mae": 0.05, "bias": 0.01, "gate_pass": not fails, "n_plays": df.height}

        monkeypatch.setattr(val_mod, "_load_pbp_for_validation", lambda seasons, data_dir: (
            pl.DataFrame({"season": seasons}), _wp_frame()))
        monkeypatch.setattr(val_mod, "validate_ep", ep)
        result = run_parity_gate(ep_model_path=tmp_path / "ep.ubj", wp_model_path=tmp_path / "wp.ubj")
        assert result["ep"]["pooled_pass"] is True
        assert all(r["gate_pass"] for r in result["ep"]["by_season"].values())
        assert result["ep"]["era"][2005]["gate_pass"] is False
        assert result["ep"]["gate_pass"] is False and result["overall_pass"] is False
        per_season = {s[0]: kw for s, kw in seen if "min_plays" in kw}
        assert sorted(per_season) == sorted(EP_GATE_SEASONS + EP_ERA_SEASONS)
        assert {kw["min_plays"] for kw in per_season.values()} == {val_mod.EP_MIN_SEASON_PLAYS}
        for s, kw in per_season.items():  # held-out seasons get the tight ceilings, era seasons their own
            held = s in EP_GATE_SEASONS
            assert kw["mae_threshold"] == (val_mod.EP_MAE_THRESHOLD if held else val_mod.EP_ERA_MAE_THRESHOLD), s
            assert kw["bias_threshold"] == (val_mod.EP_BIAS_THRESHOLD if held else val_mod.EP_ERA_BIAS_THRESHOLD), s

    def test_the_era_seasons_cannot_be_switched_off(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, tmp_path=tmp_path)
        with pytest.raises(ValueError, match="era seasons"):
            run_parity_gate(ep_model_path=tmp_path / "ep.ubj", wp_model_path=tmp_path / "wp.ubj", era_seasons=[])

    def test_a_subset_of_the_default_seasons_is_refused(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, tmp_path=tmp_path)
        with pytest.raises(ValueError, match=r"missing \[2022, 2025\]"):
            run_parity_gate(ep_model_path=tmp_path / "ep.ubj", wp_model_path=tmp_path / "wp.ubj",
                            sample_seasons=[2023, 2024])
        with pytest.raises(ValueError, match=r"missing \[2019\]"):
            run_parity_gate(ep_model_path=tmp_path / "ep.ubj", wp_model_path=tmp_path / "wp.ubj",
                            era_seasons=[1999, 2005, 2012, 2016])

    def test_a_season_the_booster_trained_on_is_refused(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, tmp_path=tmp_path)
        with pytest.raises(ValueError, match=r"\[2019\] are inside ep.ubj's training seasons 1999-2019"):
            run_parity_gate(
                ep_model_path=tmp_path / "ep.ubj",
                wp_model_path=tmp_path / "wp.ubj",
                sample_seasons=[2019, 2022],
            )

    def test_result_has_ep_and_wp_keys(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, tmp_path=tmp_path)
        result = run_parity_gate(
            ep_model_path=tmp_path / "ep.ubj",
            wp_model_path=tmp_path / "wp.ubj",
        )
        assert "ep" in result and "wp" in result


class TestStampEpCard:
    def test_the_verdict_lands_in_the_card_beside_its_sha(self, tmp_path):
        import json

        _write_booster_and_card(tmp_path / "ep.ubj", roof_mapping="nflfastr")
        row = {"n_plays": 40_000, "correlation": 0.99, "mae": 0.05, "bias": -0.01, "gate_pass": True}
        res = {**row, "by_season": {2022: row}, "era": {1999: {**row, "gate_pass": False}}, "gate_pass": False,
               "r_min": 0.98}
        val_mod.stamp_ep_card(tmp_path / "ep.ubj", res)
        card = json.loads((tmp_path / "ep.json").read_text(encoding="utf-8"))
        assert card["gate"]["verdict"] == "FAIL" and card["gate"]["era_seasons"]["1999"]["pass"] is False
        assert card["gate"]["seasons"]["2022"] == {"plays": 40000, "r": 0.99, "mae": 0.05, "bias": -0.01, "pass": True}
        assert card["booster_sha256"] and card["roof_mapping"] == "nflfastr"
        assert card["gate"]["ceilings"] == val_mod.ep_gate_ceilings()


class TestEpRoofMapping:
    def test_a_booster_without_the_nflfastr_roof_card_is_refused(self, tmp_path):
        from model_training.play_level.validate import check_ep_roof_mapping

        ubj = tmp_path / "ep_model.ubj"
        with pytest.raises(ValueError, match="roof_mapping=None"):
            check_ep_roof_mapping(ubj)  # no card: the June artifact's state
        (tmp_path / "ep_model.json").write_text('{"model_type": "ep"}', encoding="utf-8")
        with pytest.raises(ValueError, match="roof_mapping=None"):
            check_ep_roof_mapping(ubj)  # a card that predates the mapping
        (tmp_path / "ep_model.json").write_text('{"roof_mapping": "nflfastr"}', encoding="utf-8")
        check_ep_roof_mapping(ubj)


class TestEpHoldout:
    def test_gate_seasons_are_outside_the_training_window(self):
        lo, hi = EP_TRAINING_SEASONS
        assert (lo, hi) == (1999, 2019)  # nflfastR-data models/model_data.R cal_data window
        assert not [s for s in EP_GATE_SEASONS if lo <= s <= hi]

    def test_a_card_without_a_training_range_is_refused(self, tmp_path):
        from model_training.play_level.validate import check_ep_holdout

        ubj = tmp_path / "ep_model.ubj"
        with pytest.raises(ValueError, match="no training_seasons range"):
            check_ep_holdout(ubj, [2022])  # no card at all
        (tmp_path / "ep_model.json").write_text('{"roof_mapping": "nflfastr"}', encoding="utf-8")
        with pytest.raises(ValueError, match="no training_seasons range"):
            check_ep_holdout(ubj, [2022])
        (tmp_path / "ep_model.json").write_text('{"training_seasons": [1999, 2025]}', encoding="utf-8")
        with pytest.raises(ValueError, match=r"\[2022\] are inside"):
            check_ep_holdout(ubj, [2022])  # the 2026-10-27 booster's window: every gate season is in-sample
        with pytest.raises(ValueError, match="at least one season"):
            check_ep_holdout(ubj, [])
        _write_booster_and_card(ubj, training_seasons=[1999, 2019])
        check_ep_holdout(ubj, EP_GATE_SEASONS)

    def test_a_card_that_is_not_the_boosters_is_refused(self, tmp_path):
        from model_training.play_level.validate import check_ep_holdout

        ubj = tmp_path / "ep_model.ubj"
        _write_booster_and_card(ubj, training_seasons=[1999, 2019])
        ubj.write_bytes(b"a retrained booster")  # the card left behind still names the old one
        with pytest.raises(ValueError, match="cannot vouch"):
            check_ep_holdout(ubj, EP_GATE_SEASONS)
        (tmp_path / "ep_model.json").write_text('{"training_seasons": [1999, 2019]}', encoding="utf-8")
        with pytest.raises(ValueError, match="cannot vouch"):
            check_ep_holdout(ubj, EP_GATE_SEASONS)  # a card with no booster_sha256
