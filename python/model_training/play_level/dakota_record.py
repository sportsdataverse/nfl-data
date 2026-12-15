"""Write ``models/dakota/dakota_gate.json``: the dakota gate's floors, re-derived on the published model_pbp.

The 2026-09-01 floors were set from one observation each, by rules not written down then. The rules below are
consistent with them (each is asserted to give back its old floor from the old observation); other rules would
be too, so the record says "consistent with", not "the". Each is applied to today's observation; nothing is tuned
beyond that. The record also carries a passer-clustered bootstrap interval for each margin (the gate's floors are
not drawn from it) and the same gate on nflverse's own ``cpoe`` as a cross-check.

Usage::

    PYTHONPATH=python python -m model_training.play_level.dakota_record [--out models/dakota/dakota_gate.json]
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl
from model_training.docs_release import release_asset
from model_training.play_level import validate as V

SEASONS = range(2006, 2026)
COLS = ["season", "passer_player_id", "passer_player_name", "qb_epa", "cpoe"]
CACHE = (
    Path(__file__).resolve().parents[3] / "docs" / "models" / ".cache"
)  # shared with the docs pages


def _down(x: float, step: float) -> float:
    return round(math.floor(round(x / step, 9)) * step, 2)


#: measure -> (rule text, rule, 2026-09-01 observed, 2026-09-01 floor, the constant it sets)
RULES = {
    "cpoe_yoy": (
        "observed - 0.10, down to 0.01",
        lambda x: _down(x - 0.10, 0.01),
        0.7031,
        0.60,
        "DAKOTA_CPOE_STABILITY_FLOOR",
    ),
    "premise_margin": (
        "0.65 x observed, down to 0.01",
        lambda x: _down(0.65 * x, 0.01),
        None,
        None,
        "DAKOTA_PREMISE_MARGIN_FLOOR",
    ),
    "dakota_yoy": (
        "observed - 0.10, down to 0.01",
        lambda x: _down(x - 0.10, 0.01),
        0.6820,
        0.58,
        "DAKOTA_STABILITY_FLOOR",
    ),
    "stability_margin": (
        "0.65 x observed, down to 0.01",
        lambda x: _down(0.65 * x, 0.01),
        0.2313,
        0.15,
        "DAKOTA_STABILITY_MARGIN_FLOOR",
    ),
    "gam_fidelity": (
        "observed - 0.05, down to 0.05",
        lambda x: _down(x - 0.05, 0.05),
        0.8542,
        0.80,
        "DAKOTA_GAM_FIDELITY_FLOOR",
    ),
}


N_BOOT, BOOT_SEED = 500, 0


def _margins(pairs: pl.DataFrame) -> dict:
    """The gate's two margins on ``pairs`` (:func:`validate.dakota_pairs` rows)."""
    a, b = V.DAKOTA_LINEAR_COEFFICIENTS
    e, c, e1, c1 = (pairs[k].to_numpy() for k in ("epa_play", "cpoe", "epa_play_next", "cpoe_next"))
    r = lambda x, y: float(np.corrcoef(x, y)[0, 1])  # noqa: E731
    return {
        "premise_margin": r(c, c1) - r(e, e1),
        "stability_margin": r(a * e + b * c, a * e1 + b * c1) - r(e, e1),
    }


def _bootstrap(pairs: pl.DataFrame, n: int = N_BOOT, seed: int = BOOT_SEED) -> dict:
    """95% percentile interval of each margin, resampling passers (all of a passer's pairs move together)."""
    ids = sorted(
        pairs["passer_player_id"].unique().to_list()
    )  # sorted: unique() order varies run to run
    rng = np.random.default_rng(seed)
    out: dict = {"premise_margin": [], "stability_margin": []}
    for _ in range(n):
        pick = pl.DataFrame({"passer_player_id": rng.choice(ids, len(ids))})
        for k, v in _margins(pick.join(pairs, on="passer_player_id")).items():
            out[k].append(v)
    return {
        k: [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]
        for k, v in out.items()
    }


def run(nflverse: bool = True) -> dict:
    frames, stamps = [], {}
    for s in SEASONS:
        path, stamps[s] = release_asset("nfl_model_pbp", f"model_pbp_{s}.parquet", CACHE)
        frames.append(pl.read_parquet(path, columns=COLS))
    pbp = pl.concat(frames, how="vertical_relaxed")
    g = V.validate_dakota(pbp)
    pairs = V.dakota_pairs(pbp)
    full = _margins(pairs)
    for k in full:  # the bootstrap resamples exactly the gate's sample
        assert abs(full[k] - g[k]) < 1e-9, (k, full[k], g[k])
    floors = {}
    for k, (text, rule, old_obs, old_floor, const) in RULES.items():
        if old_obs is not None:
            assert rule(old_obs) == old_floor, (
                k,
                rule(old_obs),
                old_floor,
            )  # the rule gives back the old floor
        new_floor = rule(g[k])
        assert getattr(V, const) == new_floor, (
            const,
            getattr(V, const),
            new_floor,
        )  # the constant is the record's
        floors[k] = {
            "rule_consistent_with_2026_09_01": text,
            "constant": const,
            "old_observed": old_obs,
            "old_floor": old_floor,
            "new_observed": round(g[k], 4),
            "new_floor": new_floor,
            "passes": g[k] >= new_floor,
        }
    rec = {
        "what": "dakota gate floors (play_level.validate.validate_dakota), re-derived on the republished model_pbp "
        "2006-2025 (owner 2026-12-15 19:31Z)",
        "why": "The 2026-09-01 floors were measured on a stale model_pbp cache whose cpoe came from an earlier CP model "
        "(2024 cpoe mean -2.03; +0.83 in the release, +0.98 in nflverse). The 2026-10-29 re-run (CPOE YoY 0.7459) "
        "scored nflverse plays with the CP refit candidate (#88), not nflverse's own cpoe. On nflverse's own cpoe the "
        "gate reads like the republished release (cross_check_nflverse_cpoe).",
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_commit": subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip(),
        "data": {
            "source": "sportsdataverse-data release nfl_model_pbp",
            "asset_updated_at": stamps,
            "n_pairs": g["n_pairs"],
            "n_passer_seasons": g["n_passer_seasons"],
        },
        "floors": floors,
        "gate_pass": g["gate_pass"],
        "margin_ci95_passer_bootstrap": _bootstrap(pairs),
        "bootstrap": {
            "n_boot": N_BOOT,
            "seed": BOOT_SEED,
            "unit": "passer (all of a passer's pairs together)",
            "interval": "percentile, 2.5 to 97.5",
        },
        "reported_not_gated": {
            k: round(g[k], 4)
            for k in (
                "epa_yoy",
                "gam_mean_abs_diff",
                "forecast_r",
                "forecast_r_gam",
                "epa_forecast_r",
            )
        },
    }
    if nflverse:
        from sportsdataverse.nfl import load_nfl_pbp

        nv = V.validate_dakota(
            pl.concat([load_nfl_pbp([s]).select(COLS) for s in SEASONS], how="vertical_relaxed")
        )
        rec["cross_check_nflverse_cpoe"] = {
            k: round(nv[k], 4)
            for k in (
                "n_pairs",
                "epa_yoy",
                "cpoe_yoy",
                "dakota_yoy",
                "stability_margin",
                "premise_margin",
                "gam_fidelity",
            )
        }
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m model_training.play_level.dakota_record")
    ap.add_argument("--out", default="models/dakota/dakota_gate.json")
    ap.add_argument("--no-nflverse", action="store_true", help="skip the nflverse cpoe cross-check")
    args = ap.parse_args(argv)
    Path(args.out).write_text(
        json.dumps(run(not args.no_nflverse), indent=1, default=str) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
