"""Stage 01 — EP model (expected points, multi:softprob).

Thin numbered pipeline for ONE model: the training logic lives in
``model_training`` (shared, single implementation); this file owns the model's
operability — fingerprint skip/--force, gate rc, ledger append.

Usage::

    python -m nfl_model_01_ep [--force] ...
    scripts/nfl_models.sh 01
"""
from __future__ import annotations

from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    from model_training._stage import parse_seasons, play_level_parser, run_stage
    from model_training.play_level.pipeline import _ep_training_seasons

    args = play_level_parser("nfl_model_01_ep").parse_args(argv)
    seasons = parse_seasons(args.seasons)

    def train():
        from model_training.play_level.constants import EP_GATE_SEASONS, EP_TRAINING_SEASONS
        from model_training.play_level.pipeline import _download_pbp, run_ep_pipeline
        from model_training.play_level.validate import run_ep_gate, stamp_ep_card

        ep = run_ep_pipeline(seasons, data_dir=Path(args.data_dir),
             models_dir=Path(args.models_dir), download=args.download)
        lo, hi = EP_TRAINING_SEASONS
        if _ep_training_seasons(seasons) != list(range(lo, hi + 1)):  # a smoke run: unstamped, so never shipped
            print(f"[ep] trained on part of {lo}-{hi}: not gated, and the bundle will not ship it")
            return None
        if args.download:
            _download_pbp(EP_GATE_SEASONS, Path(args.data_dir))
        # the EP half of the parity gate; the bundle ships EP only with the PASS stamp this writes into its card
        stamp = stamp_ep_card(ep, run_ep_gate(ep, data_dir=Path(args.data_dir)))
        return {"gate_pass": stamp["verdict"] == "PASS", **stamp}

    return run_stage(
        name="ep", suite="play_level", force=args.force,
        config={"model": "ep", "seasons": _ep_training_seasons(seasons), "source": "nflverse"},
        artifacts=[Path(args.models_dir) / "ep_model.ubj"],
        train=train,
    )


if __name__ == "__main__":
    raise SystemExit(main())
