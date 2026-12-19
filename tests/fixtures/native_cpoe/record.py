"""Record the four real games of ``tests/test_native_cpoe.py``.

Run from the repo root with an ESPN finals cache: ``python tests/fixtures/native_cpoe/record.py <cache_dir>``
(2011 and 2025 recorded 2026-12-16, 2014 recorded 2026-12-18). Kept: each final's ids and passing box, the play fields the join reads, and the same
games' ``nfl_model_pbp`` rows.

* 401772726, CLE @ BAL 2025: Dillon Gabriel went 3 for 3, the case ESPN's own numbers got wrong.
* 2011_09_BAL_PIT: its ESPN event ids do not end in GSIS play ids.
* 2011_10_BUF_DAL: the same season, with ids that do.
* 2014_09_OAK_SEA: incomplete native coverage despite two passers above the individual floor.
"""

import gzip
import json
import sys
from pathlib import Path

import polars as pl
from sportsdataverse.nfl import load_nfl_pbp

HERE = Path(__file__).parent
GAMES = {
    2014: {"2014_09_OAK_SEA"},
    2025: {"2025_02_CLE_BAL"},
    2011: {"2011_09_BAL_PIT", "2011_10_BUF_DAL"},
}
PLAY = ["id", "pass", "scrimmage_play", "pass_attempt", "completion", "pos_team"]
PLAY += [f"{r}_player_{k}" for r in ("passer", "rusher", "receiver") for k in ("id", "name")]

for season, games in GAMES.items():
    finals = []
    for path in sorted((Path(sys.argv[1]) / str(season)).glob("*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            final = json.load(fh)
        if final.get("nflverse_game_id") not in games:
            continue
        finals.append(
            {k: final[k] for k in ("id", "season", "season_type", "week", "nflverse_game_id")}
            | {"plays": [{k: p.get(k) for k in PLAY} for p in final["plays"]]}
            | {"advBoxScore": {"pass": final["advBoxScore"]["pass"]}}
            | {"header": {"competitions": [{"date": final["header"]["competitions"][0]["date"]}]}}
        )
    assert {f["nflverse_game_id"] for f in finals} == games
    with gzip.GzipFile(HERE / f"finals_{season}.json.gz", "wb", mtime=0) as fh:
        fh.write(json.dumps(finals).encode())
    native = load_nfl_pbp([season], source="sdv").filter(pl.col("game_id").is_in(list(games)))
    native.select(
        "game_id", "play_id", "cp", completion=pl.col("complete_pass") == 1
    ).write_parquet(HERE / f"native_{season}.parquet")
