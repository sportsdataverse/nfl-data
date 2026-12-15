"""The conftest guard that stops the suite on a .venv whose sdv-py is not the locked one."""

from __future__ import annotations

import json
from importlib import metadata
from pathlib import Path

import pytest

from tests.conftest import _LOCK, _OVERRIDE, pytest_configure, sdv_lock_drift

LOCKED = "a" * 40
OTHER = "b" * 40
LOCK_TEXT = (
    '[[package]]\nname = "sportsdataverse"\n'
    f'source = {{ git = "https://github.com/sportsdataverse/sportsdataverse-py?rev=main#{LOCKED}" }}\n'
)


def _vcs(commit: str) -> str:
    return json.dumps(
        {"url": "https://github.com/x", "vcs_info": {"vcs": "git", "commit_id": commit}}
    )


def test_matching_commit_is_not_drift():
    assert sdv_lock_drift(LOCK_TEXT, _vcs(LOCKED)) is None


def test_stale_commit_is_drift():
    assert sdv_lock_drift(LOCK_TEXT, _vcs(OTHER)) == (LOCKED, OTHER)


def test_local_path_install_is_not_judged():
    assert (
        sdv_lock_drift(LOCK_TEXT, json.dumps({"url": "file:///x", "dir_info": {"editable": True}}))
        is None
    )


def test_missing_pin_or_direct_url_is_not_judged():
    assert sdv_lock_drift("no pin here", _vcs(OTHER)) is None
    assert sdv_lock_drift(LOCK_TEXT, None) is None


def test_the_real_lock_carries_a_pin_the_guard_can_read():
    # If the lock format changes and the regex stops matching, the guard goes
    # silent; this keeps that from happening unnoticed.
    assert sdv_lock_drift(_LOCK.read_text(encoding="utf-8"), _vcs("0" * 40)) is not None


class _FakeDist:
    def __init__(self, text: str):
        self._text = text

    def read_text(self, name: str) -> str:
        assert name == "direct_url.json"
        return self._text


def test_configure_raises_on_drift_and_honors_override(monkeypatch: pytest.MonkeyPatch):
    pin = sdv_lock_drift(Path(_LOCK).read_text(encoding="utf-8"), _vcs("0" * 40))
    assert pin is not None
    monkeypatch.setattr(metadata, "distribution", lambda name: _FakeDist(_vcs("0" * 40)))
    monkeypatch.delenv(_OVERRIDE, raising=False)
    with pytest.raises(pytest.UsageError) as err:
        pytest_configure(None)  # type: ignore[arg-type]
    assert str(err.value).startswith(
        f"installed sportsdataverse is 0000000000 but uv.lock pins {pin[0][:10]}: "
    )
    assert "uv sync --frozen --dev" in str(err.value)
    monkeypatch.setenv(_OVERRIDE, "1")
    pytest_configure(None)  # type: ignore[arg-type]
    monkeypatch.delenv(_OVERRIDE)
    monkeypatch.setattr(metadata, "distribution", lambda name: _FakeDist(_vcs(pin[0])))
    pytest_configure(None)  # type: ignore[arg-type]


def test_the_guard_is_a_live_hook_of_this_session(request: pytest.FixtureRequest):
    # The direct calls above would still pass if the hook stopped being collected
    # (renamed, or the conftest moved); this checks pytest registered it.
    import tests.conftest as guard

    plugins = request.config.pluginmanager.get_plugins()
    assert guard in plugins
    assert callable(getattr(guard, "pytest_configure", None))
