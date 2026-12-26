"""Per-season dataset build: cached finals -> reshape -> drift-safe union -> parquet.

Outputs land under ``{out}/{dataset}/{stem}_{season}.parquet`` (``out/`` is
git-ignored in this repo; the release tag is the distribution channel, as for
every other nfl-data dataset). A season is read from the cache ONCE and every
requested dataset is cut from it.

Every written parquet carries :func:`nfl_espn_build.config.processing_version`
in its **file-level** key-value metadata (no schema change, readable with
``pl.read_parquet_metadata``), and each dataset keeps a manifest
``{out}/{dataset}/espn_nfl_{dataset}_in_data_repo.csv`` -- one upserted row per
season with its row count, stamp and build time -- published to the dataset's
tag next to the season parquet. Without it a cron run that straddles a sdv-py
change leaves a tag holding pre- and post-change seasons with no boundary.
"""

from __future__ import annotations

import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from nfl_espn_build import rolling as _rolling
from nfl_espn_build import tendencies as _tendencies
from nfl_espn_build.config import REGISTRY, DatasetSpec, processing_version, strict_inputs
from nfl_espn_build.ingest import EspnStore
from nfl_espn_build.native_air_yards import DATASETS as AIR_YARDS
from nfl_espn_build.native_air_yards import attach_native_air_yards
from nfl_espn_build.native_cpoe import (
    NativeGamesLate,
    NativeMatchError,
    attach_native_cpoe,
    typed,
)
from nfl_espn_build.process import load_season_finals
from nfl_espn_build.reshape import bind_games, flat_block_frame
from nfl_espn_build.reshapers import RESHAPERS
from nfl_espn_build.tendencies import (
    COUNTED_SEASON_TYPES,
    FRANCHISE_TEAM_IDS,
    coach_careers,
    coach_tendencies,
    season_plays,
    team_tendencies,
)
from nfl_espn_build.usage_guard import DETAIL_BY_BOARD, verify_board

log = logging.getLogger(__name__)


class UsageGateError(ValueError):
    """A usage input or board failed validation. Hold this season only."""


def _resolve_block(game: dict[str, Any], path: tuple[str, ...]) -> Any:
    node: Any = game
    for k in path:
        if not isinstance(node, dict):
            return None
        node = node.get(k)
    return node


# The processor puts a team ID in `pos_team` / `def_pos_team` -- a name-shaped
# column. As in the cfb family, the id moves to `<col>_id` and `<col>` becomes
# the display name, so the column means what it is named (and the espn_cfb_*
# consumers -- game-on-paper's Paper Index fit reads `pos_team_id` -- work
# unchanged).
_TEAM_ID_COLS = ("pos_team", "def_pos_team")


def is_exhibition(game: dict[str, Any]) -> bool:
    """Whether a final is the Pro Bowl: a side that is not one of the 32 franchises."""
    try:
        comps = game["header"]["competitions"][0]["competitors"]
    except (KeyError, IndexError, TypeError):
        return False
    ids: set[int] = set()
    for c in comps or []:
        raw = (c.get("team") or {}).get("id")
        if raw not in (None, ""):
            ids.add(int(raw))
    # a competitor without an id says nothing; only a known non-franchise side does
    return bool(ids) and not ids <= FRANCHISE_TEAM_IDS


def is_counted(game: dict[str, Any]) -> bool:
    """Whether a final belongs in a season number: regular season or postseason, not the Pro Bowl.

    nfl-raw's library holds the preseason from 2026 on (49 games that year).
    """
    return game.get("season_type") in COUNTED_SEASON_TYPES and not is_exhibition(game)


def team_names(finals: list[dict[str, Any]]) -> pl.DataFrame:
    """``(team_id, team_name)`` over every final's header competitors."""
    rows: dict[int, str] = {}
    for game in finals:
        try:
            comps = game["header"]["competitions"][0]["competitors"]
        except (KeyError, IndexError, TypeError):
            continue
        for c in comps or []:
            team = c.get("team") or {}
            tid, name = team.get("id"), team.get("displayName")
            if tid is not None and name:
                rows.setdefault(int(tid), str(name))
    return pl.DataFrame(
        {"team_id": list(rows.keys()), "team_name": list(rows.values())},
        schema={"team_id": pl.Int64, "team_name": pl.Utf8},
    )


def resolve_team_names(df: pl.DataFrame, names: pl.DataFrame) -> pl.DataFrame:
    """Split ``pos_team`` / ``def_pos_team`` into ``<col>_id`` + readable ``<col>``.

    No-op when the frame carries neither column. The id column sits adjacent
    to the name in the original position, so the column order stays readable.
    """
    present = [c for c in _TEAM_ID_COLS if c in df.columns]
    if not present or df.height == 0:
        return df
    # an empty lookup still yields the normalized shape: ids in <col>_id, null names
    order: list[str] = []
    for col in df.columns:
        order.extend([f"{col}_id", col] if col in present else [col])
    for col in present:
        df = df.with_columns(pl.col(col).cast(pl.Int64, strict=False).alias(f"{col}_id")).drop(col)
        df = df.join(
            names.rename({"team_id": f"{col}_id", "team_name": col}), on=f"{col}_id", how="left"
        )
    return df.select(order)


class UsageCache:
    """Per-build memo of the build-time computations shared between datasets.

    ``create_usage_box`` per final (eleven usage datasets, one computation),
    the season's reshaped plays (both tendencies datasets) and the season's
    per-game schedule lookup (coaches + game context).
    """

    def __init__(self, league: str = "nfl") -> None:
        self.league = league
        self._box: dict[int, dict[str, list[dict[str, Any]]]] = {}
        self._plays: pl.DataFrame | None = None
        self._coaches: dict[int, pl.DataFrame] = {}

    def plays(self, finals: list[dict[str, Any]]) -> pl.DataFrame:
        if self._plays is None:
            self._plays = season_plays(finals)
        return self._plays

    def coaches(self, season: int) -> pl.DataFrame:
        if season not in self._coaches:
            # resolved through the module so a test can stub the schedule lookup
            self._coaches[season] = _tendencies.coach_games(season)
        return self._coaches[season]

    def box(self, game: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        key = int(game["id"])
        if key not in self._box:
            from sportsdataverse.football.usage_box import create_usage_box

            plays = game.get("plays") or []
            parts = game.get("play_participants") or []
            self._box[key] = create_usage_box(
                pl.from_dicts(plays, infer_schema_length=None) if plays else pl.DataFrame(),
                pl.from_dicts(parts, infer_schema_length=None) if parts else None,
                league=self.league,
                # a cached final is a finished game, so ESPN's own player lines may settle mixed-foul,
                # aborted-snap and lateral yards (sdv-py #1829); a truncated feed's
                # plays never add up to those lines, so its yards are left alone
                official_players=(game.get("advBoxScore") or {}).get("espn_players"),
            )
        return self._box[key]


def dataset_frame(
    spec: DatasetSpec, finals: list[dict[str, Any]], usage: UsageCache | None = None
) -> pl.DataFrame:
    """Build one dataset over a list of finals (one season, typically)."""
    frames: list[pl.DataFrame] = []
    usage = usage or UsageCache()
    if spec.tendencies in ("team", "coach"):
        plays = usage.plays(finals)
        season = int(plays["season"][0]) if plays.height else 0
        if spec.tendencies == "team":
            df = team_tendencies(plays, usage.coaches(season))
        else:
            df = coach_tendencies(plays, usage.coaches(season))
        return resolve_team_names(df, team_names(finals))
    if spec.tendencies == "careers":
        raise ValueError("coach_careers is cut from the written coach seasons; use build_season")
    for game in finals:
        if spec.aggregate and not is_counted(game):
            continue  # neither the preseason nor the Pro Bowl enters a season leaderboard
        if spec.usage_section is not None:
            frames.append(flat_block_frame(usage.box(game).get(spec.usage_section), game))
        elif spec.block is not None:
            frames.append(flat_block_frame(_resolve_block(game, spec.block), game))
        else:
            frames.append(RESHAPERS[spec.reshaper](game))  # type: ignore[index]
    df = bind_games(frames)
    if df.height and spec.aggregate:
        from sportsdataverse.football.usage_box import aggregate_usage_box

        df = aggregate_usage_box(spec.usage_section, [df])  # type: ignore[arg-type]
    if df.height and "game_id" in df.columns:
        sort_keys = [c for c in ("season", "week", "game_id") if c in df.columns]
        df = df.sort(sort_keys, maintain_order=True)
    return resolve_team_names(df, team_names(finals))


def output_path(spec: DatasetSpec, season: int, out: str | Path) -> Path:
    if spec.tendencies == "careers":  # one file across seasons
        return Path(out) / spec.dataset / f"{spec.stem}.parquet"
    return Path(out) / spec.dataset / f"{spec.stem}_{season}.parquet"


def manifest_path(spec: DatasetSpec, out: str | Path) -> Path:
    """The dataset's per-season manifest (``espn_nfl_{dataset}_in_data_repo.csv``)."""
    return Path(out) / spec.dataset / f"espn_nfl_{spec.dataset}_in_data_repo.csv"


MANIFEST_SCHEMA: dict[str, type[pl.DataType]] = {
    "season": pl.Int64,
    "row_count": pl.Int64,
    "processing_version": pl.Utf8,
    "generated_at_utc": pl.Utf8,
}


def _upsert_manifest(
    spec: DatasetSpec, season: int, row_count: int | None, out: str | Path
) -> Path | None:
    """Replace ``season``'s manifest row, or drop it when ``row_count`` is None.

    Idempotent per season, as ``cfbfastR-cfb-data``'s ``.append_manifest`` is,
    plus the ``processing_version`` that cut the season. The whole file goes
    when the last row does, so a tag never keeps a manifest for nothing.
    """
    path = manifest_path(spec, out)
    rows = (
        pl.read_csv(path, schema_overrides=MANIFEST_SCHEMA).filter(pl.col("season") != int(season))
        if path.exists()
        else pl.DataFrame(schema=MANIFEST_SCHEMA)
    )
    if row_count is not None:
        rows = pl.concat(
            [
                rows,
                pl.DataFrame(
                    {
                        "season": [int(season)],
                        "row_count": [int(row_count)],
                        "processing_version": [processing_version()],
                        "generated_at_utc": [
                            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                        ],
                    },
                    schema=MANIFEST_SCHEMA,
                ),
            ],
            how="vertical",
        )
    if rows.height == 0:
        path.unlink(missing_ok=True)
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    rows.sort("season").write_csv(path)
    return path


def careers_frame(
    out: str | Path, through: int | None = None, written: frozenset[int] = frozenset()
) -> pl.DataFrame:
    """``coach_careers`` from every ``coach_tendencies`` season parquet under ``out``.

    With ``through`` (the run's last season), every coach season from the history floor (2002)
    to the later of ``through`` and the latest season on the published
    ``espn_nfl_coach_tendencies`` tag is wanted, and only those are summed. A season this run
    ``written`` is read from ``out``; every other one is the tag's copy, downloaded to a
    temporary directory, because a local file the run did not write may be stale (the
    git-tracked ``nfl/espn`` copy lags the tag the nightly CI updates). A scheduled run in CI
    writes only the current season, so without the download it summed that one season and
    republished a one-season careers table every night; without the tag's latest season, a run
    over a past range (``-s 2005 -e 2008``) published careers that stopped in 2008. A wanted
    season still missing raises, rather than publishing short careers; only ``through`` past
    the tag's latest may be absent (no final game yet, or its schedule read failed).
    """
    spec = REGISTRY["coach_tendencies"]
    if through is None:
        files = sorted((Path(out) / spec.dataset).glob(f"{spec.stem}_*.parquet"))
        log.info("coach_careers: summing %d coach season file(s)", len(files))
        return coach_careers(files)
    on_tag = _rolling.tag_seasons("coach_tendencies")
    latest = max([through, *on_tag])
    seasons = list(range(_rolling.PBP_FLOOR, latest + 1))
    # ignore_cleanup_errors: Windows can still hold a just-read parquet open
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tag_dir:
        tag = [s for s in seasons if s not in written]
        _rolling.download_missing("coach_tendencies", tag, tag_dir)
        paths = {
            s: _rolling.season_path("coach_tendencies", s, tag_dir if s in tag else out)
            for s in seasons
        }
        missing = [
            s
            for s in seasons
            if not paths[s].is_file() and (s != through or s <= max(on_tag, default=0))
        ]
        if missing:
            raise RuntimeError(
                f"coach_careers through {latest}: coach_tendencies missing for {missing}; "
                "not publishing short careers"
            )
        present = [s for s in seasons if paths[s].is_file()]
        log.info("coach_careers: summing %d coach season(s) %s", len(present), present)
        return coach_careers([paths[s] for s in present])


def write_dataset(df: pl.DataFrame, spec: DatasetSpec, season: int, out: str | Path) -> Path | None:
    """Write the stamped season parquet + manifest row; ``None`` for an empty frame.

    The stamp rides in the parquet's file-level metadata rather than a column:
    it is one value per file, and a new column would change the schema of all
    ~60 ``espn_nfl_*`` datasets (loader snapshots, returns tables) to say
    nothing about any individual row.
    """
    path = output_path(spec, season, out)
    if df is None or df.height == 0:
        # never leave a previous cut -- or its manifest row -- behind for a
        # season that now has no rows
        path.unlink(missing_ok=True)
        if spec.tendencies != "careers":
            _upsert_manifest(spec, season, None, out)
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.write_parquet(
        tmp,
        metadata={
            "processing_version": processing_version(),
            "dataset": spec.dataset,
            "season": "" if spec.tendencies == "careers" else str(season),
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        },
    )
    tmp.replace(path)
    # the season-less careers file spans every season, so no per-season row
    if spec.tendencies != "careers":
        _upsert_manifest(spec, season, df.height, out)
    return path


def attach_crosswalk(finals: list[dict[str, Any]], store: EspnStore | None, season: int) -> None:
    """Overwrite each final's nflverse / Shield ids from the CURRENT crosswalk.

    The ids are stamped into the final at process time, but the crosswalk can
    improve (a matcher fix, a flex game getting its kickoff) without the game
    itself changing, so the build re-reads it rather than trusting the cache.
    """
    if store is None:
        return
    xw = {int(g["espn_event_id"]): g for g in store.season_events(season)}
    for final in finals:
        g = xw.get(int(final["id"]))
        if g is None:
            continue
        final["nflverse_game_id"] = g.get("game_id") or final.get("nflverse_game_id")
        final["shield_game_id"] = g.get("shield_game_id") or final.get("shield_game_id")


def qa_sidecar(qa_df: pl.DataFrame, season: int, out: str | Path) -> Path:
    """Write the season's QA ``_summary.json``: the aggregate + the drift gate.

    Best-effort about its inputs: with no season pbp parquet on disk
    (``--dataset qa`` on its own) or no previous release to compare against,
    the drift list is simply empty. For an enforced season (``qa.enforced``) a
    failing gate raises ``qa.QAGateError`` after the summary is written.
    """
    from nfl_espn_build import qa as _qa

    pbp = REGISTRY["pbp"]
    pbp_path = output_path(pbp, season, out)
    drift: list[dict[str, Any]] = []
    if pbp_path.exists():
        drift = _qa.drift_findings(
            pl.read_parquet(pbp_path),
            _qa.published_frame(_qa.published_url(pbp.tag, pbp.stem, season)),
        )
    summary = _qa.season_summary(
        qa_df, season, processing_version=processing_version(), drift=drift
    )
    _qa.log_summary(summary)
    path = _qa.write_summary(summary, _qa.summary_path(output_path(REGISTRY["qa"], season, out)))
    failures = _qa.gate_failures(summary)
    if failures:
        raise _qa.QAGateError(f"qa gate {season}: {'; '.join(failures)}")
    return path


def build_season(
    datasets: list[str],
    season: int,
    *,
    cache_dir: str | Path,
    out: str | Path,
    store: EspnStore | None = None,
    coach_written: frozenset[int] = frozenset(),
    held: list[str] | None = None,
) -> dict[str, Path | None]:
    """Cut every requested dataset for one season from its cached finals.

    ``coach_written``: the ``coach_tendencies`` seasons this run wrote, for ``coach_careers``.
    ``held``: collects the datasets this season could not build (``adv_passing`` without its native
    completion odds, everything with air yards without the native season); they are not written, and the
    caller must fail the run.
    """
    boards = any(REGISTRY[name].aggregate for name in datasets)
    if boards:
        try:
            finals = load_season_finals(cache_dir, season, strict=True)
        except ValueError as exc:
            raise UsageGateError(f"season {season}: {exc}") from exc
    else:
        finals = load_season_finals(cache_dir, season)
    attach_crosswalk(finals, store, season)
    log.info("season %s: %d cached finals", season, len(finals))
    written: dict[str, Path | None] = {}
    if AIR_YARDS.intersection(datasets):
        try:
            attach_native_air_yards(finals, season)
        except NativeGamesLate as exc:
            if strict_inputs():
                raise
            # a daily run still publishes: every other game is filled, and a later run fills these
            log.error("season %s: late games keep ESPN's air yards: %s", season, exc)
        except NativeMatchError as exc:
            if held is None or strict_inputs():
                raise
            # published without them, these files would replace ones that have the whole season's air yards
            stay = [d for d in datasets if d in AIR_YARDS]
            log.error("season %s %s: not built: %s", season, stay, exc)
            held.extend(stay)
            written = dict.fromkeys(stay)
            datasets = [d for d in datasets if d not in AIR_YARDS]
            if "pbp" in stay:
                # an older cut must not pass for this run's: qa's drift check reads the file
                output_path(REGISTRY["pbp"], season, out).unlink(missing_ok=True)
    usage = UsageCache("nfl")
    exhibitions = tuple(int(g["id"]) for g in finals if is_exhibition(g)) if boards else ()
    for name in datasets:
        spec = REGISTRY[name]
        if name == "adv_passing":
            try:
                attach_native_cpoe(finals, season)
            except NativeMatchError as exc:
                if held is None:
                    raise
                log.error("season %s %s: not built: %s", season, name, exc)
                held.append(name)
                written[name] = None
                continue
        if spec.tendencies == "careers":
            df = careers_frame(out, through=season, written=coach_written)
        elif spec.rolling:
            # only a pbp this run already WROTE is fresh; listing pbp after rolling_windows
            # (or an empty pbp) must not vouch for the file on disk
            df = _rolling.season_frame(season, out, store, pbp_cut=written.get("pbp") is not None)
        else:
            df = dataset_frame(spec, finals, usage)
        if name == "adv_passing":
            df = typed(df)
        if spec.aggregate:
            source = DETAIL_BY_BOARD[name]
            # Cron's 'all' reads the file cut in this run. A leaderboard-only dispatch
            # recomputes the per-game rows from these finals, never from an older out/.
            if source in written:
                path = written[source]
                detail = pl.read_parquet(path) if path is not None else pl.DataFrame()
            else:
                detail = dataset_frame(REGISTRY[source], finals, usage)
            try:
                verify_board(name, season, detail, df, exhibitions)
            except ValueError as exc:
                raise UsageGateError(f"season {season} {name}: {exc}") from exc
        path = write_dataset(df, spec, season, out)
        written[name] = path
        if name == "qa":
            qa_sidecar(df, season, out)
        log.info(
            "season %s %s: %d rows x %d cols -> %s",
            season,
            name,
            df.height,
            df.width,
            path if path else "(empty, not written)",
        )
    return written
