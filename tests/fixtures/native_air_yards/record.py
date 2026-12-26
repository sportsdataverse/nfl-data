"""Record the real games of ``tests/test_native_air_yards.py`` from the published release files.

Run from the repo root: ``python tests/fixtures/native_air_yards/record.py`` (recorded 2026-12-26). ``finals.json.gz``
holds each game in the cached final's shape: the play fields the module reads, from ``espn_nfl_pbp``, and the
air-yards columns of its two boxes, from ``espn_nfl_adv_passing`` / ``espn_nfl_adv_receiving``. ``pos_team`` is the team
id, as in a final (the published files keep it as ``pos_team_id``). ``native.parquet`` is the same games' throws from
``nfl_model_pbp``, read as the module reads them, with the passer to check the match against.
``season_excerpt.parquet`` is every play of 2025_02_CLE_BAL there, the kicks, runs and sacks too, in the columns the
module asks for.

The release files were read as they stood before the December 26-27, 2026 rebuild, which fills their air yards from
``nfl_model_pbp``. Recorded again from the rebuilt files, ``finals.json.gz`` would already hold the numbers the tests
expect the module to add, so don't rerun this against them.

* 2025_02_CLE_BAL: ESPN's plays carry air yards on completions.
* 2011_10_BUF_DAL: none, as in every season before 2025.
* 2011_09_BAL_PIT, 2009_17_NYG_MIN: the ESPN event ids do not end in GSIS play ids.
* 2008_02_PHI_DAL: nor here, and ESPN's plays are out of order.
* 2012_04_OAK_DEN: play ids, but ESPN flags the wrong throws as complete.
* 2009_13_TB_CAR: ESPN and the NFL disagree on one of Antonio Bryant's catches.
* 2007_15_IND_OAK: the NFL charted under half of its throws.
* 2026_PRE1_DET_CIN: a 2026 preseason game, not in the native season.
"""

import gzip
import io
import json
import urllib.request
from pathlib import Path

import polars as pl

HERE = Path(__file__).parent
BASE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download"
GAMES = {
    2007: ["2007_15_IND_OAK"],
    2008: ["2008_02_PHI_DAL"],
    2009: ["2009_13_TB_CAR", "2009_17_NYG_MIN"],
    2011: ["2011_09_BAL_PIT", "2011_10_BUF_DAL"],
    2012: ["2012_04_OAK_DEN"],
    2025: ["2025_02_CLE_BAL"],
    2026: ["2026_PRE1_DET_CIN"],
}
PLAY = ["id", "pass", "scrimmage_play", "pass_attempt", "completion", "yds_receiving", "period"]
PLAY += ["start.down", "start.distance", "start.yardsToEndzone"]
PLAY += ["air_yards", "yards_after_catch", "air_yardsToEndzone"]
PLAY += [f"{r}_player_{k}" for r in ("passer", "rusher", "receiver") for k in ("id", "name")]
BOX = ["AirYds", "aDOT", "CompAirYds", "YAC", "AirYdsPct"]
NATIVE = ["game_id", "play_id", "qtr", "down", "ydstogo", "yardline_100", "air_yards"]
NATIVE += ["yards_after_catch", "receiving_yards", "passer_player_name"]


def read(tag: str, name: str) -> pl.DataFrame:
    with urllib.request.urlopen(f"{BASE}/{tag}/{name}") as fh:
        return pl.read_parquet(io.BytesIO(fh.read()))


def team_id(df: pl.DataFrame) -> pl.DataFrame:
    return df.drop("pos_team").rename({"pos_team_id": "pos_team"})


finals, natives = [], []
for season, games in GAMES.items():
    pbp = team_id(read("espn_nfl_pbp", f"play_by_play_{season}.parquet"))
    boxes = {
        "pass": ("passer", team_id(read("espn_nfl_adv_passing", f"adv_passing_{season}.parquet"))),
        "receiver": (
            "receiver",
            team_id(read("espn_nfl_adv_receiving", f"adv_receiving_{season}.parquet")),
        ),
    }
    for game in games:
        plays = pbp.filter(pl.col("nflverse_game_id") == game)
        first = plays.row(0, named=True)
        event = pl.col("game_id") == first["game_id"]
        finals.append(
            {"id": first["game_id"], "season": season}
            | {k: first[k] for k in ("season_type", "week", "nflverse_game_id")}
            | {"plays": plays.select(*PLAY, "pos_team").to_dicts()}
            | {
                "advBoxScore": {
                    box: df.filter(event)
                    .select("pos_team", f"{player}_player_name", *BOX)
                    .to_dicts()
                    for box, (player, df) in boxes.items()
                }
            }
            # the module reads the kickoff only to tell a game of the last four days from an older one
            | {"header": {"competitions": [{"date": f"{season}-09-01T17:00Z"}]}}
        )
    native = read("nfl_model_pbp", f"model_pbp_{season}.parquet")
    if season == 2025:
        read_by_module = [c for c in NATIVE if c != "passer_player_name"]
        native.filter(pl.col("game_id").is_in(games)).select(
            *read_by_module, "cp", "complete_pass", "pass_attempt", "sack"
        ).write_parquet(HERE / "season_excerpt.parquet")
    natives.append(
        native.filter(
            pl.col("game_id").is_in(games) & (pl.col("pass_attempt") == 1) & (pl.col("sack") == 0)
        ).select(*NATIVE, completion=pl.col("complete_pass") == 1)
    )
with gzip.GzipFile(HERE / "finals.json.gz", "wb", mtime=0) as fh:
    fh.write(json.dumps(finals).encode())
pl.concat(natives, how="vertical_relaxed").write_parquet(HERE / "native.parquet")
