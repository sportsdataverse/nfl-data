"""Real captures from nfl-raw PR 9 and base 837424d9. No network or generated plays."""

import gzip
import json
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build import gate, phi_was, process
from nfl_espn_build.ingest import EspnStore
from nfl_espn_build.reshapers import reshape_pbp
from nfl_team_summaries.paper_index import paper_index_games_table

ROOT = Path(__file__).parent / "fixtures" / "espn_recovery"
STORE = EspnStore(str(ROOT))
EVENT = phi_was.EVENT


def test_recovery(tmp_path):
    summary = STORE.summary(2014, EVENT)
    drives = summary["drives"]["previous"]
    assert len(drives) == 22
    assert sum(len(d["plays"]) for d in drives) == 188  # coin toss excluded
    assert sum(d["isScore"] for d in drives) == 9
    assert drives[9]["end"]["clock"]["displayValue"] == "0:00"
    assert drives[10]["start"]["clock"]["displayValue"] == "15:00"
    assert drives[10]["offensivePlays"] == drives[10]["yards"] == 0
    assert drives[10]["result"] == "FUMBLE"
    assert drives[14]["yards"] == 64
    assert drives[14]["end"]["yardLine"] == 100
    assert drives[-1]["end"]["clock"]["displayValue"] == "0:00"
    # nflverse schedules, 2014 week 16. Washington was a seven-point underdog.
    final = process.build_final(
        summary,
        STORE.plays(2014, EVENT),
        EVENT,
        nflverse_game_id=phi_was.GAME,
        odds_override={
            "gameSpread": 7.0,
            "homeFavorite": False,
            "overUnder": 51.0,
            "gameSpreadAvailable": True,
        },
    )
    assert final["qa"]["ok"] and final["qa"]["n_errors"] == 0
    frame = reshape_pbp(final)
    assert final["playByPlaySource"] == phi_was.SOURCE
    path = process.final_path(tmp_path, 2014, EVENT)
    process.write_final(path, final)
    assert process.final_is_current(path)
    assert process.load_season_finals(tmp_path, 2014)[0]["id"] == EVENT
    assert frame["drive.team.shortDisplayName"].null_count() == 0
    assert "clock.value" not in frame.columns
    # The late-filed play must land in gamebook order while its ESPN keys
    # still join exactly to the captures. No internal sort keys may leak.
    source = {int(p["id"]): int(p["sequenceNumber"]) for p in STORE.plays(2014, EVENT)}
    assert all(source[i] == seq for i, seq in frame.select("id", "sequenceNumber").rows())
    assert all(int(p["id"]) in source for d in final["drives"]["previous"] for p in d["plays"])
    assert all(int(p["play_id"]) in source for p in final["play_participants"])
    at = frame["id"].to_list().index(4005543661960)
    assert frame["id"][at - 1 : at + 2].to_list() == [4005543661873, 4005543661960, 4005543661908]
    catch = frame.row(at, named=True)
    assert (
        catch["clock.displayValue"],
        catch["start.yardsToEndzone"],
        catch["end.yardsToEndzone"],
    ) == ("1:28", 77, 67)
    assert catch["receiver_player_name"] == "Zach Ertz"
    assert frame.height == frame["id"].n_unique() == 184
    assert frame["nflverse_game_id"].unique().to_list() == [phi_was.GAME]
    # Full rushing totals include the end-of-half kneel.
    assert frame.filter(pl.col("rush")).group_by("pos_team").agg(
        pl.len(), pl.col("yds_rushed").sum()
    ).sort("pos_team").rows() == [(21, 31, 134), (28, 29, 100)]
    games = paper_index_games_table(
        frame.rename({"pos_team": "pos_team_id"}).with_columns(
            pl.col("pos_team_id", "game_id", "homeTeamId", "awayTeamId").cast(pl.Int64)
        ),
        2014,
    ).sort("team_id")
    assert games.select("team_id", "won").rows() == [(21, False), (28, True)]
    # Offline replay of the captured Core page, matched on the other 15 games that week. It was 0.25728 while
    # the eight scores whose text has the snap clock started at ESPN's end clock (sportsdataverse-py #2165).
    assert games["paper_share"].to_list() == pytest.approx(
        [0.2573608367980275, 0.7426391632019725], abs=1e-9, rel=0
    )


def test_coverage():
    assert gate.expected_games(ROOT, 2014) == ({EVENT}, 0, 0)
    postponed = STORE.summary(2014, 400554331)
    assert not process.summary_has_box_score(postponed)
    giants = STORE.summary(2005, 250919018)
    assert process.summary_has_box_score(giants)
    assert not process.summary_has_play_text(giants)
    assert not STORE.plays(2005, 250919018)


def test_missing_recovery_fails_closed(tmp_path):
    # Copy the real site summary alone, without its companion archive.
    src = Path("raw/2014/400554366.json.gz")
    (tmp_path / src).parent.mkdir(parents=True)
    (tmp_path / src).write_bytes((ROOT / src).read_bytes())
    with pytest.raises(ValueError, match="Core plays"):
        EspnStore(str(tmp_path)).summary(2014, EVENT)


def test_wrong_participants_rejected():
    def read(path):
        return json.loads(gzip.decompress((ROOT / path).read_bytes()))

    with pytest.raises(ValueError, match="participant IDs"):
        phi_was.recover(
            read("raw/2014/400554366.json.gz"),
            read("recovery/2014/400554366.json.gz"),
            json.loads((ROOT / "recovery/2014/400554366.drives.json").read_bytes()),
            STORE.plays(2005, 250919018),
        )


def test_box_only_cache_cannot_bypass_recovery(tmp_path):
    raw = json.loads(gzip.decompress((ROOT / "raw/2014/400554366.json.gz").read_bytes()))
    old = process.build_final(raw, None, EVENT, box_only=True)
    path = process.final_path(tmp_path, 2014, EVENT)
    process.write_final(path, old)
    assert not process.final_is_current(path)
    with pytest.raises(ValueError, match="stale recovery source"):
        process.load_season_finals(tmp_path, 2014)


def test_single_participant_snapshot(monkeypatch):
    reads = []
    read = EspnStore._read

    def record(store, rel):
        reads.append(rel)
        return read(store, rel)

    monkeypatch.setattr(EspnStore, "_read", record)
    store = EspnStore(str(ROOT))
    store.summary(2014, EVENT)
    assert len(store.plays(2014, EVENT)) == 189
    assert reads.count("plays/2014/400554366.json.gz") == 1
