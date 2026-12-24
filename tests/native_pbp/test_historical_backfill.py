"""Real backfill inputs and released rows for sportsdataverse-py #415.

The existing shield_thin fixture supplies nflverse inputs. backfill_2001_02.parquet
projects the columns under test from sportsdataverse-data's nfl_model_pbp releases.
Keep all pass attempts for 2001_11_MIA_BUF and 2001_14_GB_TEN, plus every kickoff
with kickoff_attempt=0 and non-null distance in 2001 and 2002, sorted by game and
play. These are the only four void kickoffs with distances in the 1999-2002 replay.
"""

from pathlib import Path

import polars as pl
from native_pbp.cli import (
    _align_backfill_kicks,
    _align_backfill_roles,
    _fill_old_feed_targets,
    _restore_backfill_passers,
)
from polars.testing import assert_frame_equal

FIX = Path(__file__).parents[1] / "fixtures"
NV = pl.read_parquet(FIX / "shield_thin/nflverse_pbp.parquet")
RELEASE = pl.read_parquet(FIX / "backfill_2001_02.parquet")


def test_only_confirmed_initial_spacing_changes():
    result = _align_backfill_roles(NV)
    cols = [f"{role}_player_name" for role in ("passer", "receiver", "rusher", "td")]
    assert_frame_equal(result.drop(cols), NV.drop(cols))
    assert result.filter(pl.col("game_id") == "2002_13_STL_PHI", pl.col("play_id") == 251).select(
        "passer_player_name", "receiver_player_name"
    ).row(0) == ("K.Warner", "I.Bruce")
    for col in cols:
        changed = result.filter(result[col].ne_missing(NV[col]))
        assert changed.select(pl.col("desc").str.contains(pl.col(col), literal=True).all()).item()
    assert_frame_equal(result, _align_backfill_roles(result))


def test_pats_and_voided_kickoffs_do_not_supply_a_kick_distance():
    result = _align_backfill_kicks(NV)
    assert_frame_equal(result.drop("kick_distance"), NV.drop("kick_distance"))
    changed = result.filter(result["kick_distance"].ne_missing(NV["kick_distance"]))
    assert changed.height == 12
    assert changed["extra_point_attempt"].sum() == 12
    assert changed["kick_distance"].null_count() == 12
    void = RELEASE.filter(pl.col("play_type") == "kickoff")
    assert void.height == 4 and void["kick_distance"].to_list() == [70] * 4
    assert _align_backfill_kicks(void)["kick_distance"].null_count() == 4


def test_two_2001_passers_require_an_independent_credit_in_the_game():
    throws = RELEASE.filter(pl.col("pass_attempt") == 1)
    repaired = _restore_backfill_passers(throws)
    changed = repaired.filter(repaired["passer_player_id"].ne_missing(throws["passer_player_id"]))
    assert changed.select(
        "game_id", "play_id", "passer_player_name", "passer_player_id"
    ).rows() == [
        ("2001_11_MIA_BUF", 394, "J.Fiedler", "00-0005180"),
        ("2001_14_GB_TEN", 1559, "B.Favre", "00-0005106"),
    ]
    assert_frame_equal(
        repaired.drop("passer_player_id", "passer_player_name"),
        throws.drop("passer_player_id", "passer_player_name"),
    )
    partial = throws.filter(pl.col("passer_player_id").is_null())
    assert_frame_equal(_restore_backfill_passers(partial), partial)


def test_filled_targets_keep_the_alias_but_render_the_source_spacing():
    # Project all 2001_18_NYJ_OAK pass attempts from the 2001 nfl_model_pbp release.
    throws = pl.read_parquet(FIX / "targets_2001_18_NYJ_OAK.parquet")
    filled = _fill_old_feed_targets(throws)
    result = _align_backfill_roles(filled)
    assert result.filter(pl.col("play_id") == 620).select(
        "receiver", "receiver_id", "receiver_player_name", "receiver_player_id"
    ).row(0) == ("J.Rice", "00-0013639", "J. Rice", "00-0013639")
    assert_frame_equal(
        result.select("receiver", "receiver_id"), throws.select("receiver", "receiver_id")
    )
    assert_frame_equal(result, _align_backfill_roles(result))
