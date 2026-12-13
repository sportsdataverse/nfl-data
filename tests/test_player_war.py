"""Stage 11 (``nfl_player_war``): its gate, the season skip, the failure path and the publish order."""

from __future__ import annotations

import datetime as dt
from concurrent.futures import Future
from pathlib import Path

import nfl_data_11_player_war as stage
import polars as pl
import pytest
import sportsdataverse.nfl as sdv_nfl
from nfl_model_publish.artifacts import _RELEASE_BODY, PKG_FUNCTION
from sportsdataverse.nfl.nfl_player_war import NFL_PLAYER_WAR_SCHEMA

ROOT = Path(__file__).resolve().parents[1]


def _frame(**over) -> pl.DataFrame:
    row = {c: None for c in NFL_PLAYER_WAR_SCHEMA}
    row.update(season=2015, player_id="00-0001", war=1.5, war_sd=0.4, n_boot=200)
    df = pl.DataFrame(
        [row, {**row, "player_id": "00-0002", "war": -0.2}], schema=NFL_PLAYER_WAR_SCHEMA
    )
    return df.with_columns(
        **{k: pl.lit(v, dtype=NFL_PLAYER_WAR_SCHEMA[k]) for k, v in over.items()}
    )


def _unrated() -> pl.DataFrame:
    """Player 00-0002's position has no replacement-level player: war and its interval null."""
    two = pl.col("player_id") == "00-0002"
    return _frame().with_columns(
        war=pl.when(two).then(None).otherwise(pl.col("war")),
        war_sd=pl.when(two).then(None).otherwise(pl.col("war_sd")),
    )


def test_gate_passes_a_good_season():
    stage.gate(_frame(), 2015, 200, complete=True)
    stage.gate(_frame(war_sd=None, n_boot=0), 2015, 0, complete=True)  # no resamples, no interval
    stage.gate(_frame(n_boot=190), 2015, 200, complete=True)  # sdv-py dropped 10 thin resamples
    stage.gate(_unrated(), 2015, 200, complete=False)  # a part season can leave war null


@pytest.mark.parametrize(
    ("frame", "n_boot", "complete", "message"),
    [
        (_frame(war=None, war_sd=None), 200, False, "no rated player"),
        (_frame(season=2014), 200, True, "seasons [2014]"),
        (_frame(player_id="00-0001"), 200, True, "duplicate player_id"),
        (_frame(war=float("inf")), 200, True, "NaN or infinite war"),
        (_unrated(), 200, True, "1 null war"),  # a full season never leaves war null
        (_frame(n_boot=100), 200, True, "n_boot [100] for 200 asked"),
        (_frame(n_boot=0, war_sd=None), 200, True, "n_boot [0] for 200 asked"),
        (_frame(), 100, True, "n_boot [200] for 100 asked"),
        (_frame(war_sd=None), 200, True, "war_sd missing on a rated player"),
        (_frame().drop("war_upper"), 200, True, "schema"),
    ],
)
def test_gate_stops_a_bad_season(frame, n_boot, complete, message):
    with pytest.raises(ValueError, match=message.replace("[", r"\[").replace("]", r"\]")):
        stage.gate(frame, 2015, n_boot, complete=complete)


def test_current_season_rolls_over_in_march():
    assert stage.current_season(dt.date(2027, 2, 14)) == 2026
    assert stage.current_season(dt.date(2027, 3, 1)) == 2027


def _pbp_dir(tmp_path, season, rows) -> str:
    pl.DataFrame(rows, schema={"season": pl.Int64, "season_type": pl.String}).write_parquet(
        tmp_path / f"model_pbp_{season}.parquet"
    )
    return str(tmp_path)


def test_build_season_skips_a_season_with_no_regular_season_play(monkeypatch, tmp_path):
    # a pre-kickoff build publishes an empty model pbp without sdv-py's columns
    monkeypatch.setattr(sdv_nfl, "nfl_player_war", lambda *a, **k: pytest.fail("fit an empty pbp"))
    assert stage.build_season(2026, _pbp_dir(tmp_path, 2026, []), 200) is None
    pre = _pbp_dir(tmp_path, 2026, [{"season": 2026, "season_type": "PRE"}])
    assert stage.build_season(2026, pre, 200) is None


def test_build_season_gates_what_sdv_py_returns(monkeypatch, tmp_path):
    reg = _pbp_dir(tmp_path, 2015, [{"season": 2015, "season_type": "REG"}])
    monkeypatch.setattr(sdv_nfl, "nfl_player_war", lambda *a, **k: _frame())
    assert stage.build_season(2015, reg, 200).height == 2
    monkeypatch.setattr(sdv_nfl, "nfl_player_war", lambda *a, **k: _frame(n_boot=10))
    with pytest.raises(ValueError, match="n_boot"):
        stage.build_season(2015, reg, 200)
    # an empty result from a season that HAS regular-season play is a failure, not a skip
    monkeypatch.setattr(sdv_nfl, "nfl_player_war", lambda *a, **k: _frame().head(0))
    with pytest.raises(ValueError, match="rated nobody"):
        stage.build_season(2015, reg, 200)


class _InlinePool:
    """Runs each submitted call in this process (a monkeypatched function cannot cross a spawn)."""

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def submit(self, fn, *args):
        fut = Future()
        try:
            fut.set_result(fn(*args))
        except Exception as e:  # noqa: BLE001 -- handed to the caller, as a real pool would
            fut.set_exception(e)
        return fut


def _run_main(monkeypatch, tmp_path, build):
    published = []
    monkeypatch.setattr(stage, "ProcessPoolExecutor", _InlinePool)
    monkeypatch.setattr(stage, "build_season", build)
    monkeypatch.setattr(stage, "_publish", lambda sets, *a: published.append(sets))
    rc = stage.main(["--seasons", "2014:2015", "--out", str(tmp_path), "--publish"])
    return rc, published


def test_main_publishes_what_passed_and_fails_on_the_rest(monkeypatch, tmp_path):
    def build(season, *_):
        if season == 2014:
            raise ValueError("2014: gate")
        return _frame()

    rc, published = _run_main(monkeypatch, tmp_path, build)
    assert rc == 1
    [sets] = published
    assert [f.name for f in sets[0]][-1] == "nfl_player_war_2015.parquet"  # parquet last
    assert not list(tmp_path.rglob("*2014*"))


def test_main_skips_seasons_nobody_plays_in(monkeypatch, tmp_path):
    rc, published = _run_main(monkeypatch, tmp_path, lambda *a: None)
    assert rc == 0 and published == []


def test_seasons_before_air_wpa_are_skipped(monkeypatch):
    monkeypatch.setattr(stage, "build_season", lambda *a: pytest.fail("built a pre-2006 season"))
    assert stage.main(["--seasons", "2003:2005"]) == 0


@pytest.mark.parametrize("n_boot", ["1", "-5"])
def test_one_resample_is_refused(n_boot):
    with pytest.raises(SystemExit):
        stage.main(["--seasons", "2015", "--n-boot", n_boot])


def test_manifest_goes_up_after_the_files_and_not_when_they_fail(monkeypatch, tmp_path):
    import nfl_model_publish.artifacts as artifacts
    import nfl_model_publish.pbp_manifest as manifest
    import nfl_model_publish.seasons as seasons

    calls = []
    pq = tmp_path / "nfl_player_war_2015.parquet"
    pq.touch()

    def files(sets, **k):
        calls.append("files")
        return {"uploaded": [], "skipped": []}

    monkeypatch.setattr(seasons, "publish", files)
    monkeypatch.setattr(manifest, "fetch_manifest", lambda *a, **k: pl.DataFrame())
    monkeypatch.setattr(manifest, "upsert", lambda m, parquets: pl.DataFrame({"season": [2015]}))
    monkeypatch.setattr(artifacts, "gh_retry", lambda args, **k: calls.append(args[0:2]))
    stage._publish([[pq]], "o/r", dry_run=False)
    assert calls == ["files", ["release", "upload"]]

    calls.clear()

    def boom(sets, **k):
        raise RuntimeError("upload failed")

    monkeypatch.setattr(seasons, "publish", boom)
    with pytest.raises(RuntimeError):
        stage._publish([[pq]], "o/r", dry_run=False)
    assert calls == []


def test_registered_with_its_tag_and_wired_after_the_pbp_publish():
    assert PKG_FUNCTION[stage.TAG].endswith("nfl_data_11_player_war.py")
    assert "nflWAR" in _RELEASE_BODY[stage.TAG] and "2006" in _RELEASE_BODY[stage.TAG]
    cron = (ROOT / ".github" / "workflows" / "nfl_pbp_cron.yml").read_text()
    at = cron.index("nfl_data_11_player_war")
    step = cron[cron.rindex("- name:", 0, at) : at]
    assert "steps.publish_model_pbp.outcome == 'success'" in step and "%u" in step
