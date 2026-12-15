"""The EP gate scores against the pinned pre-#618 nflverse ``ep``, not the live column (ACC-2026-0302).

Fixture ``nflverse_pbp_2016_wk1_post618.parquet``: every 2016 week-1 play (2,831 rows, 16 games) from the nflverse
``play_by_play_2016.parquet`` release asset as downloaded 2026-12-01 (sha256
38d95978904775106a5687e35595049da688df73b820c7f654631aacc28edf2a), after nflfastR #618 (2026-11-16) re-defined
``ep`` as points net of the next possession. It keeps the 13 columns the EP frame needs: season, game_id, play_id
(Float64, as nflverse ships it), ep, home_team, posteam, yardline_100,
half_seconds_remaining, down, ydstogo, posteam_timeouts_remaining, defteam_timeouts_remaining, roof. The shipped
sdv-py EP booster passes the gate against the pin and fails it against the live column.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from model_training.play_level import validate as val
from model_training.play_level.features import make_model_mutations

#: sha256 of the EP booster sdv-py ships (locked sdv-py 37cdc64); a lock bump that changes it must update this on purpose.
SHIPPED_EP_SHA256 = "5fa5abcbc4cde77adb8bafdf6679e0172f10e6762629d59a7d290e40fc7f7521"
FIXTURE = Path(__file__).parent / "fixtures" / "nflverse_pbp_2016_wk1_post618.parquet"
#: The seasons the EP floors were measured on (validate.py, 2026-10-27), plus 2016.
THRESHOLD_SEASONS = {1999, 2005, 2012, 2016, 2019, 2022, 2023, 2024, 2025}


def _frame(df: pl.DataFrame | None = None) -> pl.DataFrame:
    df = pl.read_parquet(FIXTURE) if df is None else df
    return val._ep_oracle_frame(make_model_mutations(df, nflfastr_roof=True), [2016])


def _shipped_ep_booster():
    from xgboost import Booster

    spec = importlib.util.find_spec("sportsdataverse.nfl")
    assert spec is not None, "sportsdataverse (a project dependency) ships the EP booster under test; install it"
    path = Path(spec.origin).parent / "models" / "ep_model.ubj"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == SHIPPED_EP_SHA256, "the shipped EP booster changed"
    booster = Booster()
    booster.load_model(str(path))
    return booster


def test_pin_is_intact_unique_and_covers_the_threshold_seasons():
    raw = val.EP_ORACLE_PIN.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == val.EP_ORACLE_PIN_SHA256
    pin = val._read_ep_oracle_pin()
    assert set(pin["season"].unique().to_list()) == THRESHOLD_SEASONS
    assert pin.select(val._EP_ORACLE_KEYS).is_duplicated().sum() == 0
    assert pin["ep"].null_count() == 0


def test_gate_frame_carries_the_pinned_ep_not_the_live_one():
    fx = pl.read_parquet(FIXTURE)
    frame = _frame(fx)
    pin = val._read_ep_oracle_pin().filter(pl.col("season") == 2016)
    expected = make_model_mutations(fx, nflfastr_roof=True).join(
        pin.select(*val._EP_ORACLE_KEYS, pl.col("ep").alias("ep_pin")), on=val._EP_ORACLE_KEYS
    )
    assert frame.height == 2380  # all 16 week-1 games, the EP model's domain
    assert sorted(frame["ep"].to_list()) == sorted(
        expected.filter(pl.col("ep_pin").is_not_null() & pl.col("down").is_not_null())[
            "ep_pin"
        ].to_list()
    )
    # The fixture is post-#618: the live column moved on nearly every row, which is why the gate pins.
    moved = (frame["ep"] - frame["ep_live"]).abs() > 1e-6
    assert moved.mean() > 0.99


def test_shipped_booster_passes_on_the_pin_and_fails_on_the_live_column():
    booster = _shipped_ep_booster()
    frame = _frame()
    # The ceilings the shipped booster was gated under (2026-10-27): it passes the pin and fails the live column.
    old = {"mae_threshold": 0.10, "bias_threshold": 0.03, "min_plays": frame.height}
    pinned = val.validate_ep(booster, frame, **old)
    live = val.validate_ep(booster, frame.with_columns(ep=pl.col("ep_live")).drop("ep_live"), **old)
    assert pinned["gate_pass"], pinned
    assert not live["gate_pass"]
    # The ceilings re-derived from the 1999-2019 refit (MAE 0.06): the shipped booster's MAE here is 0.063.
    assert not val.validate_ep(booster, frame, min_plays=frame.height)["gate_pass"]
    # The #618 shift itself, independent of any booster: the live column sits ~0.33 points below the pin.
    assert pinned["live_ep"]["live_minus_pin_mean"] < -0.3
    assert pinned["live_ep"]["n_moved"] > 0.99 * frame.height
    assert pinned["live_ep"]["mae"] == pytest.approx(live["mae"])


def test_unpinned_season_fails_closed():
    with pytest.raises(ValueError, match="no pre-#618 EP oracle pinned for \\[2026\\]"):
        val._ep_oracle_frame(
            make_model_mutations(pl.read_parquet(FIXTURE), nflfastr_roof=True), [2026]
        )


def test_key_dtype_mismatch_is_refused():
    fx = pl.read_parquet(FIXTURE).with_columns(pl.col("play_id").cast(pl.Int64))
    with pytest.raises(ValueError, match="'play_id'"):
        _frame(fx)


def test_low_match_rate_is_refused():
    fx = pl.read_parquet(FIXTURE)
    fx = fx.with_columns(
        pl.when(pl.int_range(pl.len()) % 2 == 0)
        .then(pl.lit("2016_99_XXX_YYY"))
        .otherwise(pl.col("game_id"))
        .alias("game_id")
    )
    with pytest.raises(ValueError, match="found a pinned ep"):
        _frame(fx)


def test_a_changed_pin_is_refused(monkeypatch):
    monkeypatch.setattr(val, "EP_ORACLE_PIN_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="the EP oracle moved"):
        _frame()


def test_the_loader_builds_the_ep_frame_through_the_pin(monkeypatch):
    """``run_parity_gate``'s loader routes the EP frame through the pin, on the requested seasons."""
    from model_training.play_level import ingest

    loaded, seen = [], {}

    def fake_load(seasons, data_dir):
        loaded.append(list(seasons))
        return pl.read_parquet(FIXTURE)

    real = val._ep_oracle_frame

    class Stop(Exception):
        pass

    def spy(df, seasons):
        seen["frame"], seen["seasons"] = real(df, seasons), seasons
        raise Stop  # the fixture has no WP columns; the EP half is what is under test

    monkeypatch.setattr(ingest, "load_local_pbp", fake_load)
    monkeypatch.setattr(val, "_ep_oracle_frame", spy)
    with pytest.raises(Stop):
        val._load_pbp_for_validation([2016], Path("unused"))
    assert loaded == [[2016]] and seen["seasons"] == [2016]
    assert seen["frame"].height == 2380 and {"ep_live", "season"} <= set(seen["frame"].columns)


def test_a_null_live_ep_keeps_the_row_and_the_diagnostics_finite():
    # The pinned ep is the reference; a null in the live column must not shrink the gate frame.
    fx = pl.read_parquet(FIXTURE)
    fx = fx.with_columns(pl.when(pl.int_range(pl.len()) % 10 == 0).then(None).otherwise(pl.col("ep")).alias("ep"))
    frame = _frame(fx)
    assert frame.height == 2380
    live = val.validate_ep(_shipped_ep_booster(), frame, min_plays=frame.height)["live_ep"]
    assert live["n_null"] == frame["ep_live"].null_count() > 0
    assert np.isfinite([live["mae"], live["bias"], live["live_minus_pin_mean"]]).all()
