"""Prove the NFL checkout and imported sdv-py match two reviewed revisions, offline.

Run using the job's Python after all install steps, from the checkout root.
This never syncs dependencies, processes a game or authorizes a release.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from importlib import import_module, metadata
from pathlib import Path

_MODULES = (
    "sportsdataverse.nfl.nfl_pbp",
    "sportsdataverse.nfl.nfl_player_war",
    "sportsdataverse.football.player_war",
    "sportsdataverse.football.varying_intercepts",
)


def _revision(value: object, name: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError(f"{name} must be a full lowercase git commit ID")
    return value


def _locked(lock: bytes) -> str:
    packages = tomllib.loads(lock.decode("utf-8"))["package"]
    sdv = [p for p in packages if p["name"] == "sportsdataverse"]
    if len(sdv) != 1:
        raise ValueError("expected exactly one sportsdataverse dependency")
    url = sdv[0]["source"]["git"]
    return _revision(url.partition("#")[2], "uv.lock pin")


def _installed(dist: metadata.Distribution) -> str:
    receipt = json.loads(dist.read_text("direct_url.json") or "{}")
    if not isinstance(receipt, dict):
        raise ValueError("invalid direct_url.json metadata")
    vcs = receipt.get("vcs_info", {})
    if not isinstance(vcs, dict) or vcs.get("vcs") != "git":
        raise ValueError("cannot prove a git install from direct_url.json")
    return _revision(vcs.get("commit_id"), "installed revision")


def _verify_module(name: str, files: dict[str, metadata.PackagePath]) -> str:
    entry = files.get(name.replace(".", "/") + ".py")
    if entry is None or not entry.hash or entry.hash.mode != "sha256":
        raise ValueError(f"{name}: missing SHA-256 installation record")
    path = Path(import_module(name).__file__).resolve()
    if path != Path(entry.locate()).resolve():
        raise ValueError(f"{name}: imported from outside the recorded installation")
    digest = hashlib.sha256(path.read_bytes())
    if base64.urlsafe_b64encode(digest.digest()).rstrip(b"=").decode() != entry.hash.value:
        raise ValueError(f"{name}: installed bytes differ from RECORD")
    return digest.hexdigest()


def check(root: Path, producer: str, library: str) -> dict[str, object]:
    """Compare independently supplied revisions with Git, uv and actual imports."""
    producer = _revision(producer, "producer revision")
    library = _revision(library, "library revision")
    root = root.resolve()

    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("run from the NFL repository root")
    if git("rev-parse", "HEAD") != producer:
        raise ValueError("producer revision differs from the reviewed commit")
    if git(
        "status",
        "--porcelain",
        "--untracked-files=all",
        "--",
        "python",
        "scripts",
        "uv.lock",
        "pyproject.toml",
    ):
        raise ValueError("producer code or dependency files have local changes")
    if _locked((root / "uv.lock").read_bytes()) != library:
        raise ValueError("uv.lock differs from the reviewed library revision")
    dist = metadata.distribution("sportsdataverse")
    if _installed(dist) != library:
        raise ValueError("installed sportsdataverse differs from the reviewed library revision")
    path = Path(import_module("nfl_espn_build").__file__).resolve()
    if path != (root / "python/nfl_espn_build/__init__.py").resolve():
        raise ValueError("NFL producer imported from another checkout")
    files = {f.as_posix(): f for f in dist.files or ()}
    return {
        "producer": producer,
        "sportsdataverse": library,
        "imports": {name: _verify_module(name, files) for name in _MODULES},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--producer", required=True, help="approved full nfl-data SHA")
    parser.add_argument("--library", required=True, help="approved full sdv-py SHA")
    args = parser.parse_args()
    try:
        receipt = check(Path.cwd(), args.producer, args.library)
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        ImportError,
        OSError,
        RuntimeError,
        subprocess.CalledProcessError,
    ) as exc:
        print(f"runtime check failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
