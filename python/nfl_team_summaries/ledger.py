"""Stage 10: ``nfl_team_adjustment_ledger``, the team summaries' Adj EPA/Play game by game.

``nfl_team_summaries``' ``net_adj_epa`` is ``cfb_adjusted_epa(plays, method="current")`` over the
regular season's scrimmage plays (stage 06). This stage lays that season figure out per team-game
with sdv-py's ``cfb_adjusted_epa_ledger`` on the SAME ``prepare_plays`` frame: per game the team's
raw net EPA/play, the schedule term (the opponent's fitted offense minus its fitted defense), the
game's weight and its contribution, plus each game's leave-one-out influence. sdv-py's
``nfl_adjusted_epa_ledger`` is the same fit with an nflverse / ESPN column mapping in front; it is
not called here because stage 06 hands the fit this repo's own prepared frame, and the ledger has
to see exactly those plays to add up to the published number.

**Reconciliation, the gate.** For every team, the sum of ``contribution`` over its games equals its
season ``net_adj_epa`` in ``nfl_team_summaries`` within :data:`TOLERANCE`, and the two tables rate
the same teams. A season that does not reconcile is not written. The summaries are the published
release asset (what the cron's stage 06 just uploaded), or ``--summaries-dir`` for a local copy.

**Neutral sites.** ``prepare_plays`` takes each game's neutral flag from the nflverse schedule and,
for stage 06, falls back to "no neutral game" when that read fails. Here the schedule is read first
and a failed read fails the season, so a ledger never goes out with London games as home games.

One parquet + rds + csv.gz per season (``team_adjustment_ledger_{season}``), parquet last (the
parquet's ``generated_at_utc`` changes its sha256, so every run uploads it), then ``timestamp.json``
and the per-season manifest
``nfl_team_adjustment_ledger_in_data_repo.csv``: ``nfl_model_publish.seasons``' publish path.

    python -m nfl_data_10_team_adjustment_ledger --seasons 2025 --pbp-dir out/model_pbp \\
        --summaries-dir out/nfl_team_summaries/nfl_team_summaries --publish
    python -m nfl_data_10_team_adjustment_ledger --seasons 1999:2026 --check   # read back the release
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import logging
import sys
import time
from pathlib import Path

import polars as pl
from sportsdataverse.cfb import cfb_adjusted_epa_ledger

from .build import _SEASON_TYPE_CODE, ESPN_FIRST_SEASON
from .crosswalk import load_espn_game_ids
from .input import DEFAULT_SEASON_TYPES, load_model_pbp, prepare_plays

REPO = "sportsdataverse/sportsdataverse-data"
TAG = "nfl_team_adjustment_ledger"
STEM = "team_adjustment_ledger"
MANIFEST = f"{TAG}_in_data_repo.csv"


def _asset_url(repo: str, tag: str, name: str) -> str:
    return f"https://github.com/{repo}/releases/download/{tag}/{name}"


def summaries_url(season: int, repo: str = REPO) -> str:
    """The published ``nfl_team_summaries`` parquet of ``season``."""
    return _asset_url(repo, "nfl_team_summaries", f"team_summaries_{season}.parquet")


#: |sum of a team's contributions - its published net_adj_epa| allowed (the sdv-py N2.1 gate)
TOLERANCE = 1e-9

OUTPUT_SCHEMA: dict[str, pl.DataType] = {
    "season": pl.Int64(),
    "season_type": pl.Int64(),
    "week": pl.Int64(),
    "game_id": pl.Int64(),
    "nflverse_game_id": pl.Utf8(),
    "team_id": pl.Int64(),
    "pos_team": pl.Utf8(),
    "opponent_id": pl.Int64(),
    "site": pl.Utf8(),
    "off_plays": pl.Int64(),
    "def_plays": pl.Int64(),
    **{
        c: pl.Float64()
        for c in (
            "raw_off_epa",
            "raw_def_epa",
            "raw_net_epa",
            "off_strength_faced",
            "def_strength_faced",
            "schedule_adj",
            "adj_off_epa",
            "adj_def_epa",
            "adj_net_epa",
            "off_weight",
            "def_weight",
            "raw_contribution",
            "schedule_contribution",
            "contribution",
            "net_adj_epa",
            "loo_net_adj_epa",
            "game_influence",
        )
    },
}


def build_ledger(plays: pl.DataFrame, yr: int, espn_game_ids: pl.DataFrame) -> pl.DataFrame:
    """The season's ledger in :data:`OUTPUT_SCHEMA`, from stage 06's ``prepare_plays`` frame.

    ``team_id`` / ``opponent_id`` are ESPN team ids (stage 06's key) and ``pos_team`` the nflverse
    abbreviation; ``game_id`` is the ESPN event id from nfl-raw's crosswalk with
    ``nflverse_game_id`` alongside (null where the crosswalk has no ESPN event, which happens only
    before 2002: some 1999 games); ``season_type`` is ESPN's code (2 regular season, 3 postseason).

    Args:
        plays: :func:`nfl_team_summaries.input.prepare_plays` output for one season.
        yr: the season.
        espn_game_ids: :func:`nfl_team_summaries.crosswalk.load_espn_game_ids`.

    Returns:
        One row per (game, team) for the teams the fit rates (two or more games), sorted by
        ``team_id``, ``week``, ``nflverse_game_id``. Empty early in a season, before any team has
        played twice.

    Raises:
        ValueError: if a game's season type is not unique; or, from 2002 on, a game has no ESPN
            event id (a missing or stale crosswalk must fail, not publish null ids).
        TypeError: if a join key's dtype differs between the ledger and its inputs.
    """
    games = plays.select(pl.col("game_id").alias("nflverse_game_id"), "season_type").unique()
    dup = games.filter(pl.col("nflverse_game_id").is_duplicated())["nflverse_game_id"].to_list()
    if dup:
        raise ValueError(f"team_adjustment_ledger {yr}: season_type not unique for {dup[:5]}")
    led = cfb_adjusted_epa_ledger(plays.drop("season_type", strict=False), influence=True).rename(
        {"game_id": "nflverse_game_id"}
    )
    for name, other in (("games", games), ("crosswalk", espn_game_ids)):
        if led.schema["nflverse_game_id"] != other.schema["nflverse_game_id"]:
            raise TypeError(
                f"nflverse_game_id dtype: ledger {led.schema['nflverse_game_id']}, {name} "
                f"{other.schema['nflverse_game_id']}"
            )
    out = led.join(games, on="nflverse_game_id", how="left", validate="m:1").join(
        espn_game_ids.select("nflverse_game_id", "game_id"),
        on="nflverse_game_id",
        how="left",
        validate="m:1",
    )
    unmatched = sorted(out.filter(pl.col("game_id").is_null())["nflverse_game_id"].unique())
    if unmatched and yr >= ESPN_FIRST_SEASON:
        raise ValueError(
            f"team_adjustment_ledger {yr}: {len(unmatched)} game(s) have no ESPN event id in "
            f"nfl-raw's crosswalk (missing or stale?): {unmatched[:5]}"
        )
    return (
        out.with_columns(
            season=pl.lit(int(yr), dtype=pl.Int64),
            season_type=pl.col("season_type").replace_strict(
                _SEASON_TYPE_CODE, return_dtype=pl.Int64
            ),
            # ESPN team ids arrive as strings of integers: cast, never via float
            team_id=pl.col("team_id").cast(pl.Int64),
            opponent_id=pl.col("opponent_id").cast(pl.Int64),
        )
        .select([pl.col(c).cast(t) for c, t in OUTPUT_SCHEMA.items()])
        .sort("team_id", "week", "nflverse_game_id")
    )


def reconcile(ledger: pl.DataFrame, summaries: pl.DataFrame, *, label: str) -> float:
    """The largest |sum of a team's ``contribution`` - its summaries ``net_adj_epa``|.

    Args:
        ledger: :func:`build_ledger` output (or the published asset).
        summaries: the same season's ``nfl_team_summaries`` (``team_id``, ``net_adj_epa``).
        label: names the season in an error.

    Returns:
        The largest absolute difference over the rated teams.

    Raises:
        ValueError: when the two tables rate different teams, when neither rates any team (nothing
            to check is not a pass), or when any team is off by more than :data:`TOLERANCE`: then
            the ledger would contradict the number it explains.
    """
    rated = summaries.filter(pl.col("net_adj_epa").is_not_null()).select(
        pl.col("team_id").cast(pl.Int64), "net_adj_epa"
    )
    sums = ledger.group_by("team_id").agg(total=pl.col("contribution").sum())
    if sums.schema["team_id"] != rated.schema["team_id"]:
        raise TypeError(
            f"team_id dtype: ledger {sums.schema['team_id']}, summaries {rated.schema['team_id']}"
        )
    joined = sums.join(rated, on="team_id", how="full", coalesce=True, validate="1:1")
    missing = joined.filter(pl.col("total").is_null() | pl.col("net_adj_epa").is_null())
    if missing.height:
        raise ValueError(
            f"{label}: ledger and team_summaries rate different teams: "
            f"{sorted(missing['team_id'].to_list())}"
        )
    if joined.height == 0:
        raise ValueError(f"{label}: neither table rates a team; nothing to reconcile")
    worst = joined.select((pl.col("total") - pl.col("net_adj_epa")).abs().max()).item()
    if not worst <= TOLERANCE:
        raise ValueError(f"{label}: ledger sums miss team_summaries' net_adj_epa by {worst:.3g}")
    return float(worst)


class AssetMissing(FileNotFoundError):
    """The release has no asset at that URL (HTTP 404)."""


def _read_url(url: str, tries: int = 3) -> pl.DataFrame:
    """A parquet release asset; a dropped connection or a 5xx is retried, a 404 is :class:`AssetMissing`."""
    import requests

    for attempt in range(tries):
        try:
            resp = requests.get(url, timeout=300)
        except requests.RequestException:
            if attempt == tries - 1:
                raise
        else:
            if resp.status_code == 404:
                raise AssetMissing(url)
            if resp.status_code < 500 or attempt == tries - 1:
                resp.raise_for_status()
                return pl.read_parquet(io.BytesIO(resp.content))
        time.sleep(10 * 2**attempt)
    raise AssertionError("unreachable")


def load_summaries(season: int, summaries_dir: str | None, repo: str = REPO) -> pl.DataFrame:
    """``team_summaries_{season}.parquet`` from ``summaries_dir`` (must exist), else ``repo``'s release."""
    if summaries_dir is not None:
        return pl.read_parquet(Path(summaries_dir) / f"team_summaries_{season}.parquet")
    return _read_url(summaries_url(season, repo))


def _rates_no_team(season: int, repo: str) -> bool:
    """True when ``repo`` publishes no summaries for ``season`` or they rate no team (week 1, spring)."""
    try:
        summaries = _read_url(summaries_url(season, repo))
    except AssetMissing:
        return True
    return bool(summaries["net_adj_epa"].is_null().all())


def load_schedule(season: int) -> pl.DataFrame:
    """The season's nflverse schedule (``game_id``, ``location``); raises when it cannot be read.

    Stage 06 treats a failed read as "no neutral game"; the ledger refuses it (see the module notes).
    """
    from sportsdataverse.nfl import load_nfl_schedule

    sched = load_nfl_schedule(seasons=[season])
    if sched.height == 0 or "location" not in sched.columns:
        raise ValueError(f"nflverse schedule {season}: empty or no location column")
    return sched


def _parse_seasons(value: str) -> list[int]:
    start, _, end = value.partition(":")
    return list(range(int(start), int(end or start) + 1))


def _publish(parquet_sets: list[list[Path]], repo: str, dry_run: bool) -> None:
    from nfl_model_publish.artifacts import gh_retry
    from nfl_model_publish.pbp_manifest import fetch_manifest, upsert
    from nfl_model_publish.seasons import publish

    done = publish(parquet_sets, tag=TAG, repo=repo, dry_run=dry_run)
    logging.info("%s: %d uploaded, %d unchanged", TAG, len(done["uploaded"]), len(done["skipped"]))
    if dry_run:
        print(f"[dry-run] would upsert {MANIFEST} on {repo}:{TAG}")
        return
    # after the parquets, so a manifest row never names a file that is not there
    parquets = [next(f for f in files if f.name.endswith(".parquet")) for files in parquet_sets]
    path = parquets[0].parent / MANIFEST
    upsert(fetch_manifest(TAG, repo, name=MANIFEST), parquets).write_csv(path)
    gh_retry(["release", "upload", TAG, str(path), "--repo", repo, "--clobber"])


def check(seasons: list[int], repo: str = REPO) -> list[str]:
    """Read the published assets back as a consumer would and re-run the gate; the problems found.

    Per season: the parquet at its download URL has :data:`OUTPUT_SCHEMA` and reconciles with the
    published ``nfl_team_summaries``, and the tag's manifest row has its row count. A season with
    no ledger asset passes only when its published summaries are absent or rate no team, the cases
    where stage 10 writes nothing (so a span can run to the current season in spring or week 1).
    """
    from nfl_model_publish.pbp_manifest import fetch_manifest

    problems = []
    try:
        manifest = dict(
            fetch_manifest(TAG, repo, name=MANIFEST).select("season", "row_count").iter_rows()
        )
    except Exception as e:  # noqa: BLE001 -- reported with the seasons, not a traceback
        problems.append(f"manifest: {e}")
        manifest = {}
    for season in seasons:
        try:
            try:
                led = _read_url(_asset_url(repo, TAG, f"{STEM}_{season}.parquet"))
            except AssetMissing:
                if not _rates_no_team(season, repo):
                    problems.append(
                        f"{season}: no ledger asset, but nfl_team_summaries rates teams"
                    )
                else:
                    print(f"{season}: no ledger; the published summaries rate no team (expected)")
                continue
            if dict(led.schema) != OUTPUT_SCHEMA:
                problems.append(f"{season}: schema {dict(led.schema)}")
                continue
            worst = reconcile(
                led,
                _read_url(summaries_url(season, repo)),
                label=str(season),
            )
        except Exception as e:  # noqa: BLE001 -- every season is reported, not the first failure
            problems.append(f"{season}: {e}")
            continue
        if manifest.get(season) != led.height:
            problems.append(f"{season}: manifest row_count {manifest.get(season)} != {led.height}")
        print(
            f"{season}: {led.height} rows, {led['team_id'].n_unique()} teams, max |diff| {worst:.2e}"
        )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m nfl_data_10_team_adjustment_ledger", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--seasons", required=True, help="Single year (2025) or range (1999:2026).")
    parser.add_argument("--out", default="out/nfl_team_adjustment_ledger")
    parser.add_argument(
        "--pbp-dir", default=None, help="model_pbp_{season}.parquet dir (else the release)."
    )
    parser.add_argument(
        "--summaries-dir",
        default=None,
        help="team_summaries_{season}.parquet dir to reconcile against (else the release asset).",
    )
    parser.add_argument("--publish", action="store_true", help=f"Upload to {REPO}@{TAG}.")
    parser.add_argument("--dry-run", action="store_true", help="With --publish: plan only.")
    parser.add_argument(
        "--check", action="store_true", help="Read the published seasons back and re-run the gate."
    )
    parser.add_argument("--repo", default=REPO)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    seasons = _parse_seasons(args.seasons)
    if args.check:
        problems = check(seasons, args.repo)
        for p in problems:
            logging.error("check: %s", p)
        return 1 if problems else 0

    from nfl_espn_build.config import processing_version
    from nfl_model_publish.seasons import write_formats

    out = Path(args.out) / TAG
    stamp = {
        "processing_version": processing_version(),
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    sets: list[list[Path]] = []
    failed: list[int] = []
    for season in seasons:
        try:
            sched = load_schedule(season)
            plays = prepare_plays(
                load_model_pbp(season, args.pbp_dir),
                season,
                season_types=DEFAULT_SEASON_TYPES,
                schedule_fn=lambda seasons: sched,
            )
            if plays.height == 0:
                logging.warning("season %s: no scrimmage plays; nothing written", season)
                continue
            led = build_ledger(plays, season, load_espn_game_ids())
            summaries = load_summaries(season, args.summaries_dir, args.repo)
            if led.height == 0 and summaries["net_adj_epa"].is_null().all():
                # week 1: no team has two games, so neither table rates anyone. Not a failure, and
                # not a pass either: nothing is written until there is something to check.
                logging.warning("season %s: no team rated yet; nothing written", season)
                continue
            worst = reconcile(led, summaries, label=f"ledger {season}")
        except Exception:
            logging.exception("season %s: %s NOT written", season, TAG)
            failed.append(season)
            continue
        logging.info(
            "season %s: %d rows, %d teams, max |sum - net_adj_epa| %.2e",
            season,
            led.height,
            led["team_id"].n_unique(),
            worst,
        )
        sets.append(
            write_formats(led, out, f"{STEM}_{season}", metadata={**stamp, "season": str(season)})
        )
    if args.publish and sets:
        _publish(sets, args.repo, args.dry_run)
    if failed:
        logging.error("%s NOT built for season(s) %s (see above)", TAG, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
