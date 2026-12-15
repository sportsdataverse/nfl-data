"""The EP gate scores against the pinned pre-#618 nflverse ``ep``, not the live column (ACC-2026-0302).

Fixture: every 2016 week-1 play from the nflverse ``play_by_play_2016`` release as downloaded 2026-12-01, after
nflfastR #618 (2026-11-16) re-defined ``ep`` as points net of the next possession. Only the columns the EP features
need are kept. The shipped sdv-py EP booster passes the gate against the pin and fails it against the live column.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import polars as pl
import pytest
from model_training.play_level import validate as val
from model_training.play_level.features import make_model_mutations

FIXTURE = Path(__file__).parent / "fixtures" / "nflverse_pbp_2016_wk1_post618.parquet"
#: The seasons the EP floors were measured on (validate.py, 2026-10-27), plus 2016.
THRESHOLD_SEASONS = {1999, 2005, 2012, 2016, 2019, 2022, 2023, 2024, 2025}


def _frame(df: pl.DataFrame | None = None) -> pl.DataFrame:
    df = pl.read_parquet(FIXTURE) if df is None else df
    return val._ep_oracle_frame(make_model_mutations(df, nflfastr_roof=True), [2016])


def _shipped_ep_booster():
    from xgboost import Booster

    spec = importlib.util.find_spec("sportsdataverse.nfl")
    path = Path(spec.origin).parent / "models" / "ep_model.ubj"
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
    pinned = val.validate_ep(booster, frame, min_plays=frame.height)
    live = val.validate_ep(
        booster, frame.with_columns(ep=pl.col("ep_live")).drop("ep_live"), min_plays=frame.height
    )
    assert pinned["gate_pass"], pinned
    assert pinned["mae"] < 0.07 and abs(pinned["bias"]) < 0.02
    assert not live["gate_pass"]
    assert live["mae"] > 0.3 and live["bias"] > 0.3  # the #618 shift, reported but never gated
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
