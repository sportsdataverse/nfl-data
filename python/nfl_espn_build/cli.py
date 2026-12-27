"""CLI for ``nfl_espn_build`` -- ``-s/-e`` seasons, one or every dataset.

    python -m nfl_espn_build --dataset usage_yard_credits -s 2026 -e 2026
    python -m nfl_espn_build --dataset pbp -s 2025 -e 2025
    python -m nfl_espn_build --dataset all -s 2002 -e 2026 --workers 4
    python -m nfl_espn_build --dataset adv_box -s 2025 -e 2025 --publish

Processing (the slow step, ~8 s a game) runs once per game into the final
cache; every dataset is then cut from the cache. ``--no-process`` builds from
whatever is cached; ``--reprocess`` rebuilds every final regardless of its
stamp.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from nfl_espn_build.build import (
    UsageGateError,
    _upsert_manifest,
    build_season,
    manifest_path,
    output_path,
)
from nfl_espn_build.config import (
    ADV_ORDER,
    ALL_ORDER,
    REGISTRY,
    TENDENCIES_ORDER,
    USAGE_ADV_ORDER,
    USAGE_LEADERBOARD_ORDER,
)
from nfl_espn_build.ingest import EspnStore, resolve_raw_root
from nfl_espn_build.native_cpoe import NativeMatchError
from nfl_espn_build.process import process_season
from nfl_espn_build.publish import (
    DEFAULT_REPO,
    PUBLISH_HELD,
    merge_published_manifest,
    publish_files,
)
from nfl_espn_build.qa import QAGateError

GROUPS = {
    "all": ALL_ORDER,
    "adv_box": ADV_ORDER,
    # A single cut of both yard-credit products. Detail must precede its
    # board so verification reads the actual files destined for upload.
    "usage_yard_credits": [
        "adv_player_usage",
        "adv_position_group_usage",
        "usage_players",
        "usage_position_groups",
    ],
    "usage_box": USAGE_ADV_ORDER,
    "usage_leaderboards": USAGE_LEADERBOARD_ORDER,
    "tendencies": TENDENCIES_ORDER,
}


#: exit code when a dataset was held back and everything else was built: the scripts carry on, then end with it
HELD_EXIT = 3


def build_parser() -> argparse.ArgumentParser:
    # allow_abbrev=False: the numbered shims inject --dataset and refuse a caller's
    # own; an abbreviated --dat would slip past that check and win
    ap = argparse.ArgumentParser(
        prog="nfl_espn_build", description=__doc__.split("\n\n")[0], allow_abbrev=False
    )
    ap.add_argument("--dataset", required=True, choices=sorted(REGISTRY) + sorted(GROUPS))
    ap.add_argument("-s", "--start-year", type=int, required=True)
    ap.add_argument("-e", "--end-year", type=int, default=None)
    ap.add_argument(
        "--raw-dir",
        default=None,
        help="nfl-raw checkout (or its nfl/espn); default: sibling, else HTTP",
    )
    ap.add_argument("--cache-dir", default=".cache/nfl_espn_final", help="per-game final cache")
    ap.add_argument("--out", default="out/espn_nfl", help="parquet output root")
    ap.add_argument("--workers", type=int, default=2, help="processor workers (spawned processes)")
    ap.add_argument(
        "--reprocess", action="store_true", help="rebuild every final, ignoring the cache stamp"
    )
    ap.add_argument("--no-process", action="store_true", help="build from cached finals only")
    ap.add_argument(
        "--publish", action="store_true", help="upload each season parquet to its espn_nfl_* tag"
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="with --publish: plan uploads, send nothing"
    )
    ap.add_argument(
        "--gate-season",
        action="store_true",
        help="manual all-dataset rebuild: build Paper Index and require G-NFL-1 before any upload",
    )
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument(
        "--no-careers",
        action="store_true",
        help="skip the season-less coach_careers table (a per-season reprocess publishes it once at the end)",
    )
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument(
        "--completed-pbp", type=Path, help="Write completed PBP seasons for this run to a fresh file"
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="[%(asctime)s] %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
    log = logging.getLogger("nfl_espn_build")
    datasets = GROUPS.get(args.dataset, [args.dataset])
    # coach_careers sums EVERY written coach season into one season-less file:
    # cut and publish it once after the loop, never per season (a per-season
    # cut would publish a partial career table mid-run)
    careers = "coach_careers" in datasets and not args.no_careers
    datasets = [d for d in datasets if d != "coach_careers"]
    end = args.end_year if args.end_year is not None else args.start_year
    if end < args.start_year:
        build_parser().error("--end-year must be >= --start-year")
    if args.gate_season and (
        args.dataset != "all" or not args.raw_dir or not args.no_careers or end != args.start_year
    ):
        build_parser().error(
            "--gate-season requires one season, --dataset all, --raw-dir and --no-careers"
        )
    seasons = list(range(args.start_year, end + 1))
    store = EspnStore(resolve_raw_root(args.raw_dir))
    log.info(
        "raw root: %s | seasons %s-%s | datasets %s", store.root, seasons[0], seasons[-1], datasets
    )

    if args.completed_pbp is not None:
        args.completed_pbp.touch(exist_ok=False)
    failed = 0
    gate_failed: list[int] = []
    held: list[str] = []
    # coach seasons this run wrote: careers read these from --out, every other one from the tag
    coach_written: set[int] = set()
    for season in seasons:
        if not args.no_process:
            tally = process_season(
                store, season, args.cache_dir, workers=args.workers, reprocess=args.reprocess
            )
            if tally.get("failed"):
                # a failed game has no current final; a dataset cut now would
                # silently miss it (or carry a stale one), so neither build nor
                # publish this season -- rerun after the failure is fixed
                failed += tally["failed"]
                log.error(
                    "season %s: %d game(s) failed to process; build and publish skipped",
                    season,
                    tally["failed"],
                )
                continue
            if tally.get("no_clocks"):  # published on ESPN's clock; the exit code says to run it again
                held.append(f"snap clocks {season}")
        try:
            written = build_season(
                datasets, season, cache_dir=args.cache_dir, out=args.out, store=store, held=held
            )
        except (NativeMatchError, QAGateError, UsageGateError) as exc:
            # not published; the next season still runs. Drop the held pbp so a later
            # season's rolling_windows fetches the published one as history instead.
            gate_failed.append(season)
            for name in datasets:  # no held-season manifest row may reach a first release
                _upsert_manifest(REGISTRY[name], season, None, args.out)
            if "pbp" in datasets:  # only the pbp this run cut; never a file it did not write
                output_path(REGISTRY["pbp"], season, args.out).unlink(missing_ok=True)
            log.error("%s: season %s not published", exc, season)
            continue
        if args.gate_season:
            # Keep the same written set through both checks and publication. A second
            # build could see a different native season and reverse a passing hold.
            from nfl_team_summaries import paper_index

            from nfl_espn_build import gate

            pbp = written.get("pbp")
            if pbp is None:
                log.error("season %s: no fresh pbp for G-NFL-1", season)
                return 1
            if paper_index.main(
                [
                    "--seasons",
                    str(season),
                    "--pbp-dir",
                    str(pbp.parent),
                    "--out",
                    str(Path(args.out) / "paper_index_games"),
                ]
            ):
                return 1
            if gate.main(
                ["--pbp-dir", str(pbp.parent), "--raw-dir", args.raw_dir, "-s", str(season)]
            ):
                log.error("season %s: G-NFL-1 failed, nothing published", season)
                return 1
        if written.get("coach_tendencies") is not None:
            coach_written.add(season)
        if args.publish:
            for name, path in written.items():
                if path is None:
                    continue
                if name in PUBLISH_HELD:
                    log.info("%s: built, publish held (see publish.PUBLISH_HELD)", name)
                    continue
                spec = REGISTRY[name]
                # the manifest rides with the season parquet so the tag itself
                # records which processing_version cut each season
                manifest = manifest_path(spec, args.out)
                if not args.dry_run:
                    # the tag's other seasons stay listed: merge into the published manifest
                    merge_published_manifest(manifest, season, spec.tag, repo=args.repo)
                files = [path, manifest]
                if name == "qa":
                    # the season summary (error-free share + drift findings)
                    # is part of the asset, not a build artefact
                    from nfl_espn_build.qa import summary_path

                    files.append(summary_path(path))
                publish_files(spec.tag, files, repo=args.repo, dry_run=args.dry_run)
        # Only attest to this invocation's completed cuts, after all requested uploads.
        # A later refusal must not lose these seasons or authorize an old file on disk.
        if args.completed_pbp is not None and written.get("pbp") is not None:
            with args.completed_pbp.open("a", encoding="utf-8") as receipt:
                print(season, file=receipt)
    if careers and failed:
        log.error(
            "coach_careers skipped: %d game(s) failed, so the career table would be partial", failed
        )
    elif careers:
        try:
            written = build_season(
                ["coach_careers"],
                seasons[-1],
                cache_dir=args.cache_dir,
                out=args.out,
                coach_written=frozenset(coach_written),
            )
        except RuntimeError as exc:  # a coach-season history gap: publish nothing, fail the run
            log.error("coach_careers skipped: %s", exc)
            return 1
        if args.publish:
            for name, path in written.items():
                if path is not None:
                    publish_files(REGISTRY[name].tag, [path], repo=args.repo, dry_run=args.dry_run)
    if failed:
        log.error("%d game(s) failed to process; see the log", failed)
    if gate_failed:
        log.error("season(s) %s failed a validation gate and were not published", gate_failed)
    if held:
        log.error("not built or published: %s (see the log)", held)
    if failed or gate_failed:
        return 1
    return HELD_EXIT if held else 0
