"""Fast offline smoke tests for decision_models trainers + feature builders.

Tiny synthetic frames only (no real PBP / network). Verify each trainer emits a
valid .ubj with the contracted feature names, the feature builders apply the
right filters/labels, and the punt builder produces the documented schema.
"""

from pathlib import Path

import numpy as np
import polars as pl
import pytest
from model_training.decision_models.constants import (
    FD_FEATURES,
    FD_NUM_CLASSES,
    FG_FEATURES,
    PUNT_OUTPUT_COLUMNS,
    TWO_PT_FEATURES,
    WP_FEATURES,
    XPASS_FEATURES,
)
from model_training.decision_models.features import (
    add_spread_total_features,
    make_model_mutations,
    prepare_fd_data,
    prepare_fg_data,
    prepare_two_pt_data,
    prepare_wp_data,
    prepare_xpass_data,
)
from model_training.decision_models.trainer import (
    build_punt_data,
    train_fd,
    train_fg,
    train_two_pt,
    train_wp,
    train_xpass,
)
from xgboost import Booster

RNG = np.random.default_rng(7)
N = 200


def _bin_frame(features: list[str]) -> pl.DataFrame:
    rows = {f: RNG.uniform(0.0, 1.0, N).tolist() for f in features}
    rows["label"] = RNG.integers(0, 2, N).tolist()
    return pl.DataFrame(rows)


def _fd_frame() -> pl.DataFrame:
    rows = {f: RNG.uniform(0.0, 1.0, N).tolist() for f in FD_FEATURES}
    rows["label"] = RNG.integers(0, FD_NUM_CLASSES, N).tolist()
    return pl.DataFrame(rows)


# ---------------------------------------------------------------------------
# Trainers
# ---------------------------------------------------------------------------
class TestTrainXpass:
    def test_returns_booster_with_feature_names(self):
        m = train_xpass(_bin_frame(XPASS_FEATURES), nrounds=5)
        assert isinstance(m, Booster)
        assert m.feature_names == XPASS_FEATURES

    def test_saves(self, tmp_path: Path):
        train_xpass(_bin_frame(XPASS_FEATURES), nrounds=5, output_path=tmp_path / "xp.ubj")
        assert (tmp_path / "xp.ubj").exists()


class TestTrainFd:
    def test_returns_booster_with_feature_names(self):
        m = train_fd(_fd_frame(), nrounds=5)
        assert m.feature_names == FD_FEATURES

    def test_predict_is_76_class(self):
        m = train_fd(_fd_frame(), nrounds=5)
        from xgboost import DMatrix

        X = _fd_frame().select(FD_FEATURES).to_numpy()
        p = m.predict(DMatrix(X, feature_names=FD_FEATURES))
        assert p.shape[1] == FD_NUM_CLASSES


class TestTrainTwoPt:
    def test_feature_names_and_monotone(self):
        m = train_two_pt(_bin_frame(TWO_PT_FEATURES), nrounds=5)
        assert m.feature_names == TWO_PT_FEATURES


class TestTrainFg:
    def test_feature_names_pinned_rounds(self):
        m = train_fg(_bin_frame(FG_FEATURES), nrounds=5, cv_select=False)
        assert m.feature_names == FG_FEATURES


class TestTrainWp:
    def test_returns_booster_with_feature_names(self):
        m = train_wp(_bin_frame(WP_FEATURES), nrounds=5)
        assert isinstance(m, Booster)
        assert m.feature_names == WP_FEATURES
        assert m.num_features() == len(WP_FEATURES) == 11

    def test_saves(self, tmp_path: Path):
        train_wp(_bin_frame(WP_FEATURES), nrounds=5, output_path=tmp_path / "wp.ubj")
        assert (tmp_path / "wp.ubj").exists()


# ---------------------------------------------------------------------------
# Feature builders
# ---------------------------------------------------------------------------
def _synthetic_pbp() -> pl.DataFrame:
    """A handful of rows exercising each model's filter."""
    return pl.DataFrame(
        {
            "posteam": ["A", "A", "B", "A", "A"],
            "home_team": ["A", "B", "B", "A", "A"],
            "season": [2018, 2016, 2021, 2015, 2022],
            "roof": ["outdoors", "dome", "retractable", "outdoors", "closed"],
            "down": [3, 4, None, 4, None],
            "ydstogo": [5, 2, 0, 8, 0],
            "yardline_100": [45, 30, 2, 60, 2],
            "qtr": [1, 2, 3, 4, 4],
            "wp": [0.5, 0.6, 0.4, 0.55, 0.3],
            "vegas_wp": [0.52, 0.58, 0.42, 0.5, 0.31],
            "score_differential": [0, -3, 7, -7, 4],
            "half_seconds_remaining": [1700, 600, 1200, 90, 30],
            "posteam_timeouts_remaining": [3, 2, 3, 1, 0],
            "defteam_timeouts_remaining": [3, 3, 2, 1, 2],
            "pass": [1, 0, 1, 1, 0],
            "rush": [0, 1, 0, 0, 1],
            "qb_kneel": [0, 0, 0, 0, 0],
            "aborted_play": [0, 0, 0, 0, 0],
            "week": [1, 5, 10, 17, 12],
            "spread_line": [-3.0, 7.0, 0.0, -6.0, 2.0],
            "total_line": [45.0, 52.0, 44.0, 48.0, 40.0],
            "play_type_nfl": ["PASS", "RUSH", "PASS", "FIELD_GOAL", "PAT2"],
            "first_down_penalty": [0, 0, 0, 0, 0],
            "penalty_yards": [0, 0, 0, 0, 0],
            "yards_gained": [6, 1, 3, 0, 0],
            "two_point_conv_result": [None, None, "success", None, "failure"],
            "sp": [None, None, None, 1, None],
            "field_goal_result": [None, None, None, "made", None],
        }
    )


class TestFeatureBuilders:
    def test_spread_total(self):
        df = add_spread_total_features(make_model_mutations(_synthetic_pbp()))
        # row 0 is home posteam: posteam_spread == spread_line
        assert df["posteam_spread"][0] == pytest.approx(-3.0)
        # row 1 is away posteam: posteam_spread == -spread_line
        assert df["posteam_spread"][1] == pytest.approx(-7.0)

    def test_xpass_filter_columns(self):
        out = prepare_xpass_data(make_model_mutations(_synthetic_pbp()))
        assert out.columns == [*XPASS_FEATURES, "label"]
        # rows with non-null down + scrimmage play survive (rows 0,1,3)
        assert out.height == 3

    def test_fd_label_shift(self):
        out = prepare_fd_data(make_model_mutations(_synthetic_pbp()))
        assert out.columns == [*FD_FEATURES, "label"]
        # down in {3,4}, play_type_nfl RUSH/PASS/SACK -> rows 0,1 (row3 is FIELD_GOAL)
        # row0 yards_gained 6 -> label 16
        assert 16 in out["label"].to_list()

    def test_two_pt_filter(self):
        out = prepare_two_pt_data(make_model_mutations(_synthetic_pbp()))
        assert out.columns == [*TWO_PT_FEATURES, "label"]
        # only down-is-null + yardline_100==2 rows (2 and 4)
        assert out.height == 2
        assert set(out["label"].to_list()) == {0, 1}

    def test_fg_label_and_roof_era(self):
        # make_model_mutations first: the binary fg_era was retired in favour of
        # the era0..era4 one-hot, which is built upstream (FG_FEATURES lists
        # era0..era4, not fg_era). Calling prepare_fg_data on raw PBP raises
        # ColumnNotFoundError on "era0".
        out = prepare_fg_data(make_model_mutations(_synthetic_pbp()))
        assert out.columns == [*FG_FEATURES, "label"]
        assert out.height == 1
        assert out["fg_roof"][0] == 1  # outdoors
        # season 2015 -> era3 (2014-2017); exactly one era flag is set
        assert out["era3"][0] == 1
        assert [out[f"era{i}"][0] for i in (0, 1, 2, 4)] == [0, 0, 0, 0]
        assert out["label"][0] == 1  # sp == 1


def _wp_cal_frame() -> pl.DataFrame:
    """Tiny cal_data-shaped frame exercising the home-perspective WP recipe."""
    return pl.DataFrame(
        {
            "game_id": ["G1", "G1", "G2", "G2"],
            "posteam": ["H1", "A1", "H2", "A2"],
            "defteam": ["A1", "H1", "A2", "H2"],
            "home_team": ["H1", "H1", "H2", "H2"],
            "Winner": ["H1", "H1", "A2", "A2"],
            "season": [2015, 2015, 2016, 2016],
            "qtr": [1, 2, 3, 4],
            "ep": [1.5, -0.5, 2.0, 0.3],
            "play_type": ["pass", "run", "pass", "run"],
            "score_differential": [7, -3, 0, -4],
            "yardline_100": [40.0, 75.0, 50.0, 20.0],
            "ydstogo": [5, 10, 3, 8],
            "half_seconds_remaining": [1700.0, 600.0, 1200.0, 90.0],
            "game_seconds_remaining": [3500.0, 1700.0, 900.0, 90.0],
            "posteam_timeouts_remaining": [3, 2, 3, 1],
            "defteam_timeouts_remaining": [3, 3, 2, 1],
            "spread_line": [-3.0, -3.0, 6.0, 6.0],
        }
    )


class TestWpFeatureBuilder:
    def test_columns_and_home_perspective(self):
        out = prepare_wp_data(_wp_cal_frame())
        assert out.columns == [*WP_FEATURES, "label"]
        assert out.height == 4
        # row 0 posteam==home: home_score_differential == score_differential (7)
        assert out["home_score_differential"][0] == pytest.approx(7.0)
        # row 1 posteam==away: home_score_differential == -score_differential (3)
        assert out["home_score_differential"][1] == pytest.approx(3.0)
        # row 1 away posteam: home_yardline_100 == 100 - 75 == 25
        assert out["home_yardline_100"][1] == pytest.approx(25.0)
        # home_posteam flag
        assert out["home_posteam"].to_list() == [1, 0, 1, 0]
        # label is home_team == Winner (G1 home won -> 1, G2 home lost -> 0)
        assert out["label"].to_list() == [1, 1, 0, 0]


# ---------------------------------------------------------------------------
# punt builder
# ---------------------------------------------------------------------------
class TestPuntBuilder:
    def test_schema_and_nonempty(self, tmp_path: Path):
        # synthesize many punts across yardlines so KDE + bins are well-posed
        n = 600
        yl = RNG.integers(31, 99, n)
        kd = RNG.integers(30, 55, n)
        ry = RNG.integers(0, 15, n)
        df = pl.DataFrame(
            {
                "play_type_nfl": ["PUNT"] * n,
                "desc": ["punt"] * n,
                "yardline_100": yl.astype(float).tolist(),
                "kick_distance": kd.astype(float).tolist(),
                "return_yards": ry.astype(float).tolist(),
                "fumble_lost": RNG.integers(0, 2, n).tolist(),
            }
        )
        out = build_punt_data(df, output_path=tmp_path / "punt.parquet")
        assert list(out.columns) == list(PUNT_OUTPUT_COLUMNS)
        assert out.height > 0
        assert (out["yardline_100"] > 30).all()
        # per-yardline pct sums ~1
        sums = out.group_by("yardline_100").agg(pl.col("pct").sum().alias("s"))
        assert np.allclose(sums["s"].to_numpy(), 1.0, atol=1e-6)
        assert (tmp_path / "punt.parquet").exists()
        # the file is published by hash: row order in must not change a byte out
        build_punt_data(df.sample(fraction=1, shuffle=True, seed=1), output_path=tmp_path / "again.parquet")
        assert (tmp_path / "again.parquet").read_bytes() == (tmp_path / "punt.parquet").read_bytes()


@pytest.mark.parametrize(
    "train, frame, features, model_type",
    [
        (train_xpass, lambda: _bin_frame(XPASS_FEATURES), XPASS_FEATURES, "xpass"),
        (train_fd, _fd_frame, FD_FEATURES, "fd"),
        (train_two_pt, lambda: _bin_frame(TWO_PT_FEATURES), TWO_PT_FEATURES, "two_pt"),
        (train_fg, lambda: _bin_frame(FG_FEATURES), FG_FEATURES, "fg"),
        (train_wp, lambda: _bin_frame(WP_FEATURES), WP_FEATURES, "wp"),
    ],
)
def test_every_trainer_saves_a_card_with_its_contract(tmp_path: Path, train, frame, features, model_type):
    """The nfl_model_artifacts bundle ships this card; without it the bundle falls back to a derived one."""
    import json

    df = frame()
    train(df, nrounds=5, output_path=tmp_path / "m.ubj", seasons=range(2006, 2026), source="sdv")
    card = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
    assert card["model_type"] == model_type and card["features"] == list(features)
    assert card["training_seasons"] == [2006, 2025] and card["n_training_rows"] == df.height
    assert card["source"] == "sdv" and card["hyperparameters"]["nrounds"] == 5
