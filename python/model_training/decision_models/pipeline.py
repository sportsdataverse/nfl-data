"""Training + parity-gate orchestrator for the NFL model suite (decision_models).

``train_all`` loads the per-model PBP spans, builds each training frame, trains
every model (xpass / fd / two_pt / fg), builds the punt distribution, runs the
parity gate against the converted R oracles, and writes a ``report.md``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import polars as pl

from . import validate as V
from .constants import WP_FEATURES
from .features import (
    make_model_mutations,
    prepare_fd_data,
    prepare_fg_data,
    prepare_two_pt_data,
    prepare_xpass_data,
)
from .ingest import load_training_pbp
from .trainer import (
    build_punt_data,
    train_fd,
    train_fg,
    train_two_pt,
    train_wp,
    train_xpass,
)

__all__ = ["WP_HOLDOUT_SEASONS", "WP_SEASONS", "fit_wp", "train_all", "wp_frame"]

# Full-history training spans (1999-2025). This departs from the upstream
# nfl4th/nflverse recipe windows (xpass 2006+, fd 2014-2019, two_pt 2010-2019,
# fg 2014+, punt 2010-2019): the models are now full-history nflverse-data
# retrains, so parity-vs-oracle below is INFORMATIONAL, not a reproduction gate.
# None of these models use air_yards, so 1999 is a valid floor; the era one-hots
# cover the post-2005 cuts only, so pre-2006 plays train as the baseline era.
FULL_HISTORY = list(range(1999, 2026))
XPASS_SEASONS = FULL_HISTORY
FD_SEASONS = FULL_HISTORY
FG_SEASONS = FULL_HISTORY
# punt keeps the nfl4th 2010 start and extends through 2025, like two_pt. The pre-2010 punts describe another
# punting era: with them the surface lands 2.8 yards long on held-out 2023-2025 punts (weighted KS 0.158) and
# misses the oracle gate (freq-weighted TV 0.105 > 0.10); from 2010 it lands 1.6 yards long (KS 0.119) and the
# gate holds (TV 0.070 trained through 2022, 0.076 through 2025). models/fourth_down/punt_window.json has the runs.
# The '1999' window has no punts from 1999, 2000 or 2003 and one from 2004: nflverse has no play_type_nfl == PUNT
# rows there (all null in 1999), and this filter drops them, as stage 11 always has.
PUNT_SEASONS = list(range(2010, 2026))
# two_pt keeps the nfl4th 2010 start (pre-2010 2-pt attempts are sparse + a
# different strategic era) but EXTENDS through 2025 so the modern analytics-driven
# go-for-2 era is included. Not full-history (no era0/era1): 2010-2025 spans
# era2/era3/era4 only.
TWO_PT_SEASONS = list(range(2010, 2026))
HOLDOUT_SEASONS = [2022, 2023]
# The decision WP trains on nfl-data#110's frame (``refit_gate.wp_rows`` over nflverse pbp, in cal_data's
# shape: regular season, a down, the six cal_data play types, ``Winner`` from ``result``) for every season
# but the 2022-2023 holdout: the frame and seasons the shipped booster (nfl_model_artifacts wp_model.ubj,
# 912dacb9) was fit on. The holdout is scored against the official nfl4th WP (validate.validate_wp).
WP_HOLDOUT_SEASONS = list(HOLDOUT_SEASONS)
WP_SEASONS = [s for s in FULL_HISTORY if s not in HOLDOUT_SEASONS]
# two_pt parity is data-vintage-limited (~0.87 vs the 0.99 floor; see report Notes):
# a documented SOFT gate — tolerated on failure and labelled "SOFT PASS" /
# "SOFT FAIL" everywhere (console, ledger, report.md) so it is never read as a
# hard-gate PASS. The floor itself is not lowered.
SOFT_GATES = frozenset({"two_pt"})


def _fmt(d: Dict[str, Any]) -> str:
    return "  ".join(f"{k}={v}" for k, v in d.items())


def train_all(
    *,
    out_dir: Path = Path("out"),
    nrounds_override: Optional[int] = None,
    source: str = "nflverse",
) -> Dict[str, Any]:
    """Train every decision_models model, build punt_data, run the parity gate, write report.

    Args:
        out_dir: Directory for the ``.ubj`` / ``.parquet`` artifacts + report.md.
        nrounds_override: If set (e.g. 5), every booster trains with that round
            count — for fast smoke runs (will NOT pass the parity gate).
        source: PBP source passed to ``load_training_pbp`` (``"nflverse"``).

    Returns:
        Dict mapping model name -> parity result dict (plus ``"artifacts"``).

    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: Dict[str, Any] = {}
    artifacts: Dict[str, Path] = {}

    # --- holdout slice for the booster parity comparisons ---
    print(f"[decision_models] loading holdout PBP {HOLDOUT_SEASONS} (source={source})...")
    hold_raw = make_model_mutations(load_training_pbp(HOLDOUT_SEASONS, source=source))

    # --- xpass ---
    print(f"[decision_models] xpass: loading {XPASS_SEASONS[0]}-{XPASS_SEASONS[-1]}...")
    xp_df = prepare_xpass_data(
        make_model_mutations(load_training_pbp(XPASS_SEASONS, source=source))
    )
    print(f"[decision_models] xpass: training on {xp_df.height:,} plays...")
    xp_model = train_xpass(
        xp_df, nrounds=nrounds_override, output_path=out_dir / "xpass_model.ubj",
        seasons=XPASS_SEASONS, source=source,
    )
    artifacts["xpass"] = out_dir / "xpass_model.ubj"
    results["xpass"] = V.validate_xpass(xp_model, prepare_xpass_data(hold_raw))
    print(f"[decision_models] xpass parity: {_fmt(results['xpass'])}")

    # --- fd ---
    print(f"[decision_models] fd: loading {FD_SEASONS[0]}-{FD_SEASONS[-1]}...")
    fd_df = prepare_fd_data(make_model_mutations(load_training_pbp(FD_SEASONS, source=source)))
    print(f"[decision_models] fd: training on {fd_df.height:,} plays...")
    fd_model = train_fd(
        fd_df, nrounds=nrounds_override, output_path=out_dir / "fd_model.ubj",
        seasons=FD_SEASONS, source=source,
    )
    artifacts["fd"] = out_dir / "fd_model.ubj"
    results["fd"] = V.validate_fd(fd_model, prepare_fd_data(hold_raw))
    print(f"[decision_models] fd parity: {_fmt(results['fd'])}")

    # --- two_pt ---
    print(f"[decision_models] two_pt: loading {TWO_PT_SEASONS[0]}-{TWO_PT_SEASONS[-1]}...")
    tp_df = prepare_two_pt_data(
        make_model_mutations(load_training_pbp(TWO_PT_SEASONS, source=source))
    )
    print(f"[decision_models] two_pt: training on {tp_df.height:,} plays...")
    tp_model = train_two_pt(
        tp_df, nrounds=nrounds_override, output_path=out_dir / "two_pt_model.ubj",
        seasons=TWO_PT_SEASONS, source=source,
    )
    artifacts["two_pt"] = out_dir / "two_pt_model.ubj"
    # two_pt holdout is tiny (yardline_100==2); validate on a multi-season slice
    tp_hold = prepare_two_pt_data(
        make_model_mutations(load_training_pbp(TWO_PT_SEASONS, source=source))
    )
    results["two_pt"] = V.validate_two_pt(tp_model, tp_hold)
    print(f"[decision_models] two_pt parity: {_fmt(results['two_pt'])}")

    # --- fg ---
    print(f"[decision_models] fg: loading {FG_SEASONS[0]}-{FG_SEASONS[-1]}...")
    fg_df = prepare_fg_data(make_model_mutations(load_training_pbp(FG_SEASONS, source=source)))
    print(f"[decision_models] fg: training on {fg_df.height:,} attempts...")
    fg_model = train_fg(
        fg_df,
        nrounds=nrounds_override,
        cv_select=False,
        output_path=out_dir / "fg_model.ubj",
        seasons=FG_SEASONS,
        source=source,
    )
    artifacts["fg"] = out_dir / "fg_model.ubj"
    results["fg"] = V.validate_fg(fg_model, attempts=fg_df)
    print(f"[decision_models] fg parity: {_fmt(results['fg'])}")

    # --- wp (home-perspective; the nfl4th wp_model contract) ---
    results["wp"], artifacts["wp"] = fit_wp(out_dir, nrounds_override, source=source)
    print(f"[decision_models] wp parity: {_fmt(results['wp'])}")

    # --- punt ---
    print(f"[decision_models] punt: loading {PUNT_SEASONS[0]}-{PUNT_SEASONS[-1]}...")
    punt_raw = load_training_pbp(PUNT_SEASONS, source=source)
    punt_df = build_punt_data(punt_raw, output_path=out_dir / "punt_data.parquet")
    artifacts["punt"] = out_dir / "punt_data.parquet"
    punt_w = {
        float(r["yardline_100"]): float(r["n"])
        for r in punt_raw.filter(pl.col("play_type_nfl") == "PUNT")
        .group_by(pl.col("yardline_100").cast(pl.Float64))
        .agg(pl.len().alias("n"))
        .iter_rows(named=True)
    }
    results["punt"] = V.validate_punt(punt_df, punt_weights=punt_w)
    print(f"[decision_models] punt parity: {_fmt(results['punt'])}")

    results["artifacts"] = artifacts
    _write_report(out_dir / "report.md", results, nrounds_override)
    return results


def wp_frame(seasons: Sequence[int], *, source: str = "nflverse") -> pl.DataFrame:
    """The decision-WP frame for ``seasons``: ``refit_gate.wp_rows`` one season at a time, stacked.

    Season by season in the order given, as ``refit_gate.build_frames`` built the shipped booster's frame,
    so the rows (and so the booster's row subsampling) line up with it.
    """
    from .refit_gate import wp_rows

    return pl.concat(
        [wp_rows(load_training_pbp([s], source=source)) for s in seasons], how="diagonal_relaxed"
    )


def fit_wp(
    out_dir: Path, nrounds_override: Optional[int] = None, *, source: str = "nflverse"
) -> "tuple[Dict[str, Any], Path]":
    """Train the decision WP on ``WP_SEASONS``, save it and its card, and gate it on ``WP_HOLDOUT_SEASONS``.

    Stage 10 (``nfl_model_10_wp``) and ``train_all`` both call this, so they fit the same recipe:
    ``train_wp`` (CPU only) on :func:`wp_frame`, scored against the official nfl4th WP by
    ``validate.validate_wp``. ``models/fourth_down/wp_stage10_rebuild.json`` records this recipe against
    the shipped booster.

    Returns:
        ``(validate_wp result, artifact path)``.
    """
    out_dir = Path(out_dir)
    df = wp_frame(WP_SEASONS, source=source)
    print(f"[decision_models] wp: training on {df.height:,} plays ({WP_SEASONS[0]}-{WP_SEASONS[-1]} "
          f"without {WP_HOLDOUT_SEASONS})...")
    path = out_dir / "wp_model.ubj"
    model = train_wp(
        df.select([*WP_FEATURES, "label"]), nrounds=nrounds_override, output_path=path,
        seasons=WP_SEASONS, source=f"{source} pbp, refit_gate.wp_rows",
    )
    result = V.validate_wp(model, wp_frame(WP_HOLDOUT_SEASONS, source=source))
    if sorted(result["by_season"]) != sorted(WP_HOLDOUT_SEASONS):  # the per-season gate must not drop away
        raise ValueError(f"the WP gate scored seasons {sorted(result['by_season'])}, not {WP_HOLDOUT_SEASONS}")
    return result, path


def _write_report(path: Path, results: Dict[str, Any], nrounds_override: Optional[int]) -> None:
    from model_training._stage import gate_status

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# decision_models — NFL model suite parity report",
        "",
        f"Generated: {ts}",
        f"nrounds_override: {nrounds_override}",
        "",
        "| model | metric | value | gate | status |",
        "|---|---|---|---|---|",
    ]

    def row(name, metric, value, gate, ok, *, soft=False, report_only=False):
        if report_only:
            status = "report-only"
        else:
            status = gate_status(
                {"gate_pass": bool(ok)}, soft_gate=soft, smoke=nrounds_override is not None
            )
        lines.append(f"| {name} | {metric} | {value} | {gate} | {status} |")

    if "xpass" in results:
        r = results["xpass"]
        row("xpass", "P(pass) corr", f"{r['correlation']:.4f}", "≥0.99", r["gate_pass"])
    if "fd" in results:
        r = results["fd"]
        row("fd", "mean-gain corr", f"{r['correlation']:.4f}", "≥0.99", r["gate_pass"])
    if "two_pt" in results:
        r = results["two_pt"]
        row(
            "two_pt",
            "P(success) corr",
            f"{r['correlation']:.4f}",
            "≥0.99 (SOFT gate)",
            r["gate_pass"],
            soft=True,
        )
    if "wp" in results:
        r = results["wp"]
        if r.get("skipped"):
            lines.append(
                f"| wp | P(win) corr | — | ≥{V.WP_PARITY_FLOOR} | SKIPPED ({r.get('reason', 'no reason given')}) |"
            )
        else:
            row("wp", "P(win) corr", f"{r['correlation']:.4f}", f"≥{V.WP_PARITY_FLOOR}, each season", r["gate_pass"])
    if "fg" in results:
        r = results["fg"]
        row(
            "fg", f"corr ({r.get('scope', '')})", f"{r['correlation']:.4f}", "≥0.98", r["gate_pass"]
        )
        row(
            "fg",
            "freq-weighted corr",
            f"{r.get('weighted_correlation', float('nan')):.4f}",
            "report-only",
            True,
            report_only=True,
        )
        row(
            "fg",
            "full-grid corr",
            f"{r.get('full_grid_correlation', float('nan')):.4f}",
            "report-only",
            True,
            report_only=True,
        )
        row(
            "fg",
            "max abs FG% diff",
            f"{r['max_abs_fg_pct_diff']:.4f}",
            "report-only",
            True,
            report_only=True,
        )
    if "punt" in results:
        r = results["punt"]
        row(
            "punt",
            "freq-weighted TV",
            f"{r['weighted_mean_total_variation']:.4f}",
            "≤0.10",
            r["gate_pass"],
        )
        row(
            "punt",
            "mean TV dist",
            f"{r['mean_total_variation']:.4f}",
            "report-only",
            True,
            report_only=True,
        )
        row(
            "punt",
            "median TV dist",
            f"{r['median_total_variation']:.4f}",
            "report-only",
            True,
            report_only=True,
        )
        row(
            "punt",
            "max TV dist",
            f"{r['max_total_variation']:.4f}",
            "report-only",
            True,
            report_only=True,
        )
    lines.append("")
    lines.append("Feature-name checks:")
    for m in ("xpass", "fd", "two_pt", "wp", "fg"):
        if m in results and not results[m].get("skipped"):
            lines.append(f"- {m}: feature_names_ok = {results[m].get('feature_names_ok')}")
    lines += [
        "",
        "## Notes",
        "- **two_pt** parity is capped at ~0.87 by training-data vintage drift: the",
        "  oracle trained on the 2020-era nflfastR-data RDS (726 rows, 21 rounds); the",
        "  current nflverse PBP revised those same plays (spread/total backfills, a few",
        "  changed 2-pt results). The recipe (features, params, monotone, filters) is a",
        "  verified faithful match — the residual is irreducible without the frozen",
        "  training snapshot, analogous to the low-SNR ceiling documented for wpa.",
        "  It is therefore a SOFT gate: the 0.99 floor is NOT lowered, a miss is",
        "  tolerated, and the status is labelled `SOFT PASS` / `SOFT FAIL` here, in the",
        "  console summary and in models/ledger.jsonl — never a hard-gate `PASS`.",
        "- **fg** was a GAM (mgcv spline); a step-function booster cannot reproduce the",
        "  spline's extrapolation into never-attempted (yardline x roof x era) cells, so",
        "  the gate corr is scoped to cells with >=1 real FG attempt (the operating",
        "  domain). Freq-weighted corr ~0.99; full-grid corr is lower by construction.",
        "- **wp_model** (home-perspective WP) trains in Python on nfl-data#110's frame:",
        "  `refit_gate.wp_rows` over nflverse pbp (cal_data's shape: regular season, a down,",
        "  the six cal_data play types, `Winner` from `result`) for every season but the",
        "  2022-2023 holdout, on CPU only (a GPU fit does not reproduce the CPU booster).",
        "  Its parity is P(win) corr against the official nfl4th WP (`nfl4th::wp_model()`,",
        "  release `model_archive/wp_model.rds`, sha256-pinned), pooled and per holdout season,",
        "  floor `validate.WP_PARITY_FLOOR`. Its 11-feature HOME-perspective contract is",
        "  `nfl4th` `R/apply_win_prob.R::wp_model_select()`; it is NOT nflfastR MODELS.R's",
        "  possession-team `wp_model` (play_level's WP suite). Params follow play_level's",
        "  WP family (binary:logistic, eta 0.025, max_depth 5, gamma 1, subsample/colsample",
        "  0.8, nrounds 500, seed 2013). `models/fourth_down/wp_stage10_rebuild.json` records",
        "  this recipe against the shipped booster.",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[decision_models] report written -> {path}")
