"""Score retrained NFL models against the ones in use, on the same plays of a season neither trained on.

Report only: it trains nothing, gates nothing and publishes nothing. The reports read the JSON it writes. "In use" is
the copy inside the installed sdv-py, or the ``nfl_model_artifacts`` copy (``--published-dir``) for the models sdv-py
downloads. Differences are new minus current with a 95% interval that resamples games, so negative is better.

    PYTHONPATH=python python -m model_training.retrain_compare --season 2026 --new-dir fit/sdv \\
        --published-dir nfl_model_artifacts --pbp sdv=model_pbp_2026.parquet --pbp nflverse=pbp_2026.parquet \\
        --ep refit_1999_2019=ep_model.ubj --out models/retrain/2026-12-23.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Callable

import numpy as np
import polars as pl
import xgboost as xgb
from model_training.decision_models import features as F
from model_training.decision_models import refit_gate as R
from model_training.decision_models.validate import validate_punt_holdout
from model_training.play_level import label as L
from model_training.play_level.constants import EP_CLASS_ORDER, EP_FEATURES
from model_training.play_level.ingest import to_nflverse_dtypes

N_BOOT = 2000
POINTS = {
    "Touchdown": 7,
    "Opp_Touchdown": -7,
    "Field_Goal": 3,
    "Opp_Field_Goal": -3,
    "Safety": 2,
    "Opp_Safety": -2,
}
FILES = {
    "ep": "ep_model.ubj", "wp_spread": "wp_spread.ubj", "wp_naive": "wp_naive.ubj", "cp": "cp_model.ubj",
    "xyac": "xyac_model.ubj", "xpass": "xpass_model.ubj", "fd": "fd_model.ubj", "two_pt": "two_pt_model.ubj",
    "fg": "fg_model.ubj", "wp_decision": "wp_model.ubj", "punt": "punt_data.parquet",
}  # fmt: skip


def predict(path: Path, rows: pl.DataFrame, features: list[str] | None = None) -> np.ndarray:
    """Score ``rows``. ``features`` is only for a booster that carries no feature names (nflfastR's own)."""
    model = xgb.Booster()
    model.load_model(str(path))
    names = list(model.feature_names or features or [])
    if not names:
        raise ValueError(f"{path} carries no feature names")
    return model.predict(
        xgb.DMatrix(rows.select(names).to_numpy().astype("float32"), feature_names=names)
    )


def by_game(diff: np.ndarray, games: np.ndarray, n_boot: int = N_BOOT) -> dict[str, float]:
    """Mean of a per-play difference with a 95% interval from resampling whole games."""
    k = np.unique(games, return_inverse=True)[1]
    n = int(k.max()) + 1
    total, count = np.bincount(k, weights=diff, minlength=n), np.bincount(k, minlength=n)
    rng = np.random.default_rng(0)
    w = np.array([np.bincount(rng.integers(0, n, n), minlength=n) for _ in range(n_boot)])
    lo, hi = np.percentile((w @ total) / (w @ count), [2.5, 97.5])
    return {"diff": float(np.mean(diff)), "lo": float(lo), "hi": float(hi)}


def compare(y: np.ndarray, current: np.ndarray, new: np.ndarray, games: np.ndarray) -> dict:
    """Brier score for a probability, log loss for a class distribution, with calibration for the first."""
    if current.ndim == 1:
        old_loss, new_loss = (current - y) ** 2, (new - y) ** 2
        extra = {"cal_current": float(R.cal_err(current, y)), "cal_new": float(R.cal_err(new, y))}
    else:
        i, c = np.arange(len(y)), y.astype(int)
        old_loss, new_loss = (-np.log(np.clip(p[i, c], 1e-9, 1)) for p in (current, new))
        extra = {}
    return {
        "metric": "brier" if current.ndim == 1 else "log_loss", "plays": len(y), "games": len(np.unique(games)),
        "current": float(old_loss.mean()), "new": float(new_loss.mean()), **by_game(new_loss - old_loss, games), **extra,
    }  # fmt: skip


def _per_game(df: pl.DataFrame, build: Callable[[pl.DataFrame], pl.DataFrame]) -> pl.DataFrame:
    parts = [(g, build(d)) for (g,), d in df.partition_by("game_id", as_dict=True).items()]
    rows = [b.with_columns(pl.lit(g).alias("_g")) for g, b in parts if b.height]
    return pl.concat(rows, how="diagonal_relaxed") if rows else pl.DataFrame()


def evaluation_rows(done: pl.DataFrame) -> dict[str, tuple[pl.DataFrame, str]]:
    """Each model's own training-row builder, run on the played games: ``{model: (rows, label column)}``."""
    keep = ("game_id",)
    # rows with no team (timeouts, quarter ends) all carry a loss label and would only dilute the WP scores
    snaps = done.filter(pl.col("posteam").fill_null("") != "")
    muts = F.make_model_mutations(done)
    tag = lambda d: d.with_columns(pl.col("game_id").alias("_g"))  # noqa: E731
    label = lambda d, *names: next(n for n in names if n in d.columns)  # noqa: E731
    xpass, fg, wp = (
        tag(F.prepare_xpass_data(muts, keep=keep)),
        tag(F.prepare_fg_data(muts, keep=keep)),
        tag(R.wp_rows(done, keep=keep)),
    )
    tries = done.filter(
        pl.col("game_id").is_in(
            done.filter(pl.col("two_point_attempt") == 1)["game_id"].unique().implode()
        )
    )
    two = _per_game(tries, lambda d: F.prepare_two_pt_data(F.make_model_mutations(d)))
    return {
        "ep": (_per_game(done, L.build_ep_training_set), "next_score_class"),
        "wp_spread": (
            _per_game(snaps, lambda d: L.build_wp_training_set(d, variant="spread")),
            "label",
        ),
        "wp_naive": (
            _per_game(snaps, lambda d: L.build_wp_training_set(d, variant="naive")),
            "label",
        ),
        "cp": (_per_game(done, L.build_cp_training_set), "complete_pass"),
        "xyac": (_per_game(done, L.build_xyac_training_set), "label"),
        "xpass": (xpass, label(xpass, "label", "pass")),
        "fd": (tag(R.fd_rows(done, keep=keep)), "label"),
        # early in a season no game may have a two-point try: leave that model out
        **({"two_pt": (two, label(two, "label", "success", "two_pt_success"))} if two.height else {}),
        "fg": (fg, label(fg, "label", "made", "fg_made")),
        "wp_decision": (wp, label(wp, "label", "home_win", "wp_label")),
    }


def ep_points(rows: pl.DataFrame, models: dict[str, Path], reference: str) -> dict[str, dict]:
    """Expected points models in points: bias and squared error against the next score, each versus ``reference``."""
    y, games = rows["next_score_class"].to_numpy().astype(int), rows["_g"].to_numpy()
    worth = np.array([POINTS.get(c, 0) for c in EP_CLASS_ORDER], float)
    actual, i = worth[y], np.arange(len(y))
    p = {k: predict(f, rows, list(EP_FEATURES)) for k, f in models.items()}
    ep, ll = (
        {k: v @ worth for k, v in p.items()},
        {k: -np.log(np.clip(v[i, y], 1e-9, 1)) for k, v in p.items()},
    )
    return {
        k: {
            "sha256": _sha(models[k]), "mean_ep": float(ep[k].mean()), "bias": by_game(ep[k] - actual, games),
            "log_loss": float(ll[k].mean()), "log_loss_vs_current": by_game(ll[k] - ll[reference], games),
            "sq_error_vs_current": by_game((ep[k] - actual) ** 2 - (ep[reference] - actual) ** 2, games),
            "mean_ep_vs_current": float((ep[k] - ep[reference]).mean()),
        }
        for k in p
    }  # fmt: skip


def gate_verdicts(log_dir: Path) -> dict[str, str]:
    """``{stage: verdict}`` from the numbered stages' own logs (``[xpass] parity gate: FAIL``)."""
    found = {}
    for log in sorted(log_dir.glob("*.log")):
        for m in re.finditer(
            r"\[(\w+)\] parity gate: (PASS|SOFT FAIL|FAIL)",
            log.read_text(encoding="utf-8", errors="replace"),
        ):
            found["wp_decision" if m[1] == "wp" else m[1]] = m[2]
    return found


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _find(name: str, *dirs: Path) -> Path:
    hit = next((d / name for d in dirs if (d / name).exists()), None)
    if hit is None:
        raise FileNotFoundError(f"{name} is in none of {[str(d) for d in dirs]}")
    return hit


def main(argv: list[str] | None = None) -> None:
    import sportsdataverse

    pairs = lambda s: (s.split("=", 1)[0], Path(s.split("=", 1)[1]))  # noqa: E731
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument(
        "--new-dir", type=Path, required=True, help="holds models/, out/ and the stage logs"
    )
    ap.add_argument("--published-dir", type=Path, required=True)
    ap.add_argument(
        "--pbp", type=pairs, action="append", required=True, help="source=parquet, repeatable"
    )
    ap.add_argument(
        "--ep", type=pairs, action="append", default=[], help="another EP booster, name=path"
    )
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)

    bundled = Path(sportsdataverse.__file__).parent / "nfl" / "models"
    current = {k: _find(f, bundled, a.published_dir) for k, f in FILES.items()}
    new = {k: _find(f, a.new_dir / "models", a.new_dir / "out") for k, f in FILES.items()}
    record: dict = {
        "season": a.season, "n_boot": N_BOOT, "gates": gate_verdicts(a.new_dir),
        "models": {k: {"current_sha256": _sha(current[k]), "new_sha256": _sha(new[k])} for k in FILES}, "scores": {},
    }  # fmt: skip
    for source, path in a.pbp:
        df = to_nflverse_dtypes(pl.read_parquet(path))
        if df["season"].unique().to_list() != [a.season]:
            raise ValueError(f"{path} is not season {a.season}")
        done = df.filter(pl.col("result").is_not_null())
        record.setdefault("inputs", {})[source] = _sha(path)
        rows = evaluation_rows(done)
        scores = {}
        for k, (r, label) in rows.items():
            y, old, fresh = (
                r[label].to_numpy().astype(float),
                predict(current[k], r),
                predict(new[k], r),
            )
            if k == "fd":  # 76 yardage classes: judged on the event the fourth-down math uses
                togo = r["ydstogo"].to_numpy()
                old, fresh, y = (
                    R.p_first_down(old, togo),
                    R.p_first_down(fresh, togo),
                    R.first_down_event(y, togo).astype(float),
                )
            scores[k] = compare(y, old, fresh, r["_g"].to_numpy())
        landing = {
            n: validate_punt_holdout(pl.read_parquet(p["punt"]), done)
            for n, p in (("current", current), ("new", new))
        }
        scores["punt"] = {"metric": "mean_landing_miss_yd", "punts": landing["new"]["n_punts"],
                          **{n: float(v["mean_landing_diff"]) for n, v in landing.items()}}  # fmt: skip
        record["scores"][source] = scores
        record.setdefault("ep_points", {})[source] = ep_points(
            rows["ep"][0], {"current": current["ep"], "new": new["ep"], **dict(a.ep)}, "current"
        )
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"[retrain_compare] wrote {a.out}")


if __name__ == "__main__":
    main()
