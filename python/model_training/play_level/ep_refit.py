"""EP refit r1: train on nflfastR's 1999-2019 window, gate held-out 2022-2025, write the gate record.

Every number in ``models/ep/ep_refit_r1.gate.json`` came from this script at its recorded ``code_commit``, run on the
pre-#618 nflverse download the oracle pin was built from (``models/oracles/README.md``). The gate it runs now scores
the published oracle (``validate.EP_ORACLE_URL``), so a rerun gives r2's gate numbers
(``models/ep/ep_oracle_r2.gate.json``), not r1's::

    PYTHONPATH=python python -m model_training.play_level.ep_refit \\
        --data-dir python/.cache/nflverse_pbp --wp-model <wp_spread.ubj> \\
        --reference-ep <sdv-py>/sportsdataverse/nfl/models/ep_model.ubj --out-dir <scratch>

It trains three boosters (the candidate through :func:`pipeline.run_ep_pipeline`, plus 1999-2019 and 1999-2021
window comparisons scored on 2022-2025): about 20 minutes on an idle machine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import polars as pl

from .constants import (
    EP_CLASS_ORDER,
    EP_ERA_SEASONS,
    EP_FEATURES,
    EP_GATE_SEASONS,
    EP_LABEL_TO_SCORE,
    EP_TRAINING_SEASONS,
)
from .validate import _gate_row as _row

_REPO = Path(__file__).resolve().parents[3]
RECORD = _REPO / "models" / "ep" / "ep_refit_r1.gate.json"
#: The 1999-2025 booster the diagnosis explains (sdv-py #1027, 2026-10-27).
REFERENCE_EP_SHA256 = "5fa5abcbc4cde77adb8bafdf6679e0172f10e6762629d59a7d290e40fc7f7521"
_POINTS = np.array([EP_LABEL_TO_SCORE[c] for c in EP_CLASS_ORDER], dtype=np.float64)


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _commit() -> str:
    """The code this record came from: ``HEAD``, marked ``-dirty`` when the worktree has uncommitted changes."""
    import subprocess

    def git(*a: str) -> str:
        return subprocess.run(
            ["git", "-C", str(_REPO), *a], capture_output=True, text=True, check=True
        ).stdout

    return git("rev-parse", "HEAD").strip() + (
        "-dirty" if git("status", "--porcelain", "--untracked-files=no") else ""
    )


def _reference_on_gate_frame(reference_ep: Path, data_dir: Path) -> Dict[str, Any]:
    """The reference booster scored exactly as the gate scores the candidate (same frame, ceilings and floors)."""
    from . import validate as v

    ref = v._load_model(reference_ep)
    df, _ = v._load_pbp_for_validation(EP_GATE_SEASONS, data_dir)
    rows = {
        str(s): _row(
            v.validate_ep(ref, df.filter(pl.col("season") == s), min_plays=v.EP_MIN_SEASON_PLAYS)
        )
        for s in EP_GATE_SEASONS
    }
    return {**rows, "pooled": _row(v.validate_ep(ref, df))}


def _domain(seasons: List[int], data_dir: Path) -> pl.DataFrame:
    """The EP training rows for ``seasons`` with ``season`` and the download's pre-#618 ``ep``."""
    from .ingest import load_local_pbp
    from .label import build_ep_training_set

    return build_ep_training_set(
        load_local_pbp(seasons, data_dir=data_dir), extra_cols=("season", "ep")
    )


def _probs(model, df: pl.DataFrame) -> np.ndarray:
    from xgboost import DMatrix

    X = DMatrix(df.select(EP_FEATURES).to_numpy(), feature_names=EP_FEATURES)
    return model.predict(X).reshape(-1, len(EP_CLASS_ORDER))


def diagnosis(data_dir: Path, reference_ep: Path) -> Dict[str, Any]:
    """Why 1999-2019: the reference booster's shift per season, and two training windows scored on 2022-2025."""
    from xgboost import Booster

    from .trainer import train_ep
    from .validate import _ep_expected_points

    if _sha(reference_ep) != REFERENCE_EP_SHA256:
        raise ValueError(f"{reference_ep} is not the 1999-2025 booster this diagnosis explains")
    every = _domain(list(range(1999, 2026)), data_dir)
    ref = Booster()
    ref.load_model(str(reference_ep))
    y = every["next_score_class"].cast(pl.Int64).to_numpy()
    by_season = (
        every.select("season", "ep")
        .with_columns(
            ref_ep=pl.Series(_ep_expected_points(_probs(ref, every))), real=pl.Series(_POINTS[y])
        )
        .group_by("season")
        .agg(minus=(pl.col("ref_ep") - pl.col("ep")).mean(), real=pl.col("real").mean())
        .sort("season")
    )
    hold = every.filter(pl.col("season").is_in(EP_GATE_SEASONS))
    yh = hold["next_score_class"].cast(pl.Int64).to_numpy()
    windows = []
    for lo, hi in [(1999, 2019), (1999, 2021)]:
        p = _probs(train_ep(every.filter(pl.col("season").is_between(lo, hi))), hold)
        ep = _ep_expected_points(p)
        windows.append(
            {
                "training_seasons": [lo, hi],
                "logloss": round(
                    float(-np.log(np.clip(p[np.arange(len(yh)), yh], 1e-15, 1)).mean()), 4
                ),
                "bias_vs_realized_points": round(float((ep - _POINTS[yh]).mean()), 4),
                "bias_vs_pre618_ep": round(float((ep - hold["ep"].to_numpy()).mean()), 4),
            }
        )
    return {
        "cause": (
            "nflfastR's pre-#618 EP trained on cal_data REG 1999-2019 (nflfastR-data models/model_data.R), so its "
            "era4 (2018+) saw 2018-2019 only; the 2026-10-27 booster trained era4 on 2018-2025; adding 2020-2021 "
            "to the window reproduces the whole-bucket shift (holdout_window_comparison), though the record does "
            "not show why those two seasons cause it"
        ),
        "reference_booster_sha256": REFERENCE_EP_SHA256,
        "reference_on_gate_frame": _reference_on_gate_frame(reference_ep, data_dir),
        "reference_minus_pre618_ep_by_season": {
            str(s): round(m, 4) for s, m in by_season.select("season", "minus").rows()
        },
        "mean_next_score_points_per_play": {
            str(s): round(m, 4) for s, m in by_season.select("season", "real").rows()
        },
        "holdout_window_comparison": windows,
        "note": (
            "reference_on_gate_frame scores the reference booster on the gate's frame, like gate.seasons; the "
            f"by-season shift and the window comparison use the EP training domain (REG snaps with a down; holdout "
            f"{EP_GATE_SEASONS} is {len(yh):,} plays there); the log-loss difference is not significance-tested"
        ),
    }


def run(data_dir: Path, wp_model: Path, reference_ep: Path, out_dir: Path) -> Dict[str, Any]:
    """Train the candidate, gate it, and return the gate record."""
    from . import validate as v
    from .pipeline import run_ep_pipeline

    ep = run_ep_pipeline(list(range(1999, 2026)), data_dir=data_dir, models_dir=out_dir)
    res = v.run_parity_gate(ep, wp_model, data_dir=data_dir)
    g = res["ep"]
    v.stamp_ep_card(ep, g)  # the bundle ships this booster only with the stamp
    lo, hi = EP_TRAINING_SEASONS
    return {
        "status": "complete",
        "decision": "owner 2026-12-15 01:50 ET: 'Refit EP' (instead of pinning the gate to pooled seasons)",
        "code_commit": _commit(),
        "rule": (
            f"EP vs the published pre-#618 nflfastR EP model (checked against the pinned ep) on held-out seasons "
            f"{EP_GATE_SEASONS}, each season alone "
            f"(>= {v.EP_MIN_SEASON_PLAYS:,} plays) and pooled (>= {v.EP_MIN_PLAYS:,}): r >= 0.98, MAE <= "
            f"{v.EP_MAE_THRESHOLD}, |bias| <= {v.EP_BIAS_THRESHOLD} (the worst held-out season rounded up to the "
            f"next 0.01; models/ep/ep_oracle_r2.gate.json); the era seasons {EP_ERA_SEASONS} inside the training window, each "
            f"alone: r >= 0.98, MAE <= {v.EP_ERA_MAE_THRESHOLD}, |bias| <= {v.EP_ERA_BIAS_THRESHOLD} (the worst era "
            "season rounded up the same way); gate seasons disjoint from the training_seasons of a card whose "
            "booster_sha256 is the booster's (validate.run_ep_gate); the verdict is stamped into the card, which the "
            "bundle requires"
        ),
        "candidate": {
            "booster_sha256": _sha(ep),
            "card": json.loads(ep.with_suffix(".json").read_text(encoding="utf-8")),
            "trained_by": f"model_training.play_level.ep_refit: run_ep_pipeline(range(1999, 2026)) keeps {lo}-{hi}",
        },
        "inputs_sha256": {
            "ep_oracle": v.EP_ORACLE_SHA256,
            "ep_oracle_pin": _sha(v.EP_ORACLE_PIN),
            "wp_spread": _sha(wp_model),
            **{f"pbp_{s}": _sha(Path(data_dir) / f"pbp_{s}.parquet") for s in range(1999, 2026)},
        },
        "pbp_source": (
            "nflverse pbp downloaded 2026-06-17 (2025: 2026-06-24) through sportsdataverse.nfl.load_nfl_pbp, "
            "pre-#618; the files the oracle pin was built from (models/oracles/README.md)"
        ),
        "gate": {
            "seasons": {str(k): _row(r) for k, r in g["by_season"].items()},
            "pooled": _row(g),
            "era_seasons": {str(k): _row(r) for k, r in g["era"].items()},
            "verdict": "PASS" if g["gate_pass"] else "FAIL",
            "features_from": (
                "--data-dir, here the pre-#618 download, so the live-ep drift the gate reports is 0 rows by "
                "construction; `validate` on a later download scores features nflverse has since revised and "
                "need not reproduce these numbers exactly"
            ),
            "wp_brier": round(res["wp"]["brier_score"], 4),
            "wp_note": "in-sample: the WP boosters train on 1999-2025",
        },
        "diagnosis": diagnosis(data_dir, reference_ep),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m model_training.play_level.ep_refit", description=__doc__.split("\n")[0]
    )
    p.add_argument(
        "--data-dir", required=True, type=Path, help="pre-#618 pbp_<season>.parquet, 1999-2025"
    )
    p.add_argument(
        "--wp-model", required=True, type=Path, help="wp_spread.ubj for the WP half of the gate"
    )
    p.add_argument(
        "--reference-ep",
        required=True,
        type=Path,
        help="the 1999-2025 booster the diagnosis explains",
    )
    p.add_argument(
        "--out-dir",
        required=True,
        type=Path,
        help="where the candidate booster and card are written",
    )
    p.add_argument("--record", type=Path, default=RECORD)
    a = p.parse_args(argv)
    record = run(a.data_dir, a.wp_model, a.reference_ep, a.out_dir)
    a.record.parent.mkdir(parents=True, exist_ok=True)
    a.record.write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    print(f"[ep_refit] {record['gate']['verdict']} -> {a.record}")
    return 0 if record["gate"]["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
