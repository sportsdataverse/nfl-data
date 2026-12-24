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
    (play / "wp_naive.json").write_text(_card(play / "wp_naive.ubj"), encoding="utf-8")
    for name in ("fg_model.ubj", "two_pt_model.ubj", "punt_data.parquet"):
        shutil.copyfile(SDV_MODELS / name, decision / name)
    return play, decision, tmp_path / "stage"


STAGED = {"wp_naive.ubj", "fg_model.ubj", "two_pt_model.ubj", "punt_data.parquet"}


def _card(booster: Path) -> str:
    """A trainer card for ``booster``: it records the booster's sha256, as every trainer's does."""
    return json.dumps({"model_type": booster.stem, "booster_sha256": sha256(booster)[7:]})


def _published():
    """A published MANIFEST covering every model this test run does not train."""
    names = [n for ns in bundle.bundle_models().values() for n in ns if n not in STAGED]
    return {"assets": {n: {"sha256": "p", "bytes": 1} for n in names}}


def _all_published():
    """A published MANIFEST covering every model."""
    names = [n for ns in bundle.bundle_models().values() for n in ns]
    return {"assets": {n: {"sha256": "p", "bytes": 1} for n in names}}


def _tag(staged, *, stale=()):
    """The release's digests: the published (kept) assets as they are, plus ``staged`` files."""
    remote = {n: "sha256:p" for n in _published()["assets"]}
    remote |= {f.name: ("sha256:old" if f.name in stale else sha256(f)) for f in staged}
    return remote


@pytest.fixture()
def full_sources(tmp_path, monkeypatch):
    """Every bundle model present, as real boosters: sdv-py's where it ships one, else its two_pt booster.

    Their cards carry no gate stamp, so the EP gate check is off here; the check_gated tests cover it.
    """
    monkeypatch.setattr(bundle, "_gated", dict)
    monkeypatch.setattr(bundle, "_registered", dict)  # synthetic boosters: the wp sha check is tested below
    play, decision = tmp_path / "models", tmp_path / "out"
    for suite, d in (("play_level", play), ("decision_models", decision)):
        d.mkdir()
        for name in bundle.bundle_models()[suite]:
            src = SDV_MODELS / name
            shutil.copyfile(src if src.is_file() else SDV_MODELS / "two_pt_model.ubj", d / name)
    return play, decision, tmp_path / "stage"


def _stamped(spec, **gate):
    """A card whose gate stamp is a pass of today's gate on ``spec``'s window, with ``gate`` overriding it."""
    from model_training.play_level.validate import (
        EP_ORACLE_PIN_SHA256,
        EP_ORACLE_SHA256,
        ep_gate_ceilings,
    )

    stamp = {"verdict": "PASS", "seasons": {str(s): {} for s in spec["gate_seasons"]},
             "oracle_sha256": EP_ORACLE_SHA256, "oracle_pin_sha256": EP_ORACLE_PIN_SHA256,
             "ceilings": ep_gate_ceilings()}
    return {"training_seasons": spec["training_seasons"], "gate": stamp | gate}


def test_check_gated_wants_a_pass_of_todays_gate():
    spec = bundle._gated()["ep_model.ubj"]
    bundle.check_gated("ep_model.ubj", _stamped(spec), spec)
    for card in (
        None, {}, _stamped(spec, verdict="FAIL"), _stamped(spec, seasons={"2023": {}}),
        _stamped(spec, oracle_pin_sha256="another"), _stamped(spec, oracle_sha256="another"),
        _stamped(spec, ceilings={}),
        {**_stamped(spec), "training_seasons": [2018, 2019]},
    ):
        with pytest.raises(ValueError, match="no passing gate stamp"):
            bundle.check_gated("ep_model.ubj", card, spec)


def test_ep_ships_only_with_a_passing_gate_stamp(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "_registered", dict)  # the stamp alone: registration is tested below
    assert set(bundle._gated()) == {"ep_model.ubj"}
    spec = bundle._gated()["ep_model.ubj"]
    play, decision = tmp_path / "models", tmp_path / "out"
    play.mkdir()
    decision.mkdir()
    ep = play / "ep_model.ubj"
    shutil.copyfile(SDV_MODELS / "wp_naive.ubj", ep)  # any booster: its card's stamp decides, not its sha
    prior = {"assets": {n: {"sha256": "p", "bytes": 1} for ns in bundle.bundle_models().values() for n in ns}}
    card = {"model_type": "ep_model", "booster_sha256": sha256(ep)[7:]}
    with pytest.raises(ValueError, match="no passing gate stamp"):  # no trainer card
        bundle.stage_bundle(play, decision, tmp_path / "s1", prior=prior)
    for stamp in ({}, _stamped(spec, verdict="FAIL")):
        (play / "ep_model.json").write_text(json.dumps(card | stamp), encoding="utf-8")
        with pytest.raises(ValueError, match="no passing gate stamp"):
            bundle.stage_bundle(play, decision, tmp_path / "s2", prior=prior)
    (play / "ep_model.json").write_text(json.dumps(card | _stamped(spec)), encoding="utf-8")
    staged, _ = bundle.stage_bundle(play, decision, tmp_path / "s3", prior=prior)
    assert "ep_model.ubj" in {f.name for f in staged}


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
    assert (stage / "wp_naive.card.json").read_text(encoding="utf-8") == _card(play / "wp_naive.ubj")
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
    calls = []
    remote = _tag([f for f in staged if f.name != "fg_model.ubj"], stale={"MANIFEST.json"})
    moved = bundle.publish_bundle(staged, run=calls.append, digests=lambda t, r: remote)
    assert moved == ["fg_model.ubj", "MANIFEST.json"]
    uploads = [Path(c[3]).name for c in calls if c[:2] == ["release", "upload"]]
    assert uploads[:2] == ["fg_model.ubj", "MANIFEST.json"]


def test_a_kept_entry_that_no_longer_matches_the_tag_is_refused(sources):
    play, decision, stage = sources
    staged, _ = bundle.stage_bundle(play, decision, stage, _published())
    remote = _tag(staged) | {"ep_model.ubj": "sha256:replaced-by-another-writer"}
    with pytest.raises(RuntimeError, match="ep_model.ubj"):
        bundle.publish_bundle(staged, dry_run=True, run=None, digests=lambda t, r: remote)


def test_a_run_with_no_model_is_refused(tmp_path):
    (tmp_path / "m").mkdir()
    (tmp_path / "o").mkdir()
    with pytest.raises(FileNotFoundError, match="no model found"):
        bundle.stage_bundle(tmp_path / "m", tmp_path / "o", tmp_path / "stage", _published())


def test_publish_dry_run_and_missing_release(full_sources):
    play, decision, stage = full_sources
    staged, missing = bundle.stage_bundle(play, decision, stage)
    assert missing == []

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
    calls = []
    assert bundle.publish_bundle(staged, run=calls.append, digests=lambda t, r: _tag(staged)) == []
    assert any(Path(c[3]).name.startswith("timestamp.") for c in calls)  # stamp only, no data
    calls.clear()
    stamped = _tag(staged) | {"timestamp.json": "x"}
    bundle.publish_bundle(staged, run=calls.append, digests=lambda t, r: stamped)
    assert calls == []  # complete and unchanged: nothing at all


def test_a_card_from_another_run_is_refused(sources):
    play, decision, stage = sources
    (play / "wp_naive.json").write_text('{"features": ["not", "these"]}', encoding="utf-8")
    with pytest.raises(ValueError, match="stale card"):
        bundle.stage_bundle(play, decision, stage, _published())


def test_the_pipeline_unpacks_stage_artifacts_where_the_bundle_reads_them():
    """upload-artifact roots an artifact at the paths' common ancestor; download must unpack it there,
    or `bundle --models models --decision-out out` (run from nfl-data/python) finds no model."""
    import os

    import yaml

    wf = Path(__file__).parents[2] / ".github" / "workflows" / "nfl_model_pipeline.yml"
    jobs = yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]
    up = next(s for s in jobs["stage"]["steps"] if "upload-artifact" in s.get("uses", ""))
    down = next(s for s in jobs["publish"]["steps"] if "download-artifact" in s.get("uses", ""))
    paths = [p.split("*")[0].rstrip("/") for p in up["with"]["path"].split()]
    root = os.path.commonpath(paths).replace("\\", "/")
    assert down["with"]["path"] == root == "nfl-data"
    publish = next(s for s in jobs["publish"]["steps"] if "nfl_model_publish bundle" in s.get("run", ""))
    assert publish["working-directory"] == "nfl-data/python"


def test_stage_selectors_resolve_as_the_pipeline_matrix_matches_them():
    got = bundle.stage_artifacts(["01", "fg", "nfl_model_11_punt"])
    assert got == ["ep_model.ubj", "fg_model.ubj", "punt_data.parquet"]
    assert bundle.stage_artifacts([]) == [n for ns in bundle.bundle_models().values() for n in ns]
    with pytest.raises(ValueError, match="nope"):
        bundle.stage_artifacts(["01", "nope"])


def test_a_selected_stage_without_its_artifact_fails(sources):
    """ep_model.ubj is in the published MANIFEST, so without the requirement its old entry is kept."""
    play, decision, stage = sources
    bundle.stage_bundle(play, decision, stage, _all_published(), required=["fg_model.ubj"])
    with pytest.raises(FileNotFoundError, match="ep_model.ubj"):
        bundle.stage_bundle(
            play, decision, stage, _all_published(), required=bundle.stage_artifacts(["01", "fg"])
        )


def test_only_the_selected_stages_are_staged(sources):
    """The December retrain left refits that were not chosen in the same folder: --stages 01 must not ship them."""
    play, decision, stage = sources
    files, missing = bundle.stage_bundle(
        play, decision, stage, _all_published(), required=["fg_model.ubj"]
    )
    assert {f.name for f in files if f.suffix in (".ubj", ".parquet")} == {"fg_model.ubj"}
    assert "wp_naive.ubj" in missing and (play / "wp_naive.ubj").is_file()


def test_a_card_written_for_another_booster_is_refused(sources):
    play, decision, stage = sources
    card = play / "wp_naive.json"
    card.write_text(json.dumps({"booster_sha256": sha256(play / "wp_naive.ubj")[7:]}), encoding="utf-8")
    bundle.stage_bundle(play, decision, stage, _published())  # its own booster's card ships
    for stale in ({"booster_sha256": "0" * 64}, {"model_type": "wp_naive"}, {"booster_sha256": None}):
        card.write_text(json.dumps(stale), encoding="utf-8")  # another booster's, or none recorded
        with pytest.raises(ValueError, match="stale card"):
            bundle.stage_bundle(play, decision, stage, _published())


def test_the_bundle_command_requires_the_stages_it_is_given(sources):
    """--stages reaches stage_bundle: ep (stage 01) is not in this run, fg is; omitted, nothing is required."""
    from nfl_model_publish.cli import main

    play, decision, stage = sources
    argv = ["bundle", "--models", str(play), "--decision-out", str(decision), "--stage-dir", str(stage)]
    with pytest.raises(FileNotFoundError, match=r"produced no \['ep_model.ubj'\]"):
        main([*argv, "--stages", "01 fg"])
    with pytest.raises(FileNotFoundError, match="produced no .*ep_model.ubj"):
        main([*argv, "--stages", " "])  # blank = every stage, as the pipeline's selector reads it
    with pytest.raises(FileNotFoundError, match="not staged"):  # omitted: only the bundle-wide check
        main(argv)


def test_a_trainer_card_records_the_booster_it_was_saved_beside(tmp_path):
    import xgboost as xgb
    from model_training.decision_models.trainer import _save

    bst = xgb.Booster()
    bst.load_model(str(SDV_MODELS / "fg_model.ubj"))
    out = tmp_path / "fg_model.ubj"
    _save(bst, out, "fg", bst.feature_names, {"objective": "binary:logistic"}, 10, [2020], "test")
    card = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert card["booster_sha256"] == sha256(out)[7:]


def test_the_publish_job_requires_the_selected_stages():
    import yaml

    wf = Path(__file__).parents[2] / ".github" / "workflows" / "nfl_model_pipeline.yml"
    steps = yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]["publish"]["steps"]
    publish = next(s for s in steps if "nfl_model_publish bundle" in s.get("run", ""))
    assert publish["env"]["STAGES"] == "${{ inputs.stages }}"
    assert '--stages "${STAGES}"' in publish["run"]


def test_the_decision_wp_and_ep_ship_only_as_their_registered_boosters():
    reg = bundle._registered()
    assert reg == {
        "wp_model.ubj": "912dacb9d8c106faac271d600c42d8dc08014561599ee3ed0fc7b66c4b9de21c",
        "ep_model.ubj": "5fa5abcbc4cde77adb8bafdf6679e0172f10e6762629d59a7d290e40fc7f7521",  # kept over the refit
    }
    with pytest.raises(ValueError, match="only through a registration"):  # the December refit
        bundle.check_registered("ep_model.ubj", "93d409a1221989363538e1908dfc4a87d25ae857d7c5a9d6cc06ab7b900854a9", reg)
    bundle.check_registered("wp_model.ubj", reg["wp_model.ubj"], reg)
    bundle.check_registered("fd_model.ubj", "anything", reg)  # not registered: not checked here
    with pytest.raises(ValueError, match="only through a registration"):
        bundle.check_registered("wp_model.ubj", "0" * 64, reg)


def test_stage_bundle_refuses_a_decision_wp_that_is_not_the_registered_booster(full_sources, monkeypatch):
    play, decision, out = full_sources
    monkeypatch.setattr(bundle, "_registered", lambda: {"wp_model.ubj": "0" * 64})
    with pytest.raises(ValueError, match="only through a registration"):
        bundle.stage_bundle(play, decision, out, required=("wp_model.ubj",))


def test_an_unregistered_decision_wp_not_trained_this_run_is_left_out(full_sources, monkeypatch, capsys):
    play, decision, out = full_sources
    monkeypatch.setattr(bundle, "_registered", lambda: {"wp_model.ubj": "0" * 64})
    prior_wp = {"sha256": "0" * 64, "bytes": 1, "card": "wp_model.card.json"}
    prior = {"assets": {"wp_model.ubj": prior_wp, "wp_model.card.json": {"sha256": "1" * 64, "bytes": 1}}}
    staged, _ = bundle.stage_bundle(play, decision, out, prior=prior)
    assert "wp_model.ubj" not in {s.name for s in staged} and not (out / "wp_model.ubj").exists()
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["assets"]["wp_model.ubj"] == prior_wp  # the published entry is kept
    assert "not the registered wp_model.ubj" in capsys.readouterr().out


def test_an_unregistered_model_with_no_published_entry_fails_the_bundle(full_sources, monkeypatch):
    """Rebuilding a lost MANIFEST must not drop a model whose release copy is not the registered one."""
    play, decision, out = full_sources
    monkeypatch.setattr(bundle, "_registered", lambda: {"wp_model.ubj": "0" * 64})
    with pytest.raises(FileNotFoundError, match="wp_model.ubj"):
        bundle.stage_bundle(play, decision, out)
    assert not (out / "MANIFEST.json").exists()
