"""``nfl_model_pbp`` (nflfastR shape) -> the cfbfastR-schema frame the grid builder reads.

One boundary, one rename map. Everything downstream speaks the CFB builder's
names (``EPA``, ``pos_team_id``, ``yards_gained``, ``epa_success`` ...) so the
grid math is a transcription of the college producer, not a second definition.

nflfastR conventions kept on purpose (rbsdm.com uses the same ones):

* a DROPBACK (``pass`` here) is a pass attempt, a sack or a QB scramble;
* a RUSH is a rush attempt that is not a scramble;
* ``success`` is ``epa > 0``;
* kneels, spikes, no-plays (penalties), kickoffs, punts, FGs and conversions are
  not scrimmage plays. Fourth-down decisions and special teams are read from
  the raw frame separately (:mod:`nfl_team_summaries.rbsdm`).
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Callable, Iterable, Optional

import polars as pl

from .crosswalk import attach_team_ids

RELEASE_URL = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    "nfl_model_pbp/model_pbp_{season}.parquet"
)

#: the season types that make up a season's tables; POST is excluded because a
#: playoff team's extra games would inflate its per-game totals against the field
DEFAULT_SEASON_TYPES = ("REG",)

_SCRIMMAGE_PLAY_TYPES = ("pass", "run")


def load_model_pbp(season: int, source_dir: Optional[str | Path] = None) -> pl.DataFrame:
    """One season of ``nfl_model_pbp``: a local ``model_pbp_{season}.parquet`` if
    ``source_dir`` holds one, else the release asset."""
    if source_dir is not None:
        local = Path(source_dir) / f"model_pbp_{season}.parquet"
        if local.exists():
            return pl.read_parquet(local)
    import requests

    resp = requests.get(RELEASE_URL.format(season=season), timeout=300)
    resp.raise_for_status()
    return pl.read_parquet(io.BytesIO(resp.content))


def load_rosters(season: int) -> pl.DataFrame:
    """The season's nflverse roster (``gsis_id``, ``position``): the player tables'
    ``position_group`` source. A download failure raises, so a build never
    publishes a ``_pos_pct`` nulled by a network blip."""
    from sportsdataverse.nfl import load_nfl_rosters

    return load_nfl_rosters(seasons=[season])


def _flag(col: str) -> pl.Expr:
    return pl.col(col).fill_null(0).cast(pl.Int64)


def filter_season_types(pbp: pl.DataFrame, season_types: Iterable[str]) -> pl.DataFrame:
    return pbp.filter(pl.col("season_type").is_in(list(season_types)))


# nflfastR clean_pbp's receiver parser (helper_additional_functions.R): "to" or "for",
# maybe a jersey number and a dash, then big_parser's name. Rust regex has no
# lookbehind or possessive quantifiers, so the name is a capture group instead.
_RECEIVER_NAME = (
    r"[A-Z][A-Za-z]*(?:\.|\s)+[A-Z][A-Za-z]*'*-*[A-Z]*[a-z]*(?:\s(?:Jr\.|Sr\.|I{2,3})|IV)?"
)
_RECEIVER_RX = rf"(?:to|for)\s(?:\d{{1,2}}-)?({_RECEIVER_NAME})"


def fill_receiver_ids(pbp: pl.DataFrame) -> pl.DataFrame:
    """The targeted receiver on throws whose stats name none, as nflverse's ``receiver_id``.

    The 2003-2008 Shield feed has no pass-target stat (115): an incompletion or
    interception carries the passer and defenders only, so ``receiver_player_id``
    is null on ~99% of them (nflverse's raw column is null on the same plays) and
    a receiver's targets equal their catches. The target is still in ``desc``
    ("J.Harrington pass incomplete to C.Schlesinger"). nflfastR's ``clean_pbp``
    parses it and takes the most common stat id of that name on that ``posteam``
    over the season; this does the same and fills only the nulls, so a stat-sourced
    id is never overwritten. ``pbp`` must be the whole season (the mode's pool).
    """
    thrown = (_flag("pass_attempt") == 1) & (_flag("sack") == 0)
    # clean_pbp's first step: "C. Schlesinger" -> "C.Schlesinger"
    desc = pl.col("desc").str.replace_all(r"((?:\s|-)[A-Z]\.)\s+", "${1}")
    df = pbp.with_columns(
        __rx=pl.when(thrown & desc.str.contains(" pass ")).then(desc.str.extract(_RECEIVER_RX, 1))
    ).with_columns(
        # no parsed name is no group: a team's unnamed throws (throwaways, spikes, "Andre'
        # Davis", whose apostrophe stops the parser) would otherwise share one id
        __rid=pl.when(pl.col("__rx").is_not_null()).then(
            pl.col("receiver_player_id").drop_nulls().mode().min().over(["__rx", "posteam"])
        )
    )
    df = df.with_columns(
        __fill=thrown & pl.col("receiver_player_id").is_null() & pl.col("__rid").is_not_null()
    ).with_columns(
        receiver_player_id=pl.when("__fill").then("__rid").otherwise("receiver_player_id")
    )
    # the id's stat-sourced name, not the parsed one: the parser stops "A.Randle El" at "A.Randle"
    return df.with_columns(
        receiver_player_name=pl.when("__fill")
        .then(pl.col("receiver_player_name").drop_nulls().mode().min().over("receiver_player_id"))
        .otherwise("receiver_player_name")
    ).drop("__rx", "__rid", "__fill")


def prepare_plays(
    pbp: pl.DataFrame,
    season: int,
    *,
    season_types: Iterable[str] = DEFAULT_SEASON_TYPES,
    schedule_fn: Optional[Callable[..., pl.DataFrame]] = None,
) -> pl.DataFrame:
    """Scrimmage plays in the grid builder's schema.

    Args:
        pbp: a season of ``nfl_model_pbp``.
        season: the season (stamped as Int64 ``season``).
        season_types: which ``season_type`` values to keep.
        schedule_fn: injectable ``load_nfl_schedule``; supplies ``location`` for
            the neutral-site flag the opponent adjustment needs. ``None`` uses
            sdv-py's loader; a loader failure degrades to ``neutral_site=False``.
    """
    df = filter_season_types(fill_receiver_ids(pbp), season_types)
    if df.height == 0:
        return df

    # Drive context from the WHOLE frame (kickoffs/punts included) before the
    # scrimmage filter: a drive's start is its first snap from scrimmage, and
    # its yardage is what its scrimmage plays gained.
    df = df.with_columns(
        drive_id=pl.when(pl.col("fixed_drive").is_not_null())
        .then(pl.col("game_id") + "_" + pl.col("fixed_drive").cast(pl.Utf8))
        .otherwise(None)
    )
    is_scrim = pl.col("play_type").is_in(_SCRIMMAGE_PLAY_TYPES) & pl.col("down").is_not_null()
    df = df.sort(["game_id", "play_id"]).with_columns(
        drive_start_yards_to_goal=pl.when(is_scrim)
        .then(pl.col("yardline_100"))
        .otherwise(None)
        .drop_nulls()
        .first()
        .over("drive_id"),
        drive_yards=pl.when(is_scrim)
        .then(pl.col("yards_gained"))
        .otherwise(0)
        .sum()
        .over("drive_id"),
        # what each offense scored on the drive, from its own plays (owner rule 2026-12-16): 7 for a touchdown it
        # scored, 3 for a field goal, else 0. The extra point and a defensive or return touchdown are not the
        # drive's doing, nor is a kickoff its coverage team recovers for a score: that row still carries the drive
        # before it (2025_02_SEA_PIT drive 18, a field goal drive). fixed_drive_result is one label for the whole
        # drive, so a drive two offenses share gave both its last result (2025_01_CAR_JAX drive 5, a touchdown
        # read as "Punt"). A drive ends on its score, so the last one is paid: a 2011_13_DET_NO built before
        # native_pbp/repeats.py repeats part of its second quarter inside drive 13, a field goal drive, with a
        # touchdown drive 8 already has. An asset
        # without the scoring columns has UNKNOWN points (null), never 0, and the builder publishes no points per
        # trip or per drive for it
        drive_points=pl.when(
            (_flag("touchdown") == 1)
            & (pl.col("td_team") == pl.col("posteam"))
            & pl.col("play_type").ne_missing("kickoff")
        )
        .then(7.0)
        .when(pl.col("field_goal_result") == "made")
        .then(3.0)
        .drop_nulls()
        .last()
        .over("drive_id", "posteam")
        .fill_null(0.0)
        if {"touchdown", "td_team", "field_goal_result"} <= set(df.columns)
        else pl.lit(None, dtype=pl.Float64),
    )

    df = df.filter(is_scrim & pl.col("posteam").is_not_null() & pl.col("epa").is_not_null())

    dropback = (_flag("pass_attempt") == 1) | (_flag("sack") == 1) | (_flag("qb_scramble") == 1)
    rush = (_flag("rush_attempt") == 1) & (_flag("qb_scramble") == 0)
    df = df.with_columns(
        season=pl.lit(int(season), dtype=pl.Int64),
        game_id=pl.col("game_id").cast(pl.Utf8),
        game_play_number=pl.col("play_id"),
        pos_team=pl.col("posteam"),
        def_pos_team=pl.col("defteam"),
        home=pl.col("home_team"),
        away=pl.col("away_team"),
        EPA=pl.col("epa"),
        wpa=pl.col("wpa"),
        wp_before=pl.col("wp"),
        **{"pass": dropback.cast(pl.Float64), "rush": rush.cast(pl.Float64)},
        # nflfastR leaves yards_gained NULL on incompletions and interceptions
        # (~18% of scrimmage plays); cfbfastR carries 0. A null is skipped by
        # mean(), so yardsplay would divide the same yards by a fifth fewer
        # plays than plays_*, and play_stuffed/havoc would drop those plays
        # from their denominators too. Both gain the offence 0 yards: say so.
        yards_gained=pl.col("yards_gained").fill_null(0.0).cast(pl.Float64),
        distance=pl.col("ydstogo"),
        yards_to_goal=pl.col("yardline_100"),
        # the offense's margin before the snap (posteam_score - defteam_score)
        pos_score_diff_start=pl.col("score_differential"),
        # the quarter, for the opponent adjustment's garbage-time rule (overtime is 5)
        period=pl.col("qtr"),
        epa_success=(pl.col("epa") > 0).cast(pl.Float64),
        success=(pl.col("epa") > 0).cast(pl.Float64),
        sack_vec=_flag("sack").cast(pl.Float64),
        int=_flag("interception").cast(pl.Float64),
        fumble_vec=_flag("fumble").cast(pl.Float64),
        pass_breakup=pl.col("pass_defense_1_player_id").is_not_null(),
        # nflfastR's pass_attempt is 1 on sacks too; an ATTEMPT here is a ball
        # actually thrown (complete, incomplete or intercepted)
        pass_attempt=((_flag("pass_attempt") == 1) & (_flag("sack") == 0)).cast(pl.Float64),
        completion=_flag("complete_pass").cast(pl.Float64),
        pass_td=_flag("pass_touchdown").cast(pl.Float64),
        rush_td=_flag("rush_touchdown").cast(pl.Float64),
        yds_rushed=pl.when(rush)
        .then(pl.col("rushing_yards").fill_null(pl.col("yards_gained")))
        .otherwise(None)
        .cast(pl.Float64),
        yds_receiving=pl.when(_flag("complete_pass") == 1)
        .then(pl.col("receiving_yards").fill_null(pl.col("yards_gained")))
        .otherwise(None)
        .cast(pl.Float64),
        yds_passing=pl.when(_flag("complete_pass") == 1)
        .then(pl.col("passing_yards").fill_null(pl.col("yards_gained")))
        .otherwise(0.0)
        .cast(pl.Float64),
        yds_sacked=pl.when(_flag("sack") == 1)
        .then(pl.col("yards_gained"))
        .otherwise(None)
        .cast(pl.Float64),
    )
    df = df.with_columns(
        pos_EPA_pass=pl.when(pl.col("pass") == 1).then(pl.col("EPA")).otherwise(None),
        pos_EPA_rush=pl.when(pl.col("rush") == 1).then(pl.col("EPA")).otherwise(None),
    )

    df = attach_team_ids(df, "pos_team", "pos_team")
    df = attach_team_ids(df, "def_pos_team", "def_pos_team")
    df = attach_team_ids(df, "home", "home_team")
    df = attach_team_ids(df, "away", "away_team")

    df = df.with_columns(neutral_site=pl.lit(False))
    sched = _schedule(season, schedule_fn)
    if sched is not None and "location" in sched.columns:
        neutral = sched.select(
            pl.col("game_id").cast(pl.Utf8), (pl.col("location") == "Neutral").alias("__neutral")
        ).unique(subset=["game_id"])
        df = (
            df.join(neutral, on="game_id", how="left")
            .with_columns(neutral_site=pl.col("__neutral").fill_null(False))
            .drop("__neutral")
        )
    return df


def box_classification(plays: pl.DataFrame) -> pl.DataFrame:
    """:func:`prepare_plays` output with each QB scramble moved from the dropbacks to the
    rushes, as sdv-py's box score counts it (ESPN types a scramble ``Rush``).

    The percentile ladder is cut from this frame, so a box cell (EPA/Rush, EPA/Dropback,
    Yards/Dropback, Def Run Stuff Rate) is ranked against its own play set. The season
    tables keep nflfastR's convention: a scramble is a dropback.
    """
    scramble = _flag("qb_scramble") == 1
    rush = (pl.col("rush") == 1) | scramble
    return plays.with_columns(
        **{"pass": ((pl.col("pass") == 1) & ~scramble).cast(pl.Float64)},
        rush=rush.cast(pl.Float64),
        yds_rushed=pl.when(scramble)
        .then(pl.col("rushing_yards").fill_null(pl.col("yards_gained")).cast(pl.Float64))
        .otherwise(pl.col("yds_rushed")),
        pos_EPA_pass=pl.when((pl.col("pass") == 1) & ~scramble).then(pl.col("EPA")),
        pos_EPA_rush=pl.when(rush).then(pl.col("EPA")),
    )


def _schedule(season: int, schedule_fn) -> Optional[pl.DataFrame]:
    try:
        if schedule_fn is None:
            from sportsdataverse.nfl import load_nfl_schedule

            schedule_fn = load_nfl_schedule
        return schedule_fn(seasons=[season])
    except Exception as e:  # neutral-site is a refinement, not worth failing a daily build
        from nfl_espn_build.config import strict_inputs

        if strict_inputs():  # a reprocess: the next steps upload what this would get wrong
            raise
        print(
            f"[nfl_team_summaries {season}] schedule unavailable ({e}); neutral_site=False",
            flush=True,
        )
        return None
