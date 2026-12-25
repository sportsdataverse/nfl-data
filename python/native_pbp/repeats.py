"""The season builders, without the plays the feed lists twice.

``2011_13_DET_NO`` comes with its second quarter entered twice: 47 entries from late in the first quarter on
(45 plays and two New Orleans timeouts) have a second copy under another ``playId``, so its touchdowns count
twice and the game ends 45-24 instead of 31-17. Nothing in the payload marks a copy, and the two wordings differ, so the ids are listed here. It is the
only game of 1999-2026 whose plays do not add up to its final score (checked 2026-12-24).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import polars as pl

from native_pbp import build, playstats

#: game id -> the ``playId`` of every second copy
REPEATED_PLAYS = {
    "2011_13_DET_NO": frozenset(
        # fmt: off
        [
            665, 686, 716, 737, 765, 786, 807, 842, 866, 889, 913, 939, 972, 996, 1017, 1041, 1081, 1102, 1126,
            1152, 1169, 1185, 1199, 1221, 1240, 1264, 1292, 1313, 1335, 1360, 1381, 1401, 1417, 1448, 1472, 1496,
            1520, 1541, 1565, 1586, 1610, 1631, 1655, 1672, 1688,
            955, 1431,  # the timeouts
        ]
        # fmt: on
    ),
}

#: game id -> how many plays its payload had when the list was read
FEED_PLAYS = {"2011_13_DET_NO": 230}


def without_repeats(game: dict, game_id: str) -> dict:
    """The payload of one game without the plays :data:`REPEATED_PLAYS` lists for it.

    Raises:
        ValueError: a listed play is gone from the payload, or its number of plays moved: the feed changed (a
            repair may have kept the copies and deleted the originals), so the list has to be read again.
    """
    drop = REPEATED_PLAYS[game_id]
    chart = game["driveChart"]
    if gone := drop - {p["playId"] for p in chart["plays"]}:
        raise ValueError(f"{game_id}: listed repeated plays {sorted(gone)} are not in the feed any more")
    if len(chart["plays"]) != FEED_PLAYS[game_id]:
        raise ValueError(f"{game_id}: the feed has {len(chart['plays'])} plays, it had {FEED_PLAYS[game_id]}")
    return {**game, "driveChart": {**chart, "plays": [p for p in chart["plays"] if p["playId"] not in drop]}}


def _rebuild(
    df: pl.DataFrame, raw_dir: str | Path, build_game: Callable[[dict, str], pl.DataFrame]
) -> pl.DataFrame:
    """*df*, a season frame, with each game of :data:`REPEATED_PLAYS` in it built again without its copies."""
    if not df.height:
        return df
    for game_id in REPEATED_PLAYS.keys() & set(df["game_id"]):
        path = Path(raw_dir, game_id[:4], f"{game_id}.json")
        game = without_repeats(json.loads(path.read_text(encoding="utf-8")), game_id)
        others = df.filter(pl.col("game_id") != game_id)
        # the season builders order games by id
        df = pl.concat([others, build_game(game, game_id)], how="diagonal_relaxed").sort(
            "game_id", maintain_order=True
        )
    return df


def build_season(season, raw_dir="nfl/raw", *, schedule_lookup=None, game_ids=None) -> pl.DataFrame:
    """The library's ``build_season``, with every play once."""

    def build_game(game, game_id):
        meta = (schedule_lookup or {}).get(game_id, {})
        return build.build_pbp(
            game, game_id=game_id, **{k: meta.get(k) for k in ("roof", "spread_line", "total_line")}
        )

    df = build.build_season(season, raw_dir, schedule_lookup=schedule_lookup, game_ids=game_ids)
    return _rebuild(df, raw_dir, build_game)


def build_playstats_season(season, raw_dir="nfl/raw", *, game_ids=None) -> pl.DataFrame:
    """The library's ``build_playstats_season``, with every play once."""
    df = playstats.build_playstats_season(season, raw_dir, game_ids=game_ids)
    return _rebuild(df, raw_dir, lambda game, game_id: playstats.build_playstats_frame(game, game_id=game_id))
