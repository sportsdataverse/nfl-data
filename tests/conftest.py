"""Suite-wide pytest hooks.

The sdv-py drift guard: ``sportsdataverse`` is a git dependency pinned by commit
in ``uv.lock``, and a checkout whose ``.venv`` was not re-synced after the pin
moved keeps running the old sdv-py. On 2026-12-15 that showed up as 15 failures
in ``tests/native_pbp`` (sdv-py ``cb6002c6`` predates the polars-2 Null-dtype
fix, #1624) and a collection error in ``tests/test_player_war.py`` (the module
it imports landed in #1648), none of them a defect in this repo. The guard turns
that into one message that names both commits and the command that fixes it.
"""

from __future__ import annotations

import json
import os
import re
from importlib import metadata
from pathlib import Path

import pytest

_LOCK = Path(__file__).resolve().parents[1] / "uv.lock"
_LOCK_PIN = re.compile(r"sportsdataverse-py\?rev=[^#\"]+#([0-9a-f]{40})")
_OVERRIDE = "NFL_DATA_ALLOW_SDV_DRIFT"


def sdv_lock_drift(lock_text: str, direct_url_text: str | None) -> tuple[str, str] | None:
    """Return ``(locked, installed)`` commits when they differ, else ``None``.

    ``None`` also covers the cases the guard cannot judge: no pin in the lock,
    or an install that is not a git checkout (an editable or local-path install
    of sdv-py carries ``dir_info`` instead of ``vcs_info``; a wheel from an index
    has no ``direct_url.json``). The failure it exists for, a venv left behind by
    a moved pin, is always a uv git install, so these stay silent.
    """
    pin = _LOCK_PIN.search(lock_text)
    if pin is None or not direct_url_text:
        return None
    installed = json.loads(direct_url_text).get("vcs_info", {}).get("commit_id")
    if not installed or installed == pin.group(1):
        return None
    return pin.group(1), installed


def pytest_configure(config: pytest.Config) -> None:
    if os.environ.get(_OVERRIDE) == "1" or not _LOCK.exists():
        return
    try:
        direct_url = metadata.distribution("sportsdataverse").read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return
    drift = sdv_lock_drift(_LOCK.read_text(encoding="utf-8"), direct_url)
    if drift is not None:
        locked, installed = drift
        raise pytest.UsageError(
            f"installed sportsdataverse is {installed[:10]} but uv.lock pins {locked[:10]}: "
            "this .venv is stale. Run `uv sync --frozen --dev` and re-run the tests "
            f"(set {_OVERRIDE}=1 to test against a deliberately different sdv-py)."
        )
