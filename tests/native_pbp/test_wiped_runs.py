"""``rush`` on runs a penalty wiped out, against nflverse; see fixtures/wiped_runs_2024.md."""

from pathlib import Path

import polars as pl
from native_pbp import cli
from polars.testing import assert_frame_equal

_PLAYS = Path(__file__).parents[1] / "fixtures" / "wiped_runs_2024.parquet"
_MISSED = pl.col("rush") != pl.col("nflverse_rush").fill_null(0)


def _plays() -> pl.DataFrame:
    return pl.read_parquet(_PLAYS)


def test_wiped_runs_are_rushes_as_in_nflverse():
    before = _plays()
    missed = before.filter(_MISSED)
    assert missed.height == 6
    assert missed["play_type"].to_list() == ["no_play"] * 6
    assert missed["rusher_player_name"].null_count() == 6  # no stat credit, the text names him

    after = cli._rush_from_rusher(before)

    assert after.filter(_MISSED).height == 0
    assert after["rush"].dtype == before["rush"].dtype
    assert_frame_equal(after.drop("rush"), before.drop("rush"))
    # a kneel and a scramble have a rusher too and stay out
    assert after.filter(pl.col("qb_kneel") == 1)["rush"].to_list() == [0]
    assert after.filter(pl.col("qb_scramble") == 1)["rush"].to_list() == [0, 0]


def test_the_season_build_applies_it_before_the_enrichment(tmp_path, monkeypatch):
    seen = {}

    def enrich(df, method):
        seen["missed"] = df.filter(_MISSED).height
        return df

    monkeypatch.setattr(cli, "_build_season", lambda *args, **kwargs: _plays())
    monkeypatch.setattr(cli, "_add_sdv_extras", lambda df: df)
    monkeypatch.setattr(cli, "_add_player_ids", lambda df: df)
    monkeypatch.setattr(cli, "_add_game_columns", lambda df, *args: df)
    monkeypatch.setattr(cli, "_add_jersey_numbers", lambda df, *args: df)
    monkeypatch.setattr("sportsdataverse.nfl.ep_wp.enrich_nfl_pbp", enrich)

    out = pl.read_parquet(cli.build_season(2024, tmp_path, tmp_path, enrich=True))

    assert seen == {"missed": 0}
    assert out.filter(_MISSED).height == 0
