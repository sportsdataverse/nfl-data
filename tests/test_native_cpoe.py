"""CPOE for the ESPN passing box from our own play-by-play, on real games (see fixtures/native_cpoe/record.py)."""

from __future__ import annotations

import copy
import gzip
import json
from datetime import UTC, datetime, timedelta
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


def test_historical_allowance_does_not_publish_partial_games():
    """OAK at SEA has 37 Carr and 32 Wilson scores, but the game fails its coverage check."""
    finals, native = _season(2014)
    assert finals[0]["nflverse_game_id"] == "2014_09_OAK_SEA"
    matched = native_cpoe.match_attempts(native_cpoe.attempts_frame(finals), native)
    assert matched["lines_up"].all()
    assert matched["cp"].count() == 69
    attach_native_cpoe(finals, 2014, native)
    box = _box(finals[0])
    assert set(box) == {"Derek Carr", "Russell Wilson"}
    for row in box.values():
        assert row["CPOE_att"] == 0
        assert row["CPOE"] is row["xComp"] is row["xCompPct"] is None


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


def test_the_run_fails_when_a_dataset_is_held(monkeypatch, tmp_path):
    def one_held(datasets, season, *, held, **kwargs):
        held.append("adv_passing")
        return dict.fromkeys(datasets)

    monkeypatch.setattr(cli, "build_season", one_held)
    args = ["--dataset", "adv_passing", "-s", "2025", "--no-process", "--cache-dir", str(tmp_path)]
    assert cli.main([*args, "--out", str(tmp_path)]) == cli.HELD_EXIT == 3


def _null(final: dict) -> bool:
    return {r[c] for r in final["advBoxScore"]["pass"] for c in native_cpoe.COLUMNS} == {None}


def test_a_failed_match_holds_the_passing_box_and_builds_the_rest(cle_bal, monkeypatch, tmp_path):
    finals, _ = cle_bal

    def behind(finals, season):
        raise NativeMatchError("no native season")

    monkeypatch.setattr(build, "load_season_finals", lambda cache, season, **k: finals)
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


KICKOFF = datetime(2025, 9, 14, 17, 0, tzinfo=UTC)  # CLE @ BAL


def _game(final: dict, game_id: str | None, days: int = 0, season_type: int = 2) -> dict:
    """*final* under another id, kicked off *days* after CLE @ BAL."""
    date = (KICKOFF + timedelta(days=days)).strftime("%Y-%m-%dT%H:%MZ")
    header = {"competitions": [{"date": date}]}
    return copy.deepcopy(final) | {
        "nflverse_game_id": game_id,
        "season_type": season_type,
        "header": header,
    }


def test_the_native_completion_settles_a_play_the_feeds_call_differently(cle_bal):
    """2025_11_KC_DEN: ESPN flags a Mahomes interception complete. Dropping such a play loses a miss."""
    finals, native = cle_bal
    attach_native_cpoe(finals, 2025, native)
    right = _box(finals[0])["Joe Flacco"]
    wrong = copy.deepcopy(finals)
    miss = next(
        p
        for p in wrong[0]["plays"]
        if p["pass_attempt"]
        and not p["completion"]
        and p["passer_player_name"] == "Joe Flacco"
        and native.filter(pl.col("play_id") == native_cpoe._play_id(wrong[0]["id"], p))[
            "cp"
        ].count()
    )
    miss["completion"] = True
    attach_native_cpoe(wrong, 2025, native)
    row = _box(wrong[0])["Joe Flacco"]
    assert (row["CPOE_att"], row["CPOE"]) == (right["CPOE_att"], right["CPOE"])


def test_a_game_waits_four_days_for_its_native_plays(cle_bal):
    finals, native = cle_bal
    games = [_game(finals[0], "2025_02_CLE_BAL"), _game(finals[0], "2025_03_NYG_DAL", days=7)]
    attach_native_cpoe(games, 2025, native, now=KICKOFF + timedelta(days=10))
    assert not _null(games[0])
    assert _null(games[1])
    with pytest.raises(NativeMatchError, match="no plays for 1 games: \\['2025_03_NYG_DAL'\\]"):
        attach_native_cpoe(games, 2025, native, now=KICKOFF + timedelta(days=12))


def test_a_game_without_an_nflverse_id_fails_after_its_grace_period(cle_bal):
    finals, native = cle_bal
    games = [_game(finals[0], "2025_02_CLE_BAL"), _game(finals[0], None)]
    attach_native_cpoe(games, 2025, native, now=KICKOFF + timedelta(days=1))
    with pytest.raises(NativeMatchError, match="no plays for 1 games"):
        attach_native_cpoe(games, 2025, native, now=KICKOFF + timedelta(days=5))


@pytest.mark.parametrize("damage", ["truncated", "no cp"])
def test_a_damaged_game_fails_after_its_grace_period(cle_bal, damage):
    finals, native = cle_bal
    cut = (
        native.filter(pl.col("play_id") < 3200)
        if damage == "truncated"
        else native.with_columns(cp=pl.lit(None, pl.Float64))
    )
    attach_native_cpoe(finals, 2025, cut, now=KICKOFF + timedelta(days=1))
    assert _box(finals[0])["Joe Flacco"]["CPOE"] is None
    with pytest.raises(NativeMatchError, match="incomplete for 1 games: \\['2025_02_CLE_BAL'\\]"):
        attach_native_cpoe(finals, 2025, cut, now=KICKOFF + timedelta(days=5))


def test_an_unpublished_native_season_waits_four_days_and_a_broken_one_does_not(
    cle_bal, monkeypatch
):
    from sportsdataverse.errors import NoDataError

    finals, native = cle_bal

    def native_is(result):
        def load(seasons, source):
            assert (seasons, source) == ([2025], "sdv")
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr("sportsdataverse.nfl.load_nfl_pbp", load)

    soon, late = KICKOFF + timedelta(days=1), KICKOFF + timedelta(days=5)
    plays = native.with_columns(complete_pass=pl.col("completion").cast(pl.Float64))
    native_is(plays)
    attach_native_cpoe(finals, 2025, now=late)
    assert not _null(finals[0])
    for missing in (NoDataError("no asset"), plays.clear()):
        native_is(missing)
        attach_native_cpoe(finals, 2025, now=soon)
        assert _null(finals[0])
        with pytest.raises(NativeMatchError):
            attach_native_cpoe(finals, 2025, now=late)
    broken = {
        "cannot be read": OSError("timed out"),
        "no column \\['cp'\\]": plays.drop("cp"),
        "join keys": plays.with_columns(pl.col("play_id").cast(pl.Float64)),
        "duplicate": pl.concat([plays, plays.head(1)]),
    }
    for message, result in broken.items():
        native_is(result)
        with pytest.raises(NativeMatchError, match=message):
            attach_native_cpoe(finals, 2025, now=soon)


@pytest.mark.parametrize(("season", "season_type"), [(2005, 2), (2025, 1)])
def test_seasons_before_2006_and_preseason_are_null_without_a_read(
    cle_bal, monkeypatch, season, season_type
):
    finals, _ = cle_bal
    monkeypatch.setattr(
        native_cpoe, "native_cp", lambda season: pytest.fail("read the native season")
    )
    final = _game(finals[0], "2025_PR1_CLE_BAL", season_type=season_type)
    attach_native_cpoe([final], season)
    assert _null(final)


def test_the_first_season_is_2006_and_the_pro_bowl_is_not_counted(cle_bal):
    finals, native = cle_bal
    pro_bowl = _game(finals[0], None, season_type=3)
    pro_bowl["header"]["competitions"][0]["competitors"] = [
        {"team": {"id": "31"}},
        {"team": {"id": "32"}},
    ]
    game = _game(finals[0], "2025_02_CLE_BAL")
    attach_native_cpoe([game, pro_bowl], 2006, native)
    assert not _null(game)
    assert _null(pro_bowl)


@pytest.mark.parametrize(
    ("season", "n", "found", "scored", "error"),
    [
        (2025, 1000, 985, 887, None),
        (2025, 1000, 984, 984, "98.40% of attempts found their native play, floor 98.50%"),
        (2025, 1000, 1000, 899, "89.90% of found plays have a cp, floor 90%"),
        (2025, 999, 500, 0, None),  # under a week of games
        (2012, 1000, 965, 965, None),
        (2012, 1000, 964, 964, "floor 96.50%"),
    ],
)
def test_the_season_floors(season, n, found, scored, error):
    i = pl.Series("i", range(n))
    matched = pl.DataFrame(
        {"agrees": i < found, "cp": pl.select(pl.when(i < scored).then(0.5)).to_series()}
    )
    if error is None:
        native_cpoe.check_shares(matched, season)
    else:
        with pytest.raises(NativeMatchError, match=error):
            native_cpoe.check_shares(matched, season)


def test_a_box_that_disagrees_with_the_plays_is_nulled_and_four_fail(cle_bal):
    finals, native = cle_bal
    finals[0]["advBoxScore"]["pass"][0]["Att"] += 1
    ids = ["2025_02_CLE_BAL", "2025_02_NYG_DAL", "2025_02_BUF_NYJ", "2025_02_SEA_PIT"]
    season = pl.concat([native.with_columns(game_id=pl.lit(g)) for g in ids])
    games = [_game(finals[0], g) for g in ids]
    attach_native_cpoe(games[:3], 2025, season)
    assert all(_null(g) for g in games[:3])
    with pytest.raises(NativeMatchError, match="disagree on attempts in 4 games"):
        attach_native_cpoe(games, 2025, season)


def test_a_gate_failure_outranks_a_held_dataset(monkeypatch, tmp_path):
    def gate(datasets, season, *, held, **kwargs):
        held.append("adv_passing")
        raise cli.QAGateError("qa")

    monkeypatch.setattr(cli, "build_season", gate)
    args = ["--dataset", "adv_passing", "-s", "2025", "--no-process", "--cache-dir", str(tmp_path)]
    assert cli.main([*args, "--out", str(tmp_path)]) == 1


def test_a_game_missing_one_play_in_ten_is_damaged(cle_bal):
    """95% of the native rows can move a passer 7 points, and the attempts still line up."""
    finals, native = cle_bal
    ids = [
        native_cpoe._play_id(finals[0]["id"], p) for p in finals[0]["plays"] if p["pass_attempt"]
    ]
    cut = native.filter(~pl.col("play_id").is_in(ids[-5:]))  # 72 of 77 found: 93.5%
    attach_native_cpoe(finals, 2025, cut, now=KICKOFF + timedelta(days=1))
    assert {r["CPOE"] for r in finals[0]["advBoxScore"]["pass"]} == {None}
    with pytest.raises(NativeMatchError, match="incomplete for 1 games"):
        attach_native_cpoe(finals, 2025, cut, now=KICKOFF + timedelta(days=5))


def test_a_recent_damaged_game_does_not_count_against_the_season_floors(cle_bal, monkeypatch):
    finals, native = cle_bal
    monkeypatch.setattr(native_cpoe, "MIN_FLOOR_ATTEMPTS", 77)
    monkeypatch.setattr(native_cpoe, "MIN_SEASON_SCORED", 0.85)  # this game alone: 89.6%
    games = [_game(finals[0], "2025_02_CLE_BAL"), _game(finals[0], "2025_03_NYG_DAL", days=7)]
    late = native.with_columns(game_id=pl.lit("2025_03_NYG_DAL"), cp=pl.lit(None, pl.Float64))
    both = pl.concat([native, late])
    attach_native_cpoe(games, 2025, both, now=KICKOFF + timedelta(days=8))
    assert not _null(games[0])
    # the same season with its first game short of the floor: the season check itself still runs
    monkeypatch.setattr(native_cpoe, "MIN_SEASON_SCORED", 0.95)
    with pytest.raises(NativeMatchError, match="have a cp, floor 95%"):
        attach_native_cpoe(games, 2025, both, now=KICKOFF + timedelta(days=8))


def test_a_coincidental_play_id_is_not_a_match():
    """2011_14_OAK_GB: three attempts in four find some play, with another completion as often as not."""
    n = 100
    attempts = pl.DataFrame(
        {
            "i": [0] * n,
            "play_id": range(n),
            "completion": [True, False] * 50,
            "game_id": ["2011_14_OAK_GB"] * n,
        },
        schema_overrides={"play_id": pl.Int64},
    )
    native = attempts.select("game_id", "play_id", cp=pl.lit(0.6), completion=pl.lit(True))
    assert native_cpoe.match_attempts(attempts, native)["cp"].null_count() == n


def test_one_late_game_is_enough_to_need_the_native_season(cle_bal, monkeypatch):
    finals, _ = cle_bal

    def unpublished(season):
        raise native_cpoe.NativeSeasonMissing("not published")

    monkeypatch.setattr(native_cpoe, "native_cp", unpublished)
    games = [_game(finals[0], "2025_02_CLE_BAL"), _game(finals[0], "2025_03_NYG_DAL", days=7)]
    with pytest.raises(NativeMatchError, match="not published"):
        attach_native_cpoe(games, 2025, now=KICKOFF + timedelta(days=8))


@pytest.mark.parametrize("date", [None, "soon", "2025-09-14T17:00"])
def test_a_game_without_a_usable_kickoff_gets_no_grace(cle_bal, date):
    final = cle_bal[0][0] | {"header": {"competitions": [{"date": date}]}}
    assert not native_cpoe._recent(final, KICKOFF + timedelta(hours=1))
