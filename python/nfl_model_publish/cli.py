"""CLI entrypoint for nfl_model_publish.

Usage::

    python -m nfl_model_publish seasons \\
        --parquet-dir <dir> [--work out/seasons] \\
        [--datasets model_pbp pbp_train] (--publish | --dry-run)

    python -m nfl_model_publish bundle \\
        [--models models] [--decision-out out] \\
        [--stage-dir build/nfl_model_artifacts] (--publish | --dry-run)

    python -m nfl_model_publish artifacts \\
        --models <dir> \\
        --tag <a release other than nfl_model_artifacts> \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish pbp \\
        --parquet-dir <dir> \\
        [--tag nfl_model_pbp] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish pbp-manifest \\
        (--parquet-dir <dir> | --stale 1999:2026 | --check 1999:2026) \\
        [--tag nfl_model_pbp] \\
        [--repo sportsdataverse/sportsdataverse-data]

    python -m nfl_model_publish freshness --parquet-dir <dir>

    python -m nfl_model_publish scoring-models [--cache-key]

    python -m nfl_model_publish playstats \\
        --parquet-dir <dir> \\
        [--tag nfl_play_stats] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish rosters \\
        --seasons 2022:2024 \\
        --out <dir> \\
        [--tag nfl_rosters] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish players \\
        --out <dir> \\
        [--tag nfl_players] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish player-stats \\
        --out <dir> \\
        [--seasons 1999:2024] \\
        [--tag nfl_player_stats] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish team-stats \\
        --out <dir> \\
        [--seasons 1999:2024] \\
        [--tag nfl_team_stats] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish qbr \\
        --out <dir> \\
        [--seasons 2006:2024] \\
        [--tag nfl_espn_qbr] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]

    python -m nfl_model_publish decision_models-artifacts \\
        --out-dir <dir> \\
        [--train] \\
        [--bundle-dir <dir>] \\
        [--repo sportsdataverse/sportsdataverse-data] \\
        [--dry-run]
"""

from __future__ import annotations

import argparse
import sys

import requests

from .artifacts import upload_artifacts

_REPO_DEFAULT = "sportsdataverse/sportsdataverse-data"


def _parse_seasons(spec: str) -> list[int]:
    """Parse a ``"start:end"`` (inclusive) or single ``"year"`` season spec.

    Args:
        spec: Either ``"2022:2024"`` (inclusive range) or a single ``"2023"``.

    Returns:
        Ascending list of seasons.

    Raises:
        argparse.ArgumentTypeError: On malformed input or an inverted range.
    """
    try:
        if ":" in spec:
            lo_s, hi_s = spec.split(":", 1)
            lo, hi = int(lo_s), int(hi_s)
        else:
            lo = hi = int(spec)
    except ValueError as exc:  # noqa: BLE001 - re-raise as argparse error
        raise argparse.ArgumentTypeError(
            f"invalid --seasons {spec!r}: expected 'YYYY' or 'YYYY:YYYY'"
        ) from exc
    if hi < lo:
        raise argparse.ArgumentTypeError(
            f"invalid --seasons {spec!r}: end {hi} precedes start {lo}"
        )
    return list(range(lo, hi + 1))


def _add_repo_dry(p: argparse.ArgumentParser) -> None:
    """Attach the shared ``--repo`` + ``--dry-run`` options to a subparser."""
    p.add_argument(
        "--repo",
        default=_REPO_DEFAULT,
        help="Target GitHub repository (owner/name).",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Build/plan but do not upload.",
    )


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="nfl_model_publish")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser(
        "artifacts",
        help="Upload .ubj + cards to a release OTHER than nfl_model_artifacts (models publish with `bundle`).",
    )
    a.add_argument(
        "--models", required=True, help="Directory containing *.ubj model files."
    )
    a.add_argument("--tag", default="nfl_model_artifacts", help="GitHub release tag.")
    _add_repo_dry(a)

    pbp = sub.add_parser(
        "pbp", help="Upload compiled model-PBP parquet files to a release."
    )
    pbp.add_argument(
        "--parquet-dir",
        required=True,
        help="Directory containing model_pbp_*.parquet files.",
    )
    pbp.add_argument("--tag", default="nfl_model_pbp", help="GitHub release tag.")
    pbp.add_argument(
        "--no-manifest",
        action="store_true",
        help="Skip the nfl_model_pbp_in_data_repo.csv upsert (the reprocess stamps it "
        "only after the season's stages 06-08 finish).",
    )
    _add_repo_dry(pbp)

    se = sub.add_parser(
        "seasons",
        help="Per season: model_pbp + nfl_pbp_train as parquet + rds + csv.gz; upload what changed.",
    )
    se.add_argument(
        "--parquet-dir", required=True, help="Directory containing model_pbp_*.parquet files."
    )
    se.add_argument(
        "--work", default="out/seasons", help="Where {model_pbp,pbp_train}/<name>.* are written."
    )
    se.add_argument(
        "--datasets",
        nargs="+",
        choices=["model_pbp", "pbp_train"],
        default=["model_pbp", "pbp_train"],
    )
    se.add_argument("--tag", default="nfl_model_pbp", help="GitHub release tag.")
    se.add_argument(
        "--publish", action="store_true", help="Upload the changed files (parquet last)."
    )
    _add_repo_dry(se)

    bu = sub.add_parser(
        "bundle",
        help="Stage every NFL model (models/manifest.yaml) as the nfl_model_artifacts bundle; upload what changed.",
    )
    bu.add_argument("--models", default="models", help="play_level output (<model>.ubj + <model>.json).")
    bu.add_argument("--decision-out", default="out", help="decision_models output directory.")
    bu.add_argument("--stage-dir", default="build/nfl_model_artifacts", help="Where the bundle is staged.")
    bu.add_argument(
        "--stages",
        default=None,
        help='The stages that ran (pipeline selectors, space-separated; "" = all): each must have '
        "written its artifact. Omitted: none required.",
    )
    bu.add_argument("--tag", default="nfl_model_artifacts", help="GitHub release tag.")
    bu.add_argument("--publish", action="store_true", help="Upload the changed files (MANIFEST.json last).")
    _add_repo_dry(bu)

    pm = sub.add_parser(
        "pbp-manifest",
        help="The nfl_model_pbp processing-version manifest: stamp, list stale seasons, or gate.",
    )
    act = pm.add_mutually_exclusive_group(required=True)
    act.add_argument(
        "--parquet-dir",
        help="Upsert these model_pbp_*.parquet seasons' stamps into the release manifest.",
    )
    act.add_argument(
        "--stale",
        type=_parse_seasons,
        metavar="SEASONS",
        help="Print the seasons whose published stamp is not the installed processing_version.",
    )
    act.add_argument(
        "--check",
        type=_parse_seasons,
        metavar="SEASONS",
        help="Exit 1 unless every season is in the manifest on the current SCHEMA_REV.",
    )
    pm.add_argument("--tag", default="nfl_model_pbp", help="GitHub release tag.")
    _add_repo_dry(pm)

    fr = sub.add_parser(
        "freshness",
        help="Exit 1 if a season lacks completed games or reviewed 1999 player repairs "
        "(run before publishing).",
    )
    fr.add_argument(
        "--parquet-dir", required=True, help="Directory containing model_pbp_*.parquet files."
    )

    sm = sub.add_parser(
        "scoring-models",
        help="Make the cached models `--enrich` downloads match the release's MANIFEST.json, "
        "or exit 1 (run before the build).",
    )
    sm.add_argument(
        "--cache-key",
        action="store_true",
        help="Only print a cache key made from the published sha256s; download nothing.",
    )

    psx = sub.add_parser(
        "playstats",
        help="Upload pre-built long-format play-stats parquet to a release.",
    )
    psx.add_argument(
        "--parquet-dir",
        required=True,
        help="Directory containing play_stats_*.parquet files "
        "(from `python -m native_pbp build-playstats`).",
    )
    psx.add_argument("--tag", default="nfl_play_stats", help="GitHub release tag.")
    _add_repo_dry(psx)

    r = sub.add_parser("rosters", help="Build + upload SDV-native NFL season rosters.")
    r.add_argument(
        "--seasons",
        required=True,
        type=_parse_seasons,
        help="Season range 'YYYY:YYYY' (inclusive) or a single 'YYYY'.",
    )
    r.add_argument(
        "--out",
        required=True,
        help="Output directory for roster_{season}.parquet files.",
    )
    r.add_argument("--tag", default="nfl_rosters", help="GitHub release tag.")
    _add_repo_dry(r)

    pl = sub.add_parser(
        "players", help="Build + upload the SDV-native NFL player index."
    )
    pl.add_argument(
        "--out", required=True, help="Output directory for players.parquet."
    )
    pl.add_argument("--tag", default="nfl_players", help="GitHub release tag.")
    _add_repo_dry(pl)

    ps = sub.add_parser(
        "player-stats", help="Build + upload SDV-native NFL week-level player stats."
    )
    ps.add_argument(
        "--seasons",
        type=_parse_seasons,
        default=list(range(1999, 2025)),
        help="Season range 'YYYY:YYYY' (inclusive) or a single 'YYYY' (default 1999:2024).",
    )
    ps.add_argument(
        "--out", required=True, help="Output directory for player_stats.parquet."
    )
    ps.add_argument("--tag", default="nfl_player_stats", help="GitHub release tag.")
    _add_repo_dry(ps)

    ts = sub.add_parser(
        "team-stats", help="Build + upload SDV-native NFL week-level team stats."
    )
    ts.add_argument(
        "--seasons",
        type=_parse_seasons,
        default=list(range(1999, 2025)),
        help="Season range 'YYYY:YYYY' (inclusive) or a single 'YYYY' (default 1999:2024).",
    )
    ts.add_argument(
        "--out", required=True, help="Output directory for team_stats.parquet."
    )
    ts.add_argument("--tag", default="nfl_team_stats", help="GitHub release tag.")
    _add_repo_dry(ts)

    q = sub.add_parser(
        "qbr", help="Build + upload SDV-native ESPN QBR (season-level + week-level)."
    )
    q.add_argument(
        "--seasons",
        type=_parse_seasons,
        default=list(range(2006, 2025)),
        help="Season range 'YYYY:YYYY' (inclusive) or a single 'YYYY' (default 2006:2024).",
    )
    q.add_argument(
        "--out",
        required=True,
        help="Output directory for qbr_season_level.parquet + qbr_week_level.parquet.",
    )
    q.add_argument("--tag", default="nfl_espn_qbr", help="GitHub release tag.")
    _add_repo_dry(q)

    t7 = sub.add_parser(
        "decision_models-artifacts",
        help="Train (--train) the decision_models suite, report digests and copy two_pt / fg / punt to "
        "--bundle-dir for sdv-py; uploads nothing (publish with `bundle`).",
    )
    t7.add_argument(
        "--out-dir",
        default="out",
        help="Directory with (or to receive) the trained decision_models artifacts.",
    )
    t7.add_argument(
        "--train",
        action="store_true",
        help="Run decision_models train-all into --out-dir first (else read existing).",
    )
    t7.add_argument(
        "--nrounds",
        type=int,
        default=None,
        help="Override nrounds when --train (smoke runs).",
    )
    t7.add_argument("--source", default="nflverse", help="PBP source for --train.")
    t7.add_argument(
        "--bundle-dir",
        default=None,
        help="Copy two_pt/fg/punt only from a matching, passing full train-all run.",
    )
    _add_repo_dry(t7)

    return ap


def _print_result(res: dict, repo: str, dry_run: bool) -> None:
    created = " (created release)" if res.get("created_release") else ""
    suffix = " (dry-run)" if dry_run else ""
    print(
        f"publish: uploaded={res['uploaded']} files={len(res['files'])} "
        f"-> {repo}:{res['tag']}{created}{suffix}"
    )


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    # Direct uploads can bypass the workflow's separate schedule freshness step.
    if args.cmd == "pbp" or (args.cmd == "seasons" and (args.publish or args.dry_run)):
        from native_pbp.identities import identity_problems

        problems = identity_problems(args.parquet_dir)
        if problems:
            for problem in problems[:5]:
                print(f"refusing to publish: {problem}")
            return 1
    if args.cmd == "artifacts":
        if args.tag == "nfl_model_artifacts":  # its uploads would not be in the bundle's MANIFEST.json
            print("artifacts: models publish to nfl_model_artifacts with `nfl_model_publish bundle`; "
                  "pass --tag for any other release")
            return 1
        res = upload_artifacts(args.models, args.tag, args.repo, dry_run=args.dry_run)
        _print_result(res, args.repo, args.dry_run)
    elif args.cmd == "pbp":
        res = upload_artifacts(
            args.parquet_dir,
            args.tag,
            args.repo,
            pattern="model_pbp_*.parquet",
            dry_run=args.dry_run,
        )
        _print_result(res, args.repo, args.dry_run)
        if res["files"] and not args.no_manifest:
            from .pbp_manifest import publish_manifest

            publish_manifest(args.parquet_dir, args.tag, args.repo, dry_run=args.dry_run)
    elif args.cmd == "seasons":
        from .seasons import main as seasons_main

        return seasons_main(args)
    elif args.cmd == "bundle":
        from .bundle import main as bundle_main

        return bundle_main(args)
    elif args.cmd == "pbp-manifest":
        from . import pbp_manifest as pm

        if args.parquet_dir:
            out = pm.publish_manifest(args.parquet_dir, args.tag, args.repo, dry_run=args.dry_run)
            print(f"manifest: {out.name} -> {args.repo}:{args.tag}")
            return 0
        manifest = pm.fetch_manifest(args.tag, args.repo)
        if args.stale:
            print(" ".join(map(str, pm.stale_seasons(manifest, args.stale))))
            return 0
        seasons = pm.published_seasons(pm.release_assets(args.tag, args.repo), args.check)
        unpublished = sorted(set(args.check) - set(seasons))
        if unpublished:
            print(f"pbp-manifest: no model_pbp asset yet, not gated: {unpublished}")
        problems = pm.rev_problems(manifest, seasons)
        for p in problems:
            print(f"pbp-manifest: {p}")
        print(
            f"pbp-manifest: {len(seasons) - len(problems)}/{len(seasons)} published season(s) on "
            f"SCHEMA_REV {pm.SCHEMA_REV}"
        )
        return 1 if problems else 0
    elif args.cmd == "freshness":
        from .freshness import check_dir

        problems = check_dir(args.parquet_dir)
        for p in problems:
            print(f"freshness: STALE {p}")
        if problems:
            print("freshness: refusing to publish an incomplete build")
            return 1
        print(f"freshness: {args.parquet_dir} covers every completed game")
    elif args.cmd == "scoring-models":
        from . import scoring_models as sm

        try:
            digests = sm.published_digests(sm.fetch_manifest())
            if args.cache_key:
                print(sm.cache_key(digests))
                return 0
            fetched = sm.refresh(digests)
        except (ValueError, FileNotFoundError, requests.RequestException) as exc:
            # stderr: the workflow reads stdout into the cache key
            print(
                f"scoring-models: {exc}\nRun the job again. If it fails the same way, the "
                "nfl_model_artifacts release and its MANIFEST.json disagree: publish both again.",
                file=sys.stderr,
            )
            return 1
        print(
            f"scoring-models: {len(digests)} match the release's manifest "
            f"(downloaded: {', '.join(fetched) or 'none'})"
        )
    elif args.cmd == "playstats":
        res = upload_artifacts(
            args.parquet_dir,
            args.tag,
            args.repo,
            pattern="play_stats_*.parquet",
            dry_run=args.dry_run,
        )
        _print_result(res, args.repo, args.dry_run)
    elif args.cmd == "rosters":
        from .builders import build_rosters

        built = build_rosters(args.seasons, args.out)
        total_rows = sum(b["rows"] for b in built)
        res = upload_artifacts(
            args.out,
            args.tag,
            args.repo,
            pattern="roster_*.parquet",
            dry_run=args.dry_run,
        )
        created = " (created release)" if res.get("created_release") else ""
        suffix = " (dry-run)" if args.dry_run else ""
        print(
            f"publish: seasons={len(built)} rows={total_rows} "
            f"uploaded={res['uploaded']} files={len(res['files'])} "
            f"-> {args.repo}:{res['tag']}{created}{suffix}"
        )
    elif args.cmd == "players":
        from .builders import build_players

        built = build_players(args.out)
        res = upload_artifacts(
            args.out,
            args.tag,
            args.repo,
            pattern="players.parquet",
            dry_run=args.dry_run,
        )
        created = " (created release)" if res.get("created_release") else ""
        suffix = " (dry-run)" if args.dry_run else ""
        print(
            f"publish: rows={built['rows']} "
            f"uploaded={res['uploaded']} files={len(res['files'])} "
            f"-> {args.repo}:{res['tag']}{created}{suffix}"
        )
    elif args.cmd == "player-stats":
        from .builders import build_player_stats

        built = build_player_stats(args.seasons, args.out)
        res = upload_artifacts(
            args.out,
            args.tag,
            args.repo,
            pattern="player_stats.parquet",
            dry_run=args.dry_run,
        )
        created = " (created release)" if res.get("created_release") else ""
        suffix = " (dry-run)" if args.dry_run else ""
        seasons = built["seasons"]
        print(
            f"publish: seasons={min(seasons)}-{max(seasons)} rows={built['rows']} "
            f"uploaded={res['uploaded']} files={len(res['files'])} "
            f"-> {args.repo}:{res['tag']}{created}{suffix}"
        )
    elif args.cmd == "team-stats":
        from .builders import build_team_stats

        built = build_team_stats(args.seasons, args.out)
        res = upload_artifacts(
            args.out,
            args.tag,
            args.repo,
            pattern="team_stats.parquet",
            dry_run=args.dry_run,
        )
        created = " (created release)" if res.get("created_release") else ""
        suffix = " (dry-run)" if args.dry_run else ""
        seasons = built["seasons"]
        print(
            f"publish: seasons={min(seasons)}-{max(seasons)} rows={built['rows']} "
            f"uploaded={res['uploaded']} files={len(res['files'])} "
            f"-> {args.repo}:{res['tag']}{created}{suffix}"
        )
    elif args.cmd == "qbr":
        from .builders import build_qbr

        built = build_qbr(args.seasons, args.out)
        res = upload_artifacts(
            args.out,
            args.tag,
            args.repo,
            pattern="qbr_*_level.parquet",
            dry_run=args.dry_run,
        )
        created = " (created release)" if res.get("created_release") else ""
        suffix = " (dry-run)" if args.dry_run else ""
        seasons = built["seasons"]
        print(
            f"publish: seasons={min(seasons)}-{max(seasons)} "
            f"season_rows={built['season_rows']} week_rows={built['week_rows']} "
            f"uploaded={res['uploaded']} files={len(res['files'])} "
            f"-> {args.repo}:{res['tag']}{created}{suffix}"
        )
    elif args.cmd == "decision_models-artifacts":
        from pathlib import Path

        from .decision_models_artifacts import publish_decision_models_artifacts

        res = publish_decision_models_artifacts(
            Path(args.out_dir),
            args.repo,
            train=args.train,
            nrounds_override=args.nrounds,
            source=args.source,
            bundle_dir=args.bundle_dir,
            dry_run=args.dry_run,
        )
        suffix = " (dry-run)" if args.dry_run else ""
        n_up = sum(1 for u in res["uploads"] if u.get("uploaded"))
        created = (
            f" (created {','.join(res['created_releases'])})"
            if res["created_releases"]
            else ""
        )
        print(
            f"publish: decision_models uploads={len(res['uploads'])} (uploaded={n_up}) "
            f"bundle={len(res['bundle'])} missing={len(res['missing'])} "
            f"-> {args.repo}{created}{suffix}"
        )
        for u in res["uploads"]:
            print(
                f"  upload  {u['name']:18s} -> {args.repo}:{u['tag']:20s} "
                f"{u['size_bytes']:>10,}B  sha256={u['sha256'][:12]}"
            )
        for b in res["bundle"]:
            dest = b.get("copied_to") or "(no --bundle-dir)"
            print(
                f"  bundle  {b['name']:18s} -> {dest}  "
                f"{b['size_bytes']:>10,}B  sha256={b['sha256'][:12]}"
            )
    return 0
