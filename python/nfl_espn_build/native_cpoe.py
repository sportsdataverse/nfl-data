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

#: share of the found plays that must carry a ``cp``: 92.3 in 2006, at least 95.2 in every other season
MIN_SEASON_SCORED = 0.9

#: the season floors start at this many attempts, about a week of games; one game can miss them by chance
MIN_FLOOR_ATTEMPTS = 1000

#: games whose box and plays disagree on a passer's attempts; none does in 2006-2026. One is nulled and
#: logged, more mean the box groups differently than this module
MAX_BAD_GAMES = 3

#: the passing-box columns this module owns, and their types in every season's file
COLUMNS = {"xComp": pl.Float64, "xCompPct": pl.Float64, "CPOE": pl.Float64, "CPOE_att": pl.Int64}


NAME_KEYS = ("passer_player_name", "game_id")


#: a passer who only took sacks
NO_ATTEMPTS = {"att": 0, "xComp": None, "xCompPct": None, "CPOE": None, "CPOE_att": 0}


class NativeMatchError(RuntimeError):
    """The native season is unreadable or behind, or too few ESPN attempts were scored from it."""


def native_cp(season: int) -> pl.DataFrame:
    """``game_id`` / ``play_id`` / ``cp`` / ``completion`` of the native season, one row per play."""
    from sportsdataverse.nfl import load_nfl_pbp

    try:
        df = load_nfl_pbp([int(season)], source="sdv")
    except Exception as exc:
        raise NativeMatchError(f"nfl_model_pbp {season} cannot be read: {exc}") from exc
    if not df.height:
        raise NativeMatchError(f"nfl_model_pbp {season}: no rows")
    if gone := {"game_id", "play_id", "cp", "complete_pass"} - set(df.columns):
        raise NativeMatchError(f"nfl_model_pbp {season}: no column {sorted(gone)}")
    return df.select("game_id", "play_id", "cp", completion=pl.col("complete_pass") == 1)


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
    schema = {"i": pl.Int64, "play_id": pl.Int64, "completion": pl.Boolean, "pos_team": pl.Int64}
    return (
        pl.concat(frames)
        if frames
        else pl.DataFrame(schema=schema | dict.fromkeys(NAME_KEYS, pl.String))
    )


def match_attempts(attempts: pl.DataFrame, native: pl.DataFrame) -> pl.DataFrame:
    """Each attempt with its native ``cp``.

    ``matched``: the play exists and both feeds agree on the completion (99.6% or more of every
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


def _week(final: dict[str, Any]) -> tuple[int, int]:
    return int(final.get("season_type") or 0), int(final.get("week") or 0)


def counted_games(finals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The regular-season and postseason games: the native season holds no preseason and no Pro Bowl."""
    from nfl_espn_build.build import is_exhibition

    return [f for f in finals if _week(f)[0] in (2, 3) and not is_exhibition(f)]


def check_games(games: list[dict[str, Any]], have: set[str], season: int) -> None:
    """Raise when a game before ESPN's newest week has no native plays, or no nflverse id.

    The week is ESPN's, not the native season's: a stalled native feed must not set its own deadline.
    The newest week may wait, and the next build scores it.
    """
    newest = max(map(_week, games))
    out = [f for f in games if f.get("nflverse_game_id") not in have]
    late = [f.get("nflverse_game_id") or f["id"] for f in out if _week(f) < newest]
    if late:
        raise NativeMatchError(
            f"nfl_model_pbp {season} has no plays for {len(late)} earlier games: {late[:5]}"
        )
    if out:
        log.warning(
            "season %s: no native plays yet for %d games of the newest week; CPOE is null there",
            season,
            len(out),
        )


def check_shares(matched: pl.DataFrame, season: int) -> None:
    """Raise when too few of the season's attempts found their play, or too few of those carry a ``cp``."""
    found, n = int(matched["matched"].sum()), matched.height
    scored = matched.filter(pl.col("matched") & pl.col("cp").is_not_null()).height
    log.info(
        "season %s: %d ESPN attempts, %d found their native play, %d scored",
        season,
        n,
        found,
        scored,
    )
    if n < MIN_FLOOR_ATTEMPTS:
        return
    floor = MIN_SEASON_MATCH_BY_SEASON.get(season, MIN_SEASON_MATCH)
    if found / n < floor:
        raise NativeMatchError(
            f"season {season}: {found / n:.2%} of attempts found their native play, floor {floor:.2%}"
        )
    if scored / found < MIN_SEASON_SCORED:
        raise NativeMatchError(
            f"season {season}: {scored / found:.2%} of found plays have a cp, floor {MIN_SEASON_SCORED:.0%}"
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
    for final in finals:
        for row in _pass_box(final):
            row.update(dict.fromkeys(COLUMNS))
    games = counted_games(finals)
    if season < FIRST_SEASON or not games:
        return
    try:
        native = _checked(native_cp(season) if native is None else native, season)
    except NativeMatchError as exc:
        if len(set(map(_week, games))) > 1:
            raise
        log.warning("season %s: %s; CPOE is null in its first week", season, exc)
        return
    have = set(native["game_id"].unique())
    check_games(games, have, season)
    games = [f for f in games if f.get("nflverse_game_id") in have]
    matched = match_attempts(attempts_frame(games), native)
    check_shares(matched, season)
    rows, bad = cpoe_rows(matched), []
    for i, final in enumerate(games):
        box = _pass_box(final)
        got = [rows.get((i, r["pos_team"], r["passer_player_name"]), NO_ATTEMPTS) for r in box]
        if [g["att"] for g in got] != [int(r.get("Att") or 0) for r in box]:
            bad.append(final["id"])
            continue
        for row, g in zip(box, got, strict=True):
            row.update({c: g[c] for c in COLUMNS})
    if bad:
        log.error(
            "season %s: box and plays disagree on a passer's attempts in %s; CPOE is null there",
            season,
            bad[:10],
        )
    if len(bad) > MAX_BAD_GAMES:
        raise NativeMatchError(
            f"season {season}: box and plays disagree on attempts in {len(bad)} games: {bad[:5]}"
        )


def _pass_box(final: dict[str, Any]) -> list[dict[str, Any]]:
    return (final.get("advBoxScore") or {}).get("pass") or []


def typed(df: pl.DataFrame) -> pl.DataFrame:
    """*df* with ``COLUMNS`` in their own types: a season without CPOE would write all-null columns."""
    return df.with_columns(pl.col(c).cast(t) for c, t in COLUMNS.items() if c in df.columns)
