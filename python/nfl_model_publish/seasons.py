"""Per-season model PBP and training frame, parquet + rds + csv.gz, on the ``nfl_model_pbp`` tag.

Two datasets per season, the CFB twin's layout (``cfbfastR-cfb-data`` ``cfb_model_pbp.seasons``):

* ``model_pbp_{Y}`` -- the scored play-by-play ``native_pbp build --enrich`` writes, which
  ``sportsdataverse.nfl.load_nfl_pbp(source="sdv")`` reads;
* ``nfl_pbp_train_{Y}`` -- the play-level training frame
  (:func:`model_training.play_level.label.build_training_frame` over the season in nflverse
  dtypes, the ``--source sdv`` ingest), so any EP / WP / CP / xYAC fit can be reproduced or
  audited season by season. It keeps every ingest column: the model outputs (``ep``, ``wp``,
  ``cp``, ``epa``, ...) and outcomes (``result``, final scores) are NOT features, and the model
  outputs are in-sample for the seasons the shipped models were fit on. Its parquet carries
  ``training_frame_rev`` (``label.TRAINING_FRAME_REV``); a label / mutation change bumps it and
  needs ``FORCE=1`` on the reprocess, since the season stamp does not move.

Nested cells become compact JSON strings, so the three formats share one schema; the rds is
written natively (``sportsdataverse._rds.write_rds``, no R). Every file is byte-deterministic (both
gzips carry ``mtime=0``), so only what changed uploads: one release listing gives every asset's
sha256, a file whose sha256 matches is skipped, and the parquet goes LAST -- re-sent whenever a
sibling moves -- so a matching parquet means the whole set before it landed. The repo commits only the parquets
(``nfl/model_pbp/``, ``nfl/pbp_train/``); ``scripts/reprocess_nfl_model_pbp.sh`` copies them in.

    python -m nfl_model_publish seasons --parquet-dir out/model_pbp --work out/seasons --dry-run
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

import polars as pl

from .artifacts import _RELEASE_BODY, PKG_FUNCTION

TAG = "nfl_model_pbp"
#: dataset -> file stem; each dataset lives in ``{work}/{dataset}/{stem}_{season}.*``
STEMS = {"model_pbp": "model_pbp", "pbp_train": "nfl_pbp_train"}
#: the frame's R class, as the CFB twin stamps it
RDS_CLASS = ("data.table", "data.frame")
_STAMP = ("processing_version", "season", "generated_at_utc")
GH_ATTEMPTS, GH_BACKOFF_S, GH_TIMEOUT_S = 3, 5.0, 1800
#: retry only what a repeat can fix: a 5xx or a dropped connection, never a 4xx
_TRANSIENT = re.compile(
    r"HTTP 5\d\d|connection (reset|refused)|timed? ?out|unexpected EOF|TLS handshake", re.IGNORECASE
)


def json_cells(df: pl.DataFrame) -> pl.DataFrame:
    """Nested cells (list / struct / array) to compact JSON strings: rds and csv cannot hold them."""
    nested = [c for c, t in df.schema.items() if t.base_type() in (pl.List, pl.Struct, pl.Array)]
    return df.with_columns(
        pl.Series(
            c,
            [None if v is None else json.dumps(v, separators=(",", ":")) for v in df[c].to_list()],
            dtype=pl.Utf8,
        )
        for c in nested
    )


def _frame_rev() -> int:
    from model_training.play_level.label import TRAINING_FRAME_REV

    return TRAINING_FRAME_REV


def training_frame(model_pbp: pl.DataFrame) -> pl.DataFrame:
    """``nfl_pbp_train`` for one season: the play-level training frame over the season's model PBP."""
    from model_training.play_level.ingest import to_nflverse_dtypes, validate_pbp
    from model_training.play_level.label import build_training_frame

    df = to_nflverse_dtypes(model_pbp)
    validate_pbp(df)
    # the fit sees nflverse dtypes, but a published join key keeps model_pbp's: play_id and every
    # *_id stay Int64, so (game_id, play_id) joins the two datasets without a cast
    ids = [
        c
        for c, t in model_pbp.schema.items()
        if (c == "play_id" or c.endswith("_id")) and t.is_integer()
    ]
    return build_training_frame(df).with_columns(pl.col(c).cast(model_pbp.schema[c]) for c in ids)


def write_formats(
    df: pl.DataFrame,
    out_dir: Path,
    name: str,
    *,
    metadata: dict[str, str],
    source: Path | None = None,
) -> list[Path]:
    """Write ``{name}.rds``, ``{name}.csv.gz`` and ``{name}.parquet`` (in that order, parquet last).

    ``source`` is a parquet already holding exactly ``df``: it is copied, not rewritten, so the
    bytes this publishes and the repo commits stay the builder's own.
    """
    from sportsdataverse._rds import write_rds

    out_dir.mkdir(parents=True, exist_ok=True)
    rds, csv, pq = (out_dir / f"{name}{ext}" for ext in (".rds", ".csv.gz", ".parquet"))
    # write_rds's own gzip stamps the write time; gzip it here with mtime=0 so the bytes are stable
    raw = rds.with_suffix(".rds.raw")
    write_rds(df, raw, cls=RDS_CLASS, compress=False)
    with open(raw, "rb") as src, gzip.GzipFile(rds, "wb", mtime=0) as dst:
        shutil.copyfileobj(src, dst)
    raw.unlink()
    with gzip.GzipFile(csv, "wb", mtime=0) as fh:
        df.write_csv(fh)
    if source is not None:
        shutil.copyfile(source, pq)
    else:
        df.write_parquet(pq, metadata=metadata)
    return [rds, csv, pq]


def build_season(parquet: Path, work: Path, datasets=tuple(STEMS)) -> dict[str, list[Path]]:
    """Both datasets for the season in ``parquet`` (a ``model_pbp_{Y}.parquet``), under ``work``."""
    # the build stamp nfl_model_publish's manifest reads (never pyarrow's own schema keys)
    meta = {k: v for k, v in pl.read_parquet_metadata(parquet).items() if k in _STAMP}
    season = int(re.fullmatch(r"model_pbp_(\d{4})\.parquet", parquet.name).group(1))
    pbp = pl.read_parquet(parquet)
    out: dict[str, list[Path]] = {}
    for ds in datasets:
        if ds == "model_pbp":
            df = json_cells(pbp)
            same = df.schema == pbp.schema  # nothing nested: the builder's parquet ships as is
            out[ds] = write_formats(
                df,
                work / ds,
                f"model_pbp_{season}",
                metadata=meta,
                source=parquet if same else None,
            )
        elif (
            pbp.height == 0
        ):  # a season with no game yet: its empty model_pbp ships, no training frame
            print(f"{parquet.name}: no plays, no {STEMS[ds]}_{season}")
        else:
            df = json_cells(training_frame(pbp))
            out[ds] = write_formats(
                df,
                work / ds,
                f"{STEMS[ds]}_{season}",
                # no generated_at_utc: without a wall-clock stamp the frame's bytes move only with its
                # data, so an unchanged rebuild sha-skips on the release and leaves git alone
                metadata={
                    **{k: v for k, v in meta.items() if k != "generated_at_utc"},
                    "dataset": "nfl_pbp_train",
                    "training_frame_rev": str(_frame_rev()),
                },
            )
    return out


# --- release ------------------------------------------------------------------------------


def gh_retry(args: list[str]) -> str:
    """Run ``gh``; retry a transient failure with backoff, raise anything else at once."""
    for attempt in range(1, GH_ATTEMPTS + 1):
        try:
            p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT_S)
        except subprocess.TimeoutExpired:  # a hung upload is worth one more try
            if attempt == GH_ATTEMPTS:
                raise
        else:
            if p.returncode == 0:
                return p.stdout
            if attempt == GH_ATTEMPTS or not _TRANSIENT.search(p.stderr or ""):
                raise subprocess.CalledProcessError(p.returncode, ["gh", *args], p.stdout, p.stderr)
        time.sleep(GH_BACKOFF_S * attempt)
    raise AssertionError("unreachable")


def release_digests(tag: str, repo: str) -> dict[str, str] | None:
    """``{asset: "sha256:<hex>"}`` for ``tag`` in one call; ``None`` when the release is missing."""
    try:
        out = gh_retry(
            [
                "api",
                f"repos/{repo}/releases/tags/{tag}",
                "--jq",
                r'.assets[] | "\(.name)\t\(.digest)"',
            ]
        )
    except subprocess.CalledProcessError as e:
        if "HTTP 404" in (e.stderr or ""):
            return None
        raise
    return dict(ln.split("\t", 1) for ln in out.splitlines() if "\t" in ln)


def sha256(path: Path) -> str:
    with open(path, "rb") as fh:
        return "sha256:" + hashlib.file_digest(fh, "sha256").hexdigest()


def plan(files: list[Path], remote: dict[str, str]) -> list[Path]:
    """The files of ONE dataset-season that must upload, parquet last; ``[]`` when all are current.

    Every file is compared on its own, so another writer of the tag (stage 03's ``pbp``) cannot leave
    a stale rds / csv.gz behind a matching parquet; the parquet is re-sent whenever a sibling moves.
    """
    *siblings, pq = files
    todo = [f for f in siblings if remote.get(f.name) != sha256(f)]
    return [*todo, pq] if todo or remote.get(pq.name) != sha256(pq) else []


def publish(
    sets: list[list[Path]],
    *,
    tag: str = TAG,
    repo: str = "sportsdataverse/sportsdataverse-data",
    dry_run: bool = False,
    run: Callable[[list[str]], object] = gh_retry,
    digests: Callable[[str, str], dict[str, str] | None] = release_digests,
) -> dict[str, list[str]]:
    """Upload each file set (one dataset-season, parquet last) that changed; ``{"uploaded", "skipped"}``.

    ``dry_run`` still reads the release (read-only) and prints exactly what would upload.
    """
    remote = digests(tag, repo)
    if remote is None:
        print(f"{'[dry-run] would create' if dry_run else 'creating'} release {repo}:{tag}")
        if not dry_run:
            run(
                [
                    "release",
                    "create",
                    tag,
                    "--repo",
                    repo,
                    "--title",
                    tag,
                    "--notes",
                    _RELEASE_BODY.get(tag, tag),
                ]
            )
        remote = {}
    done: dict[str, list[str]] = {"uploaded": [], "skipped": []}
    for files in sets:
        todo = plan(files, remote)
        for f in files:
            if f not in todo:
                print(f"  skip    {f.name} (on {tag}, sha256 matches)")
                done["skipped"].append(f.name)
        for f in todo:  # a failed rds / csv raises before its parquet goes
            print(
                f"  {'would upload' if dry_run else 'upload'}  {f.name}  {f.stat().st_size:>12,} B -> {repo}:{tag}"
            )
            if not dry_run:
                run(["release", "upload", tag, str(f), "--repo", repo, "--clobber"])
            done["uploaded"].append(f.name)
    # stamp last, only when data moved -- or when a stamp is missing (a failed earlier stamp)
    if (done["uploaded"] or "timestamp.json" not in remote) and not dry_run:
        from sportsdataverse.release import upload_release_sidecars

        upload_release_sidecars(tag, runner=run, pkg_function=PKG_FUNCTION.get(tag), repo=repo)
    return done


def main(args) -> int:
    """``nfl_model_publish seasons``: build (and with ``--publish`` / ``--dry-run``, publish) every season."""
    parquets = sorted(Path(args.parquet_dir).glob("model_pbp_*.parquet"))
    if not parquets:
        print(f"seasons: no model_pbp_*.parquet under {args.parquet_dir}")
        return 1
    for pq in parquets:
        # one dataset at a time: model_pbp is up before the training frame is even built, so a
        # training-frame failure never holds back the play-by-play
        for ds in args.datasets:
            for name, paths in build_season(pq, Path(args.work), (ds,)).items():
                rows = pl.scan_parquet(paths[-1]).select(pl.len()).collect().item()
                print(f"{pq.stem} {name}: {rows:,} rows")
                if args.publish or args.dry_run:
                    publish([paths], tag=args.tag, repo=args.repo, dry_run=args.dry_run)
    return 0
