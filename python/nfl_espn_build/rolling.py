"""``nfl_rolling_windows``: last-N-events form (``sportsdataverse.analytics.rolling_windows``).

Cut from the WRITTEN ``espn_nfl_pbp`` seasons 2002..S (the career history the
baselines need). A scheduled run in CI has only the current season on disk, so
missing history is downloaded from the published tag first.

Game dates come from nfl-raw's ESPN crosswalk (``crosswalk/games.json``, read
through the build's :class:`~nfl_espn_build.ingest.EspnStore`): it indexes every
event the pbp was processed from, so every pbp game has a date. The nflverse
schedule's ``espn`` ids do not -- they miss 11 ESPN regular-season games
(2003-2010) and repeat 23 ids.
"""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

import polars as pl
from nfl_model_publish.artifacts import GH_TIMEOUT_SECONDS, gh_retry
from nfl_model_publish.pbp_manifest import release_assets

from nfl_espn_build.config import REGISTRY
from nfl_espn_build.ingest import EspnStore, resolve_raw_root
from nfl_espn_build.publish import DEFAULT_REPO
from nfl_espn_build.tendencies import exclude_exhibitions

log = logging.getLogger(__name__)

PBP_FLOOR = 2002


def season_path(dataset: str, season: int, out: str | Path) -> Path:
    """Where ``dataset``'s season parquet lives under the build's ``out`` root."""
    spec = REGISTRY[dataset]
    return Path(out) / spec.dataset / f"{spec.stem}_{season}.parquet"


def _pbp_path(season: int, out: str | Path) -> Path:
    return season_path("pbp", season, out)


def download_missing(dataset: str, seasons: list[int], out: str | Path) -> None:
    """Download every missing season parquet of ``dataset`` from its published tag.

    Each download lands on a temporary name and is renamed only when ``gh``
    succeeds, so a failed or truncated transfer never leaves a partial parquet
    that the next step would take for a present season.
    """
    tag = REGISTRY[dataset].tag
    for s in seasons:
        path = season_path(dataset, s, out)
        if path.is_file():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.part")
        tmp.unlink(missing_ok=True)
        try:
            gh_retry(
                ["release", "download", tag, "-R", DEFAULT_REPO,
                 "-p", path.name, "-O", str(tmp), "--clobber"],
                timeout=GH_TIMEOUT_SECONDS,
            )  # fmt: skip
        except (OSError, subprocess.SubprocessError) as exc:
            # No such file, no gh on PATH or tries used up: the season stays missing, the caller decides.
            # The later ones are not tried: a gap already stops the caller, and each could wait an hour.
            log.warning("%s %s: gh download failed, later seasons not tried: %s", dataset, s, exc)
            tmp.unlink(missing_ok=True)
            break
        if tmp.is_file():
            tmp.replace(path)


def tag_seasons(dataset: str) -> list[int]:
    """The seasons with a ``dataset`` parquet on its published tag.

    A failed listing raises ``RuntimeError``, which the CLI's careers step logs and fails on.
    """
    spec = REGISTRY[dataset]
    name = re.compile(rf"{re.escape(spec.stem)}_(\d{{4}})\.parquet")
    try:
        assets = release_assets(spec.tag, DEFAULT_REPO)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        raise RuntimeError(f"could not list the {spec.tag} tag: {exc}") from exc
    return sorted(int(m[1]) for a in assets if (m := name.fullmatch(a)))


def fetch_history(seasons: list[int], out: str | Path) -> None:
    """Download every missing season's pbp parquet from the published tag."""
    download_missing("pbp", seasons, out)


def game_dates(store: EspnStore) -> pl.DataFrame:
    """``(game_id, game_date)`` for every crosswalked ESPN event.

    ``kickoff_utc`` (``2002-09-06T00:30Z``) is a UTC instant and a night game
    kicks off after midnight UTC, so the date is the America/New_York calendar
    day, as the league lists it.
    """
    rows = store.crosswalk_games()
    return (
        pl.DataFrame(
            {
                "game_id": [r.get("espn_event_id") for r in rows],
                "kickoff_utc": [r.get("kickoff_utc") for r in rows],
            },
            schema={"game_id": pl.Int64, "kickoff_utc": pl.Utf8},
        )
        .select(
            "game_id",
            game_date=pl.col("kickoff_utc")
            .str.to_datetime("%Y-%m-%dT%H:%MZ", time_zone="UTC")
            .dt.convert_time_zone("America/New_York")
            .dt.date(),
        )
        # identical repeats collapse; a conflicting one is left for
        # football_events to refuse
        .unique(maintain_order=True)
    )


def season_frame(
    season: int, out: str | Path, store: EspnStore | None = None, *, pbp_cut: bool = True
) -> pl.DataFrame:
    """Rolling windows for ``season`` over every written pbp season up to it.

    ``store`` is the build's nfl-raw reader (default: the CLI's resolution --
    ``$NFL_RAW_DIR``, the sibling checkout, else HTTP). Empty when ``season``
    has no written pbp.

    ``pbp_cut`` says the same run just wrote ``season``'s pbp (``--dataset all``
    cuts pbp before rolling_windows). Without it the local current-season file
    may be days old -- a rolling-only run once published 2026 cut at a pbp from
    nine days earlier -- so it is replaced from the published tag; if that
    download fails the season is empty and nothing is published.
    """
    from sportsdataverse.analytics.rolling_windows import (
        FOOTBALL_PBP_COLUMNS,
        football_events,
        rolling_windows,
    )

    seasons = list(range(PBP_FLOOR, season + 1))
    if not pbp_cut:
        _pbp_path(season, out).unlink(missing_ok=True)
    fetch_history(seasons if not pbp_cut else seasons[:-1], out)
    present = [s for s in seasons if _pbp_path(s, out).is_file()]
    if set(seasons) - {season} - set(present):
        # every season 2002.. is on the tag, so a gap is a failed download; a
        # short history would publish wrong prev / career baselines
        raise RuntimeError(
            f"rolling_windows {season}: pbp history missing for "
            f"{sorted(set(seasons) - set(present))}; not publishing short baselines"
        )
    if season not in present:
        return pl.DataFrame()
    cols = [*FOOTBALL_PBP_COLUMNS, "homeTeamId", "awayTeamId"]
    frames = []
    for s in present:
        schema = pl.read_parquet_schema(_pbp_path(s, out))
        frames.append(pl.read_parquet(_pbp_path(s, out), columns=[c for c in cols if c in schema]))
    pbp = pl.concat(frames, how="diagonal_relaxed")
    # 2002-2007 have no passer / rusher ids: the all-null column is written as
    # the Null dtype, which football_events' id guard (int or text) refuses
    pbp = pbp.with_columns(
        pl.col(c).cast(pl.Utf8)
        for c, t in pbp.schema.items()
        if t == pl.Null and c.endswith(("_id", "_name"))
    )
    dates = game_dates(store or EspnStore(resolve_raw_root()))
    return rolling_windows(football_events(exclude_exhibitions(pbp), dates), season)
