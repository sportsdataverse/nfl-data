"""CPOE for the ESPN passing box from our own play-by-play, on real games (see fixtures/native_cpoe/record.py)."""

from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build import build, cli, native_cpoe
from nfl_espn_build.native_cpoe import NativeMatchError, attach_native_cpoe

FIX = Path(__file__).parent / "fixtures" / "native_cpoe"

#: passer, attempts, attempts nflverse scores, and its mean cpoe for the game (2025 release, read 2026-12-16);
#: nflverse's completion model, not ours
NFLVERSE_2025 = [
    ("Joe Flacco", 45, 38, -0.0310),
    ("Lamar Jackson", 29, 28, 0.0671),
    ("Dillon Gabriel", 3, 3, 0.3651),
]


def _season(season: int) -> tuple[list[dict], pl.DataFrame]:
    with gzip.open(FIX / f"finals_{season}.json.gz", "rt", encoding="utf-8") as fh:
        return json.load(fh), pl.read_parquet(FIX / f"native_{season}.parquet")


def _box(final: dict) -> dict[str, dict]:
    return {r["passer_player_name"]: r for r in final["advBoxScore"]["pass"]}


@pytest.fixture
def cle_bal() -> tuple[list[dict], pl.DataFrame]:
    return _season(2025)


def test_cpoe_matches_nflverse_and_counts_the_scored_attempts(cle_bal):
    finals, native = cle_bal
    attach_native_cpoe(finals, 2025, native)
    box = _box(finals[0])
    for name, att, scored, nflverse in NFLVERSE_2025:
        row = box[name]
        assert (row["Att"], row["CPOE_att"]) == (att, scored)
        assert row["CPOE"] == pytest.approx(nflverse, abs=0.02)
        assert row["xCompPct"] == pytest.approx(row["xComp"] / scored)


def test_a_throwaway_is_left_out_of_both_sides_of_the_average(cle_bal):
    """Flacco's seven unscored passes are all incomplete: counting them would cost 8 points."""
    finals, native = cle_bal
    attach_native_cpoe(finals, 2025, native)
    flacco = _box(finals[0])["Joe Flacco"]
    assert flacco["CPOE"] == pytest.approx(25 / 38 - flacco["xCompPct"])
    assert flacco["CPOE"] - (flacco["CompPct"] - flacco["xCompPct"]) > 0.08


def test_a_game_whose_event_ids_are_not_play_ids_stays_null():
    finals, native = _season(2011)
    attach_native_cpoe(finals, 2011, native)
    games = {f["nflverse_game_id"]: _box(f) for f in finals}
    for row in games["2011_09_BAL_PIT"].values():
        assert (row["xComp"], row["xCompPct"], row["CPOE"], row["CPOE_att"]) == (
            None,
            None,
            None,
            0,
        )
    assert games["2011_10_BUF_DAL"]["T.Romo"]["CPOE"] == pytest.approx(0.2304, abs=1e-4)


def test_cpoe_is_null_under_the_coverage_minimum_but_the_count_stays(cle_bal, monkeypatch):
    finals, native = cle_bal
    flacco = [
        p
        for p in finals[0]["plays"]
        if p["pass_attempt"] and p["passer_player_name"] == "Joe Flacco"
    ]
    ids = [native_cpoe._play_id(finals[0]["id"], p) for p in flacco]
    scored = native.filter(pl.col("play_id").is_in(ids) & pl.col("cp").is_not_null())[
        "play_id"
    ].to_list()
    assert len(scored) == 38
    for drop, want in ((38 - 32, True), (38 - 31, False)):  # 32 of 45 is 0.711, 31 is 0.689
        one = copy.deepcopy(finals)
        cut = native.with_columns(cp=pl.when(~pl.col("play_id").is_in(scored[:drop])).then("cp"))
        attach_native_cpoe(one, 2025, cut)
        row = _box(one[0])["Joe Flacco"]
        assert row["CPOE_att"] == 38 - drop
        assert [row[c] is not None for c in ("xComp", "xCompPct", "CPOE")] == [want] * 3


def test_a_play_the_feeds_call_differently_is_not_scored(cle_bal):
    finals, native = cle_bal
    gabriel = [
        p
        for p in finals[0]["plays"]
        if p["pass_attempt"] and p["passer_player_name"] == "Dillon Gabriel"
    ]
    pid = native_cpoe._play_id(finals[0]["id"], gabriel[0])
    flipped = native.with_columns(completion=pl.col("completion") ^ (pl.col("play_id") == pid))
    matched = native_cpoe.match_attempts(native_cpoe.attempts_frame(finals), flipped)
    assert matched.filter(pl.col("play_id") == pid).select("matched", "cp").row(0) == (False, None)


def test_the_run_fails_when_a_dataset_is_held(monkeypatch, tmp_path):
    def one_held(datasets, season, *, held, **kwargs):
        held.append("adv_passing")
        return dict.fromkeys(datasets)

    monkeypatch.setattr(cli, "build_season", one_held)
    args = ["--dataset", "adv_passing", "-s", "2025", "--no-process", "--cache-dir", str(tmp_path)]
    assert cli.main([*args, "--out", str(tmp_path)]) == cli.HELD_EXIT == 3


def _null(final: dict) -> bool:
    return {r[c] for r in final["advBoxScore"]["pass"] for c in native_cpoe.COLUMNS} == {None}


def _game(final: dict, game_id: str, week: int, season_type: int = 2) -> dict:
    return copy.deepcopy(final) | {
        "nflverse_game_id": game_id,
        "week": week,
        "season_type": season_type,
    }


def test_a_season_under_either_floor_fails(monkeypatch):
    finals, native = _season(2011)  # 57 of 141 attempts found
    monkeypatch.setattr(native_cpoe, "MIN_FLOOR_ATTEMPTS", 141)
    with pytest.raises(NativeMatchError, match="found their native play, floor 98.50%"):
        attach_native_cpoe(copy.deepcopy(finals), 2011, native)
    monkeypatch.setattr(native_cpoe, "MIN_SEASON_MATCH", 0.3)
    attach_native_cpoe(copy.deepcopy(finals), 2011, native)
    with pytest.raises(NativeMatchError, match="0.00% of found plays have a cp"):
        attach_native_cpoe(finals, 2011, native.with_columns(cp=pl.lit(None, pl.Float64)))


def test_one_game_is_too_few_for_the_floors(cle_bal):
    finals, native = cle_bal
    attach_native_cpoe(finals, 2025, native.filter(pl.col("play_id") > 2000))
    assert _box(finals[0])["Lamar Jackson"]["CPOE_att"] < 28


def test_only_espns_newest_week_may_wait_for_its_native_plays(cle_bal):
    """The deadline is ESPN's week: a native feed stalled at week 2 is behind once ESPN has week 4."""
    finals, native = cle_bal
    week2, week3 = finals[0], _game(finals[0], "2025_03_NYG_DAL", 3)
    games = copy.deepcopy([week2, week3])
    attach_native_cpoe(games, 2025, native)
    assert not _null(games[0])
    assert _null(games[1])
    with pytest.raises(NativeMatchError, match="1 earlier games: \\['2025_03_NYG_DAL'\\]"):
        attach_native_cpoe([week2, week3, _game(week2, "2025_04_NYG_DAL", 4)], 2025, native)
    # the postseason restarts ESPN's week count
    with pytest.raises(NativeMatchError, match="2025_03_NYG_DAL"):
        attach_native_cpoe(
            [week2, week3, _game(week2, "2025_19_NYG_DAL", 1, season_type=3)], 2025, native
        )


def test_an_earlier_game_without_an_nflverse_id_fails(cle_bal):
    finals, native = cle_bal
    with pytest.raises(NativeMatchError, match="1 earlier games"):
        attach_native_cpoe([_game(finals[0], None, 1), finals[0]], 2025, native)


def test_an_unreadable_native_season_waits_in_week_one_and_fails_after(cle_bal, monkeypatch):
    finals, _ = cle_bal

    def unreadable(season):
        raise NativeMatchError("no native season")

    monkeypatch.setattr(native_cpoe, "native_cp", unreadable)
    first = [_game(finals[0], "2025_01_CLE_BAL", 1)]
    attach_native_cpoe(first, 2025)
    assert _null(first[0])
    with pytest.raises(NativeMatchError, match="no native season"):
        attach_native_cpoe([*first, finals[0]], 2025)


@pytest.mark.parametrize(("season", "season_type"), [(2005, 2), (2025, 1)])
def test_seasons_before_2006_and_preseason_are_null_without_a_read(
    cle_bal, monkeypatch, season, season_type
):
    finals, _ = cle_bal
    monkeypatch.setattr(
        native_cpoe, "native_cp", lambda season: pytest.fail("read the native season")
    )
    final = _game(finals[0], "2025_PR1_CLE_BAL", 1, season_type)
    attach_native_cpoe([final], season)
    assert _null(final)


def test_the_native_seasons_columns_and_keys_are_checked(cle_bal, monkeypatch):
    finals, native = cle_bal
    finals = [_game(finals[0], "2025_01_NYG_DAL", 1), *finals]  # two weeks, so nothing may wait
    with pytest.raises(NativeMatchError, match="join keys"):
        attach_native_cpoe(finals, 2025, native.with_columns(pl.col("play_id").cast(pl.Float64)))
    with pytest.raises(NativeMatchError, match="duplicate"):
        attach_native_cpoe(finals, 2025, pl.concat([native, native.head(1)]))
    monkeypatch.setattr(
        "sportsdataverse.nfl.load_nfl_pbp", lambda seasons, source: native.drop("cp")
    )
    with pytest.raises(NativeMatchError, match="no column \\['complete_pass', 'cp'\\]"):
        attach_native_cpoe(finals, 2025)


def test_a_box_that_disagrees_with_the_plays_is_nulled_and_four_fail(cle_bal):
    finals, native = cle_bal
    finals[0]["advBoxScore"]["pass"][0]["Att"] += 1
    ids = ["2025_02_CLE_BAL", "2025_02_NYG_DAL", "2025_02_BUF_NYJ", "2025_02_SEA_PIT"]
    season = pl.concat([native.with_columns(game_id=pl.lit(g)) for g in ids])
    games = [_game(finals[0], g, 2) for g in ids]
    attach_native_cpoe(games[:3], 2025, season)
    assert all(_null(g) for g in games[:3])
    with pytest.raises(NativeMatchError, match="disagree on attempts in 4 games"):
        attach_native_cpoe(games, 2025, season)


def test_a_failed_match_holds_the_passing_box_and_builds_the_rest(cle_bal, monkeypatch, tmp_path):
    finals, _ = cle_bal

    def behind(finals, season):
        raise NativeMatchError("no native season")

    monkeypatch.setattr(build, "load_season_finals", lambda cache, season: finals)
    monkeypatch.setattr(
        build,
        "dataset_frame",
        lambda spec, finals, usage: pl.DataFrame({"game_id": [1], "CPOE": [None]}),
    )
    with monkeypatch.context() as m:
        m.setattr(build, "attach_native_cpoe", behind)
        held: list[str] = []
        written = build.build_season(
            ["adv_passing", "adv_rushing"], 2025, cache_dir=tmp_path, out=tmp_path, held=held
        )
        assert held == ["adv_passing"]
        assert written["adv_passing"] is None
        assert written["adv_rushing"].exists()
        with pytest.raises(NativeMatchError):
            build.build_season(["adv_passing"], 2025, cache_dir=tmp_path, out=tmp_path)
    # a season without CPOE still writes the columns' own types
    monkeypatch.setattr(build, "attach_native_cpoe", lambda finals, season: None)
    path = build.build_season(["adv_passing"], 2005, cache_dir=tmp_path, out=tmp_path)[
        "adv_passing"
    ]
    assert pl.read_parquet_schema(path)["CPOE"] == pl.Float64
