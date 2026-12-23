"""nfl_model_publish.seasons: three formats per season, sha-skip uploads, parquet last (real 2024 games)."""

import gzip
import shutil
from pathlib import Path

import polars as pl
import pytest
from nfl_model_publish import seasons

FIXTURE = Path(__file__).parents[1] / "fixtures" / "model_pbp" / "model_pbp_2024.parquet"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("seasons")
    pq = d / "in" / "model_pbp_2024.parquet"
    pq.parent.mkdir()
    shutil.copyfile(FIXTURE, pq)
    return pq, seasons.build_season(pq, d / "work")


def test_both_datasets_in_three_formats_parquet_last(built):
    _, out = built
    assert {ds: [p.name for p in paths] for ds, paths in out.items()} == {
        "model_pbp": ["model_pbp_2024.rds", "model_pbp_2024.csv.gz", "model_pbp_2024.parquet"],
        "pbp_train": [
            "nfl_pbp_train_2024.rds",
            "nfl_pbp_train_2024.csv.gz",
            "nfl_pbp_train_2024.parquet",
        ],
    }
    for rds, csv, pq in out.values():
        assert rds.read_bytes()[:2] == b"\x1f\x8b"  # gzip-compressed RDS
        with gzip.open(csv) as fh:
            c = pl.read_csv(fh, infer_schema_length=0)
        p = pl.read_parquet(pq)
        assert c.columns == p.columns and c.height == p.height > 0


def test_model_pbp_parquet_is_the_builders_bytes(built):
    src, out = built
    assert out["model_pbp"][-1].read_bytes() == src.read_bytes()


def test_training_frame_carries_the_build_stamp(built):
    src, out = built
    meta = pl.read_parquet_metadata(out["pbp_train"][-1])
    assert meta["processing_version"] == pl.read_parquet_metadata(src)["processing_version"]
    assert meta["dataset"] == "nfl_pbp_train"
    from model_training.play_level.label import TRAINING_FRAME_REV

    assert meta["training_frame_rev"] == str(TRAINING_FRAME_REV)
    assert {"wp_label", "next_score_class", "era4"} <= set(
        pl.read_parquet_schema(out["pbp_train"][-1])
    )


def test_training_frame_writes_nflverse_nulls(built):
    src, out = built
    t = pl.read_parquet(out["pbp_train"][-1])
    # the fixture's own model_pbp has both, or this would pass without the restatement
    raw, snap = pl.read_parquet(src), pl.col("down").is_not_null() & pl.col("play_type").is_not_null()
    assert raw.filter(snap)["yards_gained"].null_count() > 0
    assert raw.filter(pl.col("posteam").is_null())["score_differential"].drop_nulls().len() > 0
    assert t.filter(snap)["yards_gained"].null_count() == 0
    assert t.filter(pl.col("posteam").is_null())["score_differential"].drop_nulls().len() == 0


def test_json_cells_flattens_nested_columns():
    df = pl.DataFrame({"a": [1, 2], "b": [[{"x": 1}], None]})
    got = seasons.json_cells(df)
    assert got.schema["b"] == pl.Utf8 and got["b"].to_list() == ['[{"x":1}]', None]
    assert got["a"].to_list() == [1, 2]


def _remote(files, stale=()):
    return {f.name: ("sha256:old" if f.name in stale else seasons.sha256(f)) for f in files}


def _missing(files, name):
    return {k: v for k, v in _remote(files).items() if k != name}


def test_plan_compares_every_file_and_sends_the_parquet_last(built):
    _, out = built
    files = out["pbp_train"]
    rds, csv, pq = files
    assert seasons.plan(files, _remote(files)) == []
    # a stale sibling behind a current parquet (another writer of the tag) still goes, parquet after
    assert seasons.plan(files, _remote(files, stale={rds.name})) == [rds, pq]
    assert seasons.plan(files, _missing(files, csv.name)) == [csv, pq]
    assert seasons.plan(files, _remote(files, stale={pq.name})) == [pq]
    assert seasons.plan(files, {}) == [rds, csv, pq]


def test_every_format_is_byte_stable_across_writes(built, tmp_path):
    src, out = built
    again = seasons.build_season(src, tmp_path / "again")
    for ds, paths in out.items():
        assert [seasons.sha256(p) for p in paths] == [seasons.sha256(p) for p in again[ds]], ds


def test_training_frame_keeps_model_pbp_id_dtypes(built):
    src, out = built
    a, b = pl.read_parquet_schema(src), pl.read_parquet_schema(out["pbp_train"][-1])
    assert b["play_id"] == a["play_id"] == pl.Int64
    assert b["down"] == pl.Float64  # a feature keeps the dtype the fit sees


def test_publish_uploads_only_changes_parquet_last_then_stamps(built):
    _, out = built
    calls = []
    remote = {
        **_remote(out["model_pbp"]),
        **_missing(out["pbp_train"], "nfl_pbp_train_2024.csv.gz"),
    }
    done = seasons.publish(list(out.values()), run=calls.append, digests=lambda t, r: remote)
    uploads = [c[3].split("\\")[-1].split("/")[-1] for c in calls if c[:2] == ["release", "upload"]]
    assert uploads[:2] == ["nfl_pbp_train_2024.csv.gz", "nfl_pbp_train_2024.parquet"]
    assert any(u.startswith("timestamp.") for u in uploads[2:])  # sidecars after the data
    assert len(done["skipped"]) == 4


def test_dry_run_reads_the_release_but_never_writes(built):
    _, out = built

    def boom(_args):
        raise AssertionError("dry run must not call gh")

    done = seasons.publish(list(out.values()), dry_run=True, run=boom, digests=lambda t, r: {})
    assert len(done["uploaded"]) == 6
