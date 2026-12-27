"""Air yards on every charted throw, on real games (see fixtures/native_air_yards/record.py)."""

from __future__ import annotations

import copy
import functools
import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build import build, cli, native_air_yards, native_cpoe
from nfl_espn_build.native_air_yards import BOXES, COLUMNS, DATASETS, attach_native_air_yards
from nfl_espn_build.native_cpoe import NativeGamesLate, NativeMatchError, NativeSeasonMissing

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
        caught = native.filter((pl.col("game_id") == game) & pl.col("completion"))
        for box in ("pass", "receiver"):
            done = sum(r["CompAirYds"] or 0 for r in final["advBoxScore"][box])
            # ESPN names no receiver on one of 2011's, so the receivers' box cannot hold it
            named = [
                native_cpoe._play_id(final["id"], p) for p in plays if p["receiver_player_name"]
            ]
            mine = caught if box == "pass" else caught.filter(pl.col("play_id").is_in(named))
            assert done == mine["air_yards"].sum()
        total = sum(r["AirYds"] or 0 for r in final["advBoxScore"]["pass"])
        assert total == sum(p["air_yards"] or 0 for p in plays)


def test_completed_air_yards_count_the_nfls_completions(games, native):
    """ESPN flags the wrong throws of this game as complete; CPOE already goes by the NFL's flag."""
    final = _fill(games["2012_04_OAK_DEN"], native)
    caught = native.filter((pl.col("game_id") == "2012_04_OAK_DEN") & pl.col("completion"))
    got = sum(r["CompAirYds"] or 0 for r in final["advBoxScore"]["pass"])
    espn = sum(p["air_yards"] or 0 for p in _attempts(final) if p["completion"])
    assert got == caught["air_yards"].sum() != espn


def test_a_share_of_receiving_yards_needs_the_same_completions(games, native):
    """The NFL's completed air yards over ESPN's receiving yards: empty where the two count different catches."""
    seen = set()
    for game in ("2009_13_TB_CAR", "2012_04_OAK_DEN", "2025_02_CLE_BAL"):
        final = _fill(games[game], native)
        caught = set(
            native.filter((pl.col("game_id") == game) & pl.col("completion"))["play_id"].to_list()
        )
        for box, player in BOXES.items():
            for row in final["advBoxScore"][box]:
                mine = [
                    p
                    for p in _attempts(final)
                    if (p["pos_team"], p[player]) == (row["pos_team"], row[player])
                ]
                yards = sum(p["yds_receiving"] or 0 for p in mine)
                if row[player] is None or row["CompAirYds"] is None or not yards:
                    continue
                same = all(
                    bool(p["completion"]) == (native_cpoe._play_id(final["id"], p) in caught)
                    for p in mine
                )
                if same:
                    assert row["AirYdsPct"] == pytest.approx(row["CompAirYds"] / yards, abs=0.0051)
                else:
                    assert row["AirYdsPct"] is None
                    assert row["AirYds"] is not None and row["YAC"] is not None
                seen.add((box, same))
    assert seen == {(b, s) for b in BOXES for s in (True, False)}
    # 102 completed air yards by the NFL's count, a 40-yard catch ESPN lacks among them, over ESPN's 78 yards
    bryant = next(
        r
        for r in games["2009_13_TB_CAR"]["advBoxScore"]["receiver"]
        if r["receiver_player_name"] == "A.Bryant"
    )
    assert (bryant["CompAirYds"], bryant["AirYdsPct"]) == (102, None)


def test_an_uncharted_throw_of_a_filled_game_has_no_air_yards(games, native):
    """ESPN's number for it would go into an average of the NFL's."""
    final = games["2025_02_CLE_BAL"]
    ids = {
        native_cpoe._play_id(final["id"], p)
        for p in _attempts(final)
        if p["passer_player_name"] == "Joe Flacco" and p["air_yards"] is not None
    }
    gone = min(ids)
    was = next(p for p in final["plays"] if native_cpoe._play_id(final["id"], p) == gone)
    after_catch = was["yards_after_catch"]
    cut = native.with_columns(
        pl.when((pl.col("game_id") != "2025_02_CLE_BAL") | (pl.col("play_id") != gone))
        .then(c)
        .alias(c)
        for c in ("air_yards", "yards_after_catch")
    )
    _fill(final, cut)
    assert [was[c] for c in ("air_yards", "air_yardsToEndzone", "air_yards_source")] == [None] * 3
    assert was["yards_after_catch"] == after_catch is not None
    mine = [p["air_yards"] for p in _attempts(final) if p["passer_player_name"] == "Joe Flacco"]
    mine = [a for a in mine if a is not None]
    row = next(r for r in final["advBoxScore"]["pass"] if r["passer_player_name"] == "Joe Flacco")
    assert len(mine) == 44
    assert (row["AirYds"], row["aDOT"]) == (sum(mine), round(sum(mine) / 44, 2))


def test_espns_own_numbers_go_through_the_boxes_unchanged(games):
    """Refilling with what ESPN already has gives back the published box, so only the plays move it."""
    final = games["2025_02_CLE_BAL"]
    published = copy.deepcopy(final["advBoxScore"])
    passes = native_cpoe.pass_frame([final], native_air_yards.PLAY_COLUMNS)
    same = passes.filter(pl.col("air_yards").is_not_null()).with_columns(
        native_air_yards="air_yards",
        native_yards_after_catch="yards_after_catch",
        native_completion="completion",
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


def test_a_season_that_lost_its_charting_fails_past_the_grace_period(games, native, caplog):
    def without(first: str) -> pl.DataFrame:
        return season.with_columns(air_yards=pl.when(pl.col("game_id") < first).then("air_yards"))

    finals, season = _copies(games["2025_02_CLE_BAL"], native, 14)
    with pytest.raises(NativeMatchError, match="floor 97%, with 3 games") as failed:
        attach_native_air_yards(finals, 2025, without("2025_02_G11"), NOW)
    assert not isinstance(failed.value, NativeGamesLate)  # a daily run holds the files
    # one or two games the NFL left uncharted are late instead: a daily run publishes the others
    for first, n in (("2025_02_G12", 2), ("2025_02_G13", 1)):
        finals, _ = _copies(games["2025_02_CLE_BAL"], native, 14)
        with pytest.raises(NativeGamesLate, match=f"floor 97%, with {n} games"):
            attach_native_air_yards(finals, 2025, without(first), NOW)
        assert [set(_sources(f)) for f in finals] == [{"nfl"}] * (14 - n) + [{"espn", None}] * n
    # nothing at all when the game was yesterday's
    bare = without("2025_02_G13")
    assert [r.levelname for r in caplog.records] == ["WARNING"] * 3
    caplog.clear()
    finals, _ = _copies(games["2025_02_CLE_BAL"], native, 14)
    finals[-1]["header"]["competitions"][0]["date"] = (NOW - timedelta(days=1)).isoformat()
    attach_native_air_yards(finals, 2025, bare, NOW)
    assert set(_sources(finals[-1])) == {"espn", None}
    assert not [r for r in caplog.records if r.levelname == "WARNING"]


def test_one_uncharted_game_does_not_hide_a_worse_gap(games, native, monkeypatch):
    one = pl.col("game_id") == "2025_02_G13"
    # throws missing across the other games too, each still over a game's own floor
    finals, season = _copies(games["2025_02_CLE_BAL"], native, 14)
    thin = season.with_columns(
        air_yards=pl.when(~one & (pl.col("play_id").rank("dense").over("game_id") % 10 != 0)).then(
            "air_yards"
        )
    )
    with pytest.raises(NativeMatchError, match="with 1 games") as failed:
        attach_native_air_yards(finals, 2025, thin, NOW)
    assert not isinstance(failed.value, NativeGamesLate)
    # a season cut short beside it
    monkeypatch.setattr(native_cpoe, "MAX_LATE_GAMES", 2)
    finals, season = _copies(games["2025_02_CLE_BAL"], native, 17)
    short = season.filter(pl.col("game_id") < "2025_02_G14").with_columns(
        air_yards=pl.when(~one).then("air_yards")
    )
    with pytest.raises(NativeMatchError, match="no plays for 3 games") as failed:
        attach_native_air_yards(finals, 2025, short, NOW)
    assert not isinstance(failed.value, NativeGamesLate)


def test_a_few_late_games_are_late_and_more_are_a_season_cut_short(games, native, monkeypatch):
    finals, season = _copies(games["2025_02_CLE_BAL"], native, 14)
    monkeypatch.setattr(native_cpoe, "MAX_LATE_GAMES", 2)
    with pytest.raises(NativeGamesLate, match="for 2 games"):
        attach_native_air_yards(finals, 2025, season.filter(pl.col("game_id") < "2025_02_G12"), NOW)
    assert [set(_sources(f)) for f in finals[-3:]] == [{"nfl"}, {"espn", None}, {"espn", None}]
    finals, _ = _copies(games["2025_02_CLE_BAL"], native, 14)
    with pytest.raises(NativeMatchError, match="for 3 games") as failed:
        attach_native_air_yards(finals, 2025, season.filter(pl.col("game_id") < "2025_02_G11"), NOW)
    assert not isinstance(failed.value, NativeGamesLate)
    # nothing due was found: not a late game, however few they are
    finals, _ = _copies(games["2025_02_CLE_BAL"], native, 2)
    with pytest.raises(NativeMatchError, match="for 2 games") as failed:
        attach_native_air_yards(finals, 2025, season.filter(pl.col("game_id") > "2025_02_G11"), NOW)
    assert not isinstance(failed.value, NativeGamesLate)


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
    monkeypatch.setattr(build, "load_season_finals", lambda cache, season, **k: [])
    monkeypatch.setattr(build, "attach_native_air_yards", lambda *a: pytest.fail("read"))
    monkeypatch.setattr(build, "careers_frame", lambda *a, **k: pl.DataFrame({"coach": ["A"]}))
    monkeypatch.setattr(
        build._rolling, "season_frame", lambda *a, **k: pl.DataFrame({"season": [2025]})
    )
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    monkeypatch.setattr(build, "dataset_frame", lambda *a, **k: pl.DataFrame({"game_id": [1]}))
    names = ["coach_careers", "rolling_windows", "team_tendencies", "adv_rushing"]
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


def _daily(monkeypatch, tmp_path, final, exc):
    """A season build whose native season fails with *exc*, on datasets that carry air yards and one that does not."""

    def behind(finals, season):
        raise exc

    monkeypatch.setattr(build, "load_season_finals", lambda cache, season, **k: [final])
    monkeypatch.setattr(build, "attach_native_air_yards", behind)
    monkeypatch.setattr(build, "attach_native_cpoe", lambda finals, season: None)
    monkeypatch.setattr(build, "verify_board", lambda *a, **k: None)
    monkeypatch.setattr(build, "dataset_frame", lambda *a, **k: pl.DataFrame({"game_id": [1]}))
    monkeypatch.delenv("SDV_PY_MODELS_STRICT", raising=False)
    return functools.partial(
        build.build_season,
        [*sorted(DATASETS), "adv_rushing"],
        2025,
        cache_dir=tmp_path,
        out=tmp_path,
    )


def test_a_daily_run_publishes_with_a_late_game_and_a_reprocess_stops(games, monkeypatch, tmp_path):
    run = _daily(monkeypatch, tmp_path, games["2025_02_CLE_BAL"], NativeGamesLate("one game"))
    held: list[str] = []
    written = run(held=held)
    assert held == [] and all(p.exists() for p in written.values())
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(NativeGamesLate):
        run(held=held)


@pytest.mark.parametrize("exc", [NativeMatchError("cannot be read"), NativeSeasonMissing("gone")])
def test_a_failed_read_holds_every_file_with_air_yards(games, monkeypatch, tmp_path, exc):
    """Published without the native season, they would empty the air yards of the season already up."""
    run = _daily(monkeypatch, tmp_path, games["2025_02_CLE_BAL"], exc)
    old = build.output_path(build.REGISTRY["pbp"], 2025, tmp_path)
    old.parent.mkdir()
    old.write_bytes(b"an older cut")
    held: list[str] = []
    written = run(held=held)
    assert not old.exists()
    assert sorted(held) == sorted(DATASETS)
    assert {k for k, p in written.items() if p is None} == DATASETS
    assert written["adv_rushing"].exists()
    with pytest.raises(NativeMatchError):  # nothing to report the held files to
        run()
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(NativeMatchError):
        run(held=held)
    args = [
        "--dataset",
        "adv_receiving",
        "-s",
        "2025",
        "--no-process",
        "--cache-dir",
        str(tmp_path),
    ]
    # its own raw dir: the default would read a neighbouring nfl-raw checkout
    args += ["--raw-dir", str(tmp_path), "--out", str(tmp_path)]
    assert cli.main(args) == 1
    monkeypatch.delenv("SDV_PY_MODELS_STRICT")
    assert cli.main(args) == cli.HELD_EXIT


def test_the_native_seasons_throws_are_read_from_every_play(native, monkeypatch):
    """The loader answers with the whole season; a sack is a pass attempt there and not a throw."""
    import sportsdataverse.nfl as nfl

    season = pl.read_parquet(FIX / "season_excerpt.parquet")
    asked = []

    def loader(seasons, source):
        asked.append((seasons, source))
        return season

    monkeypatch.setattr(nfl, "load_nfl_pbp", loader)
    got = native_air_yards.native_air_yards(2025)
    want = native.filter(pl.col("game_id") == "2025_02_CLE_BAL").drop("passer_player_name")
    assert asked == [([2025], "sdv")]
    assert got.sort("play_id").select(want.columns).to_dicts() == want.sort("play_id").to_dicts()
    assert set(got.columns) == set(want.columns)
    sacks = season.filter((pl.col("pass_attempt") == 1) & (pl.col("sack") == 1))
    assert sacks.height == 5 and season.height > 2 * got.height == 2 * 77
