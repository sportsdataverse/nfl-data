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
from datetime import UTC, datetime, timedelta
from typing import Any

import polars as pl

log = logging.getLogger("nfl_espn_build")

#: the first season with air yards, so with a native ``cp``
FIRST_SEASON = 2006

#: a passer's CPOE needs this share of the box's attempts scored. Of the 11,620 passer-games of ten
#: or more attempts in 2006-2026, 9 fall between 0.5 and 0.7. Above, the gaps are passes nflfastR
#: does not score (throwaways); below, 52 of the 60 have no scored attempt at all.
MIN_COVERAGE = 0.7

#: a game lines up when this share of its attempts find a play with the same completion. Of 5,608 games
#: in 2006-2026, 19 fall below, all in 2008-2014 and most with event ids that are not GSIS play ids, and
#: none between 0.85 and 0.9. In a game that lines up, every found play is the same play.
MIN_GAME_MATCH = 0.9

#: a game that lines up finds at least this share of its attempts (96% or more in 2006-2026); under it the
#: native feed is cut short, and the passes it still has give a wrong average
MIN_GAME_FOUND = 0.95

#: a game's native feed has its ``cp`` when this share of the found plays carries one
MIN_GAME_SCORED = 0.5

#: games under either line above, by season; they stay null. The 2006-2007 ones have few or no air yards
#: (Kansas City's home games of 2006 among them). Any more is a damaged native season.
KNOWN_BAD_GAMES = {2006: 8, 2007: 1, 2008: 1, 2009: 1, 2010: 1, 2011: 3, 2012: 9, 2013: 3, 2014: 1}

#: days after kickoff by which a game's native plays must be there: the native build runs daily
GRACE = timedelta(days=4)

#: games past their grace period that may still be late, a full week of them; more is a season cut short
MAX_LATE_GAMES = 16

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


#: a passer who only took sacks
NO_ATTEMPTS = {"att": 0, "xComp": None, "xCompPct": None, "CPOE": None, "CPOE_att": 0}


class NativeMatchError(RuntimeError):
    """The native season is unreadable, damaged or behind."""


class NativeSeasonMissing(NativeMatchError):
    """The native season is not published yet."""


class NativeGamesLate(NativeMatchError):
    """The native season is whole but for a few games past their grace period."""


def native_columns(season: int, columns: tuple[str, ...]) -> pl.DataFrame:
    """``game_id`` / ``play_id`` / ``cp`` / ``completion`` and *columns* of the native season, one row per play."""
    from sportsdataverse.errors import NoDataError
    from sportsdataverse.nfl import load_nfl_pbp

    try:
        df = load_nfl_pbp([int(season)], source="sdv")
    except NoDataError as exc:
        raise NativeSeasonMissing(f"nfl_model_pbp {season} is not published: {exc}") from exc
    except Exception as exc:
        raise NativeMatchError(f"nfl_model_pbp {season} cannot be read: {exc}") from exc
    if not df.height:
        raise NativeSeasonMissing(f"nfl_model_pbp {season}: no rows")
    if gone := {"game_id", "play_id", "cp", "complete_pass", *columns} - set(df.columns):
        raise NativeMatchError(f"nfl_model_pbp {season}: no column {sorted(gone)}")
    return df.select("game_id", "play_id", "cp", *columns, completion=pl.col("complete_pass") == 1)


def native_cp(season: int) -> pl.DataFrame:
    """``game_id`` / ``play_id`` / ``cp`` / ``completion`` of the native season, one row per play."""
    return native_columns(season, ())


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


def pass_frame(
    finals: list[dict[str, Any]], extra: dict[str, type[pl.DataType]] | None = None
) -> pl.DataFrame:
    """The passing box's plays, one row each, under the box's own player names.

    ``i`` is the final's index and ``n`` the play's in it; *extra* names more play columns and their types.
    """
    from sportsdataverse.football.box import _one_name_per_player

    roles = [f"{r}_player_{k}" for r in ("passer", "rusher", "receiver") for k in ("id", "name")]
    flags = ("pass", "scrimmage_play", "pass_attempt", "completion")
    schema = (
        {"i": pl.Int64, "play_id": pl.Int64, "n": pl.Int64}
        | {c: pl.String if c.endswith("_name") else pl.Int64 for c in roles}
        | {"pos_team": pl.Int64}
        | dict.fromkeys(flags, pl.Boolean)
        | (extra or {})
    )
    read = [c for c in schema if c not in ("i", "play_id", "n")]
    frames = []
    for i, final in enumerate(finals):
        plays = [p for p in final.get("plays") or [] if p.get("pass") and p.get("scrimmage_play")]
        if not plays or not final.get("nflverse_game_id"):
            continue
        # names are chosen over the whole game, as the box does
        named = _one_name_per_player(
            pl.DataFrame(
                [
                    {"i": i, "play_id": _play_id(final["id"], p), "n": n}
                    | {c: p.get(c) for c in read}
                    for n, p in enumerate(final["plays"])
                ],
                schema=schema,
                strict=False,
            )
        )
        frames.append(
            named.filter(pl.col("pass") & pl.col("scrimmage_play")).with_columns(
                game_id=pl.lit(str(final["nflverse_game_id"]))
            )
        )
    return pl.concat(frames) if frames else pl.DataFrame(schema=schema | {"game_id": pl.String})


def attempts_frame(finals: list[dict[str, Any]]) -> pl.DataFrame:
    """The passing box's attempts, one row each, under the box's own passer names."""
    return (
        pass_frame(finals)
        .filter(pl.col("pass_attempt"))
        .select("i", "play_id", "completion", "pos_team", "passer_player_name", "game_id")
    )


def match_attempts(attempts: pl.DataFrame, native: pl.DataFrame) -> pl.DataFrame:
    """Each attempt with its native ``cp`` and completion.

    ``agrees``: the play was found and both feeds call the completion the same. ``lines_up``: the game's
    attempts mostly agree, so its ids are GSIS play ids and every found play is the right one. There the
    native completion replaces ESPN's: the two differ on about 23 plays a season, mostly interceptions and
    incompletions with a fumble that ESPN flags complete.
    """
    keys = ["game_id", "play_id"]
    if [attempts.schema[k] for k in keys] != [pl.String, pl.Int64]:
        raise NativeMatchError(f"ESPN join keys are {[attempts.schema[k] for k in keys]}")
    right = native.with_columns(pl.col("play_id").cast(pl.Int64)).rename(
        {"completion": "native_completion"}
    )
    out = attempts.join(
        right, on=keys, how="left", maintain_order="left", validate="m:1"
    ).with_columns(agrees=(pl.col("completion") == pl.col("native_completion")).fill_null(False))
    return out.with_columns(
        lines_up=pl.col("agrees").mean().over("i") >= MIN_GAME_MATCH
    ).with_columns(
        cp=pl.when("lines_up").then("cp"),
        completion=pl.when("lines_up")
        .then(pl.coalesce("native_completion", "completion"))
        .otherwise("completion"),
    )


def _recent(final: dict[str, Any], now: datetime) -> bool:
    """Whether a game kicked off too lately for its native plays to be due."""
    comps = (final.get("header") or {}).get("competitions") or [{}]
    try:
        kickoff = datetime.fromisoformat(str(comps[0].get("date")))
    except ValueError:
        return False
    return kickoff.tzinfo is not None and now - kickoff < GRACE


def counted_games(finals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The regular-season and postseason games: the native season holds no preseason and no Pro Bowl."""
    from nfl_espn_build.build import is_counted

    return [f for f in finals if is_counted(f)]


def check_games(
    games: list[dict[str, Any]],
    have: set[str],
    season: int,
    now: datetime,
    effect: str = "CPOE is null",
) -> None:
    """Raise when a game past its grace period has no native plays, or no nflverse id.

    :class:`NativeGamesLate` for up to :data:`MAX_LATE_GAMES` of them, unless they are every game due.
    """
    out = [f for f in games if f.get("nflverse_game_id") not in have]
    late = [f.get("nflverse_game_id") or f["id"] for f in out if not _recent(f, now)]
    if late:
        due = sum(not _recent(f, now) for f in games)
        few = len(late) <= MAX_LATE_GAMES and len(late) < due
        raise (NativeGamesLate if few else NativeMatchError)(
            f"nfl_model_pbp {season} has no plays for {len(late)} games: {late[:5]}"
        )
    if out:
        log.warning(
            "season %s: no native plays yet for %d recent games; %s there",
            season,
            len(out),
            effect,
        )


def check_damage(
    matched: pl.DataFrame, games: list[dict[str, Any]], season: int, now: datetime
) -> list[int]:
    """Raise when more games than the known ones don't line up, or have no ``cp``: a truncated native feed.

    Return every damaged game. The historical allowance keeps the season running,
    but a partial game cannot contribute to the published averages.
    """
    found = pl.col("native_completion").is_not_null()
    bad = (
        matched.group_by("i", maintain_order=True)
        .agg(
            pl.col("lines_up").first(),
            whole=found.mean() >= MIN_GAME_FOUND,
            scored=pl.col("cp").is_not_null().sum() / found.sum() >= MIN_GAME_SCORED,
        )
        .filter(~pl.all_horizontal("lines_up", "whole", pl.col("scored").fill_null(False)))
    )
    name = {i: games[i]["nflverse_game_id"] for i in bad["i"]}
    recent = [i for i in name if _recent(games[i], now)]
    if recent:
        log.warning(
            "season %s: native plays incomplete for %s; CPOE is null there",
            season,
            [name[i] for i in recent],
        )
    late = [name[i] for i in name if i not in recent]
    if len(late) > KNOWN_BAD_GAMES.get(season, 0):
        raise NativeMatchError(
            f"nfl_model_pbp {season} is incomplete for {len(late)} games: {late[:12]}"
        )
    if late:
        log.warning("season %s: CPOE is null for damaged historical games %s", season, late)
    return list(name)


def check_shares(matched: pl.DataFrame, season: int) -> None:
    """Raise when too few of the season's attempts found their play, or too few of those carry a ``cp``."""
    found, n = int(matched["agrees"].sum()), matched.height
    scored = matched.filter(pl.col("agrees") & pl.col("cp").is_not_null()).height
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
    finals: list[dict[str, Any]],
    season: int,
    native: pl.DataFrame | None = None,
    now: datetime | None = None,
) -> None:
    """Overwrite ``COLUMNS`` in every final's passing box, in place; null where nothing can be scored."""
    for final in finals:
        for row in _pass_box(final):
            row.update(dict.fromkeys(COLUMNS))
    games, now = counted_games(finals), now or datetime.now(UTC)
    if season < FIRST_SEASON or not games:
        return
    if native is None:
        try:
            native = native_cp(season)
        except NativeSeasonMissing as exc:
            if not all(_recent(f, now) for f in games):
                raise
            log.warning("season %s: %s; CPOE is null until it is", season, exc)
            return
    _checked(native, season)
    have = set(native["game_id"].unique())
    check_games(games, have, season, now)
    games = [f for f in games if f.get("nflverse_game_id") in have]
    matched = match_attempts(attempts_frame(games), native)
    damaged = check_damage(matched, games, season, now)
    matched = matched.with_columns(cp=pl.when(~pl.col("i").is_in(damaged)).then("cp"))
    due = [i for i, f in enumerate(games) if not _recent(f, now)]
    check_shares(matched.filter(pl.col("i").is_in(due)), season)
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
