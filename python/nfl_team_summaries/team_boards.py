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

Identity columns, as stages 06 and 08 carry them: ``team_id`` is the ESPN team id, Int64, through the
vendored crosswalk (an unknown abbreviation raises), with ``pos_team`` (the nflverse abbreviation),
``team_name``, ``conference`` and ``division``. Stage 14 also carries ``opponent_id`` and keeps the
nflverse game id as ``nflverse_game_id`` (no ESPN game id is attached).

**Gate.** A season is written only when its frame has one row per key, a team id on every row and,
for 12 and 13, one row per team that ran a regular-season scrimmage play (14: four rows per game).
A season with no regular-season play yet, or (12) no team with two games yet, writes nothing and is
not a failure (as stages 10 and 11).

One parquet + rds + csv.gz per season (``{stem}_{season}``), parquet last, then ``timestamp.json``
and the ``{tag}_in_data_repo.csv`` manifest row: ``nfl_model_publish.seasons``' publish path, as
stages 10 and 11. Publishing is opt-in (``--publish``).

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

from nfl_team_summaries.build import _teams_lookup
from nfl_team_summaries.crosswalk import attach_team_ids
from nfl_team_summaries.input import load_model_pbp

REPO = "sportsdataverse/sportsdataverse-data"
#: the first nfl_model_pbp season
FLOOR = 1999
_SCRIMMAGE = (
    pl.col("play_type").is_in(["pass", "run"])
    & pl.col("epa").is_not_null()
    & pl.col("posteam").is_not_null()
    & pl.col("down").is_not_null()
)


@dataclass(frozen=True)
class Board:
    stage: str
    tag: str
    fn: str
    season_types: tuple[str, ...]

    @property
    def stem(self) -> str:
        return self.tag.removeprefix("nfl_")


BOARDS = {
    "adjusted_breakdowns": Board(
        "12", "nfl_adjusted_breakdowns", "nfl_adjusted_breakdowns", ("REG",)
    ),
    "special_teams_phase": Board(
        "13", "nfl_special_teams_phase", "nfl_special_teams_phase", ("REG",)
    ),
    "team_week_profile": Board(
        "14", "nfl_team_week_profile", "nfl_team_week_profile", ("REG", "POST")
    ),
}
_IDENTITY = ["season", "team_id", "pos_team", "team_name", "conference", "division"]


def _with_team(df: pl.DataFrame, abbr: str, prefix: str) -> pl.DataFrame:
    # the ESPN id as text off the crosswalk (an unknown abbreviation raises), then a strict
    # integer parse -- never through a float
    return attach_team_ids(df, abbr, prefix).with_columns(pl.col(f"{prefix}_id").cast(pl.Int64))


def team_board(rows: pl.DataFrame, season: int) -> pl.DataFrame:
    """A per-team sdv-py board (12, 13) with stage 06's identity columns in front."""
    out = _with_team(rows.drop("team_id"), "pos_team", "team")
    teams = _teams_lookup().select("team_id", "team_name", "conference", "division")
    assert out.schema["team_id"] == teams.schema["team_id"], (
        out.schema["team_id"],
        teams.schema["team_id"],
    )
    out = out.join(teams, on="team_id", how="left", validate="m:1").with_columns(
        season=pl.lit(season, pl.Int64)
    )
    return out.select(
        *_IDENTITY, *[c for c in rows.columns if c not in ("team_id", "pos_team")]
    ).sort("team_id")


def profile_board(rows: pl.DataFrame) -> pl.DataFrame:
    """The team-week profile (14) with ESPN team and opponent ids beside the abbreviations."""
    out = _with_team(_with_team(rows, "team", "team"), "opponent", "opponent").rename(
        {"game_id": "nflverse_game_id"}
    )
    front = [
        "season",
        "week",
        "season_type",
        "nflverse_game_id",
        "team_id",
        "team",
        "opponent_id",
        "opponent",
        "side",
    ]
    return out.select(*front, *[c for c in out.columns if c not in front])


def gate(board: Board, out: pl.DataFrame, pbp: pl.DataFrame) -> None:
    """Raise unless ``out`` is one row per key with a team id on every row (see the module docstring)."""
    if out.is_empty():
        raise ValueError(f"{board.tag}: sdv-py returned no rows")
    keys = (
        ["nflverse_game_id", "team_id", "side"]
        if board.fn == "nfl_team_week_profile"
        else ["team_id"]
    )
    dupes = out.filter(out.select(keys).is_duplicated())
    if dupes.height:
        # two abbreviations of one franchise in a season (OAK and LV) would repeat a key
        raise ValueError(f"{board.tag}: duplicate {keys} rows, e.g. {dupes.row(0, named=True)}")
    if out["team_id"].null_count():
        raise ValueError(f"{board.tag}: rows with no team_id")
    scrimmage = pbp.filter(_SCRIMMAGE)
    if keys == ["team_id"]:
        teams = scrimmage["posteam"].n_unique()
        if out.height != teams:
            raise ValueError(
                f"{board.tag}: {out.height} rows for {teams} teams with a scrimmage play"
            )
    elif out.height != 4 * scrimmage["game_id"].n_unique():
        raise ValueError(
            f"{board.tag}: {out.height} rows for {scrimmage['game_id'].n_unique()} games (4 each)"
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
    pbp = pbp.filter(pl.col("season_type").is_in(board.season_types))
    rows = getattr(nfl, board.fn)(pbp)
    games = pbp.filter(_SCRIMMAGE).group_by("posteam").agg(pl.col("game_id").n_unique())["game_id"]
    if rows.is_empty() and games.max() < 2:
        # the opponent fit behind 12 needs a team with two games (a week-1 season, as stage 10)
        return None
    out = profile_board(rows) if board.fn == "nfl_team_week_profile" else team_board(rows, season)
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
