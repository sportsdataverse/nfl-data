"""The scorer behind models/retrain/*.json: direction, clustering by game, and the gate lines it reads."""

import numpy as np
import polars as pl
import pytest
from model_training import retrain_compare as rc
from model_training.retrain_compare import by_game, compare, gate_verdicts


def test_a_better_new_model_scores_negative_and_the_interval_resamples_games():
    y = np.array([1.0, 0, 1, 0] * 25)
    games = np.repeat(np.arange(10), 10)
    r = compare(y, np.full(100, 0.5), np.where(y == 1, 0.8, 0.2), games)
    assert r["metric"] == "brier" and r["diff"] == pytest.approx(0.04 - 0.25) and r["hi"] < 0
    even, good = np.tile([0.5, 0.5], (100, 1)), np.where(y[:, None] == [0, 1], 0.8, 0.2)
    r = compare(y, even, good, games)
    assert r["metric"] == "log_loss" and r["diff"] == pytest.approx(np.log(0.5) - np.log(0.8)) and r["new"] < r["current"]
    # one game carries the whole difference: resampling plays would call it certain, resampling games must not
    d = np.where(games == 0, 1.0, 0.0)
    assert by_game(d, games)["lo"] == 0.0


def test_gate_verdicts_come_from_the_stage_logs(tmp_path):
    (tmp_path / "06_xpass.log").write_text("noise\n[xpass] parity gate: FAIL\n", encoding="utf-8")
    (tmp_path / "08_two_pt.log").write_text("[two_pt] parity gate: SOFT FAIL  (soft gate)\n", encoding="utf-8")
    (tmp_path / "10_wp.log").write_text("[wp] parity gate: PASS\n", encoding="utf-8")
    assert gate_verdicts(tmp_path) == {"xpass": "FAIL", "two_pt": "SOFT FAIL", "wp_decision": "PASS"}


def test_win_probability_is_scored_on_rows_with_a_team_only(monkeypatch):
    same = lambda d, *_, **__: d  # noqa: E731
    for mod, names in (
        (rc.F, ("make_model_mutations", "prepare_xpass_data", "prepare_fg_data", "prepare_two_pt_data")),
        (rc.L, ("build_ep_training_set", "build_wp_training_set", "build_cp_training_set", "build_xyac_training_set")),
        (rc.R, ("wp_rows", "fd_rows")),
    ):
        for name in names:
            monkeypatch.setattr(mod, name, same)
    done = pl.DataFrame({"game_id": ["g"] * 3, "posteam": ["TB", None, ""], "two_point_attempt": 1, "label": 0})
    rows = rc.evaluation_rows(done)
    assert [rows[k][0].height for k in ("wp_spread", "wp_naive", "cp")] == [1, 1, 3]


def test_a_season_with_no_two_point_try_still_scores_the_other_models(monkeypatch):
    same = lambda d, *_, **__: d  # noqa: E731
    for mod, names in (
        (rc.F, ("make_model_mutations", "prepare_xpass_data", "prepare_fg_data", "prepare_two_pt_data")),
        (rc.L, ("build_ep_training_set", "build_wp_training_set", "build_cp_training_set", "build_xyac_training_set")),
        (rc.R, ("wp_rows", "fd_rows")),
    ):
        for name in names:
            monkeypatch.setattr(mod, name, same)
    done = pl.DataFrame({"game_id": ["g"] * 2, "posteam": "TB", "two_point_attempt": 0, "label": 0})
    rows = rc.evaluation_rows(done)
    assert "two_pt" not in rows and rows["ep"][0].height == 2
