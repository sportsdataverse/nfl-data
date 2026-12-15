"""Stage 12 — QBR (frozen): CPU rebuild of sdv-py's NFL QBR booster, gated against the shipped one.

Thin numbered pipeline for ONE model: the training logic lives in ``model_training.qbr``; this file owns the
model's operability — fingerprint skip/--force, gate rc, ledger append.

QBR is frozen: the booster ships as sdv-py package data, never in the ``nfl_model_artifacts`` bundle, and this stage
publishes nothing (``models/manifest.yaml`` lists it under ``frozen_models``, which ``nfl_model_publish`` does not
read). It refits the recovered recipe on the committed CFB frame on the CPU (the exact greedy method has no GPU
implementation), then gates the rebuild: both boosters must carry the recipe
(``model_training.qbr.lineage.recipe_checks``) and agree on 573 NFL 2023 quarterback-games within seed noise.
``--record models/qbr/qbr_rebuild.json`` rewrites the committed gate record.

Usage::

    python -m nfl_model_12_qbr [--force] [--seed N] [--seed-sweep N] [--record PATH]
    scripts/nfl_models.sh 12
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    import xgboost as xgb
    from model_training._stage import run_stage
    from model_training.qbr import QBR_PARAMS, QBR_ROUNDS, TRAINING_FRAME_SHA256
    from model_training.qbr.lineage import input_hashes

    p = argparse.ArgumentParser(prog="python -m nfl_model_12_qbr")
    p.add_argument("--out-dir", default="out", metavar="DIR")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--seed-sweep",
        type=int,
        default=0,
        metavar="N",
        help="also record N seeds' agreement (seed noise)",
    )
    p.add_argument(
        "--record",
        default=None,
        metavar="PATH",
        help="gate record path (default OUT/qbr/qbr_rebuild.json)",
    )
    p.add_argument(
        "--force", action="store_true", help="rebuild even when the fingerprint is unchanged"
    )
    args = p.parse_args(argv)
    out_dir = Path(args.out_dir) / "qbr"
    out_dir.mkdir(parents=True, exist_ok=True)
    booster_path = out_dir / "qbr_rebuild.ubj"
    record_path = Path(args.record) if args.record else out_dir / "qbr_rebuild.json"

    def train():
        from model_training.qbr import lineage, train_qbr

        rebuild = train_qbr(seed=args.seed, device="cpu")
        rebuild.save_model(str(booster_path))
        gate = lineage.rebuild_gate(rebuild)
        sweep = lineage.seed_sweep(args.seed_sweep) if args.seed_sweep else None
        record = lineage.gate_record(booster_path, gate, seed=args.seed, sweep=sweep)
        record_path.parent.mkdir(parents=True, exist_ok=True)
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
        nfl = gate["nfl_2023"]
        failed = {k: [c for c, ok in v.items() if not ok] for k, v in gate["recipe_checks"].items()}
        print(
            f"[qbr] recipe checks failed: {failed}; NFL 2023 r {nfl['r']:.4f} MAE {nfl['mae']:.2f} "
            f"p95 {nfl['p95_abs_diff']:.2f} Spearman gap {nfl['spearman_gap']:.4f} -> {record['verdict']} "
            f"({record_path})"
        )
        return {
            "gate_pass": gate["gate_pass"],
            "recipe_checks_failed": failed,
            "nfl_2023": {k: nfl[k] for k in ("r", "mae", "p95_abs_diff", "spearman_gap")},
            "rebuild_sha256": record["rebuild"]["sha256"],
        }

    return run_stage(
        name="qbr",
        suite="qbr",
        force=args.force,
        config={
            "model": "qbr",
            "frame_sha256": TRAINING_FRAME_SHA256,
            "params": QBR_PARAMS,
            "nrounds": QBR_ROUNDS,
            "seed": args.seed,
            "seed_sweep": args.seed_sweep,
            "device": "cpu",
            # the installed booster's and the inputs' actual hashes, and xgboost: a change reruns the gate
            "inputs_sha256": input_hashes(),
            "xgboost": xgb.__version__,
        },
        artifacts=[booster_path, record_path],
        train=train,
    )


if __name__ == "__main__":
    raise SystemExit(main())
