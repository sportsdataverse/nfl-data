"""Captured 2006 Arizona at Minnesota scoring sequence, see fixtures/wp_2006.md."""

from pathlib import Path

import polars as pl
import pytest
from native_pbp.wp_inputs import repair_wp_inputs
from sportsdataverse.nfl import ep_wp


def test_empty_free_kick_keeps_feed_key_and_inherits_live_receiver():
    before = pl.read_parquet(Path(__file__).parents[1] / "fixtures" / "wp_2006.parquet")
    after = repair_wp_inputs(before)
    marker = after["play_id"] == 1905
    assert before.filter(~marker).equals(after.filter(~marker))
    assert after.filter(marker).select(
        "shield_play_type", "play_type", "desc", "posteam", "kickoff_attempt", "score_differential"
    ).rows() == [("FREE_KICK", "no_play", None, "ARI", 0, -1)]

    def score(frame):
        wp = ep_wp.calculate_win_probability(frame, overtime=False)
        return ep_wp._derive_wpa(ep_wp._apply_try_kickoff_wp_overlay(wp))

    scored = score(after)
    without = score(before.filter(~marker))
    for col in ("wp", "wpa", "home_wp", "vegas_wp", "vegas_wpa"):
        assert scored.filter(~marker)[col].equals(without[col])
    assert scored.filter(marker).select("wpa", "vegas_wpa").row(0) == (0, 0)
    for col in ("wp", "home_wp", "vegas_wp"):
        assert scored[col][1] == scored[col][2]

    with pytest.raises(ValueError, match="2006_12_ARI_MIN"):
        repair_wp_inputs(before.filter(pl.col("play_id") != 1915))
