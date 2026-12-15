"""The EP gate's oracle is the published pre-#618 nflfastR EP model; the pinned ep checks it (ACC-2026-0302).

Fixtures, cut from the nflverse ``play_by_play_2016.parquet`` release asset (sha256
38d95978904775106a5687e35595049da688df73b820c7f654631aacc28edf2a, uploaded 2026-11-28T19:09:44Z, the same bytes on
2026-12-01 and 2026-12-15), after nflfastR #618 (2026-11-16) re-defined ``ep`` as points net of the next possession:

- ``nflverse_pbp_2016_wk1_post618.parquet``: every week-1 play (2,831 rows, 16 games);
- ``nflverse_pbp_2016_nyg_la_post618.parquet``: 2016_07_NYG_LA (London, ``location`` "Neutral"; 181 rows).

and one from ``play_by_play_1999.parquet`` (sha256 dcf640fd18e4cdea03dba14c733bbcbd89796f100c509249b6ba5e3cff9e904c,
uploaded 2025-04-30T06:32:44Z, downloaded 2026-12-15), whose penalty plays still lack a ``play_type``:

- ``nflverse_pbp_1999_wk2_fill.parquet``: 1999_02_IND_NE and 1999_02_OAK_MIN (374 rows, 10 ``next_play_fill`` plays).

and one from ``play_by_play_2012.parquet`` (sha256 5ef7dfde98d5f14131d42ee8d161bd69616694952f93c577ed074d5974684988,
uploaded 2026-12-04T09:16:13Z, downloaded 2026-12-15), for the timeout branch of ``next_play_fill``:

- ``nflverse_pbp_2012_den_atl_timeout.parquet``: 2012_02_DEN_ATL, whose play 1409 is a challenge timeout ``no_play``.

All keep the 17 columns the EP frame needs: season, game_id, play_id (Float64, as nflverse ships it), ep,
home_team, posteam, yardline_100, half_seconds_remaining, down, ydstogo, posteam_timeouts_remaining,
defteam_timeouts_remaining, roof, play_type, location, timeout, desc. The oracle (``validate.EP_ORACLE_URL``) is
fetched once into ``python/.cache/fastrmodels`` and refused unless its sha256 is the pinned one.

The mutation tests below each break one piece of the oracle or its partition and show the frame is refused: the
neutral-site rule, the field-goal, kneel and next-play-fill partitions, the booster's class order; and one shows the
model-vs-oracle assertion going red at today's ceilings.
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
FIXTURES = Path(__file__).parent / "fixtures"
WK1 = FIXTURES / "nflverse_pbp_2016_wk1_post618.parquet"
NEUTRAL = FIXTURES / "nflverse_pbp_2016_nyg_la_post618.parquet"
FILL = FIXTURES / "nflverse_pbp_1999_wk2_fill.parquet"
TIMEOUT = FIXTURES / "nflverse_pbp_2012_den_atl_timeout.parquet"
#: The seasons the EP floors were measured on (validate.py, 2026-10-27), plus 2016.
THRESHOLD_SEASONS = {1999, 2005, 2012, 2016, 2019, 2022, 2023, 2024, 2025}


def _raw() -> pl.DataFrame:
    return pl.concat([pl.read_parquet(WK1), pl.read_parquet(NEUTRAL)])


def _frame(df: pl.DataFrame | None = None) -> pl.DataFrame:
    df = _raw() if df is None else df
    seasons = sorted(df["season"].unique().to_list())
    return val._ep_oracle_frame(make_model_mutations(df, nflfastr_roof=True), seasons)


def _shipped_ep_booster():
    from xgboost import Booster

    spec = importlib.util.find_spec("sportsdataverse.nfl")
    assert spec is not None, (
        "sportsdataverse (a project dependency) ships the EP booster under test; install it"
    )
    path = Path(spec.origin).parent / "models" / "ep_model.ubj"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == SHIPPED_EP_SHA256, (
        "the shipped EP booster changed"
    )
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


def test_the_oracle_is_the_published_booster():
    oracle = val.load_ep_oracle()
    assert hashlib.sha256(val.EP_ORACLE_CACHE.read_bytes()).hexdigest() == val.EP_ORACLE_SHA256
    assert oracle.num_features() == len(val.EP_FEATURES)



@pytest.mark.integration
def test_the_oracle_asset_publish_time_and_size_are_what_the_code_records():
    """Network: the GitHub API's record of the asset (``pytest -m integration``)."""
    import requests

    r = requests.get(
        f"https://api.github.com/repos/nflverse/fastrmodels/releases/assets/{val.EP_ORACLE_ASSET_ID}", timeout=60
    )
    r.raise_for_status()
    asset = r.json()
    assert asset["updated_at"] == val.EP_ORACLE_PUBLISHED < "2026-11-16"  # before nflfastR #618 merged
    assert asset["browser_download_url"] == val.EP_ORACLE_URL
    assert asset["size"] == 9_737_452 and asset["id"] == val.EP_ORACLE_ASSET_ID


def test_gate_frame_carries_the_oracle_ep_and_the_pin():
    raw = _raw()
    frame = _frame(raw)
    pin = val._read_ep_oracle_pin().filter(pl.col("season") == 2016)
    expected = (
        make_model_mutations(raw, nflfastr_roof=True)
        .join(
            pin.select(*val._EP_ORACLE_KEYS, pl.col("ep").alias("ep_pin")), on=val._EP_ORACLE_KEYS
        )
        .filter(pl.col("down").is_not_null())
    )
    assert frame.height == expected.height == 2380 + 159  # 16 week-1 games and the London game
    assert sorted(frame["ep_pin"].to_list()) == sorted(expected["ep_pin"].to_list())
    # ep is the published booster on nflfastR's features, scored independently of the frame here
    np.testing.assert_allclose(
        np.sort(frame["ep"].to_numpy()), np.sort(val.ep_oracle_values(expected)), atol=1e-6
    )
    # The fixture is post-#618: the live column moved on nearly every row, which is why it cannot gate.
    moved = (frame["ep_pin"] - frame["ep_live"]).abs() > 1e-6
    assert moved.mean() > 0.99


def test_the_oracle_reproduces_the_pin_on_model_plays_and_not_on_rule_plays():
    frame = _frame()
    stats = val._check_oracle_against_pin(frame)[2016]
    assert set(stats) == {"model", "fg_attempt", "own_side_kneel"}
    assert stats["model"]["pin_agreement"] == 1.0
    assert stats["fg_attempt"]["plays"] == 69 and stats["fg_attempt"]["pin_agreement"] < 0.02  # 1 of 69
    assert stats["own_side_kneel"]["plays"] > 10 and stats["own_side_kneel"]["pin_agreement"] == 0.0


def test_mutation_no_neutral_site_rule_is_refused(monkeypatch):
    monkeypatch.setattr(val, "nflfastr_ep_features", lambda df: df)
    with pytest.raises(ValueError, match=r"2016's \d[\d,]* model plays"):
        _frame()


def test_mutation_field_goals_left_in_the_model_part_is_refused(monkeypatch):
    real = val.ep_part

    def no_fg():
        return pl.when(pl.col("play_type") == "field_goal").then(pl.lit("model")).otherwise(real())

    monkeypatch.setattr(val, "ep_part", no_fg)
    with pytest.raises(ValueError, match="model plays"):
        _frame()


def test_mutation_every_play_a_rule_play_is_refused(monkeypatch):
    monkeypatch.setattr(val, "ep_part", lambda: pl.lit("fg_attempt"))
    with pytest.raises(ValueError, match="fg_attempt plays .* the partition is wrong"):
        _frame()


def test_mutation_kneels_on_the_wrong_side_of_midfield_is_refused(monkeypatch):
    pt = pl.col("play_type")

    def flipped():
        return (
            pl.when(pt == "field_goal")
            .then(pl.lit("fg_attempt"))
            .when((pt == "qb_kneel") & (pl.col("yardline_100") <= 50))
            .then(pl.lit("own_side_kneel"))
            .when(pt == "qb_kneel")
            .then(pl.lit("model"))
            .otherwise(pl.lit("model"))
        )

    monkeypatch.setattr(val, "ep_part", flipped)
    with pytest.raises(ValueError, match="model plays"):
        _frame()


def test_mutation_a_class_order_slip_is_refused(monkeypatch):
    monkeypatch.setattr(val, "_EP_POINT_VALUES", val._EP_POINT_VALUES[[1, 0, 2, 3, 4, 5, 6]])
    with pytest.raises(ValueError, match="model plays"):
        _frame()


def test_shipped_booster_scored_against_the_oracle_and_the_live_column():
    booster = _shipped_ep_booster()
    frame = _frame()
    old = {"mae_threshold": 0.10, "bias_threshold": 0.03, "min_plays": frame.height}
    oracle = val.validate_ep(booster, frame, **old)
    live = val.validate_ep(booster, frame.with_columns(ep=pl.col("ep_live")).drop("ep_live"), **old)
    assert oracle["gate_pass"], oracle
    assert not live["gate_pass"]
    assert set(oracle["parts"]) == {"model", "fg_attempt", "own_side_kneel"}
    # The #618 shift itself, independent of any booster: the live column sits ~0.33 points below the pin.
    assert oracle["live_ep"]["live_minus_pin_mean"] < -0.3
    assert oracle["live_ep"]["n_moved"] > 0.99 * frame.height
    assert oracle["live_ep"]["mae"] == pytest.approx(live["mae"])


def test_unpinned_season_fails_closed():
    with pytest.raises(ValueError, match="no pre-#618 EP oracle pinned for \\[2026\\]"):
        val._ep_oracle_frame(make_model_mutations(_raw(), nflfastr_roof=True), [2026])


def test_key_dtype_mismatch_is_refused():
    with pytest.raises(ValueError, match="'play_id'"):
        _frame(_raw().with_columns(pl.col("play_id").cast(pl.Int64)))


def test_low_match_rate_is_refused():
    fx = _raw().with_columns(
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


def test_a_changed_cached_oracle_is_fetched_again_and_other_bytes_refused(monkeypatch, tmp_path):
    import requests

    fake = tmp_path / "ep_model.ubj"
    fake.write_bytes(b"not the booster")
    monkeypatch.setattr(val, "EP_ORACLE_CACHE", fake)
    fetched = []

    class Resp:
        content = b"a re-uploaded asset"

        def raise_for_status(self):
            return None

    monkeypatch.setattr(requests, "get", lambda url, timeout: fetched.append(url) or Resp())
    with pytest.raises(ValueError, match="not the pinned EP oracle"):
        val.load_ep_oracle()
    assert fetched == [val.EP_ORACLE_URL]  # the stale cache was fetched once more
    assert fake.read_bytes() == b"not the booster"  # and other bytes never replace it


def test_a_fetched_oracle_with_another_sha_is_not_written(monkeypatch, tmp_path):
    import requests

    class Resp:
        content = b"a re-uploaded asset"

        def raise_for_status(self):
            return None

    monkeypatch.setattr(requests, "get", lambda url, timeout: Resp())
    dest = tmp_path / "cache" / "ep_model.ubj"
    with pytest.raises(ValueError, match="not the pinned EP oracle"):
        val.fetch_ep_oracle(dest)
    assert not dest.exists()


def test_the_loader_builds_the_ep_frame_through_the_oracle(monkeypatch):
    """``run_parity_gate``'s loader routes the EP frame through the oracle and the pin, on the requested seasons."""
    from model_training.play_level import ingest

    loaded, seen = [], {}

    def fake_load(seasons, data_dir):
        loaded.append(list(seasons))
        return _raw()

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
    assert seen["frame"].height == 2380 + 159
    assert {"ep_pin", "ep_live", "ep_part", "season"} <= set(seen["frame"].columns)


def test_a_null_live_ep_keeps_the_row_and_the_diagnostics_finite():
    # The oracle ep is the reference; a null in the live column must not shrink the gate frame.
    fx = _raw()
    fx = fx.with_columns(
        pl.when(pl.int_range(pl.len()) % 10 == 0).then(None).otherwise(pl.col("ep")).alias("ep")
    )
    frame = _frame(fx)
    assert frame.height == 2380 + 159
    live = val.validate_ep(_shipped_ep_booster(), frame, min_plays=frame.height)["live_ep"]
    assert live["n_null"] == frame["ep_live"].null_count() > 0
    assert np.isfinite([live["mae"], live["bias"], live["live_minus_pin_mean"]]).all()


def test_the_gate_goes_red_on_a_shifted_model(monkeypatch):
    """The model-vs-oracle assertion can fail: the same booster, shifted +0.04 points after scoring, misses |bias|."""
    booster = _shipped_ep_booster()
    frame = _frame()  # built before the patch, so the oracle's ep is untouched
    old = {"mae_threshold": 0.10, "bias_threshold": 0.03, "min_plays": frame.height}
    assert val.validate_ep(booster, frame, **old)["gate_pass"]
    real = val._ep_expected_points
    monkeypatch.setattr(val, "_ep_expected_points", lambda probs: real(probs) + 0.04)
    shifted = val.validate_ep(booster, frame, **old)
    assert not shifted["gate_pass"] and shifted["bias"] > 0.03


def test_the_fill_part_is_nflfastrs_next_play_fill():
    frame = _frame(pl.read_parquet(FILL))
    stats = val._check_oracle_against_pin(frame)[1999]
    assert stats[val.EP_FILL_PART]["plays"] == 10 and stats[val.EP_FILL_PART]["pin_equals_next"] == 1.0
    assert stats["model"]["pin_agreement"] == 1.0


def test_mutation_no_next_play_fill_rule_is_refused(monkeypatch):
    real = val.ep_part

    def no_fill():
        return pl.when(pl.col("play_type").is_null()).then(pl.lit("model")).otherwise(real())

    monkeypatch.setattr(val, "ep_part", no_fill)
    with pytest.raises(ValueError, match="1999's .* model plays"):
        _frame(pl.read_parquet(FILL))


def test_mutation_a_fill_part_that_is_not_filled_from_the_next_play_is_refused():
    frame = _frame(pl.read_parquet(FILL))
    # the previous play's ep instead of the next one's: the check nflfastR's nocb fill must pass now fails
    wrong = frame.with_columns(pl.col("ep_pin").shift(1).alias("ep_pin_next"))
    with pytest.raises(ValueError, match="filled those from the next play"):
        val._check_oracle_against_pin(wrong)


def test_the_neutral_site_and_missing_location_rule():
    raw = make_model_mutations(_raw(), nflfastr_roof=True)
    raw = raw.with_columns(
        pl.when(pl.int_range(pl.len()) == 0).then(None).otherwise(pl.col("location")).alias("location")
    )
    fed = val.nflfastr_ep_features(raw)
    assert fed["home"][0] is None  # R's fifelse(NA == "Neutral", 0, home) is NA: xgboost's missing
    neutral = raw["location"] == "Neutral"
    assert (fed.filter(neutral)["home"] == 0).all() and neutral.sum() == 181
    home = (raw["location"] == "Home").fill_null(False)
    assert fed.filter(home)["home"].equals(raw.filter(home)["home"])


def test_the_gate_goes_red_at_todays_ceilings(monkeypatch):
    """The oracle itself, scored on this repo's features, passes today's ceilings; shifted past |bias|, it fails."""
    oracle = val.load_ep_oracle()
    frame = _frame()

    today = {"min_plays": frame.height}
    assert val.validate_ep(oracle, frame, **today)["mae"] < val.EP_MAE_THRESHOLD
    real = val._ep_expected_points
    shift = val.EP_BIAS_THRESHOLD + 0.01
    monkeypatch.setattr(val, "_ep_expected_points", lambda probs: real(probs) + shift)
    shifted = val.validate_ep(oracle, frame, **today)
    assert not shifted["gate_pass"] and shifted["bias"] > val.EP_BIAS_THRESHOLD


def test_a_timeout_no_play_is_filled_from_the_next_play():
    stats = val._check_oracle_against_pin(_frame(pl.read_parquet(TIMEOUT)))[2012]
    assert stats[val.EP_FILL_PART]["plays"] == 1 and stats[val.EP_FILL_PART]["pin_equals_next"] == 1.0
    assert stats["model"]["pin_agreement"] == 1.0


def test_mutation_no_timeout_branch_is_refused(monkeypatch):
    pt = pl.col("play_type")

    def no_timeout_branch():
        return (
            pl.when(pt.is_null()).then(pl.lit(val.EP_FILL_PART))
            .when(pt == "field_goal").then(pl.lit("fg_attempt"))
            .when((pt == "qb_kneel") & (pl.col("yardline_100") > 50)).then(pl.lit("own_side_kneel"))
            .otherwise(pl.lit("model"))
        )

    monkeypatch.setattr(val, "ep_part", no_timeout_branch)
    with pytest.raises(ValueError, match="2012's .* model plays"):
        _frame(pl.read_parquet(TIMEOUT))
