"""Every trainer can fit on our own ``nfl_model_pbp``, published or staged (``NFL_SDV_PBP_DIR``)."""

from pathlib import Path

import polars as pl
import pytest
from model_training._stage import decision_parser, play_level_parser
from model_training.decision_models import ingest as decision_ingest
from model_training.play_level import ingest, pipeline


@pytest.fixture
def staged(tmp_path, monkeypatch):
    for s in (2023, 2024):
        pl.DataFrame({"play_id": [1], "season": [s], "down": [s - 2020]}).write_parquet(
            tmp_path / f"model_pbp_{s}.parquet"
        )
    monkeypatch.setenv(ingest.SDV_PBP_DIR_ENV, str(tmp_path))
    return tmp_path


def test_staged_files_replace_the_release_and_keep_nflverse_dtypes(staged, monkeypatch):
    import sportsdataverse.nfl as nfl

    monkeypatch.setattr(nfl, "load_nfl_pbp", lambda *a, **k: pytest.fail("read the release"))
    for load in (
        lambda s: ingest.load_sdv_pbp(s, validate=False),
        lambda s: decision_ingest.load_training_pbp(s, source="sdv"),
    ):
        out = load([2023, 2024])
        assert out["down"].to_list() == [3.0, 4.0]
        assert out.schema["play_id"] == pl.Float64 and out.schema["season"] == pl.Int32
    with pytest.raises(FileNotFoundError):
        ingest.load_sdv_pbp([2022], validate=False)


def test_an_empty_release_season_fails_the_span(monkeypatch):
    import sportsdataverse.nfl as nfl

    monkeypatch.delenv(ingest.SDV_PBP_DIR_ENV, raising=False)
    monkeypatch.setattr(
        nfl,
        "load_nfl_pbp",
        lambda seasons, source: pl.DataFrame({"season": [] if seasons == [2000] else seasons}),
    )
    with pytest.raises(ValueError, match=r"season\(s\) \[2000\]"):
        ingest.load_sdv_pbp([1999, 2000], validate=False)


@pytest.mark.parametrize("run", ["run_ep_pipeline", "run_wp_pipeline", "run_cp_pipeline"])
def test_each_play_level_pipeline_passes_its_source_on(run, monkeypatch, tmp_path):
    seen = []

    def stop(seasons, data_dir, download, source):
        seen.append(source)
        raise RuntimeError("loaded")

    monkeypatch.setattr(pipeline, "_resolve_pbp", stop)
    kw = {"variant": "naive"} if run == "run_wp_pipeline" else {}
    with pytest.raises(RuntimeError, match="loaded"):
        getattr(pipeline, run)([2018, 2019], models_dir=Path(tmp_path), source="sdv", **kw)
    assert seen == ["sdv"]


def test_every_stage_takes_the_source_and_defaults_to_nflverse():
    for parser in (play_level_parser("x"), play_level_parser("x", xyac=True), decision_parser("x")):
        assert parser.parse_args([]).source == "nflverse"
        assert parser.parse_args(["--source", "sdv"]).source == "sdv"


def test_our_nulls_are_restated_the_way_nflverse_writes_them():
    d = pl.DataFrame(
        {
            "desc": ["END GAME", "incomplete", "run", "kickoff"],
            "posteam": [None, "PHI", "PHI", "PHI"],
            "score_differential": [8, 8, -3, 0],
            "down": [None, 3, 1, None],
            "play_type": [None, "pass", "run", "kickoff"],
            "yards_gained": [None, None, 4, None],
        }
    )
    out = ingest.to_nflverse_nulls(d)
    assert out["score_differential"].to_list() == [None, 8, -3, 0]
    assert out["yards_gained"].to_list() == [None, 0, 4, None]
