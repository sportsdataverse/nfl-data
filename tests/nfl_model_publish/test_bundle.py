"""nfl_model_publish.bundle: the nfl_model_artifacts bundle, staged from real boosters (sdv-py's bundled ones)."""

import json
import shutil
from importlib.resources import files
from pathlib import Path

import pytest
from nfl_model_publish import bundle
from nfl_model_publish.seasons import sha256

SDV_MODELS = Path(str(files("sportsdataverse") / "nfl" / "models"))


@pytest.fixture()
def sources(tmp_path):
    play, decision = tmp_path / "models", tmp_path / "out"
    play.mkdir()
    decision.mkdir()
    shutil.copyfile(SDV_MODELS / "wp_naive.ubj", play / "wp_naive.ubj")
    (play / "wp_naive.json").write_text('{"model_type": "wp_naive"}', encoding="utf-8")
    for name in ("fg_model.ubj", "two_pt_model.ubj", "punt_data.parquet"):
        shutil.copyfile(SDV_MODELS / name, decision / name)
    return play, decision, tmp_path / "stage"


STAGED = {"wp_naive.ubj", "fg_model.ubj", "two_pt_model.ubj", "punt_data.parquet"}


def _published():
    """A published MANIFEST covering every model this test run does not train."""
    names = [n for ns in bundle.bundle_models().values() for n in ns if n not in STAGED]
    return {"assets": {n: {"sha256": "p", "bytes": 1} for n in names}}


def test_every_manifest_model_is_in_the_bundle():
    names = [a for arts in bundle.bundle_models().values() for a in arts]
    for want in (
        "ep_model.ubj",
        "wp_spread.ubj",
        "wp_naive.ubj",
        "cp_model.ubj",
        "xyac_model.ubj",
        "xpass_model.ubj",
        "fd_model.ubj",
        "wp_model.ubj",
        "fg_model.ubj",
        "two_pt_model.ubj",
        "punt_data.parquet",
    ):
        assert want in names


def test_stage_writes_models_cards_and_a_manifest_read_from_the_files(sources):
    play, decision, stage = sources
    staged, missing = bundle.stage_bundle(play, decision, stage, _published())
    names = [f.name for f in staged]
    assert names[-1] == "MANIFEST.json"
    assert {
        "wp_naive.ubj",
        "wp_naive.card.json",
        "fg_model.ubj",
        "fg_model.card.json",
        "two_pt_model.ubj",
        "two_pt_model.card.json",
        "punt_data.parquet",
    } == set(names[:-1])
    assert "ep_model.ubj" in missing and "fd_model.ubj" in missing
    m = json.loads((stage / "MANIFEST.json").read_text(encoding="utf-8"))
    assert m["bundle"] == "nfl_model_artifacts"
    assert m["ep_class_contract"]["point_values"] == [7.0, -7.0, 3.0, -3.0, 2.0, -2.0, 0.0]
    for f in staged[:-1]:
        assert m["assets"][f.name] == {
            **m["assets"][f.name],
            "sha256": sha256(f)[7:],
            "bytes": f.stat().st_size,
        }
    fg = m["assets"]["fg_model.ubj"]
    assert fg["card"] == "fg_model.card.json" and fg["n_features"] == len(fg["features"]) > 0
    assert "card" not in m["assets"]["punt_data.parquet"]
    # the trainer's card ships as is; a decision model's is derived and says so
    assert (stage / "wp_naive.card.json").read_text(
        encoding="utf-8"
    ) == '{"model_type": "wp_naive"}'
    derived = json.loads((stage / "fg_model.card.json").read_text(encoding="utf-8"))
    assert (
        "derived from the booster" in derived["card_source"]
        and derived["features"] == fg["features"]
    )


def test_restaging_an_unchanged_bundle_keeps_the_manifest_bytes(sources):
    play, decision, stage = sources
    bundle.stage_bundle(play, decision, stage, _published())
    prior = json.loads((stage / "MANIFEST.json").read_text(encoding="utf-8"))
    prior |= {"generated": "2000-01-01", "model_version": "2000.01.01"}
    bundle.stage_bundle(play, decision, stage, prior)
    again = json.loads((stage / "MANIFEST.json").read_text(encoding="utf-8"))
    assert again["generated"] == "2000-01-01"
    # an asset kept from the prior manifest (not staged this run) survives; a dropped model does not
    prior["assets"]["ep_model.ubj"] = {"sha256": "x", "bytes": 1}
    prior["assets"]["retired_model.ubj"] = {"sha256": "y", "bytes": 2}
    bundle.stage_bundle(play, decision, stage, prior)
    m = json.loads((stage / "MANIFEST.json").read_text(encoding="utf-8"))
    assert m["assets"]["ep_model.ubj"] == {"sha256": "x", "bytes": 1}
    assert "retired_model.ubj" not in m["assets"]


def test_a_model_in_neither_the_run_nor_the_published_manifest_fails(sources):
    play, decision, stage = sources
    with pytest.raises(FileNotFoundError, match="ep_model.ubj"):
        bundle.stage_bundle(play, decision, stage)


def test_publish_uploads_only_what_moved_manifest_last(sources):
    play, decision, stage = sources
    staged, _ = bundle.stage_bundle(play, decision, stage, _published())
    remote = {f.name: sha256(f) for f in staged if f.name != "fg_model.ubj"}
    remote["MANIFEST.json"] = "sha256:old"
    calls = []
    moved = bundle.publish_bundle(staged, run=calls.append, digests=lambda t, r: remote)
    assert moved == ["fg_model.ubj", "MANIFEST.json"]
    uploads = [Path(c[3]).name for c in calls if c[:2] == ["release", "upload"]]
    assert uploads[:2] == ["fg_model.ubj", "MANIFEST.json"]


def test_publish_dry_run_and_missing_release(sources):
    play, decision, stage = sources
    staged, _ = bundle.stage_bundle(play, decision, stage, _published())

    def boom(_args):
        raise AssertionError("dry run must not call gh")

    # a dry run against a missing release reports, never writes
    assert len(bundle.publish_bundle(staged, dry_run=True, run=boom, digests=lambda t, r: None)) == len(staged)
    calls = []
    bundle.publish_bundle(staged, run=calls.append, digests=lambda t, r: None)
    assert calls[0][:2] == ["release", "create"]
    assert [Path(c[3]).name for c in calls[1 : len(staged) + 1]] == [f.name for f in staged]


def test_an_unchanged_bundle_still_repairs_a_missing_stamp(sources):
    play, decision, stage = sources
    staged, _ = bundle.stage_bundle(play, decision, stage, _published())
    current = {f.name: sha256(f) for f in staged}
    calls = []
    assert bundle.publish_bundle(staged, run=calls.append, digests=lambda t, r: current) == []
    assert any(Path(c[3]).name.startswith("timestamp.") for c in calls)  # stamp only, no data
    calls.clear()
    bundle.publish_bundle(staged, run=calls.append, digests=lambda t, r: {**current, "timestamp.json": "x"})
    assert calls == []  # complete and unchanged: nothing at all


def test_a_card_from_another_run_is_refused(sources):
    play, decision, stage = sources
    (play / "wp_naive.json").write_text('{"features": ["not", "these"]}', encoding="utf-8")
    with pytest.raises(ValueError, match="stale card"):
        bundle.stage_bundle(play, decision, stage, _published())
