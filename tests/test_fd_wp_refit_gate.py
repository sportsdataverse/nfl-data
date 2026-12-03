"""The NFL fourth-down refit gate (registration R1, ``models/fourth_down/PREREG_fd_wp_refit_r1.md``).

Offline: tiny synthetic frames and boosters. The registered look itself runs on the pinned nflverse
files and is recorded in ``models/fourth_down/fd_wp_refit_r1.gate.json``.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from model_training.decision_models import refit_gate as G
from model_training.decision_models.constants import FD_FEATURES, FD_NUM_CLASSES, WP_FEATURES
from model_training.decision_models.features import prepare_fd_data
from model_training.decision_models.pipeline import FD_SEASONS, HOLDOUT_SEASONS
from model_training.decision_models.trainer import train_fd, train_wp

ROOT = Path(__file__).resolve().parents[1]


# --- the registration ---------------------------------------------------------------------------


def test_prereg_is_the_committed_file():
    """An edit to the pre-registration after it was committed changes its sha and the gate refuses."""
    assert G.text_sha256(ROOT / "models" / "fourth_down" / G.PREREG) == G.PREREG_SHA256


def test_registered_spans():
    assert G.HOLDOUT_SEASONS == tuple(HOLDOUT_SEASONS) == (2022, 2023)
    assert G.TRAIN_SEASONS == tuple(s for s in FD_SEASONS if s not in HOLDOUT_SEASONS)
    assert set(G.PBP_SHA256) == set(G.TRAIN_SEASONS) | set(G.HOLDOUT_SEASONS)
    assert (G.BRIER_MARGIN, G.CAL_MARGIN, G.N_BOOT, G.SEED, G.UPPER_PCT) == (
        0.0005,
        0.005,
        2000,
        0,
        97.5,
    )


# --- metrics ------------------------------------------------------------------------------------


def test_p_first_down_and_event():
    probs = np.zeros((2, FD_NUM_CLASSES))
    probs[0, 10 + 3] = 0.4  # gain 3
    probs[0, 10 + 5] = 0.6  # gain 5
    probs[1, 10 - 2] = 1.0  # gain -2
    ytg = np.array([4.0, 1.0])
    assert G.p_first_down(probs, ytg) == pytest.approx([0.6, 0.0])
    labels = np.array([10 + 4, 10 + 0])
    assert G.first_down_event(labels, ytg).tolist() == [1.0, 0.0]


def test_cal_err():
    assert G.cal_err(np.full(4, 0.5), np.array([0, 1, 0, 1.0])) == pytest.approx(0.0)
    assert G.cal_err(np.full(4, 0.2), np.ones(4)) == pytest.approx(0.8)
    # two bins, play-weighted: 3 rows at 0.1 (rate 0) and 1 row at 0.9 (rate 1)
    assert G.cal_err(np.array([0.1, 0.1, 0.1, 0.9]), np.array([0, 0, 0, 1.0])) == pytest.approx(0.1)


def _paired_by_rows(y, p, q, games, n_boot, seed, upper_pct):
    """cfbfastR-cfb-data's rebuild_gate.paired: concatenate the drawn games' rows."""
    _, g = np.unique(games, return_inverse=True)
    n_g = g.max() + 1
    order = np.argsort(g, kind="stable")
    starts = np.searchsorted(g[order], np.arange(n_g))
    ends = np.r_[starts[1:], len(g)]
    d = (p - y) ** 2 - (q - y) ** 2
    rng = np.random.default_rng(seed)
    bd, bc = np.empty(n_boot), np.empty(n_boot)
    for i in range(n_boot):
        pick = rng.integers(0, n_g, n_g)
        rows = order[np.concatenate([np.arange(starts[k], ends[k]) for k in pick])]
        bd[i] = d[rows].mean()
        bc[i] = G.cal_err(p[rows], y[rows]) - G.cal_err(q[rows], y[rows])
    return (
        np.percentile(bd, upper_pct),
        np.percentile(bc, upper_pct),
        np.percentile(bd, 100 - upper_pct),
    )


def test_paired_equals_row_concatenation():
    """The per-game-totals bootstrap is the row-resampling one, draw for draw."""
    rng = np.random.default_rng(7)
    games = rng.integers(0, 60, 900)
    y = rng.integers(0, 2, 900).astype(float)
    p = np.clip(rng.normal(0.5, 0.2, 900), 0, 1)
    q = np.clip(p + rng.normal(0, 0.05, 900), 0, 1)
    got = G.paired(y, p, q, games, n_boot=200, seed=3)
    bd_hi, bc_hi, bd_lo = _paired_by_rows(y, p, q, games, 200, 3, G.UPPER_PCT)
    assert got["brier_diff_hi"] == pytest.approx(bd_hi, abs=1e-12)
    assert got["brier_diff_lo"] == pytest.approx(bd_lo, abs=1e-12)
    assert got["cal_err_diff_hi"] == pytest.approx(bc_hi, abs=1e-12)


def test_paired_identical_arms_is_zero():
    rng = np.random.default_rng(1)
    p = rng.uniform(size=300)
    out = G.paired(rng.integers(0, 2, 300), p, p, rng.integers(0, 30, 300), n_boot=50)
    assert out["brier_diff"] == out["brier_diff_hi"] == out["cal_err_diff_hi"] == 0.0


@pytest.mark.parametrize(
    ("brier_hi", "cal_hi", "ok"),
    [
        (0.0004999, 0.004999, True),
        (0.0005, 0.0, False),  # the margin itself is not below the margin
        (0.0, 0.005, False),
        (-0.01, -0.01, True),
        (0.0006, -0.01, False),
        (-0.01, 0.0051, False),
    ],
)
def test_decide(brier_hi, cal_hi, ok):
    assert G.decide({"brier_diff_hi": brier_hi, "cal_err_diff_hi": cal_hi}) is ok


# --- frames -------------------------------------------------------------------------------------


def _pbp(n_games=2, plays=6, season=2019, result=(3, -7)):
    rows = []
    for gi in range(n_games):
        for k in range(plays):
            home_poss = k % 2 == 0
            rows.append(
                {
                    "game_id": f"{season}_01_G{gi}",
                    "season": season,
                    "season_type": "REG",
                    "week": 1,
                    "home_team": "HOM",
                    "away_team": "AWY",
                    "posteam": "HOM" if home_poss else "AWY",
                    "defteam": "AWY" if home_poss else "HOM",
                    "result": result[gi % len(result)],
                    "play_type": ["pass", "run", "punt", "no_play", "field_goal", "kickoff"][k % 6],
                    "down": None if k == 5 else float(1 + k % 4),
                    "qtr": 1 + k // 2,
                    "ep": 1.0,
                    "score_differential": 0.0,
                    "yardline_100": 60.0,
                    "ydstogo": 10.0,
                    "game_seconds_remaining": 3600.0 - 300 * k,
                    "half_seconds_remaining": 1800.0,
                    "posteam_timeouts_remaining": 3,
                    "defteam_timeouts_remaining": 2,
                    "spread_line": 3.0,
                }
            )
    return pl.DataFrame(rows)


def test_wp_source_rows_shape_cal_data():
    pbp = pl.concat(
        [
            _pbp(),
            _pbp(n_games=1).with_columns(
                pl.lit("POST").alias("season_type"), pl.lit("2019_19_P").alias("game_id")
            ),
        ]
    )
    src = G.wp_source_rows(pbp)
    assert set(src["season_type"].unique()) == {"REG"}
    assert set(src["play_type"].unique()) <= set(G.WP_PLAY_TYPES)
    assert src["down"].null_count() == 0
    winners = dict(src.select("game_id", "Winner").unique().iter_rows())
    assert winners == {"2019_01_G0": "HOM", "2019_01_G1": "AWY"}


def test_wp_rows_drop_ties_and_carry_keep():
    pbp = _pbp(result=(0, 4))
    out = G.wp_rows(pbp)
    assert out.columns == [*WP_FEATURES, "label", "game_id", "season"]
    assert out["game_id"].unique().to_list() == ["2019_01_G1"]  # the tie is gone
    assert out["label"].unique().to_list() == [1]  # home won G1


def test_prepare_fd_data_default_columns_unchanged():
    """``keep`` is opt-in: the pipeline's frame (and the shipped recipe) is untouched."""
    pbp = _pbp().with_columns(
        pl.lit(3.0).alias("down"),
        pl.lit(0).alias("qb_kneel"),
        pl.lit(1).alias("rush"),
        pl.lit(0).alias("pass"),
        pl.lit(44.0).alias("total_line"),
        pl.lit("outdoors").alias("roof"),
        pl.lit("RUSH").alias("play_type_nfl"),
        pl.lit(0).alias("first_down_penalty"),
        pl.lit(0).alias("penalty_yards"),
        pl.lit(4).alias("yards_gained"),
    )
    plain = prepare_fd_data(G.make_model_mutations(pbp))
    assert plain.columns == [*FD_FEATURES, "label"]
    kept = G.fd_rows(pbp)
    assert kept.columns == [*FD_FEATURES, "label", "game_id", "season"]
    assert kept.select(*FD_FEATURES, "label").equals(plain)


# --- the one look -------------------------------------------------------------------------------


def _frames(seasons, n_games=40, seed=0):
    rng = np.random.default_rng(seed + seasons[0])
    n = n_games * 25
    gid = [f"{seasons[(i // 25) % len(seasons)]}_01_G{i // 25}" for i in range(n)]
    season = [int(g[:4]) for g in gid]
    fd = pl.DataFrame({f: rng.uniform(0, 1, n) for f in FD_FEATURES}).with_columns(
        pl.Series("ydstogo", rng.integers(1, 11, n).astype(float)),
        pl.Series("label", rng.integers(5, 30, n).astype(np.int32)),
        pl.Series("game_id", gid),
        pl.Series("season", season),
    )
    wp = pl.DataFrame({f: rng.uniform(0, 1, n) for f in WP_FEATURES}).with_columns(
        pl.Series("label", rng.integers(0, 2, n).astype(np.int32)),
        pl.Series("game_id", gid),
        pl.Series("season", season),
    )
    return {"fd": fd, "wp": wp}


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    """A gate wired to synthetic frames and tiny boosters; returns (run kwargs, out_dir)."""
    out_dir = tmp_path / "models"
    out_dir.mkdir()
    hold, train = _frames(list(G.HOLDOUT_SEASONS)), _frames([2019, 2020, 2021], seed=1)
    shipped = {}
    for m, fit in (("fd", train_fd), ("wp", train_wp)):
        b = fit(train[m].select([*(FD_FEATURES if m == "fd" else WP_FEATURES), "label"]), nrounds=2)
        shipped[m] = tmp_path / f"shipped_{m}.ubj"
        b.save_model(str(shipped[m]))
    monkeypatch.setattr(G, "_inputs", lambda *a, **k: G._expected())
    monkeypatch.setattr(
        G, "build_frames", lambda d, s: hold if tuple(s) == G.HOLDOUT_SEASONS else train
    )
    monkeypatch.setattr(G, "FLOORS", {"fd": (100, 10), "wp": (100, 10)})

    def small_fit(model, frame, artifact_dir):
        fit, feats = (train_fd, FD_FEATURES) if model == "fd" else (train_wp, WP_FEATURES)
        b = fit(frame.select([*feats, "label"]), nrounds=2)
        b.save_model(str(artifact_dir / G.MODEL_FILES[model]))
        return b, G.sha256(artifact_dir / G.MODEL_FILES[model])

    monkeypatch.setattr(G, "_fit_and_save", small_fit)
    kwargs = dict(
        pbp_dir=tmp_path,
        shipped_fd=shipped["fd"],
        shipped_wp=shipped["wp"],
        out_dir=out_dir,
        artifact_dir=tmp_path / "art",
    )
    return kwargs, out_dir, hold, train


def test_run_writes_a_complete_record_once(synthetic):
    kwargs, out_dir, _, _ = synthetic
    rc = G.run(**kwargs)
    assert rc in (0, 3)
    rec = json.loads((out_dir / G.GATE).read_text(encoding="utf-8"))
    assert rec["status"] == "complete"
    for m in ("fd", "wp"):
        r = rec["models"][m]
        assert r["n_plays"] == 1000 and r["n_games"] == 40
        assert set(r["paired"]["R1-A"]) >= {"brier_diff_hi", "cal_err_diff_hi"}
        assert r["passed"] == G.decide(r["paired"]["R1-A"])
    assert rec["passed"] == (rec["models"]["fd"]["passed"] and rec["models"]["wp"]["passed"])
    assert (rc == 0) == rec["passed"]
    before = (out_dir / G.GATE).read_bytes()
    assert G.run(**kwargs) == 2  # the second look is refused
    assert (out_dir / G.GATE).read_bytes() == before


def test_run_refuses_inputs_other_than_the_registered(tmp_path):
    (tmp_path / "models").mkdir()
    for s in G.PBP_SHA256:
        G.pbp_path(tmp_path, s).write_bytes(b"not the pinned file")
    (tmp_path / "models" / G.PREREG).write_text("x", encoding="utf-8")
    fd, wp = tmp_path / "fd.ubj", tmp_path / "wp.ubj"
    fd.write_bytes(b"x")
    wp.write_bytes(b"y")
    rc = G.run(tmp_path, fd, wp, tmp_path / "models", tmp_path / "art")
    assert rc == 2
    assert not (tmp_path / "models" / G.GATE).exists()  # a refused run claims nothing


def test_run_claims_the_look_before_reading_the_holdout(synthetic, monkeypatch):
    kwargs, out_dir, _, _ = synthetic

    def boom(d, s):
        raise RuntimeError("died reading the holdout")

    monkeypatch.setattr(G, "build_frames", boom)
    with pytest.raises(RuntimeError):
        G.run(**kwargs)
    rec = json.loads((out_dir / G.GATE).read_text(encoding="utf-8"))
    assert rec["status"] == "started"
    assert G.run(**kwargs) == 2  # an interrupted look is still the look


def test_run_refuses_a_training_frame_holding_a_holdout_game(synthetic, monkeypatch):
    kwargs, out_dir, hold, train = synthetic
    leaky = {m: pl.concat([train[m], hold[m].head(5)]) for m in train}
    monkeypatch.setattr(
        G, "build_frames", lambda d, s: hold if tuple(s) == G.HOLDOUT_SEASONS else leaky
    )
    with pytest.raises(AssertionError, match="holdout games"):
        G.run(**kwargs)
    assert json.loads((out_dir / G.GATE).read_text(encoding="utf-8"))["status"] == "started"


def test_a_model_below_its_floor_does_not_pass(synthetic, monkeypatch):
    kwargs, out_dir, _, _ = synthetic
    monkeypatch.setattr(G, "FLOORS", {"fd": (100, 10), "wp": (10**6, 10)})
    assert G.run(**kwargs) == 3
    rec = json.loads((out_dir / G.GATE).read_text(encoding="utf-8"))
    assert rec["models"]["wp"]["below_floor"] is True
    assert rec["models"]["wp"]["passed"] is False
    assert rec["passed"] is False


# --- registration R2: the R1 WP candidate on the frozen 2026 games ------------------------------


def test_r2_prereg_and_game_list_are_the_committed_files():
    d = ROOT / "models" / "fourth_down"
    assert G.text_sha256(d / G.PREREG_R2) == G.PREREG_R2_SHA256
    assert G.sha256(d / G.GAMES_R2) == G.GAMES_R2_SHA256
    games = json.loads((d / G.GAMES_R2).read_text(encoding="utf-8"))
    assert games["n_games"] == len(games["game_ids"]) == len(set(games["game_ids"])) == 179
    assert all(g.startswith("2026_") for g in games["game_ids"])


def test_r2_candidate_is_the_r1_wp_refit():
    rec = json.loads((ROOT / "models" / "fourth_down" / G.GATE).read_text(encoding="utf-8"))
    assert rec["models"]["wp"]["arms"]["R1"]["sha256"] == G.R1_WP_SHA256
    assert rec["models"]["wp"]["arms"]["A"]["sha256"] == G.SHIPPED_SHA256["wp"]


@pytest.fixture
def r2(tmp_path, monkeypatch):
    out_dir = tmp_path / "models"
    out_dir.mkdir()
    frame = _frames([2026], n_games=30)["wp"].with_columns(pl.lit(5).alias("week"))
    games = frame["game_id"].unique().sort().to_list()
    (out_dir / G.GAMES_R2).write_text(json.dumps({"game_ids": games}), encoding="utf-8")
    paths = {}
    for arm, seed in (("A", 1), ("R1", 2)):
        train = _frames([2019], n_games=30, seed=seed)["wp"]
        b = train_wp(train.select([*WP_FEATURES, "label"]), nrounds=2)
        paths[arm] = tmp_path / f"wp_{arm}.ubj"
        b.save_model(str(paths[arm]))
    monkeypatch.setattr(G, "_inputs_r2", lambda *a, **k: G._expected_r2())
    monkeypatch.setattr(
        G, "read_season", lambda p: pl.DataFrame({"game_id": games, "result": [3] * len(games)})
    )
    monkeypatch.setattr(
        G,
        "wp_rows",
        lambda pbp, keep=(): frame.filter(pl.col("game_id").is_in(pbp["game_id"].to_list())),
    )
    kwargs = dict(
        pbp_2026=tmp_path / "pbp.parquet",
        shipped_wp=paths["A"],
        candidate_wp=paths["R1"],
        out_dir=out_dir,
    )
    return kwargs, out_dir, games


def test_r2_writes_a_complete_record_once(r2):
    kwargs, out_dir, games = r2
    rc = G.run_r2(**kwargs)
    rec = json.loads((out_dir / G.GATE_R2).read_text(encoding="utf-8"))
    assert rec["status"] == "complete" and rec["missing_games"] == []
    assert rec["n_games"] == rec["n_games_frozen"] == len(games)
    assert rec["passed"] == G.decide(rec["paired"]["R1-A"]) and (rc == 0) == rec["passed"]
    before = (out_dir / G.GATE_R2).read_bytes()
    assert G.run_r2(**kwargs) == 2
    assert (out_dir / G.GATE_R2).read_bytes() == before


def test_r2_refuses_unregistered_inputs(tmp_path):
    out_dir = tmp_path / "models"
    out_dir.mkdir()
    for name in (G.GAMES_R2, G.PREREG_R2):
        (out_dir / name).write_text("x", encoding="utf-8")
    files = []
    for name in ("pbp.parquet", "a.ubj", "r.ubj"):
        (tmp_path / name).write_bytes(b"x")
        files.append(tmp_path / name)
    assert G.run_r2(*files, out_dir) == 2
    assert not (out_dir / G.GATE_R2).exists()


def test_r2_claims_the_look_before_scoring(r2, monkeypatch):
    kwargs, out_dir, _ = r2

    def boom(p):
        raise RuntimeError("died reading 2026")

    monkeypatch.setattr(G, "read_season", boom)
    with pytest.raises(RuntimeError):
        G.run_r2(**kwargs)
    assert json.loads((out_dir / G.GATE_R2).read_text(encoding="utf-8"))["status"] == "started"
    assert G.run_r2(**kwargs) == 2


def test_r2_identical_arms_pass(r2):
    """Positive control: a candidate equal to the shipped booster is non-inferior."""
    kwargs, out_dir, _ = r2
    assert G.run_r2(**{**kwargs, "candidate_wp": kwargs["shipped_wp"]}) == 0


def test_r2_a_missing_frozen_game_does_not_pass(r2, monkeypatch):
    """Identical arms would pass (the control above); a frozen game absent from the frame must still fail."""
    kwargs, out_dir, games = r2
    kwargs = {**kwargs, "candidate_wp": kwargs["shipped_wp"]}
    real = G.wp_rows
    monkeypatch.setattr(
        G, "wp_rows", lambda pbp, keep=(): real(pbp, keep).filter(pl.col("game_id") != games[0])
    )
    assert G.run_r2(**kwargs) == 3
    rec = json.loads((out_dir / G.GATE_R2).read_text(encoding="utf-8"))
    assert rec["missing_games"] == [games[0]] and rec["passed"] is False


def test_run_refuses_an_artifact_dir_that_holds_the_shipped_boosters(synthetic):
    """A refit saved over a shipped input would be scored against itself under arm A's hash."""
    kwargs, out_dir, _, _ = synthetic
    shared = kwargs["shipped_fd"].parent
    shipped = shared / G.MODEL_FILES["fd"]
    shipped.write_bytes(kwargs["shipped_fd"].read_bytes())
    before = shipped.read_bytes()
    assert G.run(**{**kwargs, "shipped_fd": shipped, "artifact_dir": shared}) == 2
    assert not (out_dir / G.GATE).exists()
    assert shipped.read_bytes() == before


def test_a_claimed_record_is_never_overwritten(tmp_path):
    """Two runs that both pass the exists() check: only the first creates the record."""
    gate = tmp_path / "g.json"
    assert G._claim(gate, {"run": 1}) is True
    assert G._claim(gate, {"run": 2}) is False
    assert json.loads(gate.read_text(encoding="utf-8")) == {"run": 1}
