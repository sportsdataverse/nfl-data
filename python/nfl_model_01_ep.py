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

    parser = play_level_parser("nfl_model_01_ep")
    parser.set_defaults(source="sdv")  # the owner chose the fit on our own model_pbp (2026-12-23)
    args = parser.parse_args(argv)
    seasons = parse_seasons(args.seasons)

    def train():
        from model_training.play_level.constants import (
            EP_ERA_SEASONS,
            EP_GATE_SEASONS,
            EP_TRAINING_SEASONS,
        )
        from model_training.play_level.pipeline import _download_pbp, run_ep_pipeline
        from model_training.play_level.validate import run_ep_gate, stamp_ep_card

        ep = run_ep_pipeline(seasons, data_dir=Path(args.data_dir),
             models_dir=Path(args.models_dir), download=args.download, source=args.source)
        lo, hi = EP_TRAINING_SEASONS
        trained = _ep_training_seasons(seasons)
        if args.download:  # the gate reads nflverse plays, which only an nflverse fit has already downloaded
            have = {*trained} if args.source == "nflverse" else set()
            _download_pbp(sorted({*EP_GATE_SEASONS, *EP_ERA_SEASONS} - have), Path(args.data_dir))
        # the EP half of the parity gate; the bundle ships EP only with the PASS stamp this writes into its card
        res = run_ep_gate(ep, data_dir=Path(args.data_dir))
        if trained != list(range(lo, hi + 1)):  # a smoke run (the CI dry run): the gate is information only
            print(f"[ep] trained on part of {lo}-{hi}: gate {'PASS' if res['gate_pass'] else 'FAIL'} is information "
                  "only; the card is not stamped, so the bundle will not ship it")
            return None
        stamp = stamp_ep_card(ep, res)
        return {"gate_pass": stamp["verdict"] == "PASS", **stamp}

    return run_stage(
        name="ep", suite="play_level", force=args.force,
        config={"model": "ep", "seasons": _ep_training_seasons(seasons), "source": args.source},
        artifacts=[Path(args.models_dir) / "ep_model.ubj"],
        train=train,
    )


if __name__ == "__main__":
    raise SystemExit(main())
