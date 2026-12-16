"""The model cards' release cache is keyed on the asset's upload time (#119): no network here."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from model_training import docs_release as DR

DOCS = Path(__file__).resolve().parents[1] / "docs" / "models"


class _Resp:
    def __init__(self, payload=None, content=b""):
        self._payload, self.content = payload, content

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


@pytest.fixture
def github(monkeypatch):
    """A fake release whose asset stamp the test can move; records every download."""
    state = {"stamp": "2026-12-01T00:00:00Z", "downloads": []}

    def get(url, headers=None, timeout=None):
        if url.startswith("https://api.github.com/"):
            return _Resp(
                {
                    "assets": [
                        {
                            "name": "model_pbp_2025.parquet",
                            "updated_at": state["stamp"],
                            "browser_download_url": "https://dl/model_pbp_2025.parquet",
                        }
                    ]
                }
            )
        state["downloads"].append(url)
        return _Resp(content=f"bytes@{state['stamp']}".encode())

    monkeypatch.setattr(DR.requests, "get", get)
    DR._release_assets.cache_clear()
    DR._FAILED.clear()
    yield state
    DR._release_assets.cache_clear()
    DR._FAILED.clear()


def test_a_fresh_cache_directory_is_created(github, tmp_path):
    p, _ = DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path / "new" / "cache")
    assert p.read_bytes() == b"bytes@2026-12-01T00:00:00Z"


def test_keyed_file_is_reused_and_a_republish_refetches(github, tmp_path):
    p1, s1 = DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)
    assert p1.name == "model_pbp_2025_2026-12-01T000000Z.parquet" and s1 == github["stamp"]
    assert p1.read_bytes() == b"bytes@2026-12-01T00:00:00Z"
    DR._release_assets.cache_clear()
    assert DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)[0] == p1
    assert len(github["downloads"]) == 1  # the keyed file existed: no second download

    github["stamp"] = "2026-12-14T09:30:00Z"  # republished
    DR._release_assets.cache_clear()
    p2, _ = DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)
    assert p2 != p1 and p2.read_bytes() == b"bytes@2026-12-14T09:30:00Z"
    assert len(github["downloads"]) == 2
    assert not list(tmp_path.glob("*.part"))


def test_missing_asset_raises(github, tmp_path):
    with pytest.raises(KeyError, match="model_pbp_2031.parquet"):
        DR.release_asset("nfl_model_pbp", "model_pbp_2031.parquet", tmp_path)
    assert not list(tmp_path.iterdir())


def test_no_model_card_reads_a_fixed_name_release_cache():
    # also: a ROOT search keyed on a gitignored models/*.ubj never ends on a fresh clone or worktree
    bad = re.compile(
        r"sportsdataverse-data/releases/download/|CACHE / f?\"model_pbp_"
        r"|while not \(ROOT / \"models\" / \"[^\"]+\.ubj\"\)"
    )
    hits = [
        f"{q.name}:{n}"
        for q in sorted(DOCS.glob("*.qmd"))
        for n, line in enumerate(q.read_text(encoding="utf-8").splitlines(), 1)
        if bad.search(line)
    ]
    assert not hits, hits


def test_an_offline_lookup_falls_back_to_the_newest_cached_copy(monkeypatch, tmp_path):
    (tmp_path / "model_pbp_2025_2026-12-01T000000Z.parquet").write_bytes(b"old")
    (tmp_path / "model_pbp_2025_2026-12-13T150120Z.parquet").write_bytes(b"new")

    calls = []

    def offline(url, headers=None, timeout=None):
        calls.append(url)
        raise DR.requests.ConnectionError("offline")

    monkeypatch.setattr(DR.requests, "get", offline)
    DR._release_assets.cache_clear()
    DR._FAILED.clear()
    with pytest.warns(UserWarning, match="using the cached"):
        path, stamp = DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)
    assert path.read_bytes() == b"new"
    assert stamp == "2026-12-13T15:01:20Z"  # the online path's format, not the file key
    with pytest.raises(DR.requests.ConnectionError):  # nothing cached: the failure surfaces
        DR.release_asset("nfl_model_pbp", "model_pbp_2024.parquet", tmp_path)
    assert len(calls) == 1  # the failed lookup is not retried for the next asset in this process
    DR._release_assets.cache_clear()
    DR._FAILED.clear()


@pytest.mark.parametrize("status", [401, 404])
def test_a_wrong_tag_or_token_is_never_answered_from_the_cache(monkeypatch, tmp_path, status):
    (tmp_path / "model_pbp_2025_2026-12-01T000000Z.parquet").write_bytes(b"old")
    resp = DR.requests.Response()
    resp.status_code = status
    monkeypatch.setattr(DR.requests, "get", lambda *a, **k: resp)
    DR._release_assets.cache_clear()
    DR._FAILED.clear()
    with pytest.raises(DR.requests.HTTPError):
        DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)
    assert not DR._FAILED


def test_the_offline_fallback_ignores_a_longer_asset_name(monkeypatch, tmp_path):
    (tmp_path / "model_pbp_2025_extra_2026-12-01T000000Z.parquet").write_bytes(b"another asset")

    def offline(*a, **k):
        raise DR.requests.ConnectionError("offline")

    monkeypatch.setattr(DR.requests, "get", offline)
    DR._release_assets.cache_clear()
    DR._FAILED.clear()
    with pytest.raises(DR.requests.ConnectionError):
        DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)
    DR._FAILED.clear()


def test_a_short_download_or_a_failed_replace_leaves_no_file(github, monkeypatch, tmp_path):
    listed = DR._release_assets("nfl_model_pbp")["model_pbp_2025.parquet"]
    monkeypatch.setitem(listed, "size", 10**6)
    with pytest.raises(OSError, match="the release lists 1000000"):
        DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)
    monkeypatch.delitem(listed, "size")

    def locked(self, target):
        raise PermissionError("locked")

    monkeypatch.setattr(DR.Path, "replace", locked)
    with pytest.raises(PermissionError):
        DR.release_asset("nfl_model_pbp", "model_pbp_2025.parquet", tmp_path)
    assert not list(tmp_path.iterdir())
