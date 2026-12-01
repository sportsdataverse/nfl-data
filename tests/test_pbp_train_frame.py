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


def test_next_score_class_matches_how_each_real_drive_ended():
    """An oracle the labeller does not use: the drive summary (``fixed_drive_result`` and the drive's
    last play id). Every play of a drive the possession team finished with a touchdown, up to the
    extra point that ends the drive, must carry Touchdown; through a made field goal, Field_Goal."""
    from model_training.play_level.constants import EP_CLASS_ORDER

    frame = L.build_training_frame(_raw()).filter(pl.col("posteam").is_not_null())
    td, fg = EP_CLASS_ORDER.index("Touchdown"), EP_CLASS_ORDER.index("Field_Goal")
    on_td_drive = (pl.col("fixed_drive_result") == "Touchdown") & (pl.col("play_id") < pl.col("drive_play_id_ended"))
    on_fg_drive = (pl.col("fixed_drive_result") == "Field goal") & (pl.col("play_id") <= pl.col("drive_play_id_ended"))
    tds, fgs = frame.filter(on_td_drive), frame.filter(on_fg_drive)
    # KC 27-20 BAL: 3 + 2 TD drives, 2 + 2 field goals; CIN 19-17 at PIT: 1 + 2 TDs, 4 + 1 field goals
    assert tds.select("game_id", "fixed_drive").n_unique() == 8 and tds.height > 80
    assert fgs.select("game_id", "fixed_drive").n_unique() == 9
    assert tds["next_score_class"].unique().to_list() == [td]
    assert fgs["next_score_class"].unique().to_list() == [fg]
    # 2024_01_BAL_KC opened with Derrick Henry's 5-yard TD run for BAL (play 391)
    henry = frame.filter(pl.col("game_id") == "2024_01_BAL_KC", pl.col("play_id") == 391)
    assert henry["posteam"].item() == "BAL" and henry["next_score_class"].item() == td


def test_next_score_class_on_the_drive_before_a_score_and_at_the_end_of_a_half():
    """The opponent classes, chained drive to drive: a scoreless drive whose next drive (same half, the
    other team) ended in a touchdown / made field goal carries Opp_Touchdown / Opp_Field_Goal on every
    play; an end-of-half drive carries No_Score. Catches a swap among those classes, which the
    Touchdown / Field_Goal check above cannot see. (No safety in these two games.)"""
    from model_training.play_level.constants import EP_CLASS_ORDER

    frame = L.build_training_frame(_raw()).filter(pl.col("posteam").is_not_null())
    nxt = ("team", "result", "half")
    drives = (
        frame.group_by("game_id", "fixed_drive")
        .agg(
            pl.col("posteam").first().alias("team"),
            pl.col("fixed_drive_result").first().alias("result"),
            pl.col("game_half").first().alias("half"),
        )
        .sort("game_id", "fixed_drive")
        .with_columns(pl.col(c).shift(-1).over("game_id").alias(f"next_{c}") for c in nxt)
    )
    scoreless = pl.col("result").is_in(["Punt", "Turnover", "Turnover on downs", "Missed field goal"])
    handover = scoreless & (pl.col("next_half") == pl.col("half")) & (pl.col("next_team") != pl.col("team"))
    expected = drives.with_columns(
        pl.when(handover & (pl.col("next_result") == "Touchdown"))
        .then(pl.lit("Opp_Touchdown"))
        .when(handover & (pl.col("next_result") == "Field goal"))
        .then(pl.lit("Opp_Field_Goal"))
        .when(pl.col("result") == "End of half")
        .then(pl.lit("No_Score"))
        .alias("want")
    ).filter(pl.col("want").is_not_null())
    # KC's 4th-quarter punt before BAL's TD; 7 stops before the other team's field goal; 4 halves ending
    assert expected.group_by("want").len().sort("want").rows() == [
        ("No_Score", 4),
        ("Opp_Field_Goal", 7),
        ("Opp_Touchdown", 1),
    ]
    got = frame.join(expected, left_on=["game_id", "fixed_drive", "posteam"], right_on=["game_id", "fixed_drive", "team"])
    assert got.height > 60
    assert (got["next_score_class"] == got["want"].replace_strict(EP_CLASS_ORDER, range(7))).all()
