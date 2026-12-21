"""Score the boosters sdv-py ships against the ``nfl4th_oracle`` release, as stages 06-09 and 11 score theirs.

The ``nfl4th_oracle`` files were rebuilt from upstream after the workstation copies were lost; this is the check
that they are the oracles ``docs/models/parity.md`` was measured on (table in
``models/oracles/nfl4th_oracle/README.md``)::

    PYTHONPATH=python python -m model_training.decision_models.oracle_check \\
        --pbp-dir <dir of nflverse pbp_{season}.parquet, 1999-2025> --fd-model <fourth-down booster>

It reads only the plays each check needs, so the full history fits in memory.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl
from xgboost import Booster


def _booster(path: Path) -> Booster:
    b = Booster()
    b.load_model(str(path))
    return b


def run(pbp_dir: Path, fd_model: Path, checks: list[str]) -> dict:
    """Return each check's ``validate_*`` result on the boosters sdv-py ships (and ``fd_model`` for stage 07)."""
    import sportsdataverse.nfl as sdv_nfl

    from . import validate as V
    from .features import (
        make_model_mutations,
        prepare_fd_data,
        prepare_fg_data,
        prepare_two_pt_data,
        prepare_xpass_data,
    )
    from .pipeline import FG_SEASONS, HOLDOUT_SEASONS, PUNT_SEASONS, TWO_PT_SEASONS

    shipped = Path(sdv_nfl.__file__).parent / "models"

    def load(seasons, keep=None):
        frames = []
        for s in seasons:
            lf = pl.scan_parquet(Path(pbp_dir) / f"pbp_{s}.parquet")
            frames.append((lf if keep is None else lf.filter(keep)).collect())
        return pl.concat(frames, how="diagonal_relaxed")

    out: dict = {}
    if "xpass" in checks:
        hold = prepare_xpass_data(make_model_mutations(load(HOLDOUT_SEASONS)))
        out["xpass"] = V.validate_xpass(_booster(shipped / "xpass_model.ubj"), hold)
    if "fd" in checks:
        hold = prepare_fd_data(make_model_mutations(load(HOLDOUT_SEASONS)))
        out["fd"] = V.validate_fd(_booster(fd_model), hold)
    if "two_pt" in checks:
        df = prepare_two_pt_data(
            make_model_mutations(load(TWO_PT_SEASONS, pl.col("two_point_attempt") == 1))
        )
        out["two_pt"] = V.validate_two_pt(_booster(shipped / "two_pt_model.ubj"), df)
    if "fg" in checks:
        df = prepare_fg_data(
            make_model_mutations(load(FG_SEASONS, pl.col("play_type_nfl") == "FIELD_GOAL")),
            keep=("season",),
        )
        out["fg"] = V.validate_fg(_booster(shipped / "fg_model.ubj"), attempts=df)
    if "punt" in checks:
        raw = load(PUNT_SEASONS, pl.col("play_type_nfl") == "PUNT")
        weights = {
            float(r["yardline_100"]): float(r["n"])
            for r in raw.group_by(pl.col("yardline_100").cast(pl.Float64))
            .agg(pl.len().alias("n"))
            .iter_rows(named=True)
        }
        out["punt"] = V.validate_punt(
            pl.read_parquet(shipped / "punt_data.parquet"), punt_weights=weights
        )
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pbp-dir", type=Path, required=True)
    ap.add_argument("--fd-model", type=Path, required=True)
    ap.add_argument("--checks", nargs="+", default=["xpass", "fd", "two_pt", "fg", "punt"])
    a = ap.parse_args(argv)
    for name, res in run(a.pbp_dir, a.fd_model, a.checks).items():
        print(name, res)


if __name__ == "__main__":
    main()
