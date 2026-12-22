"""Real 2012 Miami rushers and the associated weekly rosters, see fixtures/miami_2012.md."""

from pathlib import Path

import polars as pl
import pytest
from native_pbp import cli
from native_pbp.identities import restore_2012_miami_rushers
from polars.testing import assert_frame_equal

_FIXTURES = Path(__file__).parents[1] / "fixtures"
_MATT = "00-0025708"
_MARLON = "00-0027356"


def _plays() -> pl.DataFrame:
    return pl.read_parquet(_FIXTURES / "miami_2012.parquet")


def test_2012_miami_season_vote_and_weekly_rosters(tmp_path, monkeypatch):
    before = cli._add_player_ids(_plays())
    assert before["rusher_id"].to_list() == [_MATT] * 6
    fixed = restore_2012_miami_rushers(before)
    assert_frame_equal(fixed.drop("rusher_id"), before.drop("rusher_id"))
    assert_frame_equal(restore_2012_miami_rushers(fixed), fixed)
    assert fixed.filter(pl.col("qb_kneel") == 1)["rusher_id"].to_list() == [_MATT] * 4

    roster = pl.read_csv(_FIXTURES / "miami_2012_roster.csv")
    assert (
        roster.filter(pl.col("jersey_number") == 14)["full_name"].to_list() == ["Marlon Moore"] * 3
    )
    assert roster.filter(pl.col("jersey_number") == 8)["gsis_id"].to_list() == [_MATT] * 3
    # Replay from the captured pre-clean boundary through the actual season writer.
    monkeypatch.setattr(cli, "_build_season", lambda *args, **kwargs: _plays())
    monkeypatch.setattr(cli, "_add_sdv_extras", lambda df: df)
    path = cli.build_season(
        2012, tmp_path, tmp_path, jersey_lookup=roster.select("gsis_id", "week", "jersey_number")
    )
    joined = pl.read_parquet(path)
    assert joined.filter(pl.col("qb_kneel") == 0).select(
        "play_id",
        "rusher_id",
        "rusher_player_id",
        "rush_attempt",
        "rushing_yards",
        "rusher_jersey_number",
        "jersey_number",
    ).rows() == [
        (1428, _MARLON, None, 0, None, 14, 14),
        (2798, _MARLON, _MARLON, 1, 9, 14, 14),
    ]


def test_2012_miami_partial_build_without_a_credited_run():
    week_six = cli._add_player_ids(_plays().filter(pl.col("week") == 6))
    assert week_six.select("rusher", "rusher_id").row(0) == (None, None)
    repaired = restore_2012_miami_rushers(week_six)
    assert repaired.select("rusher", "rusher_id", "rusher_player_id").row(0) == (
        "M.Moore",
        _MARLON,
        None,
    )


def test_2012_miami_requires_unique_keys_and_numbered_evidence():
    before = cli._add_player_ids(_plays())
    with pytest.raises(ValueError, match="2012_06_STL_MIA play 1428"):
        restore_2012_miami_rushers(pl.concat([before, before.head(1)]))
    # The feed's original unnumbered description cannot distinguish the two Moores.
    unnumbered = before.filter(pl.col("week") == 12).with_columns(
        desc_with_jersey_numbers=pl.col("desc")
    )
    with pytest.raises(ValueError, match="2012_12_SEA_MIA play 2798"):
        restore_2012_miami_rushers(unnumbered)
