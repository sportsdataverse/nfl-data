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


def test_recovery():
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
    assert "clock.value" not in frame.columns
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
    # Offline replay of the captured Core page, matched on the other 15 games that week.
    assert games["paper_share"].to_list() == pytest.approx(
        [0.26219511007507723, 0.7378048899249228], abs=1e-9, rel=0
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
