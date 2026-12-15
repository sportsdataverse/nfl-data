"""Stages 12-14: the NFL twins of the college team boards, and the team-week matchup profile.

Each stage is one sdv-py function over one season of ``nfl_model_pbp``, passed through with the
identity columns this repo owns added in front:

=====  ===========================  ================================  ============  ======================
stage  release tag                  sdv-py function                   seasons rows  one row per
=====  ===========================  ================================  ============  ======================
12     ``nfl_adjusted_breakdowns``  ``nfl_adjusted_breakdowns``       REG           (season, team)
13     ``nfl_special_teams_phase``  ``nfl_special_teams_phase``       REG           (season, team)
14     ``nfl_team_week_profile``    ``nfl_team_week_profile``         REG + POST    (game, team, side)
=====  ===========================  ================================  ============  ======================

* 12 and 13 are the college ``cfb_adjusted_breakdowns`` / ``cfb_special_teams_phase`` boards with
  constants refit on NFL seasons (sdv-py ``tools/fit_nfl_*.py``). Regular season only, as the
  constants were fitted: a playoff game would change a team's denominator but not its rivals'.
* 14 is the offense-vs-defense matchup table: per game and side, efficiency and neutral-script
  tendencies, each with its season to date ENTERING the game (strictly earlier weeks; the postseason
  continues the regular season's count) and that week's rank.

A relocated abbreviation (OAK, SD, STL) is folded onto the current franchise before sdv-py runs, so a
franchise is one team for the whole season. Identity columns, as stages 06 and 08 carry them:
``team_id`` is the ESPN team id, Int64, through the vendored crosswalk (an unknown abbreviation
raises), with ``pos_team`` (the current nflverse abbreviation), ``team_name``, ``conference`` and
``division``. Before the 2002 realignment (1999-2001) ``division`` is null, since today's divisions did
not exist, and Seattle's ``conference`` is the AFC, as stage 06's opponent splits have it. Stage 14 keys games as stages 06 and 10 do: ``game_id`` is the ESPN event id (Int64, from
nfl-raw's crosswalk; a played game with none raises from 2002, ESPN's first play-by-play season) beside
``nflverse_game_id``, ``season_type`` the ESPN code (2 regular season, 3 postseason), and
``opponent_id`` the opponent's ESPN team id.

**Gate.** A season is built only when its ``nfl_model_pbp`` holds every game the nflverse schedule
scores as played for its season types, except the ``KNOWN_ABSENT`` games no source has plays for
(a game the schedule does not score, such as 2022's suspended BUF-CIN, is logged): the one count
not taken from the input itself.
It is written only when its frame has one row per key, team ids on every row and one
row per team it rates: 12 one per team with two or more regular-season games (the opponent fit rates
no one before that), 13 one per team that ran a regular-season scrimmage play, 14 four per game,
no team its own opponent, no ESPN ``game_id`` repeated for a team and side, and each offense row
the mirror of its opponent's defense row (same plays). A
season with no regular-season play yet, or (12) no team with two games yet, writes nothing and is
not a failure (as stages 10 and 11).

One parquet + rds + csv.gz per season (``{stem}_{season}``), parquet last, then ``timestamp.json``
and the ``{tag}_in_data_repo.csv`` manifest row: ``nfl_model_publish.seasons``' publish path, as
stages 10 and 11. Publishing is opt-in (``--publish``). ``--pbp-dir`` is a flat directory of
``model_pbp_{season}.parquet`` (stage 02's ``--out``); a season missing there is read from the release.

    python -m nfl_data_12_adjusted_breakdowns --seasons 1999:2025 --pbp-dir out/model_pbp
    python -m nfl_data_14_team_week_profile --seasons 2025 --publish --dry-run
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
from dataclasses import dataclass
from pathlib import Path

import polars as pl
from nfl_model_publish.freshness import KNOWN_ABSENT

from nfl_team_summaries.build import (
    _SEA_AFC_THROUGH,
    _SEA_ESPN_ID,
    _SEASON_TYPE_CODE,
    ESPN_FIRST_SEASON,
    _teams_lookup,
)
from nfl_team_summaries.crosswalk import (
    attach_team_ids,
    canonical_abbr,
    load_espn_game_ids,
)
from nfl_team_summaries.input import load_model_pbp
from nfl_team_summaries.ledger import load_schedule

REPO = "sportsdataverse/sportsdataverse-data"
#: the first nfl_model_pbp season
FLOOR = 1999
_SCRIMMAGE = (
    pl.col("play_type").is_in(["pass", "run"])
    & pl.col("epa").is_not_null()
    & pl.col("posteam").is_not_null()
    & pl.col("down").is_not_null()
)
_TEAM_COLUMNS = ("posteam", "defteam", "home_team", "away_team")


@dataclass(frozen=True)
class Board:
    stage: str
    tag: str
    fn: str
    season_types: tuple[str, ...]
    #: the games a team needs before the board rates it
    min_games: int = 1

    @property
    def stem(self) -> str:
        return self.tag.removeprefix("nfl_")


BOARDS = {
    "adjusted_breakdowns": Board(
        "12",
        "nfl_adjusted_breakdowns",
        "nfl_adjusted_breakdowns",
        ("REG",),
        min_games=2,
    ),
    "special_teams_phase": Board(
        "13", "nfl_special_teams_phase", "nfl_special_teams_phase", ("REG",)
    ),
    "team_week_profile": Board(
        "14", "nfl_team_week_profile", "nfl_team_week_profile", ("REG", "POST")
    ),
}
_IDENTITY = ["season", "team_id", "pos_team", "team_name", "conference", "division"]
_PROFILE_FRONT = [
    "season",
    "week",
    "season_type",
    "game_id",
    "nflverse_game_id",
    "team_id",
    "team",
    "opponent_id",
    "opponent",
    "side",
]


def _with_team(df: pl.DataFrame, abbr: str, prefix: str) -> pl.DataFrame:
    # the ESPN id as text off the crosswalk (an unknown abbreviation raises), then a strict
    # integer parse -- never through a float
    return attach_team_ids(df, abbr, prefix).with_columns(pl.col(f"{prefix}_id").cast(pl.Int64))


def team_board(rows: pl.DataFrame, season: int) -> pl.DataFrame:
    """A per-team sdv-py board (12, 13) with stage 06's identity columns in front."""
    out = _with_team(rows.drop("team_id"), "pos_team", "team").drop("pos_team")
    teams = _teams_lookup().select("team_id", "pos_team", "team_name", "conference", "division")
    assert out.schema["team_id"] == teams.schema["team_id"], (
        out.schema["team_id"],
        teams.schema["team_id"],
    )
    out = out.join(teams, on="team_id", how="left", validate="1:1").with_columns(
        season=pl.lit(season, pl.Int64)
    )
    if season <= _SEA_AFC_THROUGH:
        # before the 2002 realignment: today's divisions did not exist, and Seattle was in the AFC
        out = out.with_columns(
            division=pl.lit(None, out.schema["division"]),
            conference=pl.when(pl.col("team_id") == _SEA_ESPN_ID)
            .then(pl.lit("AFC"))
            .otherwise(pl.col("conference")),
        )
    return out.select(
        *_IDENTITY, *[c for c in rows.columns if c not in ("team_id", "pos_team")]
    ).sort("team_id")


def profile_board(rows: pl.DataFrame, season: int, espn_game_ids: pl.DataFrame) -> pl.DataFrame:
    """The team-week profile (14) keyed as stages 06 and 10 key games (see the module docstring)."""
    out = _with_team(_with_team(rows, "team", "team"), "opponent", "opponent").rename(
        {"game_id": "nflverse_game_id"}
    )
    ids = espn_game_ids.select("nflverse_game_id", "game_id")
    assert out.schema["nflverse_game_id"] == ids.schema["nflverse_game_id"]
    out = out.join(ids, on="nflverse_game_id", how="left", validate="m:1")
    unmatched = sorted(out.filter(pl.col("game_id").is_null())["nflverse_game_id"].unique())
    if unmatched and season >= ESPN_FIRST_SEASON:
        raise ValueError(
            f"nfl_team_week_profile {season}: {len(unmatched)} played game(s) have no ESPN event id "
            f"in nfl-raw's crosswalk (missing or stale?): {unmatched[:5]}"
        )
    out = out.with_columns(
        season_type=pl.col("season_type").replace_strict(_SEASON_TYPE_CODE, return_dtype=pl.Int64)
    )
    return out.select(*_PROFILE_FRONT, *[c for c in out.columns if c not in _PROFILE_FRONT])


def check_against_schedule(
    pbp: pl.DataFrame, sched: pl.DataFrame, season_types: tuple[str, ...], season: int
) -> None:
    """Raise unless ``pbp`` holds every game ``sched`` scores as played, except ``KNOWN_ABSENT``.

    Games in ``KNOWN_ABSENT`` have no play data anywhere, nflverse included.

    The other gate counts come from the same ``pbp`` sdv-py reads, so a truncated asset would pass them.
    A game in ``pbp`` that the schedule does not score is logged, not refused: 2022's suspended
    2022_17_BUF_CIN has plays but is not on nflverse's schedule.
    """
    kind = pl.when(pl.col("game_type") == "REG").then(pl.lit("REG")).otherwise(pl.lit("POST"))
    sched = sched.filter(kind.is_in(list(season_types)))
    played = set(sched.filter(pl.col("home_score").is_not_null())["game_id"].to_list())
    have = set(pbp["game_id"].cast(pl.String).unique().to_list())
    missing = sorted(played - have - KNOWN_ABSENT)
    if missing:
        raise ValueError(
            f"model_pbp_{season} is missing {len(missing)} game(s) the nflverse schedule scores as "
            f"played: {missing[:5]}"
        )
    unscored = sorted(have - played)
    if unscored:
        logging.warning(
            "model_pbp_%d: %d game(s) the schedule does not score: %s",
            season,
            len(unscored),
            unscored[:5],
        )


def _games_per_team(pbp: pl.DataFrame) -> pl.Series:
    return pbp.filter(_SCRIMMAGE).group_by("posteam").agg(pl.col("game_id").n_unique())["game_id"]


def gate(board: Board, out: pl.DataFrame, pbp: pl.DataFrame) -> None:
    """Raise unless ``out`` is one row per key with team ids on every row (see the module docstring)."""
    if out.is_empty():
        raise ValueError(f"{board.tag}: sdv-py returned no rows")
    profile = board.fn == "nfl_team_week_profile"
    keys = ["nflverse_game_id", "team_id", "side"] if profile else ["team_id"]
    dupes = out.filter(out.select(keys).is_duplicated())
    if dupes.height:
        raise ValueError(f"{board.tag}: duplicate {keys} rows, e.g. {dupes.row(0, named=True)}")
    for col in ("team_id", "opponent_id") if profile else ("team_id",):
        if out[col].null_count():
            raise ValueError(f"{board.tag}: rows with no {col}")
    if profile:
        games = pbp.filter(_SCRIMMAGE)["game_id"].n_unique()
        if out.height != 4 * games:
            raise ValueError(f"{board.tag}: {out.height} rows for {games} games (4 each)")
        espn = out.filter(pl.col("game_id").is_not_null())
        if espn.select("game_id", "team_id", "side").is_duplicated().any():
            raise ValueError(f"{board.tag}: an ESPN game_id repeats for a team and side")
        if (out["team_id"] == out["opponent_id"]).any():
            raise ValueError(f"{board.tag}: a team is its own opponent")
        key = ["nflverse_game_id", "team_id", "opponent_id", "plays"]
        off = out.filter(pl.col("side") == "off").select(key).sort(key)
        mirror = (
            out.filter(pl.col("side") == "def")
            .select(
                "nflverse_game_id",
                pl.col("opponent_id").alias("team_id"),
                pl.col("team_id").alias("opponent_id"),
                "plays",
            )
            .sort(key)
        )
        if not off.equals(mirror):
            raise ValueError(
                f"{board.tag}: an offense row is not the mirror of its opponent's defense row"
            )
        return
    teams = int((_games_per_team(pbp) >= board.min_games).sum())
    if out.height != teams:
        raise ValueError(
            f"{board.tag}: {out.height} rows for {teams} teams with {board.min_games}+ games"
        )


def build_season(board: Board, season: int, pbp_dir: str | Path | None) -> pl.DataFrame | None:
    """One season's gated table, from ``pbp_dir`` or the release; ``None`` with no regular-season play yet."""
    import sportsdataverse.nfl as nfl

    pbp = load_model_pbp(season, pbp_dir)
    if pbp.height == 0 or pbp.filter(pl.col("season_type") == "REG").is_empty():
        return None
    stray = sorted(set(pbp["season"].unique()) - {season})
    if stray:
        raise ValueError(f"model_pbp_{season} holds season(s) {stray}, expected {season}")
    pbp = pbp.filter(pl.col("season_type").is_in(board.season_types)).with_columns(
        canonical_abbr(c) for c in _TEAM_COLUMNS if c in pbp.columns
    )
    check_against_schedule(pbp, load_schedule(season), board.season_types, season)
    if (_games_per_team(pbp).max() or 0) < board.min_games:
        # 12's opponent fit rates no team before its second game (a week-1 season, as stage 10)
        return None
    rows = getattr(nfl, board.fn)(pbp)
    if board.fn == "nfl_team_week_profile":
        out = profile_board(rows, season, load_espn_game_ids())
    else:
        out = team_board(rows, season)
    gate(board, out, pbp)
    return out


def _publish(board: Board, parquet_sets: list[list[Path]], repo: str, dry_run: bool) -> None:
    from nfl_model_publish.artifacts import gh_retry
    from nfl_model_publish.pbp_manifest import fetch_manifest, upsert
    from nfl_model_publish.seasons import publish

    manifest = f"{board.tag}_in_data_repo.csv"
    done = publish(parquet_sets, tag=board.tag, repo=repo, dry_run=dry_run)
    logging.info(
        "%s: %d uploaded, %d unchanged", board.tag, len(done["uploaded"]), len(done["skipped"])
    )
    if dry_run:
        print(f"[dry-run] would upsert {manifest} on {repo}:{board.tag}")
        return
    # after the parquets, so a manifest row never names a file that is not there
    parquets = [next(f for f in files if f.name.endswith(".parquet")) for files in parquet_sets]
    path = parquets[0].parent / manifest
    upsert(fetch_manifest(board.tag, repo, name=manifest), parquets).write_csv(path)
    gh_retry(["release", "upload", board.tag, str(path), "--repo", repo, "--clobber"])


def main(table: str, argv: list[str] | None = None) -> int:
    board = BOARDS[table]
    parser = argparse.ArgumentParser(
        prog=f"python -m nfl_data_{board.stage}_{table}", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--seasons", required=True, help="Single year (2025) or range (1999:2025).")
    parser.add_argument("--out", default=f"out/{board.tag}")
    parser.add_argument(
        "--pbp-dir", default=None, help="model_pbp_{season}.parquet dir (else the release)."
    )
    parser.add_argument("--publish", action="store_true", help=f"Upload to {REPO}@{board.tag}.")
    parser.add_argument("--dry-run", action="store_true", help="With --publish: plan only.")
    parser.add_argument("--repo", default=REPO)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    start, _, end = args.seasons.partition(":")
    seasons = [s for s in range(int(start), int(end or start) + 1) if s >= FLOOR]
    if not seasons:
        logging.warning(
            "no season in %s is %d or later (the first nfl_model_pbp season)", args.seasons, FLOOR
        )
        return 0

    from importlib.metadata import version

    from nfl_espn_build.config import processing_version
    from nfl_model_publish.seasons import write_formats

    out_dir = Path(args.out) / board.tag
    stamp = {
        "processing_version": processing_version(),
        "sportsdataverse_version": version("sportsdataverse"),
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    sets: list[list[Path]] = []
    failed: list[int] = []
    for season in seasons:
        try:
            out = build_season(board, season, args.pbp_dir)
            if out is None:
                logging.warning(
                    "season %s: no regular-season play (or second game) yet; nothing written",
                    season,
                )
                continue
            sets.append(
                write_formats(
                    out,
                    out_dir,
                    f"{board.stem}_{season}",
                    metadata={**stamp, "season": str(season)},
                )
            )
        except Exception:
            logging.exception("season %s: %s NOT written", season, board.tag)
            failed.append(season)
            continue
        logging.info("season %s: %s %d rows x %d cols", season, board.tag, out.height, out.width)
    if args.publish and sets:
        _publish(board, sets, args.repo, args.dry_run)
    if failed:
        logging.error("%s NOT built for season(s) %s (see above)", board.tag, failed)
    return 1 if failed else 0
