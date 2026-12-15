"""Stage 10 — nfl4th decision WP (home-perspective), on nfl-data#110's nflverse pbp frame.

Thin numbered pipeline for ONE model: the training logic lives in
``model_training`` (shared, single implementation); this file owns the model's
operability — fingerprint skip/--force, gate rc, ledger append.

``decision_models.pipeline.fit_wp`` trains it (CPU only) on ``refit_gate.wp_rows`` for every
season but the 2022-2023 holdout and gates it against the official nfl4th WP.
``models/fourth_down/wp_stage10_rebuild.json`` records this recipe against the shipped booster.

Usage::

    python -m nfl_model_10_wp [--force] ...
    scripts/nfl_models.sh 10
"""

from __future__ import annotations

from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    from model_training._stage import decision_parser, run_stage
    from model_training.decision_models.pipeline import WP_HOLDOUT_SEASONS, WP_SEASONS

    args = decision_parser("nfl_model_10_wp").parse_args(argv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def train():
        from model_training.decision_models.pipeline import fit_wp

        result, _path = fit_wp(out_dir, args.nrounds, source=args.source)
        return result

    return run_stage(
        name="wp",
        suite="decision_models",
        force=args.force,
        config={
            "model": "wp",
            "seasons": WP_SEASONS,
            "holdout": WP_HOLDOUT_SEASONS,
            "frame": "refit_gate.wp_rows",
            "source": args.source,
            "nrounds": args.nrounds,
        },
        artifacts=[out_dir / "wp_model.ubj"],
        train=train,
        smoke=args.nrounds is not None,
        soft_gate=False,
        allow_skip=args.allow_skip,
    )


if __name__ == "__main__":
    raise SystemExit(main())
