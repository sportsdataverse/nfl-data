"""Passing rows from ESPN's 2026 NE-DET and 2025 DAL-PHI captures."""

import gzip
import json
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build.reshapers import reshape_player_box

FIX = Path(__file__).parent / "fixtures"


def _passing():
    # nfl-raw b60cbd17, nfl/espn/raw/2026/401873053.json.gz, team 8 passing
    # projected to the category, labels, keys, athlete IDs and their original stats.
    return json.loads((FIX / "passing_401873053.json").read_text(encoding="utf-8"))


def test_passing_without_qbr_keeps_all_seven_values_and_their_names():
    frame = reshape_player_box(_passing())
    keys = [
        "completions/passingAttempts",
        "passingYards",
        "yardsPerPassAttempt",
        "passingTouchdowns",
        "interceptions",
        "sacks-sackYardsLost",
        "QBRating",
    ]
    expected = [
        ("20/31", "303", "9.8", "3", "2", "2-7", "101.9"),
        ("1/1", "7", "7.0", "0", "0", "0-0", "95.8"),
    ]
    assert frame.select("game_id", "team_id", "athlete_id").rows() == [
        (401873053, 8, 3046779),
        (401873053, 8, 3044720),
    ]
    assert frame.select(keys).rows() == expected
    assert frame.select([f"stat_{i}" for i in range(1, 8)]).rows() == expected
    assert frame["adjQBR"].null_count() == 2
    assert frame.schema["adjQBR"] == pl.String


def test_a_last_value_that_is_not_the_passer_rating_stays_positional():
    game, palmer = _passing(), ["26/40", "327", "8.2", "2", "1", "4-23", "60.4"]
    # 330908014 (ARI at STL, 2013), Carson Palmer: the rating is 96.6
    game["boxscore"]["players"][0]["statistics"][0]["athletes"][0]["stats"] = palmer
    frame = reshape_player_box(game)
    assert frame.select("passingYards", "QBRating", "stat_7").rows()[0] == ("327", None, "60.4")
    assert frame["QBRating"][1] == "95.8"
    palmer[6] = "--"
    assert reshape_player_box(game)["QBRating"].to_list() == [None, "95.8"]
    game["boxscore"]["players"][0]["statistics"][0]["athletes"].pop()
    assert reshape_player_box(game).schema["QBRating"] == pl.String


def test_eight_passing_stats_still_distinguish_adjusted_qbr_and_rating():
    with gzip.open(FIX / "espn_nfl/raw/2025/401772510.json.gz") as src:
        raw = json.load(src)
    frame = reshape_player_box({"id": 401772510, "season": 2025, "boxscore": raw["boxscore"]})
    assert frame.filter(category="passing").select("athlete_id", "adjQBR", "QBRating").rows() == [
        (2577417, "61.4", "76.6"),
        (4040715, "89.0", "94.2"),
    ]


def test_a_wrong_passer_rating_of_2013_is_empty_in_the_eight_value_layout():
    game = _passing()
    stats = game["boxscore"]["players"][0]["statistics"][0]
    # 330905007 (BAL at DEN), Peyton Manning: the rating is 141.1. The second line is right.
    lines = [
        ["27/42", "462", "11.0", "7", "0", "3-17", "86.3", "72.9"],
        ["1/1", "7", "7.0", "0", "0", "0-0", "50.0", "95.8"],
    ]
    for athlete, line in zip(stats["athletes"], lines, strict=True):
        athlete["stats"] = line
    frame = reshape_player_box(game)
    assert frame.select("passingYards", "adjQBR", "QBRating").rows() == [
        ("462", "86.3", None),
        ("7", "50.0", "95.8"),
    ]


@pytest.mark.parametrize("field", ["name", "keys", "labels"])
def test_an_unknown_layout_remains_positional(field):
    game = _passing()
    game["boxscore"]["players"][0]["statistics"][0].pop(field)
    frame = reshape_player_box(game)
    assert frame["stat_7"].to_list() == ["101.9", "95.8"]
    assert "adjQBR" not in frame and "QBRating" not in frame
