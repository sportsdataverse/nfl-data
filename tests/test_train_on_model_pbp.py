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


def test_a_staged_file_with_another_season_is_refused(staged):
    (staged / "model_pbp_2023.parquet").write_bytes((staged / "model_pbp_2024.parquet").read_bytes())
    with pytest.raises(ValueError, match=r"for 2023 holds season\(s\) \[2024\]"):
        ingest.load_sdv_pbp([2023, 2024], validate=False)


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


@pytest.mark.parametrize("argv,trains_on", [(["--source", "sdv"], "sdv"), ([], "nflverse")])
def test_stage_01_downloads_every_season_its_gate_reads(argv, trains_on, monkeypatch):
    import nfl_model_01_ep
    from model_training import _stage
    from model_training.play_level import constants, pipeline, validate

    fit, got = {}, set()

    def run_ep_pipeline(seasons, *, source, **_):
        fit["source"] = source
        got.update(pipeline._ep_training_seasons(seasons) if source == "nflverse" else ())

    monkeypatch.setattr(_stage, "run_stage", lambda *, train, **_: train() and 0)
    monkeypatch.setattr(pipeline, "run_ep_pipeline", run_ep_pipeline)
    monkeypatch.setattr(pipeline, "_download_pbp", lambda seasons, _: got.update(seasons))
    monkeypatch.setattr(validate, "run_ep_gate", lambda *_, **__: {"gate_pass": True})
    monkeypatch.setattr(validate, "stamp_ep_card", lambda *_: {"verdict": "PASS"})
    nfl_model_01_ep.main(["--download", *argv])
    assert fit["source"] == trains_on
    assert got >= {*constants.EP_GATE_SEASONS, *constants.EP_ERA_SEASONS}


@pytest.mark.parametrize("n", ["01_ep", "02_wp_spread", "03_wp_naive", "04_cp", "06_xpass", "07_fd", "08_two_pt", "09_fg", "10_wp", "11_punt"])
def test_each_stage_hands_its_source_on(n):
    code = (Path(__file__).parents[1] / "python" / f"nfl_model_{n}.py").read_text(encoding="utf-8")
    assert code.count("args.source") >= 2  # the fit and the fingerprint


def test_a_build_from_before_the_parser_fix_is_refused(tmp_path, monkeypatch):
    d = pl.DataFrame({"season": [2024, 2024], "incomplete_pass": [1, 0], "yards_gained": [None, 4]})
    with pytest.raises(ValueError, match="predates sportsdataverse-py#1837"):
        ingest.check_parser_nulls(d, 2024)
    # an untimed row or a no_play keeps the null nflverse writes there
    ingest.check_parser_nulls(d.with_columns(incomplete_pass=pl.lit(0)), 2024)
    d.write_parquet(tmp_path / "model_pbp_2024.parquet")
    monkeypatch.setenv(ingest.SDV_PBP_DIR_ENV, str(tmp_path))
    with pytest.raises(ValueError, match="predates"):
        ingest.load_sdv_pbp([2024], validate=False)


def test_other_staged_files_are_another_fingerprint(tmp_path, monkeypatch):
    from model_training import _stage

    seen = []
    monkeypatch.setattr(_stage.fp, "compute", lambda suite, config: seen.append(config) or "x")
    monkeypatch.setattr(_stage.fp, "should_skip", lambda *a: True)
    monkeypatch.setenv(ingest.SDV_PBP_DIR_ENV, str(tmp_path))
    for content in (b"a", b"bb"):  # the same folder, rebuilt
        (tmp_path / "model_pbp_2024.parquet").write_bytes(content)
        for source in ("sdv", "nflverse"):
            _stage.run_stage(name="m", suite="play_level", config={"source": source}, artifacts=[tmp_path / "m"], train=dict)
    assert seen[0] != seen[2] and seen[1] == seen[3] == {"source": "nflverse"}
