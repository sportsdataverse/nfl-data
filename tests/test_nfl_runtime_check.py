"""Exercise the frozen git installation and reject missing or mutated receipts."""

import json
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import nfl_runtime_check as guard
import pytest

ROOT = Path(__file__).resolve().parents[1]
LOCK = (ROOT / "uv.lock").read_bytes()
DIST = metadata.distribution("sportsdataverse")
FROZEN = pytest.mark.skipif(
    os.environ.get("NFL_DATA_ALLOW_SDV_DRIFT") == "1",
    reason="explicit developer override allows a different local installation",
)


@FROZEN
def test_frozen_install(tmp_path):
    # A new Git repository avoids depending on the developer's branch or uncommitted work.
    (tmp_path / "uv.lock").write_bytes(LOCK)
    package = tmp_path / "python/nfl_espn_build"
    package.mkdir(parents=True)
    (package / "__init__.py").write_bytes((ROOT / "python/nfl_espn_build/__init__.py").read_bytes())

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "--quiet")
    git("add", "uv.lock", "python")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "test",
    )
    head = git("rev-parse", "HEAD")
    expected = guard._locked(LOCK)
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "nfl_runtime_check",
        "--producer",
        head,
        "--library",
        expected,
    ]

    def run(*args):
        path = os.pathsep.join([str(tmp_path / "python"), str(ROOT / "python")])
        return subprocess.run(
            args,
            cwd=tmp_path,
            env=dict(os.environ, PYTHONPATH=path),
            text=True,
            capture_output=True,
        )

    receipt = run(*cmd)
    assert receipt.returncode == 0, receipt.stderr
    proof = json.loads(receipt.stdout)
    assert proof["producer"] == head
    assert proof["sportsdataverse"] == expected
    assert set(proof["imports"]) == set(guard._MODULES)
    wrong_checkout = run(*cmd[:5], expected, *cmd[6:])
    assert wrong_checkout.returncode and "producer revision differs" in wrong_checkout.stderr
    wrong_pin = run(*cmd[:-1], head)
    assert wrong_pin.returncode and "uv.lock differs" in wrong_pin.stderr
    shadow = tmp_path / "nfl_espn_build"
    shadow.mkdir()
    (shadow / "__init__.py").write_bytes((package / "__init__.py").read_bytes())
    shadowed = run(*cmd)
    assert shadowed.returncode and "another checkout" in shadowed.stderr
    (package / "local.py").write_bytes(b"")
    dirty = run(*cmd)
    assert dirty.returncode and "local changes" in dirty.stderr


def test_mutated_installation_receipt(monkeypatch):
    info = {"vcs_info": {"vcs": "git", "commit_id": guard._locked(LOCK)}}
    monkeypatch.setattr(DIST, "read_text", lambda _: json.dumps(info))
    assert guard._installed(DIST) == guard._locked(LOCK)
    del info["vcs_info"]["commit_id"]
    with pytest.raises(ValueError, match="installed revision"):
        guard._installed(DIST)


@pytest.mark.parametrize("value", [None, "", "{}"])
def test_missing_installation_receipt(value, monkeypatch):
    monkeypatch.setattr(DIST, "read_text", lambda _: value)
    with pytest.raises(ValueError, match="cannot prove"):
        guard._installed(DIST)


def test_reject_missing_and_duplicate_locks():
    missing = LOCK.replace(b'name = "sportsdataverse"', b'name = "unrelated"')
    with pytest.raises(ValueError, match="exactly one"):
        guard._locked(missing)
    with pytest.raises(ValueError, match="exactly one"):
        guard._locked(LOCK + b'\n[[package]]\nname = "sportsdataverse"\n')


def test_reject_missing_hash_or_modified_bytes(monkeypatch):
    name = guard._MODULES[0]
    files = {f.as_posix(): f for f in DIST.files}
    with pytest.raises(ValueError, match="missing SHA-256"):
        guard._verify_module(name, {})
    path = files[name.replace(".", "/") + ".py"]
    monkeypatch.setattr(path.hash, "value", path.hash.value[::-1])
    with pytest.raises(ValueError, match="differ from RECORD"):
        guard._verify_module(name, files)


@pytest.mark.parametrize("value", ["", "main", "bbe42204", None, 1])
def test_reject_unknown_revision(value):
    with pytest.raises(ValueError, match="full lowercase"):
        guard._revision(value, "revision")


def test_shadowed_module(monkeypatch):
    files = {f.as_posix(): f for f in DIST.files}
    monkeypatch.setattr(guard, "import_module", lambda _: guard)
    with pytest.raises(ValueError, match="outside the recorded installation"):
        guard._verify_module(guard._MODULES[0], files)


@pytest.mark.parametrize("raw", ["null", "[]", "{", '{"vcs_info": null}', '{"vcs_info": []}'])
def test_invalid_direct_url_is_a_cli_failure(monkeypatch, capsys, raw):
    monkeypatch.setattr(DIST, "read_text", lambda _: raw)
    monkeypatch.setattr(guard, "check", lambda *_: guard._installed(DIST))
    monkeypatch.setattr(sys, "argv", ["check", "--producer", "a", "--library", "b"])
    assert guard.main() == 1
    captured = capsys.readouterr()
    assert not captured.out and captured.err.startswith("runtime check failed:")


def test_bad_path_is_a_cli_failure(monkeypatch, capsys):
    def missing(*args):
        raise FileNotFoundError("missing import path")

    monkeypatch.setattr(guard, "check", missing)
    monkeypatch.setattr(sys, "argv", ["check", "--producer", "a", "--library", "b"])
    assert guard.main() == 1
    assert capsys.readouterr().err == "runtime check failed: missing import path\n"
