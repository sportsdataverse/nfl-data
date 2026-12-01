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
        # row for row: the WP builder's joins keep their input order (maintain_order="left")
        a, b = (L.build_wp_training_set(d, variant=variant) for d in (raw, frame))
        assert a.height > 0
        assert_frame_equal(a, b)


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


def test_frame_labels_are_right_on_each_row():
    """The builders recompute every label, so equality of their outputs says nothing about the frame's own
    label columns -- the ones nfl_pbp_train publishes. Check them row by row, and against real results."""
    raw = _raw()
    frame = L.build_training_frame(raw)
    # aligned row for row with labels computed straight off the ingest (a row shift would fail here)
    assert frame["next_score_class"].equals(L.compute_next_score_half(raw)["next_score_class"])
    assert frame["wp_label"].equals(L.compute_winner(raw)["wp_label"])
    # 2024 week 1: KC beat BAL 27-20; week 18: CIN won 19-17 at PIT
    won = frame.filter(pl.col("posteam").is_not_null()).group_by("game_id", "posteam").agg(pl.col("wp_label").unique())
    got = {(r["game_id"], r["posteam"]): r["wp_label"] for r in won.iter_rows(named=True)}
    assert got == {
        ("2024_01_BAL_KC", "KC"): [1.0],
        ("2024_01_BAL_KC", "BAL"): [0.0],
        ("2024_18_CIN_PIT", "CIN"): [1.0],
        ("2024_18_CIN_PIT", "PIT"): [0.0],
    }
