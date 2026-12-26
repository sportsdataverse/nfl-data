"""``2011_13_DET_NO``: the feed lists 47 entries twice (the whole payload as captured by nfl-raw)."""

import gzip
import json
from pathlib import Path

import polars as pl
import pytest
from native_pbp import cli, parity
from native_pbp.repeats import REPEATED_PLAYS, build_playstats_season, build_season, without_repeats

GAME = "2011_13_DET_NO"
FIXTURE = Path(__file__).parents[1] / "fixtures" / "repeated_plays" / f"{GAME}.json.gz"


@pytest.fixture
def raw_dir(tmp_path):
    (tmp_path / "2011").mkdir()
    (tmp_path / "2011" / f"{GAME}.json").write_bytes(gzip.decompress(FIXTURE.read_bytes()))
    return tmp_path


def test_the_game_ends_on_its_final_score_with_every_play_once(raw_dir):
    df = build_season(2011, raw_dir, schedule_lookup={GAME: {"roof": "dome", "spread_line": 9.0}})
    assert df.height == 172 and not REPEATED_PLAYS[GAME] & set(df["play_id"].cast(pl.Int64))
    score = df.select("total_home_score", "total_away_score")
    assert score.row(-1) == (31, 17) == df.select("home_score", "away_score").row(-1)
    assert score.filter(df["qtr"] == 2).row(-1) == (24, 7)
    ticks = df.select(pl.col("quarter_seconds_remaining").diff().over("qtr")).to_series()
    assert ticks.max() <= 0  # in order: the clock never goes up
    # NO called one timeout at 15:00 and one at 08:03 of the second quarter
    left = dict(df.select(pl.col("play_id").cast(pl.Int64), "home_timeouts_remaining").iter_rows())
    assert (left[978], left[1555], left[1603], left[2285]) == (2, 2, 1, 1)
    assert df["roof"].unique().to_list() == ["dome"] and df["spread_line"].unique().to_list() == [9.0]


def test_the_play_stats_have_each_play_once(raw_dir):
    df = build_playstats_season(2011, raw_dir)
    assert df.height == 717 and not REPEATED_PLAYS[GAME] & set(df["play_id"].cast(pl.Int64))


def test_every_builder_drops_the_repeats(raw_dir):
    from model_training.play_level import ingest

    out = raw_dir / "out"
    assert pl.read_parquet(cli.build_season(2011, raw_dir, out)).height == 172
    assert pl.read_parquet(cli.build_playstats_season(2011, raw_dir, out)).height == 717
    assert ingest.load_native_pbp([2011], raw_dir=raw_dir, use_schedule=False).height == 172


def test_the_parity_report_drops_the_repeats(raw_dir, monkeypatch):
    nflverse = build_season(2011, raw_dir)
    monkeypatch.setattr(parity, "_load_nflverse", lambda season: nflverse)
    got = parity.run_parity(2011, raw_dir=str(raw_dir))["games"][GAME]["columns"]["score_differential"]
    assert got["rate"] == 1.0


@pytest.mark.parametrize(
    "change", ["a copy is gone", "an original is flagged deleted", "one play for another", "a new wording", "a new stat"]
)
def test_a_changed_feed_stops_the_build(change):
    game = json.loads(gzip.decompress(FIXTURE.read_bytes()))
    plays = game["driveChart"]["plays"]
    without_repeats(game, GAME)  # as captured, it passes
    if change == "a copy is gone":
        plays[:] = [p for p in plays if p["playId"] != 665]
    elif change == "an original is flagged deleted":
        next(p for p in plays if p["playId"] == 1129)["playDeleted"] = True
    elif change == "one play for another":
        next(p for p in plays if p["playId"] == 1129)["playId"] = 99999
    elif change == "a new wording":
        next(p for p in plays if p["playId"] == 665)["playDescription"] = "(5:45) M.Ingram up the middle for 3 yards."
    else:
        next(p for p in plays if p["playId"] == 665)["stats"] = []
    with pytest.raises(ValueError, match="plays changed"):
        without_repeats(game, GAME)
