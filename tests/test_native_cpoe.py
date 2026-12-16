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


def test_a_game_whose_event_ids_are_not_play_ids_stays_null(monkeypatch):
    finals, native = _season(2011)
    monkeypatch.setitem(native_cpoe.MIN_SEASON_MATCH_BY_SEASON, 2011, 0.3)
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


def test_a_season_under_its_match_floor_fails():
    finals, native = _season(2011)
    with pytest.raises(NativeMatchError, match="floor 98.50%"):
        attach_native_cpoe(finals, 2011, native)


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


def test_only_the_newest_week_may_wait_for_its_native_plays(cle_bal):
    finals, native = cle_bal

    def other(week: str) -> pl.DataFrame:  # a native season that holds another game of *week*
        return native.with_columns(game_id=pl.lit(f"2025_{week}_NYG_DAL"))

    late = copy.deepcopy(finals[0]) | {"nflverse_game_id": "2025_02_NYG_DAL", "id": finals[0]["id"]}
    both = [copy.deepcopy(finals[0]), late]
    attach_native_cpoe(both, 2025, pl.concat([other("02"), native]))
    waiting = copy.deepcopy(finals)
    attach_native_cpoe([*waiting, late], 2025, other("02"))
    assert {r[c] for r in waiting[0]["advBoxScore"]["pass"] for c in native_cpoe.COLUMNS} == {None}
    week3 = copy.deepcopy(late) | {"nflverse_game_id": "2025_03_NYG_DAL"}
    with pytest.raises(NativeMatchError, match="1 earlier games"):
        attach_native_cpoe([copy.deepcopy(finals[0]), week3], 2025, other("03"))


def test_join_keys_are_checked(cle_bal):
    finals, native = cle_bal
    with pytest.raises(NativeMatchError, match="join keys"):
        attach_native_cpoe(finals, 2025, native.with_columns(pl.col("play_id").cast(pl.Float64)))
    with pytest.raises(NativeMatchError, match="duplicate"):
        attach_native_cpoe(finals, 2025, pl.concat([native, native.head(1)]))


def test_before_2006_the_columns_are_null_and_nothing_is_read(cle_bal, monkeypatch):
    finals, _ = cle_bal
    monkeypatch.setattr(
        native_cpoe, "native_cp", lambda season: pytest.fail("read the native season")
    )
    attach_native_cpoe(finals, 2005)
    assert {r[c] for r in finals[0]["advBoxScore"]["pass"] for c in native_cpoe.COLUMNS} == {None}


def test_a_failed_match_holds_the_passing_box_and_builds_the_rest(cle_bal, monkeypatch, tmp_path):
    finals, _ = cle_bal

    def unreadable(season):
        raise NativeMatchError("no native season")

    monkeypatch.setattr(build, "load_season_finals", lambda cache, season: finals)
    monkeypatch.setattr(build, "attach_native_cpoe", lambda finals, season: unreadable(season))
    monkeypatch.setattr(
        build, "dataset_frame", lambda spec, finals, usage: pl.DataFrame({"game_id": [1]})
    )
    held: list[str] = []
    written = build.build_season(
        ["adv_passing", "adv_rushing"], 2025, cache_dir=tmp_path, out=tmp_path, held=held
    )
    assert held == ["adv_passing"]
    assert written["adv_passing"] is None
    assert written["adv_rushing"].exists()
    with pytest.raises(NativeMatchError):
        build.build_season(["adv_passing"], 2025, cache_dir=tmp_path, out=tmp_path)


def test_the_run_fails_when_a_dataset_is_held(monkeypatch, tmp_path):
    def one_held(datasets, season, *, held, **kwargs):
        held.append("adv_passing")
        return dict.fromkeys(datasets)

    monkeypatch.setattr(cli, "build_season", one_held)
    args = ["--dataset", "adv_passing", "-s", "2025", "--no-process", "--cache-dir", str(tmp_path)]
    assert cli.main([*args, "--out", str(tmp_path)]) == 1
