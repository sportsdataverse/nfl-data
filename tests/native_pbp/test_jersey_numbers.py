"""Jersey numbers and the 2001-2002 pass targets against nflverse's, on real plays.

``tests/fixtures/jersey_numbers`` (README there) holds the published
``nfl_model_pbp`` inputs of three slices, nflverse's values for the same plays and the nflverse
roster rows of their players:

- 2025_01_KC_LAC: every play's text carries numbers.
- 2001_12_BUF_SF: an old-feed game whose text carries them, and whose roster has other numbers
  for Buffalo's passers.
- Atlanta's 2002 offense: numbered text through week 15, none from week 16 on.
- One New England play of 2002 (week 16) and Chicago's offense in 2002_10_NE_CHI.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from native_pbp.cli import (
    _JERSEY_COLUMNS,
    _add_jersey_numbers,
    _add_player_ids,
    _fill_old_feed_targets,
)

FIX = Path(__file__).parent.parent / "fixtures" / "jersey_numbers"


def _plays(season: int, posteam: str | None = None) -> pl.DataFrame:
    posteam = posteam or ("ATL" if season == 2002 else None)
    plays = pl.read_parquet(FIX / "plays.parquet").filter(pl.col("season") == season)
    return plays.filter(pl.col("posteam") == posteam) if posteam else plays


def _numbered(season: int, posteam: str | None = None) -> pl.DataFrame:
    rosters = pl.read_parquet(FIX / "rosters.parquet").filter(pl.col("season") == season)
    return _add_jersey_numbers(_add_player_ids(_plays(season, posteam)), rosters.drop("season"))


def _differences(df: pl.DataFrame) -> dict[str, int]:
    return {
        c: df.filter(pl.col(c).ne_missing(pl.col(f"nflverse_{c}"))).height for c in _JERSEY_COLUMNS
    }


@pytest.mark.parametrize("season", [2001, 2025])
def test_numbers_read_off_the_play_text_match_nflverse_everywhere(season):
    out = _numbered(season)
    assert out["jersey_number"].is_not_null().sum() > 80  # 84 in 2001, 122 in 2025
    assert _differences(out) == dict.fromkeys(_JERSEY_COLUMNS, 0)


def test_plays_without_numbers_in_the_text_take_the_roster():
    out = _numbered(2002)
    late = out.filter(pl.col("week") >= 16)
    assert late["desc"].str.contains(r"\d-[A-Z]").sum() == 0
    assert _differences(out.filter(pl.col("week") < 16)) == dict.fromkeys(_JERSEY_COLUMNS, 0)
    # Observed on 354 plays. Ours names Vick's number on 13 runs where nflverse's parser stops at the
    # feed's double space ("M.Vick  right end"); it alone reads him as a lateral's receiver once.
    ours = pl.any_horizontal(pl.col(c).is_not_null() for c in _JERSEY_COLUMNS)
    assert _differences(late) == {
        "passer_jersey_number": 11,
        "rusher_jersey_number": 2,
        "receiver_jersey_number": 1,
        "jersey_number": 2,
    }
    for c in _JERSEY_COLUMNS:
        both = late.filter(pl.col(c).is_not_null() & pl.col(f"nflverse_{c}").is_not_null())
        assert both.filter(pl.col(c) != pl.col(f"nflverse_{c}")).height == 0
    assert late.filter(ours).height > 200


def test_no_roster_leaves_only_the_plays_without_numbers_null():
    df = _add_player_ids(_plays(2002))
    out = _add_jersey_numbers(df, None)
    # one play past week 15 (Duckett's fumble, 2002_18_ATL_GB) still has numbers in its text
    assert out.filter(pl.col("week") >= 16)["jersey_number"].drop_nulls().to_list() == [45]
    early = pl.col("week") < 16
    assert out.filter(early).equals(_numbered(2002).filter(early))


def test_2002_targets_match_nflverse():
    before = _add_player_ids(_plays(2002))
    out = _fill_old_feed_targets(before)
    theirs = pl.col("nflverse_receiver_player_id")
    unnamed = pl.col("receiver_player_id").is_null() & theirs.is_not_null()
    assert before.filter(unnamed).height == 62  # the incompletions of weeks 16-19
    assert out.filter(pl.col("receiver_player_id").ne_missing(theirs)).height == 0
    assert out.filter(theirs.is_not_null())["receiver_player_name"].null_count() == 0
    changed = pl.col("receiver_player_name", "receiver_player_id")
    assert out.select(pl.exclude("receiver_player_name", "receiver_player_id")).equals(
        before.select(pl.exclude("receiver_player_name", "receiver_player_id"))
    )
    assert (
        out.filter(~before.select(unnamed).to_series())
        .select(changed)
        .equals(before.filter(~unnamed).select(changed))
    )


def test_targets_stay_as_they_are_outside_2001_and_2002():
    df = _add_player_ids(_plays(2002)).with_columns(season=pl.lit(2003, pl.Int64))
    assert _fill_old_feed_targets(df).equals(df)


def test_a_lone_eligible_lineman_number_does_not_hide_the_roster():
    """2002_16_NYJ_NE play 948: "NE 67-Ruegamer eligible. A.Smith up the middle ..."."""
    out = _numbered(2002, "NE")
    assert out["desc"].str.contains("67-Ruegamer eligible").to_list() == [True]
    assert out["rusher_jersey_number"].to_list() == [32]
    assert _differences(out) == dict.fromkeys(_JERSEY_COLUMNS, 0)


def test_a_target_the_stats_name_is_kept():
    """2002_10_NE_CHI play 2427: the passer took a handoff, and ``receiver`` reads the wrong name."""
    before = _add_player_ids(_plays(2002, "CHI"))
    play = before.filter(pl.col("play_id") == 2427)
    assert play["receiver"].to_list() == ["M.Booker"]  # who threw it to M.Robinson
    out = _fill_old_feed_targets(before)
    theirs = pl.col("nflverse_receiver_player_id")
    assert out.filter(pl.col("receiver_player_id").ne_missing(theirs)).height == 0
