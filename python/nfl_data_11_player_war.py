"""Stage 11: ``nfl_player_war``, offensive player wins above replacement by the nflWAR method.

sdv-py ``nfl_player_war`` (a port of ryurko/nflWAR: four varying-intercept WPA models per season,
REML, position replacement pools, drive-level bootstrap) over one season of ``nfl_model_pbp``: QBs,
RBs/FBs, WRs and TEs, regular season only, one row per player-season with ``war`` and, with
``--n-boot``, nflWAR's percentile interval (``war_sd``, ``war_lower``, ``war_upper``). Air and
yards-after-catch WPA start in 2006 in the model pbp, so earlier seasons are skipped.

**Gate.** A season is written only when its frame has sdv-py's ``NFL_PLAYER_WAR_SCHEMA``, that one
season, one row per ``player_id``, at least one rated player, no NaN / infinite ``war``, and (with
resamples) at least half of them fit and a ``war_sd`` on every rated row. A null ``war`` is allowed
only in the season in progress: sdv-py leaves it null when a position has no replacement-level
player, which a few weeks of games can produce and a full season cannot (so a null in a completed
season is a degenerate fit and fails it; sdv-py turns a NaN into null before the gate sees it). A
season with no regular-season play yet writes nothing and is not a failure, as a week-1 season in
stage 10; any other empty result from sdv-py (too little air WPA) fails the season.

A ``model_pbp`` reprocess does not rerun this stage (``scripts/reprocess_nfl_model_pbp.sh`` leaves it
out: about 20 min a season): rerun it over the reprocessed range afterwards.

Seasons run in parallel, one per process (``--workers``), each pinned to one BLAS thread. One
parquet + rds + csv.gz per season (``nfl_player_war_{season}``), parquet last, then
``timestamp.json`` and the ``nfl_player_war_in_data_repo.csv`` manifest row:
``nfl_model_publish.seasons``' publish path, as stage 10.

    python -m nfl_data_11_player_war --seasons 2006:2025 --n-boot 200 --workers 4 --publish
    python -m nfl_data_11_player_war --seasons 2026 --pbp-dir out/model_pbp --publish
"""

from __future__ import annotations

import os

# before numpy loads: each worker process fits its own season, so one BLAS thread apiece
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import datetime as dt  # noqa: E402
import logging  # noqa: E402
import sys  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from multiprocessing import get_context  # noqa: E402
from pathlib import Path  # noqa: E402

import polars as pl  # noqa: E402

REPO = "sportsdataverse/sportsdataverse-data"
TAG = "nfl_player_war"
STEM = "nfl_player_war"
MANIFEST = f"{TAG}_in_data_repo.csv"
#: air / yards-after-catch WPA start here in nfl_model_pbp (2003 and 2004 carry it on 1-3 plays)
FIRST_SEASON = 2006


def current_season(today: dt.date | None = None) -> int:
    """The NFL season in progress (or just ended): January and February belong to the year before."""
    today = today or dt.date.today()
    return today.year if today.month >= 3 else today.year - 1


def gate(war: pl.DataFrame, season: int, n_boot: int, *, complete: bool) -> None:
    """Raise ``ValueError`` unless ``war`` is a publishable season (see the module docstring).

    ``complete``: the season is over, so no ``war`` may be null.
    """
    from sportsdataverse.nfl.nfl_player_war import NFL_PLAYER_WAR_SCHEMA

    if dict(war.schema) != dict(NFL_PLAYER_WAR_SCHEMA):
        raise ValueError(f"{season}: schema {dict(war.schema)}")
    rated = war.filter(pl.col("war").is_not_null())
    used = war["n_boot"].unique().to_list()
    problems = [
        (rated.height == 0, "no rated player"),
        (
            war["season"].unique().to_list() != [season],
            f"seasons {war['season'].unique().to_list()}",
        ),
        (war["player_id"].is_duplicated().any(), "duplicate player_id"),
        (not rated["war"].is_finite().all(), "NaN or infinite war"),
        (complete and rated.height < war.height, f"{war.height - rated.height} null war"),
        # sdv-py drops a resample too thin to fit and records how many it used
        (
            len(used) != 1 or not (n_boot // 2 < used[0] <= n_boot or used[0] == n_boot == 0),
            f"n_boot {used} for {n_boot} asked",
        ),
        (n_boot > 0 and rated["war_sd"].is_null().any(), "war_sd missing on a rated player"),
    ]
    bad = [msg for failed, msg in problems if failed]
    if bad:
        raise ValueError(f"{season}: " + "; ".join(bad))


def build_season(season: int, pbp_dir: str | None, n_boot: int) -> pl.DataFrame | None:
    """One season's gated ``nfl_player_war`` frame, from ``pbp_dir`` or the release.

    ``None`` when the season has no regular-season play yet (a pre-kickoff build publishes an empty
    model pbp, without the columns sdv-py needs).
    """
    from sportsdataverse.nfl import load_nfl_model_pbp, nfl_player_war

    pbp = (
        pl.read_parquet(Path(pbp_dir) / f"model_pbp_{season}.parquet")
        if pbp_dir
        else load_nfl_model_pbp([season])
    )
    if pbp.height == 0 or pbp.filter(pl.col("season_type") == "REG").is_empty():
        return None
    war = nfl_player_war(pbp, n_boot=n_boot)
    if war.height == 0:
        raise ValueError(f"{season}: sdv-py rated nobody (too little air WPA?); see its warning")
    gate(war, season, n_boot, complete=season < current_season())
    return war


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m nfl_data_11_player_war", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--seasons", required=True, help="Single year (2025) or range (2006:2025).")
    parser.add_argument("--out", default="out/nfl_player_war")
    parser.add_argument(
        "--pbp-dir", default=None, help="model_pbp_{season}.parquet dir (else the release)."
    )
    parser.add_argument(
        "--n-boot", type=int, default=200, help="Drive-level resamples (0: none, else at least 2)."
    )
    parser.add_argument("--workers", type=int, default=1, help="Seasons fit in parallel.")
    parser.add_argument("--publish", action="store_true", help=f"Upload to {REPO}@{TAG}.")
    parser.add_argument("--dry-run", action="store_true", help="With --publish: plan only.")
    parser.add_argument("--repo", default=REPO)
    args = parser.parse_args(argv)
    if args.n_boot == 1 or args.n_boot < 0:
        parser.error("--n-boot is 0 or at least 2 (an interval needs two resamples)")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    start, _, end = args.seasons.partition(":")
    seasons = [s for s in range(int(start), int(end or start) + 1) if s >= FIRST_SEASON]
    if not seasons:
        logging.warning("no season at or after %d in %s; nothing to do", FIRST_SEASON, args.seasons)
        return 0

    from importlib.metadata import version

    from nfl_espn_build.config import processing_version
    from nfl_model_publish.seasons import write_formats

    out = Path(args.out) / TAG
    stamp = {
        "processing_version": processing_version(),
        "sportsdataverse_version": version("sportsdataverse"),
        "n_boot": str(args.n_boot),
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    sets: list[list[Path]] = []
    failed: list[int] = []
    # spawn, not fork: a forked child inherits polars' started thread pool and deadlocks on its locks
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=get_context("spawn")) as pool:
        futures = {s: pool.submit(build_season, s, args.pbp_dir, args.n_boot) for s in seasons}
        for season, fut in futures.items():
            try:
                war = fut.result()
                if war is None:
                    logging.warning(
                        "season %s: no regular-season play yet; nothing written", season
                    )
                    continue
                sets.append(
                    write_formats(
                        war, out, f"{STEM}_{season}", metadata={**stamp, "season": str(season)}
                    )
                )
            except Exception:
                logging.exception("season %s: %s NOT written", season, TAG)
                failed.append(season)
                continue
            logging.info(
                "season %s: %d players (%d rated), war %.1f total, max %.2f",
                season,
                war.height,
                war["war"].drop_nulls().len(),
                war["war"].sum(),
                war["war"].max(),
            )
    if args.publish and sets:
        _publish(sets, args.repo, args.dry_run)
    if failed:
        logging.error("%s NOT built for season(s) %s (see above)", TAG, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
