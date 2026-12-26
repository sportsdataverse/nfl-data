"""Air yards on every charted throw, on real games (see fixtures/native_air_yards/record.py)."""

from __future__ import annotations

import copy
import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build import build, cli, native_air_yards, native_cpoe
from nfl_espn_build.native_air_yards import COLUMNS, attach_native_air_yards
from nfl_espn_build.native_cpoe import NativeMatchError, NativeSeasonMissing

FIX = Path(__file__).parent / "fixtures" / "native_air_yards"
NOW = datetime(2026, 12, 26, tzinfo=UTC)

#: nflverse's own release for 2025_02_CLE_BAL, read 2026-12-26: passer, throws with air yards, their sum
NFLVERSE_2025 = [("Joe Flacco", 45, 307), ("Lamar Jackson", 29, 273), ("Dillon Gabriel", 3, 5)]


@pytest.fixture
def games() -> dict[str, dict]:
    with gzip.open(FIX / "finals.json.gz", "rt", encoding="utf-8") as fh:
        return {f["nflverse_game_id"]: f for f in json.load(fh)}


@pytest.fixture
def native() -> pl.DataFrame:
    return pl.read_parquet(FIX / "native.parquet")


def _fill(final: dict, native: pl.DataFrame) -> dict:
    """*final* filled on its own; returned for chaining."""
    attach_native_air_yards([final], int(final["season"]), native, NOW)
    return final


def _attempts(final: dict) -> list[dict]:
    return [p for p in final["plays"] if p["pass"] and p["scrimmage_play"] and p["pass_attempt"]]


def _sources(final: dict) -> dict[str | None, int]:
    out: dict[str | None, int] = {}
    for p in _attempts(final):
        out[p["air_yards_source"]] = out.get(p["air_yards_source"], 0) + 1
    return out


def test_every_charted_throw_is_filled_and_equals_nflverse(games, native):
    final = games["2025_02_CLE_BAL"]
    before = [p["air_yards"] for p in _attempts(final) if not p["completion"]]
    assert set(before) == {None}  # ESPN has none on an incompletion or an interception
    _fill(final, native)
    box = {r["passer_player_name"]: r for r in final["advBoxScore"]["pass"]}
    for name, throws, total in NFLVERSE_2025:
        mine = [p for p in _attempts(final) if p["passer_player_name"] == name]
        filled = [p for p in mine if p["air_yards_source"] == "nfl"]
        assert (len(filled), sum(p["air_yards"] for p in filled)) == (throws, total)
        assert (box[name]["AirYds"], box[name]["aDOT"]) == (total, round(total / throws, 2))
    assert any(p["air_yards_source"] == "nfl" and not p["completion"] for p in _attempts(final))
    for p in _attempts(final):
        if p["air_yards_source"] == "nfl":
            assert p["air_yardsToEndzone"] == p["start.yardsToEndzone"] - p["air_yards"]
            assert (p["yards_after_catch"] is not None) == p["completion"]


def test_the_boxes_agree_with_each_other_and_with_the_plays(games, native):
    for game in ("2025_02_CLE_BAL", "2011_10_BUF_DAL"):
        final = _fill(games[game], native)
        plays = _attempts(final)
        for box in ("pass", "receiver"):
            done = sum(r["CompAirYds"] or 0 for r in final["advBoxScore"][box])
            assert done == sum(p["air_yards"] or 0 for p in plays if p["completion"])
        total = sum(r["AirYds"] or 0 for r in final["advBoxScore"]["pass"])
        assert total == sum(p["air_yards"] or 0 for p in plays)


def test_espns_own_numbers_go_through_the_boxes_unchanged(games):
    """Refilling with what ESPN already has gives back the published box, so only the plays move it."""
    final = games["2025_02_CLE_BAL"]
    published = copy.deepcopy(final["advBoxScore"])
    passes = native_cpoe.pass_frame([final], native_air_yards.PLAY_COLUMNS)
    same = passes.filter(pl.col("air_yards").is_not_null()).with_columns(
        native_air_yards="air_yards", native_yards_after_catch="yards_after_catch"
    )
    native_air_yards._refill_boxes([final], passes, same)
    assert final["advBoxScore"] == published
    assert any(r["AirYds"] for r in published["pass"])


@pytest.mark.parametrize(
    ("game", "least"),
    [
        ("2011_10_BUF_DAL", 1.0),
        ("2012_04_OAK_DEN", 0.95),
        ("2011_09_BAL_PIT", 0.9),
        ("2009_17_NYG_MIN", 0.8),
    ],
)
def test_older_games_are_filled(games, native, game, least):
    """By play id, by play id with ESPN's completions wrong, and by situation where the ids are not."""
    got = _sources(_fill(games[game], native))
    assert set(got) <= {"nfl", None}
    assert got["nfl"] / sum(got.values()) >= least


@pytest.mark.parametrize("game", ["2011_09_BAL_PIT", "2009_17_NYG_MIN"])
def test_a_throw_found_by_situation_is_the_same_passers(games, native, game):
    """The match does not read the names, so they check it."""
    final = games[game]
    # the play id stands in for the air yards, to see which native throw each attempt took
    ids = native.with_columns(air_yards="play_id")
    _fill(final, ids)
    names = dict(
        native.filter(pl.col("game_id") == game).select("play_id", "passer_player_name").iter_rows()
    )
    took = [p for p in _attempts(final) if p["air_yards_source"] == "nfl"]
    assert len({p["air_yards"] for p in took}) == len(took)
    # ESPN writes "Brett Favre", and once in a while "Brett Favre deep"; the NFL "B.Favre"
    pairs = [(p["passer_player_name"], names[p["air_yards"]].split(".")[-1]) for p in took]
    assert len(pairs) > 50
    assert [(espn, nfl) for espn, nfl in pairs if espn and nfl not in espn] == []


@pytest.mark.parametrize("game", ["2008_02_PHI_DAL", "2007_15_IND_OAK"])
def test_a_game_that_does_not_line_up_or_is_half_charted_stays_as_it_was(games, native, game):
    final = games[game]
    before = copy.deepcopy(final["plays"])
    _fill(final, native)
    assert set(_sources(final)) == {None}
    assert [
        {k: v for k, v in p.items() if k != "air_yards_source"} for p in final["plays"]
    ] == before
    assert all(
        r[c] is None for b in final["advBoxScore"].values() for r in b for c in ("AirYds", "aDOT")
    )


def test_a_preseason_game_keeps_espns_completions_without_an_average(games, native):
    final = games["2026_PRE1_DET_CIN"]
    before = copy.deepcopy(final)
    _fill(final, native)
    assert set(_sources(final)) == {"espn", None}
    for p, was in zip(final["plays"], before["plays"], strict=True):
        assert p["air_yards"] == was["air_yards"]
        assert p["air_yards_source"] == ("espn" if was["air_yards"] is not None else None)
    for box, rows in final["advBoxScore"].items():
        for row, was in zip(rows, before["advBoxScore"][box], strict=True):
            assert (row["AirYds"], row["aDOT"]) == (None, None)
            assert [row[c] for c in COLUMNS[2:]] == [was[c] for c in COLUMNS[2:]]


def _copies(final: dict, native: pl.DataFrame, n: int) -> tuple[list[dict], pl.DataFrame]:
    """*n* games under their own ids, enough attempts for the season floor."""
    finals = [copy.deepcopy(final) | {"nflverse_game_id": f"2025_02_G{i:02d}"} for i in range(n)]
    one = native.filter(pl.col("game_id") == final["nflverse_game_id"])
    return finals, pl.concat(
        one.with_columns(game_id=pl.lit(f["nflverse_game_id"])) for f in finals
    )


def test_a_season_cut_short_fails_past_the_grace_period(games, native):
    finals, season = _copies(games["2025_02_CLE_BAL"], native, 14)
    cut = season.filter(pl.col("game_id") != "2025_02_G13")
    with pytest.raises(NativeMatchError, match="floor 97%"):
        attach_native_air_yards(finals, 2025, cut, NOW)
    # the games it could fill are filled, for a daily run that carries on
    assert [set(_sources(f)) for f in finals[-2:]] == [{"nfl"}, {"espn", None}]
    # the same gap in a game of yesterday is only late
    finals, _ = _copies(games["2025_02_CLE_BAL"], native, 14)
    finals[-1]["header"]["competitions"][0]["date"] = (NOW - timedelta(days=1)).isoformat()
    attach_native_air_yards(finals, 2025, cut, NOW)
    assert set(_sources(finals[-1])) == {"espn", None}


def test_one_game_missing_past_the_grace_period_fails_at_any_size(games, native):
    """The 97% floor needs 1,000 attempts, so a small week would pass with a whole game missing."""
    finals, season = _copies(games["2025_02_CLE_BAL"], native, 3)
    with pytest.raises(NativeMatchError, match="2025_02_G02"):
        attach_native_air_yards(
            finals, 2025, season.filter(pl.col("game_id") != "2025_02_G02"), NOW
        )
    assert [set(_sources(f)) for f in finals] == [{"nfl"}, {"nfl"}, {"espn", None}]
    finals, season = _copies(games["2025_02_CLE_BAL"], native, 3)
    finals[-1]["nflverse_game_id"] = None  # the crosswalk has no row for it
    with pytest.raises(NativeMatchError):
        attach_native_air_yards(finals, 2025, season, NOW)
    assert [set(_sources(f)) for f in finals] == [{"nfl"}, {"nfl"}, {"espn", None}]


def test_a_run_that_reads_no_throw_does_not_need_the_native_season(monkeypatch, tmp_path):
    monkeypatch.setattr(build, "load_season_finals", lambda cache, season: [])
    monkeypatch.setattr(build, "attach_native_air_yards", lambda *a: pytest.fail("read"))
    monkeypatch.setattr(build, "careers_frame", lambda *a, **k: pl.DataFrame({"coach": ["A"]}))
    monkeypatch.setattr(
        build._rolling, "season_frame", lambda *a, **k: pl.DataFrame({"season": [2025]})
    )
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    names = ["coach_careers", "rolling_windows"]
    written = build.build_season(names, 2025, cache_dir=tmp_path, out=tmp_path)
    assert all(written[n].exists() for n in names)


def test_a_season_before_the_charting_is_not_read(games, monkeypatch):
    monkeypatch.setattr(native_air_yards, "native_air_yards", lambda season: pytest.fail("read"))
    final = games["2007_15_IND_OAK"]
    attach_native_air_yards([final], 2005)
    assert {p["air_yards_source"] for p in final["plays"]} == {None}


def test_an_unpublished_native_season_waits_four_days(games, monkeypatch):
    def missing(season):
        raise NativeSeasonMissing("not published")

    monkeypatch.setattr(native_air_yards, "native_air_yards", missing)
    final = games["2025_02_CLE_BAL"]
    kickoff = datetime(2025, 9, 1, 17, tzinfo=UTC)
    attach_native_air_yards([final], 2025, now=kickoff + timedelta(days=1))
    assert set(_sources(final)) == {"espn", None}
    with pytest.raises(NativeSeasonMissing):
        attach_native_air_yards([final], 2025, now=kickoff + timedelta(days=5))


def test_a_reprocess_stops_the_season_and_a_daily_run_carries_on(games, monkeypatch, tmp_path):
    def behind(finals, season):
        raise NativeMatchError("cut short")

    monkeypatch.setattr(
        build, "load_season_finals", lambda cache, season: [games["2025_02_CLE_BAL"]]
    )
    monkeypatch.setattr(build, "attach_native_air_yards", behind)
    monkeypatch.setattr(build, "dataset_frame", lambda *a: pl.DataFrame({"game_id": [1]}))
    monkeypatch.delenv("SDV_PY_MODELS_STRICT", raising=False)
    written = build.build_season(["adv_rushing"], 2025, cache_dir=tmp_path, out=tmp_path)
    assert written["adv_rushing"].exists()
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(NativeMatchError):
        build.build_season(["adv_rushing"], 2025, cache_dir=tmp_path, out=tmp_path)
    args = ["--dataset", "adv_rushing", "-s", "2025", "--no-process", "--cache-dir", str(tmp_path)]
    # its own raw dir: the default would read a neighbouring nfl-raw checkout
    assert cli.main([*args, "--raw-dir", str(tmp_path), "--out", str(tmp_path)]) == 1
