"""The xpass/fd refit gate, registration R3 (``models/fourth_down/PREREG_xpass_fd_refit_r3.md``)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import polars as pl
import pytest
import xgboost as xgb
from model_training.decision_models import refit_gate as RG
from model_training.decision_models import refit_gate_r3 as G
from model_training.decision_models.constants import FD_FEATURES, XPASS_FEATURES
from model_training.decision_models.features import prepare_xpass_data
from model_training.decision_models.trainer import train_fd, train_xpass

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "models" / "fourth_down"


def test_prereg_and_game_list_are_the_committed_files():
    assert RG.text_sha256(D / G.PREREG) == G.PREREG_SHA256
    assert RG.sha256(D / G.GAMES) == G.GAMES_SHA256
    games = json.loads((D / G.GAMES).read_text(encoding="utf-8"))["game_ids"]
    assert len(games) == len(set(games)) == 208
    assert all(g.startswith("2026_") for g in games)


def test_registered_arms():
    assert G.TRAIN_SEASONS["xpass"] == tuple(range(1999, 2026))
    assert G.TRAIN_SEASONS["fd"] == tuple(range(2014, 2026))
    assert G.STAGE_SEASONS == (2022, 2023) and G.STAGE_FLOOR == 0.99
    assert (RG.BRIER_MARGIN, RG.CAL_MARGIN, RG.N_BOOT, RG.SEED) == (0.0005, 0.005, 2000, 0)


def test_prepare_xpass_data_keep_is_opt_in():
    n = 6
    pbp = pl.DataFrame({f: [1.0] * n for f in XPASS_FEATURES}).with_columns(
        pl.Series("pass", [1, 0, 1, 0, 1, 0]),
        pl.Series("rush", [0, 1, 0, 1, 0, 0]),
        pl.lit(0).alias("qb_kneel"),
        pl.lit("KC").alias("posteam"),
        pl.lit(1.0).alias("down"),
        pl.lit(3).alias("defteam_timeouts_remaining"),
        pl.lit(3).alias("posteam_timeouts_remaining"),
        pl.lit(40.0).alias("yardline_100"),
        pl.lit(0.0).alias("score_differential"),
        pl.Series("week", [1, 2, 3, 18, 5, 6]),
        pl.Series("game_id", [f"g{i}" for i in range(n)]),
    )
    plain = prepare_xpass_data(pbp)
    assert plain.columns == [*XPASS_FEATURES, "label"]
    kept = prepare_xpass_data(pbp, keep=("game_id", "week"))
    assert kept.select(*XPASS_FEATURES, "label").equals(plain)
    assert kept["game_id"].to_list() == [
        "g0",
        "g1",
        "g2",
        "g4",
    ]  # week 18 and a non-play are dropped


# --- the one look -------------------------------------------------------------------------------


def _frame(model, games, seed, seasons=(2026,)):
    rng = np.random.default_rng(seed)
    gid = [g for g in games for _ in range(30)]
    n = len(gid)
    feats = XPASS_FEATURES if model == "xpass" else FD_FEATURES
    out = pl.DataFrame({f: rng.uniform(0, 1, n) for f in feats})
    if model == "fd":
        out = out.with_columns(
            pl.Series("ydstogo", rng.integers(1, 11, n).astype(float)),
            pl.Series("label", rng.integers(5, 30, n).astype(np.int32)),
        )
    else:
        out = out.with_columns(pl.Series("label", rng.integers(0, 2, n).astype(np.int32)))
    season = [seasons[i % len(seasons)] for i in range(n)]
    return out.with_columns(
        pl.Series("game_id", gid), pl.Series("season", season), pl.lit(3).alias("week")
    )


def _train(model, seasons):
    """A training frame holding exactly ``seasons`` (what the gate asserts) and no frozen game."""
    return _frame(model, [f"t{i}" for i in range(10)], 2, tuple(seasons)).drop("week")


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    """R3 wired to synthetic frames and two-round boosters; returns (run kwargs, out_dir, games)."""
    monkeypatch.delenv("NFL_XGB_DEVICE", raising=False)
    out_dir = tmp_path / "models"
    out_dir.mkdir()
    games = [f"2026_03_G{i}" for i in range(12)]
    (out_dir / G.GAMES).write_text(json.dumps({"game_ids": games}), encoding="utf-8")
    shipped = {}
    for m, fit in (("xpass", train_xpass), ("fd", train_fd)):
        feats = XPASS_FEATURES if m == "xpass" else FD_FEATURES
        b = fit(_frame(m, [f"t{i}" for i in range(10)], 1).select([*feats, "label"]), nrounds=2)
        shipped[m] = tmp_path / f"shipped_{m}.ubj"
        b.save_model(str(shipped[m]))
    monkeypatch.setattr(G, "_prior_looks", lambda: [])
    monkeypatch.setattr(G, "_code_state", lambda: dict(CLEAN))
    monkeypatch.setattr(G, "_claim_remote", _reserve())
    monkeypatch.setattr(G, "_inputs", lambda *a, **k: G._expected())
    monkeypatch.setattr(G, "_training_frame", _train)

    def small_fit(model, train, artifact_dir):
        fit = train_xpass if model == "xpass" else train_fd
        return fit(train, nrounds=2, output_path=artifact_dir / G.MODEL_FILES[model])

    monkeypatch.setattr(G, "_fit", small_fit)
    monkeypatch.setattr(G, "_stage_gate", lambda m, b, h: {"correlation": 0.995, "gate_pass": True})
    monkeypatch.setattr(G, "_read_2026", lambda p: pl.DataFrame({"game_id": games}))
    monkeypatch.setattr(G, "_frame", lambda m, pbp, keep: _frame(m, games, 3))
    kwargs = dict(
        pbp_2026=tmp_path / "pbp.parquet",
        shipped_xpass=shipped["xpass"],
        shipped_fd=shipped["fd"],
        out_dir=out_dir,
        artifact_dir=tmp_path / "art",
    )
    return kwargs, out_dir, games


CLEAN = {"head": "c0ffee", "dirty": False, "environment_off_lock": []}


def _reserve(won=True):
    """A stand-in for the origin reservation that records each call (a refusal must make none)."""

    def claim(head):
        claim.calls.append(head)
        return won

    claim.calls = []
    return claim


def _rec(out_dir):
    return json.loads((out_dir / G.GATE).read_text(encoding="utf-8"))


def test_run_writes_a_complete_record_once(synthetic):
    kwargs, out_dir, games = synthetic
    rc = G.run_r3(**kwargs)
    rec = _rec(out_dir)
    assert rec["status"] == "complete" and rec["device"] == "cpu"
    for m in ("xpass", "fd"):
        r = rec["models"][m]
        assert r["n_games"] == len(games) and not r["missing_games"]
        assert r["candidate_sha256"] == RG.sha256(kwargs["artifact_dir"] / G.MODEL_FILES[m])
        assert len(r["training_frame_sha256"]) == 64
        assert set(r["training_rows_by_season"]) == {str(s) for s in G.TRAIN_SEASONS[m]}
        assert r["passed"] == RG.decide(r["paired"]["R3-A"])
    assert (rc == 0) == rec["passed"]
    before = (out_dir / G.GATE).read_bytes()
    assert G.run_r3(**kwargs) == 2  # the second look is refused
    assert (out_dir / G.GATE).read_bytes() == before


def test_a_candidate_equal_to_the_shipped_booster_passes(synthetic, monkeypatch):
    """The pass path runs: identical arms differ by exactly 0, inside both margins."""
    kwargs, out_dir, _ = synthetic
    shipped = {"xpass": kwargs["shipped_xpass"], "fd": kwargs["shipped_fd"]}

    def same(model, train, artifact_dir):
        b = xgb.Booster()
        b.load_model(str(shipped[model]))
        b.save_model(str(artifact_dir / G.MODEL_FILES[model]))
        return b

    monkeypatch.setattr(G, "_fit", same)
    assert G.run_r3(**kwargs) == 0
    rec = _rec(out_dir)
    for m in ("xpass", "fd"):
        pair = rec["models"][m]["paired"]["R3-A"]
        assert pair["brier_diff_hi"] == 0 and pair["cal_err_diff_hi"] == 0
        assert rec["models"][m]["passed"] is True
    assert rec["passed"] is True


@pytest.mark.parametrize("key", ["pbp_2026", "games", "shipped_xpass", "shipped_fd", "prereg"])
def test_run_refuses_any_one_input_other_than_the_registered(tmp_path, monkeypatch, key):
    monkeypatch.delenv("NFL_XGB_DEVICE", raising=False)
    monkeypatch.setattr(G, "_prior_looks", lambda: [])
    monkeypatch.setattr(G, "_code_state", lambda: dict(CLEAN))
    monkeypatch.setattr(G, "_claim_remote", _reserve())
    out = tmp_path / "models"
    out.mkdir()
    paths = {
        "pbp_2026": tmp_path / "pbp.parquet",
        "games": out / G.GAMES,
        "shipped_xpass": tmp_path / "x.ubj",
        "shipped_fd": tmp_path / "f.ubj",
        "prereg": out / G.PREREG,
    }
    for k, p in paths.items():
        p.write_text(json.dumps({"game_ids": []}) if k == "games" else k, encoding="utf-8")
    args = (paths["pbp_2026"], paths["shipped_xpass"], paths["shipped_fd"], out, tmp_path / "art")
    registered = G._inputs(paths["pbp_2026"], {"xpass": args[1], "fd": args[2]}, out)
    monkeypatch.setattr(G, "_expected", lambda: registered)
    paths[key].write_text(paths[key].read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert G.run_r3(*args) == 2
    assert not (out / G.GATE).exists()  # a refused run claims nothing


def test_run_refuses_a_gpu_device_before_claiming(synthetic, monkeypatch):
    kwargs, out_dir, _ = synthetic
    monkeypatch.setenv("NFL_XGB_DEVICE", "cuda")
    assert G.run_r3(**kwargs) == 2
    assert not (out_dir / G.GATE).exists() and G._claim_remote.calls == []


def test_run_refuses_a_look_already_taken_on_another_ref(synthetic, monkeypatch):
    kwargs, out_dir, _ = synthetic
    monkeypatch.setattr(G, "_prior_looks", lambda: ["a" * 40])
    assert G.run_r3(**kwargs) == 2
    assert not (out_dir / G.GATE).exists() and G._claim_remote.calls == []


def test_an_unreadable_origin_refuses_without_consuming(synthetic, monkeypatch):
    import subprocess

    kwargs, out_dir, _ = synthetic

    def offline():
        raise subprocess.CalledProcessError(128, "git fetch")

    monkeypatch.setattr(G, "_prior_looks", offline)
    assert G.run_r3(**kwargs) == 2
    assert not (out_dir / G.GATE).exists() and G._claim_remote.calls == []


def test_an_environment_off_the_lock_is_refused(synthetic, monkeypatch):
    kwargs, out_dir, _ = synthetic
    monkeypatch.setattr(G, "_code_state", lambda: {**CLEAN, "environment_off_lock": ["polars"]})
    assert G.run_r3(**kwargs) == 2
    assert not (out_dir / G.GATE).exists() and G._claim_remote.calls == []


@pytest.mark.parametrize(
    "code",
    [
        {"head": None, "dirty": None},
        {"head": "c0ffee", "dirty": True},
    ],
)
def test_run_refuses_an_uncommitted_or_dirty_checkout(synthetic, monkeypatch, code):
    kwargs, out_dir, _ = synthetic
    monkeypatch.setattr(G, "_code_state", lambda: {**CLEAN, **code})
    assert G.run_r3(**kwargs) == 2
    assert not (out_dir / G.GATE).exists() and G._claim_remote.calls == []


def test_a_look_reserved_by_another_checkout_is_refused(synthetic, monkeypatch):
    """Both checkouts passed _prior_looks; the tag push decides, and the loser claims nothing here."""
    kwargs, out_dir, _ = synthetic
    monkeypatch.setattr(G, "_claim_remote", _reserve(won=False))
    assert G.run_r3(**kwargs) == 2
    assert not (out_dir / G.GATE).exists() and G._claim_remote.calls == ["c0ffee"]


def test_the_look_is_claimed_before_the_fit(synthetic, monkeypatch):
    kwargs, out_dir, _ = synthetic

    def boom(model, train, artifact_dir):
        raise RuntimeError("died fitting")

    monkeypatch.setattr(G, "_fit", boom)
    with pytest.raises(RuntimeError):
        G.run_r3(**kwargs)
    assert _rec(out_dir)["status"] == "fitting"
    assert G.run_r3(**kwargs) == 2  # an interrupted look is still the look


@pytest.mark.parametrize("bad", ["seasons", "frozen_game"])
def test_a_training_frame_off_the_registration_is_refused(synthetic, monkeypatch, bad):
    kwargs, _, games = synthetic
    if bad == "seasons":
        monkeypatch.setattr(G, "_training_frame", lambda m, s: _train(m, tuple(s)[:-1]))
        match = "trains on"
    else:
        monkeypatch.setattr(
            G,
            "_training_frame",
            lambda m, s: pl.concat([_train(m, s), _frame(m, games[:1], 4, tuple(s)).drop("week")]),
        )
        match = "frozen 2026 games"
    with pytest.raises(AssertionError, match=match):
        G.run_r3(**kwargs)


def test_fits_and_stage_gate_are_recorded_before_a_2026_row_is_read(synthetic, monkeypatch):
    kwargs, out_dir, _ = synthetic

    def boom(path):
        raise RuntimeError("died reading 2026")

    monkeypatch.setattr(G, "_read_2026", boom)
    with pytest.raises(RuntimeError):
        G.run_r3(**kwargs)
    rec = _rec(out_dir)
    assert rec["status"] == "started"
    assert set(rec["models"]) == {"xpass", "fd"}
    assert all(len(r["candidate_sha256"]) == 64 for r in rec["models"].values())
    assert G.run_r3(**kwargs) == 2  # an interrupted look is still the look


def test_a_failed_stage_gate_or_a_missing_game_does_not_pass(synthetic, monkeypatch):
    kwargs, out_dir, games = synthetic
    monkeypatch.setattr(
        G, "_stage_gate", lambda m, b, h: {"correlation": 0.98, "gate_pass": m == "fd"}
    )
    monkeypatch.setattr(
        G, "_frame", lambda m, pbp, keep: _frame(m, games[:-1] if m == "fd" else games, 3)
    )
    assert G.run_r3(**kwargs) == 3
    rec = _rec(out_dir)
    assert rec["models"]["xpass"]["passed"] is False  # stage gate
    assert rec["models"]["fd"]["missing_games"] == [games[-1]]
    assert rec["models"]["fd"]["passed"] is False  # completeness
    assert rec["passed"] is False


def test_a_game_missing_from_one_frame_fails_both_models(synthetic, monkeypatch):
    """Section 4: every frozen game in both frames, or nothing passes; xpass included."""
    kwargs, out_dir, games = synthetic
    shipped = {"xpass": kwargs["shipped_xpass"], "fd": kwargs["shipped_fd"]}

    def same(
        model, train, artifact_dir
    ):  # identical arms: non-inferiority holds, so only completeness fails
        b = xgb.Booster()
        b.load_model(str(shipped[model]))
        b.save_model(str(artifact_dir / G.MODEL_FILES[model]))
        return b

    monkeypatch.setattr(G, "_fit", same)
    monkeypatch.setattr(
        G, "_frame", lambda m, pbp, keep: _frame(m, games[:-1] if m == "fd" else games, 3)
    )
    assert G.run_r3(**kwargs) == 3
    rec = _rec(out_dir)
    assert rec["complete"] is False
    assert rec["models"]["xpass"]["non_inferior"] is True
    assert rec["models"]["xpass"]["passed"] is False
    assert rec["models"]["fd"]["passed"] is False


def test_saturated_predictions_give_a_finite_log_loss():
    class Sure:
        def predict(self, dmat):
            return np.array([1.0, 0.0, 1.0], dtype=np.float32)

    frame = (
        _frame("xpass", ["g"], 5).head(3).with_columns(pl.Series("label", [1, 0, 0]).cast(pl.Int32))
    )
    _, _, stats = G._score("xpass", Sure(), frame)
    assert np.isfinite(stats["logloss"])


# --- the reservation itself, against a real bare repo -----------------------------------------------


def _clones(tmp_path, n=2):
    import subprocess

    def git(cwd, *a):
        return subprocess.run(
            ["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True
        ).stdout.strip()

    bare = tmp_path / "nfl-data.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(bare), str(seed)], check=True, capture_output=True)
    for k, v in (
        ("user.email", "t@example.invalid"),
        ("user.name", "t"),
        ("commit.gpgsign", "false"),
        ("core.hooksPath", "/dev/null"),
    ):
        git(seed, "config", k, v)
    (seed / "f").write_text("x", encoding="utf-8")
    git(seed, "add", "f")
    git(seed, "commit", "-q", "-m", "seed")
    git(seed, "push", "-q", "origin", "HEAD:main")
    clones = []
    for i in range(n):
        c = tmp_path / f"c{i}"
        subprocess.run(["git", "clone", "-q", str(bare), str(c)], check=True, capture_output=True)
        for k, v in (
            ("user.email", "t@example.invalid"),
            ("user.name", "t"),
            ("tag.gpgsign", "false"),
            ("core.hooksPath", "/dev/null"),
        ):
            git(c, "config", k, v)
        clones.append(c)
    return bare, clones, git(clones[0], "rev-parse", "HEAD"), git


def test_two_checkouts_at_the_same_head_cannot_both_reserve_the_look(tmp_path, monkeypatch):
    """The race the plain tag push lost: same HEAD, both past _prior_looks. Exactly one wins."""
    bare, (a, b), head, git = _clones(tmp_path)
    monkeypatch.setattr(G, "REGISTRY_URL", re.compile(".*"))
    monkeypatch.setattr(G, "_ROOT", a)
    assert G._claim_remote(head) is True
    won_obj = G._remote_tag()
    monkeypatch.setattr(G, "_ROOT", b)
    assert G._claim_remote(head) is False
    assert G._remote_tag() == won_obj  # the winner's object stands
    assert git(b, "tag", "-l", G.LOOK_TAG) == ""  # the loser keeps no local tag


def test_a_fork_origin_cannot_reserve(tmp_path, monkeypatch):
    bare, (a,), head, git = _clones(tmp_path, n=1)
    monkeypatch.setattr(
        G, "_ROOT", a
    )  # REGISTRY_URL stays github.com/sportsdataverse/nfl-data; origin is a local path
    assert G._claim_remote(head) is False
    assert git(a, "ls-remote", "origin", f"refs/tags/{G.LOOK_TAG}") == ""


def test_a_push_origin_cannot_confirm_keeps_the_local_tag(tmp_path, monkeypatch):
    """Origin took the tag but could not be read back: refuse, and keep the proof of whose look it is."""
    bare, (a,), head, git = _clones(tmp_path, n=1)
    monkeypatch.setattr(G, "REGISTRY_URL", re.compile(".*"))
    monkeypatch.setattr(G, "_ROOT", a)
    monkeypatch.setattr(G, "_remote_tag", lambda: "")
    assert G._claim_remote(head) is False
    ref = f"refs/tags/{G.LOOK_TAG}"
    assert git(a, "ls-remote", "origin", ref).split()[0] == git(a, "rev-parse", ref)


@pytest.mark.parametrize("written", ["xpass_model.ubj", "fd_model.ubj", "fd_train_frame.parquet"])
def test_an_input_this_run_would_overwrite_is_refused(synthetic, written):
    """The hash check passes (the bytes are still registered), but a fit would replace them before scoring."""
    kwargs, out_dir, _ = synthetic
    art = kwargs["artifact_dir"]
    art.mkdir()
    (art / written).write_bytes(kwargs["shipped_xpass"].read_bytes())
    assert G.run_r3(**{**kwargs, "shipped_xpass": art / written}) == 2
    assert not (out_dir / G.GATE).exists() and G._claim_remote.calls == []


def test_only_the_registry_repo_on_github_matches():
    for url in (
        "https://github.com/sportsdataverse/nfl-data.git",
        "https://github.com/sportsdataverse/nfl-data",
        "https://user@github.com/sportsdataverse/nfl-data.git",
        "git@github.com:sportsdataverse/nfl-data.git",
        "ssh://git@github.com/sportsdataverse/nfl-data.git",
    ):
        assert G.REGISTRY_URL.fullmatch(url), url
    for url in (
        "/srv/mirrors/sportsdataverse/nfl-data.git",
        "https://github.com/someone/nfl-data.git",
        "https://example.com/sportsdataverse/nfl-data.git",
        "https://github.com/x/sportsdataverse/nfl-data.git",
        "https://github.com.example.com/sportsdataverse/nfl-data.git",
    ):
        assert not G.REGISTRY_URL.fullmatch(url), url


def test_a_push_url_elsewhere_cannot_reserve(tmp_path, monkeypatch):
    bare, (a,), head, git = _clones(tmp_path, n=1)
    git(a, "remote", "set-url", "origin", "https://github.com/sportsdataverse/nfl-data.git")
    git(a, "remote", "set-url", "--push", "origin", str(bare))
    monkeypatch.setattr(G, "_ROOT", a)
    assert G._claim_remote(head) is False  # refused on the URL alone: no network, no tag
    assert git(a, "tag", "-l", G.LOOK_TAG) == ""
