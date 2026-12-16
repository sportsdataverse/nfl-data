"""Completion probability over expected for the ESPN passing box, from our own play-by-play.

ESPN gives air yards only on completions, so ``create_box_score`` cannot score a passer's misses
and leaves ``xComp`` / ``xCompPct`` / ``CPOE`` null. The native play-by-play (``nfl_model_pbp``)
carries a completion probability (``cp``) for every pass nflfastR scores, from 2006, and an ESPN
event id is the game id followed by the GSIS ``play_id``. So each ESPN attempt takes its ``cp``
from the native row of the same play.

Runs at build time over the cached finals, like ``attach_crosswalk``: a game whose native plays
arrive a day late is scored by the next build, without reprocessing it.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

import polars as pl

log = logging.getLogger("nfl_espn_build")

#: the first season with air yards, so with a native ``cp``
FIRST_SEASON = 2006

#: a passer's CPOE needs this share of the box's attempts scored. Of the 11,620 passer-games of ten
#: or more attempts in 2006-2026, 10 fall between 0.5 and 0.7. Above, the gaps are passes nflfastR
#: does not score (throwaways); below, 46 of the 56 have no scored attempt at all: games with other
#: event ids, and games the 2006 feed gives no air yards for.
MIN_COVERAGE = 0.7

#: a game whose attempts mostly miss has event ids that are not GSIS play ids (2011_09_BAL_PIT),
#: and its few hits are coincidences
MIN_GAME_MATCH = 0.5

#: share of a season's attempts that must find their play. Measured 2006-2026: 96.7 in 2012
#: (eight games with other ids), at least 98.8 in every other season, 99.8 or more from 2015.
MIN_SEASON_MATCH = 0.985
MIN_SEASON_MATCH_BY_SEASON = {2012: 0.965}

COLUMNS = ("xComp", "xCompPct", "CPOE", "CPOE_att")


class NativeMatchError(RuntimeError):
    """The native season is unreadable, or too few ESPN attempts found their play in it."""


def native_cp(season: int) -> pl.DataFrame:
    """``game_id`` / ``play_id`` / ``cp`` / ``completion`` of the native season, one row per play."""
    from sportsdataverse.nfl import load_nfl_pbp

    try:
        df = load_nfl_pbp([int(season)], source="sdv")
    except Exception as exc:
        raise NativeMatchError(f"nfl_model_pbp {season} cannot be read: {exc}") from exc
    if not df.height:
        raise NativeMatchError(f"nfl_model_pbp {season}: no rows")
    return _checked(
        df.select("game_id", "play_id", "cp", completion=pl.col("complete_pass") == 1), season
    )


def _checked(df: pl.DataFrame, season: int) -> pl.DataFrame:
    if df.schema["game_id"] != pl.String or not df.schema["play_id"].is_integer():
        raise NativeMatchError(
            f"nfl_model_pbp {season}: join keys are {df.schema['game_id']} / {df.schema['play_id']}"
        )
    if df.select(pl.struct("game_id", "play_id").is_duplicated().any()).item():
        raise NativeMatchError(f"nfl_model_pbp {season}: duplicate (game_id, play_id)")
    return df


def _play_id(event_id: int, play: dict[str, Any]) -> int | None:
    """The GSIS play id inside an ESPN event id: ``401772849123`` in game ``401772849`` is play 123."""
    raw, game = str(play.get("id") or ""), str(event_id)
    tail = raw[len(game) :] if raw.startswith(game) else ""
    return int(tail) if tail.isdigit() else None


def attempts_frame(finals: list[dict[str, Any]]) -> pl.DataFrame:
    """The passing box's attempts, one row each, under the box's own passer names."""
    from sportsdataverse.football.box import _one_name_per_player

    frames = []
    for i, final in enumerate(finals):
        plays = [p for p in final.get("plays") or [] if p.get("pass") and p.get("scrimmage_play")]
        if not plays or not final.get("nflverse_game_id"):
            continue
        roles = [
            f"{r}_player_{k}" for r in ("passer", "rusher", "receiver") for k in ("id", "name")
        ]
        # names are chosen over the whole game, as the box does
        named = _one_name_per_player(
            pl.DataFrame(
                [
                    {"i": i, "play_id": _play_id(final["id"], p), "n": n}
                    | {
                        c: p.get(c)
                        for c in (
                            *roles,
                            "pos_team",
                            "pass",
                            "scrimmage_play",
                            "pass_attempt",
                            "completion",
                        )
                    }
                    for n, p in enumerate(final["plays"])
                ],
                schema={"i": pl.Int64, "play_id": pl.Int64, "n": pl.Int64}
                | {c: pl.String if c.endswith("_name") else pl.Int64 for c in roles}
                | {"pos_team": pl.Int64}
                | dict.fromkeys(
                    ("pass", "scrimmage_play", "pass_attempt", "completion"), pl.Boolean
                ),
                strict=False,
            )
        )
        frames.append(
            named.filter(pl.col("pass") & pl.col("scrimmage_play") & pl.col("pass_attempt")).select(
                "i",
                "play_id",
                "completion",
                "pos_team",
                "passer_player_name",
                game_id=pl.lit(str(final["nflverse_game_id"])),
            )
        )
    return pl.concat(frames) if frames else pl.DataFrame()


def match_attempts(attempts: pl.DataFrame, native: pl.DataFrame) -> pl.DataFrame:
    """Each attempt with its native ``cp``.

    ``matched``: the play exists and both feeds agree on the completion (99.7% or more of every
    season's found plays; a disagreement is a wrong play).
    """
    keys = ["game_id", "play_id"]
    if [attempts.schema[k] for k in keys] != [pl.String, pl.Int64]:
        raise NativeMatchError(f"ESPN join keys are {[attempts.schema[k] for k in keys]}")
    right = native.with_columns(pl.col("play_id").cast(pl.Int64)).rename(
        {"completion": "native_completion"}
    )
    out = attempts.join(
        right, on=keys, how="left", maintain_order="left", validate="m:1"
    ).with_columns(matched=(pl.col("completion") == pl.col("native_completion")).fill_null(False))
    usable = pl.col("matched") & (pl.col("matched").mean().over("i") >= MIN_GAME_MATCH)
    return out.with_columns(cp=pl.when(usable).then(pl.col("cp")))


def check_match(matched: pl.DataFrame, native: pl.DataFrame, season: int) -> None:
    """Raise when too few of the season's attempts found their play.

    Games the native season has not reached yet (the newest week only) and games it never covers
    (preseason) don't count; a game missing from an earlier week does.
    """
    have = set(native["game_id"].unique())
    week = {g: int(w) for g in have if (w := g.split("_")[1]).isdigit()}
    newest = max(week.values(), default=0)
    waiting, missing = [], []
    for g in matched["game_id"].unique(maintain_order=True).to_list():
        w = g.split("_")[1]
        if g in have or not w.isdigit():
            continue
        (waiting if int(w) >= newest else missing).append(g)
    if missing:
        raise NativeMatchError(
            f"nfl_model_pbp {season} has no plays for {len(missing)} earlier games: {missing[:5]}"
        )
    if waiting:
        log.warning("season %s: no native plays yet for %s; CPOE stays null there", season, waiting)
    scored = matched.filter(pl.col("game_id").is_in(list(have)))
    if not scored.height:
        raise NativeMatchError(f"nfl_model_pbp {season}: none of the ESPN games is in it")
    share, floor = (
        scored["matched"].mean(),
        MIN_SEASON_MATCH_BY_SEASON.get(season, MIN_SEASON_MATCH),
    )
    log.info(
        "season %s: %.2f%% of %d ESPN attempts found their native play",
        season,
        100 * share,
        scored.height,
    )
    if share < floor:
        raise NativeMatchError(
            f"season {season}: {share:.2%} of ESPN attempts found their native play, floor {floor:.2%}"
        )


def cpoe_rows(matched: pl.DataFrame) -> dict[tuple[int, int, str | None], dict[str, Any]]:
    """``{(final index, pos_team, passer): box fields}``, averaged over the scored attempts only."""
    scored = pl.col("cp").is_not_null()
    enough = pl.col("CPOE_att") / pl.col("att") >= MIN_COVERAGE
    df = (
        matched.group_by("i", "pos_team", "passer_player_name")
        .agg(
            att=pl.len(),
            CPOE_att=scored.sum().cast(pl.Int64),
            xComp=pl.col("cp").sum(),
            comp=pl.col("completion").filter(scored).sum(),
        )
        .with_columns(xComp=pl.when(enough).then(pl.col("xComp")))
        .with_columns(xCompPct=pl.col("xComp") / pl.col("CPOE_att"))
        .with_columns(CPOE=pl.col("comp") / pl.col("CPOE_att") - pl.col("xCompPct"))
    )
    return {
        (r["i"], r["pos_team"], r["passer_player_name"]): {"att": r["att"]}
        | {c: r[c] for c in COLUMNS}
        for r in df.iter_rows(named=True)
    }


def attach_native_cpoe(
    finals: list[dict[str, Any]], season: int, native: pl.DataFrame | None = None
) -> None:
    """Overwrite ``COLUMNS`` in every final's passing box, in place; null where nothing can be scored."""
    boxes = [((f.get("advBoxScore") or {}).get("pass") or []) for f in finals]
    rows: dict[tuple[int, int, str | None], dict[str, Any]] = {}
    covered: dict[int, bool] = defaultdict(bool)
    if season >= FIRST_SEASON and any(boxes):
        native = native_cp(season) if native is None else _checked(native, season)
        matched = match_attempts(attempts_frame(finals), native)
        check_match(matched, native, season)
        rows = cpoe_rows(matched)
        have = set(native["game_id"].unique())
        covered.update({i: f.get("nflverse_game_id") in have for i, f in enumerate(finals)})
    for i, box in enumerate(boxes):
        for row in box:
            got = rows.get((i, row["pos_team"], row["passer_player_name"]))
            att = int(row.get("Att") or 0)
            if got is not None and got["att"] != att:
                raise NativeMatchError(
                    f"game {finals[i]['id']} {row['passer_player_name']}: box {att} attempts, plays {got['att']}"
                )
            row.update({c: got[c] if got and covered[i] else None for c in COLUMNS})
            if covered[i] and not att:
                row["CPOE_att"] = 0
