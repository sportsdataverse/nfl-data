"""The scorer behind models/retrain/*.json: direction, clustering by game, and the gate lines it reads."""

import numpy as np
import pytest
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
