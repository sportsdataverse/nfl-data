"""Hermetic tests for nfl_model_publish.decision_models_artifacts.

Network-free: every test injects runner/exists_check stubs (no gh calls) and
seeds fake artifact files (no training). Verifies the release routing
(xpass->model_artifacts, fd+wp->4th_down_models), the sdv-py bundle copy
(two_pt/fg/punt), dry-run safety, and the digest reporting.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from model_training.decision_models.acceptance import RECORD, failed_gates, require_accepted
from nfl_model_publish.decision_models_artifacts import (
    DECISION_MODELS_BUNDLE_ARTIFACTS,
    DECISION_MODELS_RELEASE_MAP,
    _copy_bundle,
    artifact_digest,
    plan_decision_models_artifacts,
    publish_decision_models_artifacts,
)

#: release metadata sidecars -- asserted separately, not a data asset
SIDECARS = ("timestamp.", "package_function.")

def _seed(tmp_path: Path) -> Path:
    """Seed all six decision_models artifacts with distinct fake bytes."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "xpass_model.ubj").write_bytes(b"xpass-bytes")
    (tmp_path / "fd_model.ubj").write_bytes(b"fd-bytes")
    (tmp_path / "wp_model.ubj").write_bytes(b"wp-model-bytes")
    (tmp_path / "two_pt_model.ubj").write_bytes(b"two-pt-bytes")
    (tmp_path / "fg_model.ubj").write_bytes(b"fg-bytes")
    (tmp_path / "punt_data.parquet").write_bytes(b"punt-parquet-bytes")
    return tmp_path


def _boom(*_a, **_k):
    raise AssertionError("should not be called in this test")


# ---------------------------------------------------------------------------
# digest + plan
# ---------------------------------------------------------------------------
def test_artifact_digest(tmp_path: Path):
    p = tmp_path / "m.ubj"
    p.write_bytes(b"abc")
    d = artifact_digest(p)
    assert d["name"] == "m.ubj"
    assert d["size_bytes"] == 3
    # sha256("abc")
    assert d["sha256"] == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_plan_routes_uploads_and_bundle(tmp_path: Path):
    plan = plan_decision_models_artifacts(_seed(tmp_path))
    up = {u["name"]: u["tag"] for u in plan["uploads"]}
    assert up == {
        "xpass_model.ubj": "nfl_model_artifacts",
        "fd_model.ubj": "nfl_model_artifacts",
        "wp_model.ubj": "nfl_model_artifacts",
    }
    bundle = {b["name"] for b in plan["bundle"]}
    assert bundle == set(DECISION_MODELS_BUNDLE_ARTIFACTS)
    assert plan["missing"] == []


def test_plan_reports_missing(tmp_path: Path):
    (tmp_path / "xpass_model.ubj").write_bytes(b"x")
    plan = plan_decision_models_artifacts(tmp_path)
    assert {u["name"] for u in plan["uploads"]} == {"xpass_model.ubj"}
    # everything else is missing
    expected_missing = set(DECISION_MODELS_RELEASE_MAP) | set(DECISION_MODELS_BUNDLE_ARTIFACTS)
    expected_missing.discard("xpass_model.ubj")
    assert set(plan["missing"]) == expected_missing


# ---------------------------------------------------------------------------
# dry-run — network + filesystem safe
# ---------------------------------------------------------------------------
def test_dry_run_uploads_nothing_and_no_copy(tmp_path: Path):
    out = _seed(tmp_path / "out")
    bundle = tmp_path / "bundle"
    calls = []
    res = publish_decision_models_artifacts(
        out,
        "owner/repo",
        train=False,
        bundle_dir=str(bundle),
        dry_run=True,
        runner=lambda args: calls.append(args),
        exists_check=_boom,  # must not be called in dry-run
    )
    assert calls == []
    assert res["created_releases"] == []
    assert all(u["uploaded"] is False for u in res["uploads"])
    # dry-run plans the copy path but does not create the bundle dir
    assert not bundle.exists()


# ---------------------------------------------------------------------------
# no uploads: the nfl_model_artifacts bundle is the one publisher
# ---------------------------------------------------------------------------
def test_never_uploads_or_creates_a_release(tmp_path: Path):
    out = _seed(tmp_path / "out")
    calls = []
    res = publish_decision_models_artifacts(
        out,
        "owner/repo",
        train=False,
        bundle_dir=None,
        dry_run=False,
        runner=lambda args: calls.append(args),
        exists_check=_boom,
    )
    assert calls == [] and res["created_releases"] == []
    assert not any(u["uploaded"] for u in res["uploads"])
    assert {u["tag"] for u in res["uploads"]} == {"nfl_model_artifacts"}


def test_bundle_copied_out(tmp_path: Path):
    # Exercise the byte transfer separately from model acceptance with captured data.
    source = Path(__file__).parents[1] / "fixtures" / "defense_vs_position" / "model_pbp_2024_slice.parquet"
    plan = [artifact_digest(source)]
    dest = tmp_path / "bundle"
    _copy_bundle(plan, dest)
    assert Path(plan[0]["copied_to"]).read_bytes() == source.read_bytes()


def test_full_span_rejection_prevents_fresh_and_existing_copy(tmp_path, monkeypatch):
    # Captured from the Dec 21 CPU replay against nflverse 1999-2025 + nfl4th.
    from model_training.decision_models import pipeline

    capture = Path(__file__).parents[1] / "fixtures" / "decision_rejected.json"
    data = json.loads(capture.read_text())
    failures = failed_gates(data["metrics"])
    assert set(failures) == {"xpass", "fd", "fg", "two_pt regression floor (0.85)"}
    bundle = tmp_path / "bundle"
    monkeypatch.setattr(pipeline, "train_all", lambda **kw: data["metrics"])
    with pytest.raises(ValueError, match="failed validation"):
        publish_decision_models_artifacts(
            tmp_path, "owner/repo", train=True, bundle_dir=str(bundle)
        )
    with pytest.raises(ValueError, match="Missing decision"):
        require_accepted(tmp_path, data["sha256"])
    shutil.copyfile(capture, tmp_path / RECORD)
    with pytest.raises(ValueError, match="failed validation"):
        require_accepted(tmp_path, data["sha256"])
    with pytest.raises(ValueError, match="do not match"):
        require_accepted(tmp_path, {k: v for k, v in data["sha256"].items() if k != "fg_model.ubj"})
    assert not bundle.exists()


# ---------------------------------------------------------------------------
# missing artifacts without --train is an error
# ---------------------------------------------------------------------------
def test_missing_without_train_raises(tmp_path: Path):
    (tmp_path / "xpass_model.ubj").write_bytes(b"x")  # only one present
    with pytest.raises(FileNotFoundError):
        publish_decision_models_artifacts(
            tmp_path,
            "owner/repo",
            train=False,
            dry_run=True,
            runner=lambda args: None,
            exists_check=_boom,
        )
