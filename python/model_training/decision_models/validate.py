"""Parity gate for the NFL model suite (decision_models).

For each model, predict BOTH the freshly trained booster and the converted R
oracle on the specified comparison population and check agreement:

    - xpass      Pearson corr >= 0.99 (per-play P(pass))
    - fd         Pearson corr >= 0.99 (mean predicted gain per play)
    - two_pt     Pearson corr >= 0.99 (per-play P(success))
    - fg         Pearson corr >= 0.98 vs the GAM grid FG% (report max abs diff)
    - punt       per-yardline total-variation distance small
    - wp         Pearson corr >= 0.99 (only if trained)

Also asserts each booster's ``feature_names == *_FEATURES``.

The oracles for stages 06-09 and 11 are release ``nfl4th_oracle`` of sportsdataverse/nfl-data, each pinned by sha256
and fetched once into ``python/.cache/nfl4th_oracle`` (:func:`oracle_path`; provenance:
``models/oracles/nfl4th_oracle/README.md``). Stage 10's comes from nfl4th's own release (:func:`load_wp_oracle`).
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Dict

import numpy as np
import polars as pl
from xgboost import Booster, DMatrix

from .constants import (
    FD_FEATURES,
    FD_NUM_CLASSES,
    FG_FEATURES,
    FG_VALIDATION_YARDLINE_RANGE,
    TWO_PT_FEATURES,
    WP_FEATURES,
    XPASS_FEATURES,
)

# An optional local copy of the oracles (``NFL4TH_ORACLE_DIR``). Unset (None), every oracle comes from the release cache,
# so a droplet or CI runner needs no workstation path; set to a directory that does not exist, it fails loudly.
ORACLE_DIR: Path | None = Path(os.environ["NFL4TH_ORACLE_DIR"]) if os.environ.get("NFL4TH_ORACLE_DIR") else None

# The oracles of stages 06-09 and 11, published 2026-12-15 as release ``nfl4th_oracle`` (owner decision ACC-2026-0351)
# so a runner or a droplet can gate them: converted upstream R objects (nflverse/fastrmodels and nflverse/nfl4th),
# rebuilt from upstream and checked against docs/models/parity.md (models/oracles/nfl4th_oracle/README.md). A file
# in ORACLE_DIR is used only when it has these bytes; otherwise the release asset is fetched and held to them.
NFL4TH_ORACLE_URL = "https://github.com/sportsdataverse/nfl-data/releases/download/nfl4th_oracle/{name}"
NFL4TH_ORACLE_SHA256 = {
    "xpass_model.ubj": "5d0dfe0a10e88c85894684b90e7a75df80d335a4f6a093163fac159449de0f72",
    "fd_model.ubj": "33f7c925a6d85fb6a24be57a834983472116128676383f21d7319222ddbc5d2b",
    "two_pt_model.ubj": "66c274d69ee264f0e0b1de1f2bfd14004ce6c924e5a7d3377d9adbb18fa32253",
    "fg_model_grid.parquet": "e54cd2ff98df12705fcfedc2e92810a78911b7fec29350a2d8f94228ea108707",
    "punt_data.parquet": "4c642045e7f409bc24f36774acd047a76e2b0efcc5c07566d7c0d7fbb4289d5d",
}
NFL4TH_ORACLE_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "nfl4th_oracle"

# The official nfl4th decision WP: nflverse/nfl4th release ``model_archive/wp_model.rds`` holds the booster's
# UBJSON bytes as an R raw vector, written as is to ``official/wp_model.ubj`` (models/oracles/README.md).
WP_ORACLE_SHA256 = "1bfea3d0e75092032989bf1d7f15a533aaa15abe1cdea8bbd5c438e63ae1c513"
# P(win) corr vs that oracle, pooled and in each holdout season. Derived from the observed values in
# models/fourth_down/wp_stage10_rebuild.json (the worst season, rounded down to 0.01); never lowered.
WP_PARITY_FLOOR = 0.99
# Corr ignores scale, so the level is gated too: mean |ours - oracle| and |mean(ours - oracle)|, pooled and
# in each season. Derived from the same record (the worst season, rounded up to 0.01); never raised.
WP_LEVEL_CEILINGS = {"mae": 0.03, "bias": 0.02}

# The era-aware full-history xpass/fd add era0/era1(/era2) on top of the converted
# oracle's narrower contract. Predict the oracle on its OWN feature subset so the
# stage gate scores both models on the same plays with their own schemas.
_ORACLE_XPASS_FEATURES = [f for f in XPASS_FEATURES if f not in ("era0", "era1")]
_ORACLE_FD_FEATURES = [f for f in FD_FEATURES if f not in ("era0", "era1", "era2")]

__all__ = [
    "pearson_correlation",
    "load_oracle_booster",
    "validate_xpass",
    "validate_fd",
    "validate_two_pt",
    "validate_fg",
    "validate_wp",
    "validate_punt",
    "validate_punt_holdout",
    "realized_punt_landings",
]


def pearson_correlation(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if a.size < 2 or b.size < 2:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def load_oracle_booster(path: Path, n_features: int) -> Booster:
    """Load a converted R oracle booster; it carries no feature names."""
    b = Booster()
    b.load_model(str(path))
    return b


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fetch_nfl4th_oracle(name: str, dest: Path | None = None) -> Path:
    """Download ``name`` from release ``nfl4th_oracle`` to ``dest``; refuse bytes that are not its pinned sha256."""
    import requests

    want = NFL4TH_ORACLE_SHA256[name]
    dest = NFL4TH_ORACLE_CACHE / name if dest is None else dest
    from model_training.play_level.validate import _get_with_retry

    url = NFL4TH_ORACLE_URL.format(name=name)
    r = _get_with_retry(requests, url)
    got = hashlib.sha256(r.content).hexdigest()
    if got != want:
        raise ValueError(f"{url} has sha256 {got[:12]}, not the pinned nfl4th oracle {want[:12]}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)  # atomic: a torn download never sits at dest
    return dest


def _oracle_dir() -> Path | None:
    """``ORACLE_DIR``, refused when ``NFL4TH_ORACLE_DIR`` names a directory that does not exist (a workstation path on a
    droplet, a typo): the oracles would otherwise come silently from the release cache instead of the copy asked for."""
    if ORACLE_DIR is not None and os.environ.get("NFL4TH_ORACLE_DIR") and not ORACLE_DIR.is_dir():
        raise FileNotFoundError(
            f"NFL4TH_ORACLE_DIR={ORACLE_DIR} is not a directory; unset it to read the pinned release asset "
            "(sportsdataverse/nfl-data release nfl4th_oracle)"
        )
    return ORACLE_DIR


def oracle_path(name: str) -> Path:
    """The pinned oracle file ``name``: from ``ORACLE_DIR`` if it holds it, else the cached release asset.

    Raises:
        KeyError: ``name`` is not one of :data:`NFL4TH_ORACLE_SHA256`.
        ValueError: ``ORACLE_DIR`` holds other bytes under ``name``, or the release asset does.
    """
    want = NFL4TH_ORACLE_SHA256[name]
    d = _oracle_dir()
    local = d / name if d is not None else None
    if local is not None and local.exists():
        if _sha256(local) != want:
            raise ValueError(f"{local} has sha256 {_sha256(local)[:12]}, not the pinned nfl4th oracle {want[:12]}")
        return local
    cached = NFL4TH_ORACLE_CACHE / name
    if cached.exists() and _sha256(cached) == want:
        return cached
    return fetch_nfl4th_oracle(name, cached)  # a miss, or a stale/torn copy: fetch once


def _predict(model: Booster, X: np.ndarray, feature_names: list[str] | None) -> np.ndarray:
    return model.predict(DMatrix(X, feature_names=feature_names))


# ---------------------------------------------------------------------------
# xpass
# ---------------------------------------------------------------------------
def validate_xpass(model: Booster, df: pl.DataFrame, *, threshold: float = 0.99) -> Dict[str, Any]:
    X = df.select(XPASS_FEATURES).to_numpy()
    ours = _predict(model, X, XPASS_FEATURES)
    oracle = load_oracle_booster(oracle_path("xpass_model.ubj"), len(_ORACLE_XPASS_FEATURES))
    ref = _predict(oracle, df.select(_ORACLE_XPASS_FEATURES).to_numpy(), None)
    r = pearson_correlation(ours, ref)
    return {
        "correlation": r,
        "gate_pass": r >= threshold,
        "n": len(df),
        "feature_names_ok": model.feature_names == XPASS_FEATURES,
    }


# ---------------------------------------------------------------------------
# fd — compare mean predicted gain per play
# ---------------------------------------------------------------------------
def _mean_gain(probs: np.ndarray) -> np.ndarray:
    if probs.ndim == 1:
        probs = probs.reshape(-1, FD_NUM_CLASSES)
    gains = np.arange(FD_NUM_CLASSES) - 10.0  # class 0 == -10 yards
    return probs @ gains


def validate_fd(model: Booster, df: pl.DataFrame, *, threshold: float = 0.99) -> Dict[str, Any]:
    X = df.select(FD_FEATURES).to_numpy()
    ours = _mean_gain(_predict(model, X, FD_FEATURES))
    oracle = load_oracle_booster(oracle_path("fd_model.ubj"), len(_ORACLE_FD_FEATURES))
    ref = _mean_gain(_predict(oracle, df.select(_ORACLE_FD_FEATURES).to_numpy(), None))
    r = pearson_correlation(ours, ref)
    return {
        "correlation": r,
        "gate_pass": r >= threshold,
        "n": len(df),
        "feature_names_ok": model.feature_names == FD_FEATURES,
    }


# ---------------------------------------------------------------------------
# two_pt
# ---------------------------------------------------------------------------
def validate_two_pt(model: Booster, df: pl.DataFrame, *, threshold: float = 0.99) -> Dict[str, Any]:
    X = df.select(TWO_PT_FEATURES).to_numpy()
    ours = _predict(model, X, TWO_PT_FEATURES)
    oracle = load_oracle_booster(oracle_path("two_pt_model.ubj"), len(TWO_PT_FEATURES))
    ref = _predict(oracle, X, None)
    r = pearson_correlation(ours, ref)
    return {
        "correlation": r,
        "gate_pass": r >= threshold,
        "n": len(df),
        "feature_names_ok": model.feature_names == TWO_PT_FEATURES,
    }


# ---------------------------------------------------------------------------
# wp — compare per-play P(posteam win) vs the naive wp_model oracle
# ---------------------------------------------------------------------------
def _wp_oracle_path() -> Path:
    """Locate nfl4th's WP booster in ORACLE_DIR (``official/`` first, then the root); the cache path when it is unset."""
    d = _oracle_dir()
    if d is None:
        return WP_ORACLE_CACHE
    for cand in (d / "official" / "wp_model.ubj", d / "wp_model.ubj"):
        if cand.exists():
            return cand
    return d / "wp_model.ubj"


WP_ORACLE_URL = "https://github.com/nflverse/nfl4th/releases/download/model_archive/wp_model.rds"
# Where load_wp_oracle keeps a fetched copy when ORACLE_DIR has none (a CI runner): python/.cache, gitignored.
WP_ORACLE_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "nfl4th" / "wp_model.ubj"


def rds_raw_vector(data: bytes) -> bytes:
    """The bytes of an ``.rds`` file that holds one R raw vector (``saveRDS(raw)``), gzip or not.

    Reads the XDR serialization header (format 2 or 3), then expects a RAWSXP (type 24) and its length.

    Raises:
        ValueError: not XDR serialization, or the object is not a raw vector.
    """
    import gzip
    import struct

    d = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
    if d[:2] != b"X\n":
        raise ValueError("not a gzip or uncompressed XDR-serialized .rds (xz/bzip2 are not read)")
    try:
        version = struct.unpack(">i", d[2:6])[0]
        if version not in (2, 3):
            raise ValueError(f"R serialization format {version}, not 2 or 3")
        off = 14
        if version == 3:  # the native-encoding string follows the three version ints
            off += 4 + struct.unpack(">i", d[off : off + 4])[0]
        flags, length = struct.unpack(">ii", d[off : off + 8])
    except struct.error as exc:
        raise ValueError(f"a truncated .rds header: {exc}") from exc
    if flags & 0xFF != 24:
        raise ValueError(f"the .rds holds R type {flags & 0xFF}, not a raw vector (24)")
    if length < 0 or off + 8 + length > len(d):  # -1 marks a long vector, which this reader does not handle
        raise ValueError(f"the .rds raw vector length {length} does not fit its {len(d) - off - 8} bytes")
    return d[off + 8 : off + 8 + length]


def fetch_wp_oracle(dest: Path | None = None) -> Path:
    """Download nfl4th's ``wp_model.rds``, write its booster bytes to ``dest``, refuse a sha256 mismatch."""
    import requests

    dest = WP_ORACLE_CACHE if dest is None else dest
    r = requests.get(WP_ORACLE_URL, timeout=300)
    r.raise_for_status()
    raw = rds_raw_vector(r.content)
    got = hashlib.sha256(raw).hexdigest()
    if got != WP_ORACLE_SHA256:
        raise ValueError(f"{WP_ORACLE_URL} holds a booster with sha256 {got[:12]}, not the pinned {WP_ORACLE_SHA256[:12]}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw)
    return dest


def load_wp_oracle() -> Booster:
    """The official nfl4th WP booster, refused unless its sha256 is ``WP_ORACLE_SHA256``.

    Read from ``ORACLE_DIR``; when that has none, from ``WP_ORACLE_CACHE``, fetched from the nfl4th
    release (:func:`fetch_wp_oracle`) the first time.
    """
    path = _wp_oracle_path()
    if not path.exists():
        path = WP_ORACLE_CACHE if WP_ORACLE_CACHE.exists() else fetch_wp_oracle()
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if got != WP_ORACLE_SHA256:
        raise ValueError(f"{path} is not the pinned nfl4th WP oracle: sha256 {got[:12]}, want {WP_ORACLE_SHA256[:12]}")
    return load_oracle_booster(path, len(WP_FEATURES))


def _level(ours: np.ndarray, ref: np.ndarray) -> Dict[str, float]:
    d = ours - ref
    return {"mae": float(np.mean(np.abs(d))), "bias": float(np.mean(d))}


def validate_wp(
    model: Booster,
    df: pl.DataFrame,
    *,
    threshold: float | None = None,
    ceilings: Dict[str, float] | None = None,
) -> Dict[str, Any]:
    """Compare our decision WP booster to the official nfl4th WP (per-play P(win)).

    Passes when the pooled numbers and, when ``df`` carries ``season``, each season's clear the gate:
    correlation at least ``threshold``, mean |ours - oracle| and |mean(ours - oracle)| at most ``ceilings``.

    Args:
        model: Trained WP booster.
        df: Held-out WP frame (``WP_FEATURES`` + ``label``, optionally ``season``).
        threshold: Min Pearson corr to pass; ``None`` is ``WP_PARITY_FLOOR``.
        ceilings: ``{"mae", "bias"}`` ceilings; ``None`` is ``WP_LEVEL_CEILINGS``.
    """
    threshold = WP_PARITY_FLOOR if threshold is None else threshold
    ceilings = WP_LEVEL_CEILINGS if ceilings is None else ceilings
    X = df.select(WP_FEATURES).to_numpy()
    ours = _predict(model, X, WP_FEATURES)
    ref = _predict(load_wp_oracle(), X, None)
    r = pearson_correlation(ours, ref)
    by_season: Dict[int, float] = {}
    level_by_season: Dict[int, Dict[str, float]] = {}
    if "season" in df.columns:
        seasons = df["season"].to_numpy()
        for s in sorted(set(seasons.tolist())):
            m = seasons == s
            by_season[int(s)] = pearson_correlation(ours[m], ref[m])
            level_by_season[int(s)] = _level(ours[m], ref[m])
    level = _level(ours, ref)

    def ok(lv: Dict[str, float]) -> bool:
        return lv["mae"] <= ceilings["mae"] and abs(lv["bias"]) <= ceilings["bias"]

    return {
        "correlation": r,
        "by_season": by_season,
        "level": level,
        "level_by_season": level_by_season,
        "threshold": threshold,
        "ceilings": dict(ceilings),
        "gate_pass": bool(
            r >= threshold
            and all(v >= threshold for v in by_season.values())
            and ok(level)
            and all(ok(v) for v in level_by_season.values())
        ),
        "n": len(df),
        "feature_names_ok": model.feature_names == WP_FEATURES,
    }


# ---------------------------------------------------------------------------
# fg — compare against the GAM grid (yardline x roof x era)
# ---------------------------------------------------------------------------
def fg_oracle_grid() -> pl.DataFrame:
    """Decode the pinned GAM grid with its original binary season split."""
    grid = pl.read_parquet(oracle_path("fg_model_grid.parquet"))
    # fg_model_roof "RE": first digit = roof (1 outdoors), second = era (1 >=2020)
    return grid.with_columns(
        pl.col("fg_model_roof").str.slice(0, 1).cast(pl.Int32).alias("fg_roof"),
        pl.col("fg_model_roof").str.slice(1, 1).cast(pl.Int32).alias("fg_era"),
    )


def validate_fg(
    model: Booster,
    *,
    threshold: float = 0.98,
    attempts: pl.DataFrame | None = None,
) -> Dict[str, Any]:
    """Predict over the GAM grid (yardline x roof x era) and compare FG%.

    The GAM grid spans every (yardline 1..99) x (4 roof/era) cell, but FG
    attempts only occur in a subset of those cells; the GAM extrapolates its
    per-combo spline into never-attempted cells (e.g. a 47-yd dome kick in a
    sparse roof/era combo) where it borrows strength across the spline and a
    step-function booster cannot follow. The GATE corr is therefore computed on
    the cells that carry >=1 real FG attempt (the model's actual operating
    domain); the full-grid corr + freq-weighted corr are reported alongside.

    Args:
        model: Trained FG booster.
        threshold: Min Pearson corr to pass.
        attempts: The FG frame from ``prepare_fg_data(..., keep=("season",))`` used to
            identify attempted (yardline, roof, era) cells. When None, falls
            back to the realistic yardline-range scoping.
    """
    grid = fg_oracle_grid()
    # The report-only full grid includes unobserved cells with no season to
    # condition on. Keep its era3 / era4 proxy out of the attempted-cell gate.
    grid = grid.with_columns(
        pl.lit(0).cast(pl.Int32).alias("era0"),
        pl.lit(0).cast(pl.Int32).alias("era1"),
        pl.lit(0).cast(pl.Int32).alias("era2"),
        (1 - pl.col("fg_era")).cast(pl.Int32).alias("era3"),
        pl.col("fg_era").cast(pl.Int32).alias("era4"),
    )

    full_r = pearson_correlation(
        _predict(model, grid.select(FG_FEATURES).to_numpy().astype(float), FG_FEATURES),
        grid["prob"].to_numpy(),
    )

    if attempts is not None:
        if not attempts.height or "season" not in attempts.columns or attempts["season"].null_count():
            raise ValueError("FG parity requires observed attempts with a season")
        # The GAM switches in 2020. The booster's era4 starts in 2018. Score
        # each actual attempt with its own era flags, then give each distinct
        # GAM cell one vote in the gate. Frequency weighting is report-only.
        keys = ["yardline_100", "fg_roof", "fg_era"]
        predictions = _predict(model, attempts.select(FG_FEATURES).to_numpy(), FG_FEATURES)
        cells = (
            attempts.select(
                pl.col("yardline_100", "fg_roof").cast(pl.Int32),
                (pl.col("season") >= 2020).cast(pl.Int32).alias("fg_era"),
                pl.Series("prediction", predictions, dtype=pl.Float64),
            )
            .group_by(keys)
            .agg(pl.len().alias("attempt_n"), pl.col("prediction").mean())
        )
        grid_obs = grid.with_columns(pl.col("yardline_100").cast(pl.Int32)).join(
            cells, on=keys, how="inner", validate="1:1"
        )
        if grid_obs.height != cells.height:
            raise ValueError("FG oracle grid does not cover every attempted cell")
        ours = grid_obs["prediction"].to_numpy()
        weights = grid_obs["attempt_n"].to_numpy().astype(float)
        scope = "attempted-cells"
    else:
        lo, hi = FG_VALIDATION_YARDLINE_RANGE
        grid_obs = grid.filter((pl.col("yardline_100") >= lo) & (pl.col("yardline_100") <= hi))
        weights = np.ones(grid_obs.height)
        scope = f"yardline {lo}-{hi}"
        ours = _predict(model, grid_obs.select(FG_FEATURES).to_numpy().astype(float), FG_FEATURES)

    ref = grid_obs["prob"].to_numpy()
    r = pearson_correlation(ours, ref)
    max_abs = float(np.max(np.abs(ours - ref))) if grid_obs.height else float("nan")

    # frequency-weighted corr (how the model is actually exercised)
    mx, my = np.average(ours, weights=weights), np.average(ref, weights=weights)
    cov = np.average((ours - mx) * (ref - my), weights=weights)
    sx = np.sqrt(np.average((ours - mx) ** 2, weights=weights))
    sy = np.sqrt(np.average((ref - my) ** 2, weights=weights))
    wr = float(cov / (sx * sy)) if sx > 0 and sy > 0 else float("nan")

    return {
        "correlation": r,
        "weighted_correlation": wr,
        "max_abs_fg_pct_diff": max_abs,
        "full_grid_correlation": full_r,
        "gate_pass": r >= threshold,
        "n": grid_obs.height,
        "scope": scope,
        "feature_names_ok": model.feature_names == FG_FEATURES,
    }


# ---------------------------------------------------------------------------
# punt — total-variation distance of per-yardline landing distributions
# ---------------------------------------------------------------------------
def validate_punt(
    ours: pl.DataFrame,
    *,
    threshold: float = 0.10,
    punt_weights: dict[float, float] | None = None,
) -> Dict[str, Any]:
    """Compare per-yardline landing distributions vs the oracle punt_data.

    Marginalizes muff (sums pct over muff in {0,1}) into a P(yardline_after |
    yardline_100) distribution per yardline, then computes the total-variation
    distance per yardline. The GATE is the **frequency-weighted** mean TV (each
    yardline weighted by how often a punt actually occurs there) — the raw
    per-yardline mean is dominated by the rare 31-39 yardlines (punts almost
    never happen near FG range), where small-sample + KDE-bandwidth divergence is
    expected and the SPEC anticipates it. Raw mean / median / max are reported.

    Args:
        ours: Our ``build_punt_data`` output.
        threshold: Max freq-weighted mean TV to pass.
        punt_weights: Optional ``{yardline_100: punt_count}`` weights; when None,
            every yardline is weighted equally (raw mean == gate metric).
    """
    oracle = pl.read_parquet(oracle_path("punt_data.parquet"))

    def _marginal(df: pl.DataFrame) -> dict[float, dict[float, float]]:
        agg = df.group_by(["yardline_100", "yardline_after"]).agg(pl.col("pct").sum().alias("pct"))
        out: dict[float, dict[float, float]] = {}
        for row in agg.iter_rows(named=True):
            out.setdefault(float(row["yardline_100"]), {})[float(row["yardline_after"])] = float(row["pct"])
        return out

    o, r = _marginal(ours), _marginal(oracle)
    shared = sorted(set(o) & set(r))
    tvs, weights = [], []
    for yl in shared:
        keys = set(o[yl]) | set(r[yl])
        tv = 0.5 * sum(abs(o[yl].get(k, 0.0) - r[yl].get(k, 0.0)) for k in keys)
        tvs.append(tv)
        weights.append((punt_weights or {}).get(yl, 1.0))
    tv_arr = np.asarray(tvs, dtype=np.float64)
    w_arr = np.asarray(weights, dtype=np.float64)
    weighted = float(np.average(tv_arr, weights=w_arr)) if tv_arr.size and w_arr.sum() else float("nan")
    return {
        "weighted_mean_total_variation": weighted,
        "mean_total_variation": float(np.mean(tv_arr)) if tv_arr.size else float("nan"),
        "median_total_variation": float(np.median(tv_arr)) if tv_arr.size else float("nan"),
        "max_total_variation": float(np.max(tv_arr)) if tv_arr.size else float("nan"),
        "gate_pass": weighted <= threshold,
        "n_yardlines": len(shared),
    }
# ---------------------------------------------------------------------------
# punt — distribution gate against HELD-OUT seasons (not the R oracle)
# ---------------------------------------------------------------------------
#: Max freq-weighted per-yardline KS distance vs realized holdout landings.
#: Observed on the shipped surface (2026-09-01): 0.0874 on 2010-2014 (seasons
#: inside the classic training span), 0.1223 pooled 2020-2025, worst single
#: season 0.1881 (2024). The ceiling sits above the worst observed value so it
#: catches a regression without firing on the drift already documented in
#: docs/models/punt.md. Never raise it to make a build pass -- diagnose instead.
PUNT_HOLDOUT_KS_MAX: float = 0.22
#: Max |surface expected landing - realized mean landing| in yards on the holdout
#: snap mix, over the SAME yardlines KS scores. Observed 2026-09-02: 0.27 yd on
#: 2010-2014, 2.12 yd pooled 2020-2025, 2.48 on the 3-season gate window, worst
#: single season 2.77 (2024). Same never-lower rule.
PUNT_HOLDOUT_MEAN_YARDS_MAX: float = 3.5
#: A yardline needs this many real holdout punts before its empirical landing
#: distribution is worth comparing against. Below it the comparison measures
#: sampling noise, not the surface.
PUNT_HOLDOUT_MIN_PUNTS_PER_YARDLINE: int = 25


def realized_punt_landings(pbp: pl.DataFrame) -> pl.DataFrame:
    """Derive realized punt landing spots from PBP, mirroring ``build_punt_data``.

    Applies the same ``yardline_after`` construction the builder uses (end-zone
    NA->20, BLOCKED NA->yardline_100, cap 100, 0->1) so the comparison is
    like-for-like, then keeps ``yardline_100 > 30`` -- the builder's own domain.

    Punts are selected on ``play_type == "punt"``; the builder uses the nflverse
    ``play_type_nfl == "PUNT"``, which the published ``model_pbp`` corpus does
    not carry. Both select the same plays.

    Args:
        pbp: PBP carrying ``desc``, ``play_type``, ``yardline_100``,
            ``kick_distance``, ``return_yards``.

    Returns:
        One row per punt with ``yardline_100`` / ``yardline_after`` (Float64).
    """
    desc = pl.col("desc").fill_null("")
    ya = pl.col("yardline_100") - pl.col("kick_distance") + pl.col("return_yards").fill_null(0)
    ya = pl.when(desc.str.contains("end zone") & pl.col("kick_distance").is_null()).then(pl.lit(20.0)).otherwise(ya)
    ya = (
        pl.when(desc.str.contains("BLOCKED") & ya.is_null()).then(pl.col("yardline_100").cast(pl.Float64)).otherwise(ya)
    )
    ya = pl.when(ya > 100).then(pl.lit(100.0)).otherwise(ya)
    ya = pl.when(ya == 0).then(pl.lit(1.0)).otherwise(ya)
    return (
        pbp.filter(pl.col("play_type") == "punt")
        .select("desc", "yardline_100", "kick_distance", "return_yards")
        .with_columns(ya.alias("yardline_after"))
        .filter(pl.col("yardline_after").is_not_null() & (pl.col("yardline_100") > 30))
        .select(
            pl.col("yardline_100").cast(pl.Float64),
            pl.col("yardline_after").cast(pl.Float64).round(0),
        )
    )


def validate_punt_holdout(
    ours: pl.DataFrame,
    holdout_pbp: pl.DataFrame,
    *,
    ks_threshold: float = PUNT_HOLDOUT_KS_MAX,
    mean_yards_threshold: float = PUNT_HOLDOUT_MEAN_YARDS_MAX,
    min_punts_per_yardline: int = PUNT_HOLDOUT_MIN_PUNTS_PER_YARDLINE,
) -> Dict[str, Any]:
    """Gate the punt landing surface against REALITY on held-out seasons.

    ``validate_punt`` answers "does this reproduce the R oracle"; this answers
    "does this describe how punts actually land", which is the question the
    4th-down decision layer's punt branch depends on and the one an oracle-only
    gate cannot see. They are complementary: a surface can reproduce the oracle
    perfectly and still no longer match the modern game.

    **The gate statistic is KS, not total variation.** The surface is a smooth
    KDE over ~50 discrete landing spots per snap yardline, while a single season
    puts only ~45 punts on each yardline, so the empirical mass is spiky and TV
    -- a sum of pointwise differences -- is dominated by that discreteness (0.39
    per season vs 0.23 pooled, on a surface whose CDF tracks reality to 0.12).
    KS compares CDFs and is not fooled by where a sparse sample falls inside a
    bin. TV is still returned, as informational.

    Args:
        ours: ``build_punt_data`` output (or the shipped ``punt_data.parquet``).
        holdout_pbp: PBP for the seasons to check against. Pass seasons OUTSIDE
            the surface's training span for an honest read -- passing
            in-training seasons measures fit, not generalization.
        ks_threshold: Max freq-weighted KS distance.
        mean_yards_threshold: Max |expected - realized| mean landing, in yards.
        min_punts_per_yardline: Yardlines with fewer real punts are skipped.

    Returns:
        Dict with ``weighted_ks`` / ``max_ks`` / ``weighted_total_variation``,
        ``mean_landing_surface`` / ``_realized`` / ``mean_landing_diff``,
        ``n_punts``, ``n_yardlines``, and ``gate_pass`` (both criteria).
    """
    real = realized_punt_landings(holdout_pbp)
    surface = (
        ours.group_by(["yardline_100", "yardline_after"])
        .agg(pl.col("pct").sum().alias("pct"))
        .with_columns(
            pl.col("yardline_100").cast(pl.Float64),
            pl.col("yardline_after").cast(pl.Float64),
        )
    )

    counts = real.group_by(["yardline_100", "yardline_after"]).agg(pl.len().alias("n"))
    totals = counts.group_by("yardline_100").agg(pl.col("n").sum().alias("tot"))
    empirical = counts.join(totals, on="yardline_100", how="inner").with_columns(
        (pl.col("n") / pl.col("tot")).alias("p")
    )
    punts_at = {float(r["yardline_100"]): float(r["tot"]) for r in totals.iter_rows(named=True)}

    def _by_yardline(df: pl.DataFrame, value: str) -> "dict[float, dict[float, float]]":
        out: "dict[float, dict[float, float]]" = {}
        for row in df.iter_rows(named=True):
            out.setdefault(float(row["yardline_100"]), {})[float(row["yardline_after"])] = float(row[value])
        return out

    surf_by, emp_by = _by_yardline(surface, "pct"), _by_yardline(empirical, "p")
    ks_vals, tv_vals, weights, qualified = [], [], [], []
    for yardline in sorted(set(surf_by) & set(emp_by)):
        if punts_at.get(yardline, 0.0) < min_punts_per_yardline:
            continue
        s_row, e_row = surf_by[yardline], emp_by[yardline]
        cum_s = cum_e = ks = tv = 0.0
        for spot in sorted(set(s_row) | set(e_row)):
            s_p, e_p = s_row.get(spot, 0.0), e_row.get(spot, 0.0)
            tv += abs(s_p - e_p)
            cum_s += s_p
            cum_e += e_p
            ks = max(ks, abs(cum_s - cum_e))
        ks_vals.append(ks)
        tv_vals.append(0.5 * tv)
        weights.append(punts_at[yardline])
        qualified.append(yardline)

    ks_arr = np.asarray(ks_vals, dtype=np.float64)
    tv_arr = np.asarray(tv_vals, dtype=np.float64)
    w_arr = np.asarray(weights, dtype=np.float64)
    have = ks_arr.size > 0 and w_arr.sum() > 0
    weighted_ks = float(np.average(ks_arr, weights=w_arr)) if have else float("nan")

    expected = surface.group_by("yardline_100").agg(
        ((pl.col("yardline_after") * pl.col("pct")).sum() / pl.col("pct").sum()).alias("expected_after")
    )
    landed = (
        real.group_by("yardline_100")
        .agg(pl.col("yardline_after").mean().alias("realized_after"), pl.len().alias("n"))
        .join(expected, on="yardline_100", how="inner")
        # Same qualified set as KS. Without this a yardline too sparse for KS to
        # score could still swing the mean and fail the gate on its own -- two
        # criteria measuring different populations is not a gate, it is a coin.
        .filter(pl.col("yardline_100").is_in(qualified))
    )
    if landed.height:
        n_at = landed["n"].to_numpy().astype(float)
        mean_surface = float(np.average(landed["expected_after"].to_numpy(), weights=n_at))
        mean_realized = float(np.average(landed["realized_after"].to_numpy(), weights=n_at))
    else:
        mean_surface = mean_realized = float("nan")
    mean_diff = mean_surface - mean_realized

    return {
        "weighted_ks": weighted_ks,
        "max_ks": float(np.max(ks_arr)) if have else float("nan"),
        "weighted_total_variation": (float(np.average(tv_arr, weights=w_arr)) if have else float("nan")),
        "mean_landing_surface": mean_surface,
        "mean_landing_realized": mean_realized,
        "mean_landing_diff": mean_diff,
        "n_punts": real.height,
        "n_yardlines": int(ks_arr.size),
        "gate_pass": bool(have and weighted_ks <= ks_threshold and abs(mean_diff) <= mean_yards_threshold),
    }
