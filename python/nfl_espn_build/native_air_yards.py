"""Air yards on every charted throw of the ESPN play-by-play, from our own play-by-play.

ESPN gives no air yards. From 2025 its plays carry yards after catch, so the processor can work them out
for completions alone, and before 2025 for nothing. The NFL's own feed charts them on every throw from
2006, and ``nfl_model_pbp`` carries them. This fills ``air_yards`` and ``yards_after_catch`` on the ESPN
plays from the same play there, says so in ``air_yards_source``, and recomputes the air-yards columns of
the passing and receiving boxes. The usage box reads the filled plays.

The NFL's number replaces the one worked out from ESPN: of 11,659 completions of 2025 the two agree on
8,845, are one yard apart on 1,875 and further apart on 939.

Runs at build time over the cached finals, like :mod:`nfl_espn_build.native_cpoe`: a game whose native plays
arrive a day late is filled by the next build, without reprocessing it.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import polars as pl

from nfl_espn_build.native_cpoe import (
    FIRST_SEASON,
    MIN_FLOOR_ATTEMPTS,
    MIN_GAME_MATCH,
    NativeGamesLate,
    NativeMatchError,
    NativeSeasonMissing,
    _checked,
    _recent,
    check_games,
    counted_games,
    native_columns,
    pass_frame,
)

log = logging.getLogger("nfl_espn_build")

#: ``air_yards_source``: the NFL's charting, or worked out from ESPN's yards after catch. Null without air yards
NATIVE, ESPN = "nfl", "espn"

#: the native columns read besides the join keys: the situation a play is recognized by, and the values
SITUATION = {"qtr": "period", "down": "down", "ydstogo": "distance", "yardline_100": "to_endzone"}
VALUES = ("air_yards", "yards_after_catch")

#: a game whose event ids are not GSIS play ids is matched by situation instead, when this share of its
#: attempts find one and this share of the completions found gained the same yards
MIN_SITUATION_FOUND = 0.7
MIN_SITUATION_YARDS = 0.9

#: a game is charted when this share of its attempts have the NFL's air yards. In 2006-2026 one game that
#: lines up falls below (2007_15_IND_OAK, 0.46), and the next is 0.82
MIN_GAME_CHARTED = 0.8

#: share of a season's attempts filled, past the grace period
MIN_SEASON_FILLED = 0.97
#: when this many games alone put the season under that share, they are late, not a season that lost its charting:
#: early on, one game like 2007_15_IND_OAK is 7% of the attempts
MAX_UNFILLED_GAMES = 2

#: the air-yards columns of the two boxes, by box key and the player column it is grouped on
BOXES = {"pass": "passer_player_name", "receiver": "receiver_player_name"}
#: over every throw, so wrong when only completions have air yards
ALL_THROWS = ("AirYds", "aDOT")
COLUMNS = (*ALL_THROWS, "CompAirYds", "YAC", "AirYdsPct")

#: the datasets that hold air yards: built only from filled finals, and not published when the native season
#: cannot fill them. The usage tables and their season boards take theirs from the filled plays
DATASETS = frozenset(
    {
        "pbp",
        "adv_passing",
        "adv_receiving",
        "adv_player_usage",
        "adv_position_group_usage",
        "usage_players",
        "usage_position_groups",
    }
)

#: what :func:`nfl_espn_build.native_cpoe.pass_frame` reads from each play for this module
PLAY_COLUMNS = {
    "period": pl.Int64,
    "start.down": pl.Int64,
    "start.distance": pl.Int64,
    "start.yardsToEndzone": pl.Int64,
    "yds_receiving": pl.Int64,
    "air_yards": pl.Int64,
    "yards_after_catch": pl.Int64,
}


def native_air_yards(season: int) -> pl.DataFrame:
    """The native season's throws: join keys, situation, completion, yards and air yards."""
    df = native_columns(season, (*SITUATION, *VALUES, "receiving_yards", "pass_attempt", "sack"))
    return df.filter((pl.col("pass_attempt") == 1) & (pl.col("sack") == 0)).drop(
        "pass_attempt", "sack", "cp"
    )


def match_throws(attempts: pl.DataFrame, native: pl.DataFrame) -> pl.DataFrame:
    """*attempts* with the native ``air_yards`` / ``yards_after_catch`` / ``completion`` of the same throw.

    The first two are null where there is none; ``native_completion`` is ESPN's own flag there.

    By GSIS play id in a game whose ids are play ids: 90% of its attempts agree with the play they find on
    the completion, or on period, down and field position. Either alone is not enough: ESPN calls the
    completions wrong in two games (2011_14_OAK_GB, 2012_04_OAK_DEN), and field position disagrees in six
    games of the Chargers and Rams or the Raiders and Browns (0.56 to 0.88). In 2006-2026 the games whose
    ids are not play ids are at 0 to 0.48 on both.

    The rest (14 games of 2009-2013) are matched by situation, see :func:`_by_situation`.
    """
    keys = ["game_id", "play_id"]
    if [attempts.schema[k] for k in keys] != [pl.String, pl.Int64]:
        raise NativeMatchError(f"ESPN join keys are {[attempts.schema[k] for k in keys]}")
    right = native.select(
        "game_id",
        pl.col("play_id").cast(pl.Int64),
        *(pl.col(c).cast(pl.Int64).alias(f"_{to}") for c, to in SITUATION.items()),
        *(pl.col(c).cast(pl.Int64).alias(f"_{c}") for c in VALUES),
        _completion=pl.col("completion"),
    )
    same_spot = pl.all_horizontal(
        pl.col(c) == pl.col(f"_{c}") for c in ("period", "down", "to_endzone")
    )
    out = attempts.join(
        right, on=keys, how="left", maintain_order="left", validate="m:1"
    ).with_columns(
        _by_id=pl.max_horizontal(
            same.fill_null(False).mean().over("i")
            for same in (pl.col("completion") == pl.col("_completion"), same_spot)
        )
        >= MIN_GAME_MATCH
    )
    by_id = pl.col("_by_id")
    out = out.with_columns(pl.when(by_id).then(f"_{c}").alias(f"_{c}") for c in VALUES)
    rest = _by_situation(
        attempts.join(out.filter(~by_id).select("i").unique(), on="i", how="semi"), native
    )
    out = out.join(rest, on=["i", "n"], how="left", maintain_order="left", validate="1:1")
    return out.select(
        *attempts.columns,
        *(pl.coalesce(f"_{c}", f"{c}_native").alias(f"native_{c}") for c in VALUES),
        # a throw found by situation has ESPN's completion: it is part of what they are matched on
        native_completion=pl.when(by_id)
        .then(pl.coalesce("_completion", "completion"))
        .otherwise("completion"),
    )


def _by_situation(attempts: pl.DataFrame, native: pl.DataFrame) -> pl.DataFrame:
    """``i`` / ``n`` and the native values of the throws recognized by situation, for the games that pass.

    Period, down, distance, field position and completion. Several throws can share one, such as two
    incompletions at the same spot: they are paired in order, and only when both feeds have as many. A game
    counts when enough of its attempts are found and its completions gained the same yards, which the match
    does not use. 2008_02_PHI_DAL, whose ESPN plays are not in the NFL's order, does not pass.
    """
    key = ["game_id", "period", "down", "distance", "to_endzone", "completion"]

    def numbered(df: pl.DataFrame, order: str) -> pl.DataFrame:
        return df.sort("game_id", order).with_columns(
            nth=pl.int_range(pl.len()).over(key), of=pl.len().over(key)
        )

    left = numbered(attempts.select("i", "n", *key, "yds_receiving"), "n")
    right = numbered(
        native.select(
            "game_id",
            "play_id",
            *(pl.col(c).cast(pl.Int64).alias(to) for c, to in SITUATION.items()),
            "completion",
            _yards=pl.col("receiving_yards").cast(pl.Int64),
            _found=pl.lit(True),
            **{f"{c}_native": pl.col(c).cast(pl.Int64) for c in VALUES},
        ),
        "play_id",
    ).drop("play_id")
    out = left.join(right, on=[*key, "nth", "of"], how="left", validate="1:1")
    caught = pl.col("completion") & pl.col("_found")
    same_yards = (pl.col("yds_receiving") == pl.col("_yards")).fill_null(False)
    good = (pl.col("_found").fill_null(False).mean().over("i") >= MIN_SITUATION_FOUND) & (
        same_yards.filter(caught).mean().over("i").fill_null(0) >= MIN_SITUATION_YARDS
    )
    return out.filter(good & pl.col("_found")).select("i", "n", *(f"{c}_native" for c in VALUES))


def attach_native_air_yards(
    finals: list[dict[str, Any]],
    season: int,
    native: pl.DataFrame | None = None,
    now: datetime | None = None,
) -> None:
    """Fill the finals in place: every play's ``air_yards_source``, and the boxes' ``COLUMNS``.

    A game is filled whole or not at all: under :data:`MIN_GAME_CHARTED` (and in the preseason and the Pro
    Bowl, which the native season does not hold) it keeps ESPN's completions, and its boxes lose
    ``AirYds`` / ``aDOT``, an average over completions that cannot stand beside one over every throw. In a
    filled game a throw the NFL did not chart has no air yards.

    Raises :class:`NativeGamesLate` when a few games past their grace period are not in the native season, have no
    nflverse id or are not charted: every other game is filled then, and a daily run publishes. Raises plain
    :class:`NativeMatchError` when the season is missing, unreadable or cut short.
    """
    for final in finals:
        for play in final.get("plays") or []:
            play["air_yards_source"] = None if play.get("air_yards") is None else ESPN
        for box in BOXES:
            for row in _box(final, box):
                row.update({c: None for c in ALL_THROWS if c in row})
    games, now = counted_games(finals), now or datetime.now(UTC)
    if season < FIRST_SEASON or not games:
        return
    if native is None:
        try:
            native = native_air_yards(season)
        except NativeSeasonMissing as exc:
            if not all(_recent(f, now) for f in games):
                raise
            log.warning("season %s: %s; no air yards on incompletions until it is", season, exc)
            return
    _checked(native, season)
    passes = pass_frame(games, PLAY_COLUMNS).rename(
        {"start.down": "down", "start.distance": "distance", "start.yardsToEndzone": "to_endzone"}
    )
    matched = match_throws(passes.filter(pl.col("pass_attempt")), native)
    charted = pl.col("native_air_yards").is_not_null()
    matched = matched.with_columns(filled=charted.mean().over("i") >= MIN_GAME_CHARTED)
    # ESPN's number, yards less yards after catch, cannot stand in an average of the NFL's
    for i, n in matched.filter(pl.col("filled") & ~charted).select("i", "n").iter_rows():
        games[i]["plays"][n].update(air_yards=None, air_yardsToEndzone=None, air_yards_source=None)
    fills = matched.filter(pl.col("filled") & charted)
    for r in fills.iter_rows(named=True):
        games[r["i"]]["plays"][r["n"]].update(
            air_yards=r["native_air_yards"],
            yards_after_catch=r["native_yards_after_catch"],
            air_yardsToEndzone=None
            if r["to_endzone"] is None
            else r["to_endzone"] - r["native_air_yards"],
            air_yards_source=NATIVE,
        )
    _refill_boxes(games, passes, matched.filter("filled"))
    have = set(native["game_id"])
    try:
        _check_filled(matched.filter(pl.col("game_id").is_in(have)), games, season, now)
    except NativeGamesLate:
        # a season cut short is worse than a game or two without charting, and must not pass for it
        check_games(games, have, season, now, "no air yards on incompletions")
        raise
    check_games(games, have, season, now, "no air yards on incompletions")


def _refill_boxes(games: list[dict[str, Any]], passes: pl.DataFrame, throws: pl.DataFrame) -> None:
    """The boxes' ``COLUMNS`` over the filled games, by the function the processor builds them with.

    *throws* are every attempt of those games. ``CompAirYds`` counts the NFL's completions, as CPOE does: the two feeds
    disagree on 12 to 48 throws a season, and ``Comp`` stays on ESPN's flag. An uncharted throw keeps ESPN's yards
    after catch, which ESPN records, but not the air yards worked out from them. ``AirYdsPct`` divides by ESPN's
    receiving yards, so it is empty on a row where the feeds disagree on a completion: the two are not the same catches.
    """
    from sportsdataverse.football.box import air_yards_box

    values = (*VALUES, "completion")
    new = throws.select("i", "n", *(f"native_{c}" for c in values), hit=pl.lit(True))
    hit = pl.col("hit").fill_null(False)
    charted = pl.col("native_air_yards").is_not_null()
    plays = passes.join(new, on=["i", "n"], how="left", maintain_order="left", validate="1:1")
    plays = plays.with_columns(
        air_yards=pl.when(hit).then("native_air_yards").otherwise("air_yards"),
        yards_after_catch=pl.when(charted)
        .then("native_yards_after_catch")
        .otherwise("yards_after_catch"),
        completion=pl.when(hit).then("native_completion").otherwise("completion"),
        disputed=hit
        & (pl.col("native_completion").fill_null(False) != pl.col("completion").fill_null(False)),
    )
    for (i,), game in plays.filter(hit.any().over("i")).group_by("i", maintain_order=True):
        for box, player in BOXES.items():
            got = {
                (r["pos_team"], r[player]): r
                for r in air_yards_box(game, player).iter_rows(named=True)
                if r[player] is not None
            }
            for key in game.filter("disputed").select("pos_team", player).iter_rows():
                if key in got:
                    got[key]["AirYdsPct"] = None
            for row in _box(games[i], box):
                r = got.get((row.get("pos_team"), row.get(player)), {})
                # the processor's Float32 averages reach the final rounded to two places
                row.update({c: _round(r.get(c)) for c in COLUMNS})


def _round(value: float | int | None) -> float | int | None:
    return round(value, 2) if isinstance(value, float) else value


def _check_filled(
    matched: pl.DataFrame, games: list[dict[str, Any]], season: int, now: datetime
) -> None:
    """Log what stayed on ESPN's numbers; raise when that is too much of the season to be the known gaps.

    *matched* are the games the native season holds; :func:`check_games` reports the ones it does not.
    """
    by_game = matched.group_by("i", maintain_order=True).agg(pl.col("filled").first(), att=pl.len())
    left = [games[i] for i in by_game.filter(~pl.col("filled"))["i"]]
    late = [f["nflverse_game_id"] for f in left if not _recent(f, now)]
    due = [i for i, f in enumerate(games) if not _recent(f, now)]
    asked = matched.filter(pl.col("i").is_in(due))
    has = (pl.col("filled") & pl.col("native_air_yards").is_not_null()).mean()
    share = asked.select(has).item()
    log.log(
        logging.WARNING if late else logging.INFO,
        "season %s: air yards on %s of the attempts due, %d recent and %d older games not filled %s",
        season,
        "none" if share is None else f"{share:.2%}",
        len(left) - len(late),
        len(late),
        late[:12],
    )
    if matched.height >= MIN_FLOOR_ATTEMPTS and share is not None and share < MIN_SEASON_FILLED:
        rest = asked.filter("filled").select(has).item()
        few = len(late) <= MAX_UNFILLED_GAMES and rest is not None and rest >= MIN_SEASON_FILLED
        raise (NativeGamesLate if few else NativeMatchError)(
            f"season {season}: {share:.2%} of attempts have the NFL's air yards, floor {MIN_SEASON_FILLED:.0%}, "
            f"with {len(late)} games not charted: {late[:5]}"
        )


def _box(final: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return (final.get("advBoxScore") or {}).get(name) or []
