"""Reviewed kickoff and try inputs. See tests/fixtures/wp_1999.md."""

from __future__ import annotations

import polars as pl

# The first row of each nflverse backfill has no pre-kick score.
_OPENERS = {
    "1999_15_ATL_TEN": 34,
    "1999_15_DET_CHI": 34,
    "1999_15_JAX_CLE": 34,
    "1999_15_NYJ_DAL": 34,
    "1999_15_SEA_DEN": 34,
    "1999_21_STL_TEN": 35,
}
_TRY = "1999_07_SF_MIN"
# Placeholder, subsequent live kickoff and receiving team.
_BLANK_KICKS = {
    "1999_11_NYG_WAS": (638, 648, "NYG"),
    "2006_12_ARI_MIN": (1905, 1915, "ARI"),
}
_TARGETS = {**_OPENERS, _TRY: 913, **{game: ids[0] for game, ids in _BLANK_KICKS.items()}}
_SCORES = ("posteam_score", "defteam_score", "score_differential")
_CONTEXT = (
    "posteam",
    "defteam",
    "posteam_type",
    "home",
    "posteam_timeouts_remaining",
    "defteam_timeouts_remaining",
    *_SCORES,
)


def _check(condition: bool, game: str) -> None:
    if not condition:
        raise ValueError(f"Review changed WP inputs for {game} play {_TARGETS[game]}")


def _repair(row: dict, following: dict, first: bool) -> None:
    game = row["game_id"]
    _check(row["down"] is None and following["game_id"] == game, game)
    if game in _OPENERS:
        _check(
            first
            and row["game_seconds_remaining"] == 3600
            and row["kickoff_attempt"] == 1
            and row["play_type"] == "kickoff"
            and row["total_home_score"] == row["total_away_score"] == 0
            and row["score_differential_post"] == following["score_differential"] == 0
            and all(row[c] is None for c in _SCORES),
            game,
        )
        row.update(dict.fromkeys(_SCORES, 0))
        return

    # Keep both feed keys. These events consume no time and change no score.
    # Use the next live pre-play context so WP and its running totals are
    # derived together, including the retry recognized from the penalty text.
    _check(
        row["game_seconds_remaining"] == following["game_seconds_remaining"]
        and following["down"] is None
        and following["posteam"] == row["away_team"]
        and following["defteam"] == row["home_team"]
        and all(following[c] is not None for c in _CONTEXT)
        and following["posteam_score"] == row["total_away_score"]
        and following["defteam_score"] == row["total_home_score"]
        and following["score_differential"] == row["total_away_score"] - row["total_home_score"],
        game,
    )
    if game == _TRY:
        _check(
            row["shield_play_type"] == "XP_KICK"
            and row["extra_point_attempt"] == 0
            and row["posteam"] is None
            and row["yrdln"] == "MIN 2"
            and row["penalty"] == 1
            and "No Play" in (row["desc"] or "")
            and following["play_id"] == 929
            and following["extra_point_attempt"] == 1
            and following["posteam"] == "SF",
            game,
        )
        row["yardline_100"] = 2  # Preserve the original spot, not the retry's.
    else:
        _, kickoff_id, receiver = _BLANK_KICKS[game]
        _check(
            row["shield_play_type"] == "FREE_KICK"
            and row["kickoff_attempt"] == 0
            and row["desc"] is None
            and row["penalty"] == 0
            and following["play_id"] == kickoff_id
            and following["kickoff_attempt"] == 1
            and following["posteam"] == receiver,
            game,
        )
        row["yardline_100"] = following["yardline_100"]
    row["play_type"] = "no_play"
    for column in _CONTEXT:
        row[column] = following[column]
    for column in _SCORES:
        row[f"{column}_post"] = following[column]


def repair_wp_inputs(df: pl.DataFrame) -> pl.DataFrame:
    """Repair only reviewed games present in this build, before enrichment."""
    if df.is_empty():
        return df
    selected = df.with_row_index().filter(pl.col("game_id").is_in(list(_TARGETS)))
    if selected.is_empty():
        return df

    patches = []
    for (game,), plays in selected.group_by("game_id", maintain_order=True):
        target = plays.filter(pl.col("play_id") == _TARGETS[game])
        _check(target.height == 1, game)
        row = target.row(0, named=True)
        index = row["index"]
        _check(index + 1 < df.height, game)
        _repair(row, df.row(index + 1, named=True), index == plays["index"][0])
        patches.append(row)

    columns = [
        "game_id",
        "play_id",
        "play_type",
        "yardline_100",
        *_CONTEXT,
        *(f"{c}_post" for c in _SCORES),
    ]
    changes = pl.DataFrame(patches, schema={c: df.schema[c] for c in columns})
    return df.update(changes, on=["game_id", "play_id"])
