"""Real build inputs and same-weight nflfastR outputs, documented in fixtures/wp_1999.md."""

from pathlib import Path

import polars as pl
import pytest
from native_pbp.wp_1999 import repair_1999_wp_inputs
from sportsdataverse.nfl import ep_wp

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "wp_1999.parquet"


def test_repair_preserves_feed_rows_and_matches_r():
    captured = pl.read_parquet(_FIXTURE)
    before = captured.drop("r_wp", "r_wpa")
    after = repair_1999_wp_inputs(before)
    assert after.schema == before.schema
    kept = [
        "game_id",
        "play_id",
        "desc",
        "shield_play_type",
        "kickoff_attempt",
        "extra_point_attempt",
    ]
    assert after.select(kept).equals(before.select(kept))
    openers = before["score_differential"].is_null()
    dead = captured["r_wp"].is_null()
    assert openers.sum() == 6 and dead.sum() == 2
    assert before.filter(~(openers | dead)).equals(after.filter(~(openers | dead)))
    for field in ("posteam_score", "defteam_score", "score_differential"):
        assert after[field].filter(openers).to_list() == [0] * 6
    assert after.filter(dead).select("play_type", "posteam", "yardline_100").rows() == [
        ("no_play", "SF", 2),
        ("no_play", "NYG", 30),
    ]

    # Use the production WP stages. Disjoint snippets include the opening
    # defense for receive_2h_ko. Only compare WPA across contiguous plays.
    scored = ep_wp.calculate_win_probability(after, overtime=False)
    scored = ep_wp._apply_try_kickoff_wp_overlay(scored)
    scored = ep_wp._derive_wpa(scored)
    assert scored["wp"].filter(~dead).to_list() == pytest.approx(
        captured["r_wp"].filter(~dead).to_list(), abs=1e-12
    )
    for field in ("wp", "vegas_wp", "home_wp", "vegas_home_wp"):
        assert scored[field].filter(dead).equals(scored[field].shift(-1).filter(dead))
    for field in ("wpa", "vegas_wpa"):
        assert scored[field].filter(dead).to_list() == [0.0, 0.0]
    contiguous = openers | dead.shift(-1, fill_value=False)
    assert scored["wpa"].filter(contiguous).to_list() == pytest.approx(
        captured["r_wpa"].filter(contiguous).to_list(), abs=1e-12
    )


def test_partial_build_rejects_missing_retry_and_duplicate_kick():
    plays = pl.read_parquet(_FIXTURE)
    sf = plays.filter(pl.col("game_id") == "1999_07_SF_MIN")
    assert repair_1999_wp_inputs(sf).height == sf.height
    with pytest.raises(ValueError, match="1999_07_SF_MIN"):
        repair_1999_wp_inputs(plays.filter(pl.col("play_id") != 929))
    atl = plays.filter(pl.col("game_id") == "1999_15_ATL_TEN")
    with pytest.raises(ValueError, match="1999_15_ATL_TEN"):
        repair_1999_wp_inputs(pl.concat([atl, atl.head(1)]))
