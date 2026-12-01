"""``build_training_frame`` is the boundary every play-level builder starts from (real 2024 games)."""

from pathlib import Path

import polars as pl
from model_training.play_level import label as L
from model_training.play_level.ingest import to_nflverse_dtypes
from polars.testing import assert_frame_equal

FIXTURE = Path(__file__).parent / "fixtures" / "model_pbp" / "model_pbp_2024.parquet"


def _raw() -> pl.DataFrame:
    return to_nflverse_dtypes(pl.read_parquet(FIXTURE))


def test_every_builder_returns_the_same_set_on_the_frame():
    raw = _raw()
    frame = L.build_training_frame(raw)
    for build in (L.build_ep_training_set, L.build_cp_training_set, L.build_xyac_training_set):
        assert_frame_equal(build(raw), build(frame))
    for variant in ("spread", "naive"):
        # the WP builder's own joins do not keep row order, so compare the rows as a set
        a, b = (L.build_wp_training_set(d, variant=variant) for d in (raw, frame))
        assert a.height > 0
        assert_frame_equal(a.sort(a.columns), b.sort(b.columns))


def test_frame_keeps_ingest_rows_and_adds_labels_and_mutations():
    raw = _raw()
    frame = L.build_training_frame(raw)
    assert frame.select("game_id", "play_id").equals(raw.select("game_id", "play_id"))
    added = set(frame.columns) - set(raw.columns)
    assert {
        "next_score_class",
        "next_score_half",
        "winner",
        "wp_label",
        "era4",
        "down1",
        "dome",
    } <= added
    assert not [c for c in frame.columns if c.startswith("_")]  # no labeller scratch columns
    # make_model_mutations recomputes `home` (null off a possession); every other column is the ingest's
    same = [c for c in raw.columns if c != "home"]
    assert frame.select(same).equals(raw.select(same))
