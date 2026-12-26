"""Hermetic tests for nfl_model_publish.artifacts.

Network-free: every test injects runner/exists_check stubs so no gh calls are made.
"""

from __future__ import annotations

import json
from pathlib import Path

from nfl_model_publish.artifacts import plan_uploads, upload_artifacts

# ---------------------------------------------------------------------------
# Fixture seeder
# ---------------------------------------------------------------------------

#: release metadata sidecars -- asserted separately, not a data asset
SIDECARS = ("timestamp.", "package_function.")


def _data_calls(calls):
    """gh calls minus the four release sidecars."""
    return [
        c
        for c in calls
        if not (c[:2] == ["release", "upload"] and Path(c[3]).name.startswith(SIDECARS))
    ]


def _seed(tmp_path):
    """Create two .ubj models with their .json card sidecars."""
    (tmp_path / "ep.ubj").write_bytes(b"ep-model-bytes")
    (tmp_path / "ep.json").write_text(json.dumps({"model_type": "ep"}))
    (tmp_path / "wp_spread.ubj").write_bytes(b"wp-spread-model-bytes")
    (tmp_path / "wp_spread.json").write_text(json.dumps({"model_type": "wp_spread"}))
    return tmp_path


def _boom(*_a, **_k):
    raise AssertionError("should not be called in this test")


# ---------------------------------------------------------------------------
# plan_uploads
# ---------------------------------------------------------------------------


def test_plan_uploads_lists_models_and_cards(tmp_path):
    files = {p.name for p in plan_uploads(_seed(tmp_path))}
    assert files == {"ep.ubj", "ep.json", "wp_spread.ubj", "wp_spread.json"}


def test_plan_uploads_skips_missing_card(tmp_path):
    """A model without a sidecar card should still appear (just no card)."""
    (tmp_path / "cp.ubj").write_bytes(b"cp-bytes")
    # no cp.json
    files = {p.name for p in plan_uploads(tmp_path)}
    assert "cp.ubj" in files
    assert "cp.json" not in files


def test_plan_uploads_empty_dir(tmp_path):
    assert plan_uploads(tmp_path) == []


# ---------------------------------------------------------------------------
# dry_run — network-free, exists_check must NOT be called
# ---------------------------------------------------------------------------


def test_dry_run_uploads_nothing(tmp_path):
    calls = []
    res = upload_artifacts(
        _seed(tmp_path),
        "nfl_model_artifacts",
        "owner/repo",
        dry_run=True,
        runner=lambda args: calls.append(args),
        exists_check=_boom,  # must not be called
    )
    assert res["uploaded"] == 0
    assert len(res["files"]) == 4
    assert calls == []
    assert res["created_release"] is False


# ---------------------------------------------------------------------------
# create-when-missing — first runner call must be release create
# ---------------------------------------------------------------------------


def test_creates_release_when_missing(tmp_path):
    calls = []
    res = upload_artifacts(
        _seed(tmp_path),
        "nfl_model_artifacts",
        "owner/repo",
        dry_run=False,
        runner=lambda args: calls.append(args),
        exists_check=lambda tag, repo: False,
    )
    assert calls[0][:4] == ["release", "create", "nfl_model_artifacts", "--repo"]
    assert res["created_release"] is True
    # 1 create + 4 uploads
    assert len(_data_calls(calls)) == 5
    assert res["uploaded"] == 4


# ---------------------------------------------------------------------------
# skip-when-present — no release create call
# ---------------------------------------------------------------------------


def test_skips_create_when_present(tmp_path):
    calls = []
    res = upload_artifacts(
        _seed(tmp_path),
        "nfl_model_artifacts",
        "owner/repo",
        dry_run=False,
        runner=lambda args: calls.append(args),
        exists_check=lambda tag, repo: True,
    )
    assert res["created_release"] is False
    assert all(c[:2] != ["release", "create"] for c in calls)
    assert res["uploaded"] == 4
    assert len(_data_calls(calls)) == 4


# ---------------------------------------------------------------------------
# return dict contract
# ---------------------------------------------------------------------------


def test_upload_result_keys(tmp_path):
    res = upload_artifacts(
        _seed(tmp_path),
        "nfl_model_artifacts",
        "owner/repo",
        dry_run=True,
        runner=lambda args: None,
        exists_check=_boom,
    )
    assert set(res.keys()) == {"uploaded", "files", "tag", "created_release"}
    assert res["tag"] == "nfl_model_artifacts"


# ---------------------------------------------------------------------------
# pattern mode — flat glob, no card-sidecar pairing
# ---------------------------------------------------------------------------


def test_pattern_uploads_matching_glob(tmp_path):
    (tmp_path / "roster_2022.parquet").write_bytes(b"r22")
    (tmp_path / "roster_2023.parquet").write_bytes(b"r23")
    (tmp_path / "ep.ubj").write_bytes(b"ignored")  # not matched by pattern
    calls = []
    res = upload_artifacts(
        tmp_path,
        "nfl_rosters",
        "owner/repo",
        pattern="roster_*.parquet",
        dry_run=False,
        runner=lambda args: calls.append(args),
        exists_check=lambda tag, repo: True,  # skip create
    )
    names = {Path(c[3]).name for c in _data_calls(calls)}
    assert names == {"roster_2022.parquet", "roster_2023.parquet"}
    assert res["uploaded"] == 2


def test_pattern_single_file(tmp_path):
    (tmp_path / "players.parquet").write_bytes(b"players")
    res = upload_artifacts(
        tmp_path,
        "nfl_players",
        "owner/repo",
        pattern="players.parquet",
        dry_run=True,
        runner=lambda args: None,
        exists_check=_boom,
    )
    assert len(res["files"]) == 1
    assert res["files"][0].endswith("players.parquet")


# ---------------------------------------------------------------------------
# playstats subcommand — dry-run dispatch is network-free (mirrors pbp)
# ---------------------------------------------------------------------------


def test_playstats_subcommand_dry_run_matches_glob(tmp_path, capsys):
    from nfl_model_publish.cli import main

    (tmp_path / "play_stats_2023.parquet").write_bytes(b"ps23")
    (tmp_path / "play_stats_2024.parquet").write_bytes(b"ps24")
    (tmp_path / "model_pbp_2024.parquet").write_bytes(b"ignored")  # not matched
    rc = main(["playstats", "--parquet-dir", str(tmp_path), "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "uploaded=0" in out  # dry-run uploads nothing
    assert "files=2" in out  # only the two play_stats_*.parquet matched


# ---------------------------------------------------------------------------
# _parse_seasons
# ---------------------------------------------------------------------------


def test_parse_seasons_range_and_single():
    from nfl_model_publish.cli import _parse_seasons

    assert _parse_seasons("2022:2024") == [2022, 2023, 2024]
    assert _parse_seasons("2023") == [2023]


def test_parse_seasons_rejects_inverted_and_malformed():
    import argparse

    import pytest
    from nfl_model_publish.cli import _parse_seasons

    with pytest.raises(argparse.ArgumentTypeError):
        _parse_seasons("2024:2022")
    with pytest.raises(argparse.ArgumentTypeError):
        _parse_seasons("twenty:twentytwo")


# ---------------------------------------------------------------------------
# gh_retry: a transient GitHub failure must not fail a season after its rebuild
# ---------------------------------------------------------------------------


def _fake_gh(monkeypatch, results):
    """Replay ``results`` ((returncode, stderr) per call) as ``gh``; return (calls, sleeps)."""
    import subprocess

    from nfl_model_publish import artifacts

    calls, sleeps, it = [], [], iter(results)

    def run(cmd, **kw):
        calls.append(cmd)
        rc, err = next(it)
        return subprocess.CompletedProcess(cmd, rc, "ok" if rc == 0 else "", err)

    monkeypatch.setattr(artifacts.subprocess, "run", run)
    monkeypatch.setattr(artifacts.time, "sleep", sleeps.append)
    monkeypatch.setattr(artifacts, "_core_budget", lambda: (5000, 0))  # plenty left
    return calls, sleeps


def test_gh_retry_retries_a_5xx_then_succeeds(monkeypatch):
    from nfl_model_publish.artifacts import GH_BACKOFF_S, gh_retry

    calls, sleeps = _fake_gh(monkeypatch, [(1, "HTTP 502: Server Error"), (1, "HTTP 503"), (0, "")])
    assert gh_retry(["release", "upload", "t", "f", "--clobber"]) == "ok"
    assert len(calls) == 3
    assert sleeps == [GH_BACKOFF_S, 2 * GH_BACKOFF_S]


def test_gh_retry_raises_a_4xx_at_once(monkeypatch):
    import subprocess

    import pytest
    from nfl_model_publish.artifacts import gh_retry

    calls, sleeps = _fake_gh(monkeypatch, [(1, "HTTP 404: Not Found")])
    with pytest.raises(subprocess.CalledProcessError):
        gh_retry(["release", "view", "t"])
    assert len(calls) == 1 and sleeps == []


def test_gh_retry_fails_loudly_after_the_last_try(monkeypatch, capsys):
    import subprocess

    import pytest
    from nfl_model_publish.artifacts import GH_ATTEMPTS, gh_retry

    calls, _ = _fake_gh(monkeypatch, [(1, "HTTP 502: Server Error")] * GH_ATTEMPTS)
    with pytest.raises(subprocess.CalledProcessError) as e:
        gh_retry(["release", "upload", "t", "f"])
    assert len(calls) == GH_ATTEMPTS
    assert "HTTP 502" in e.value.stderr
    assert f"try {GH_ATTEMPTS}/{GH_ATTEMPTS}" in capsys.readouterr().err


def test_gh_retry_waits_out_a_rate_limit_without_spending_a_try(monkeypatch):
    from nfl_model_publish import artifacts

    limited = (1, "HTTP 403: API rate limit exceeded for user ID 1.")
    calls, sleeps = _fake_gh(monkeypatch, [limited] * artifacts.GH_RATE_PAUSES + [(0, "")])
    monkeypatch.setattr(artifacts.time, "time", lambda: 1000.0)
    monkeypatch.setattr(artifacts, "_core_budget", lambda: (0, 1600))  # resets in 600 s
    assert artifacts.gh_retry(["release", "view", "t"]) == "ok"
    assert len(calls) == artifacts.GH_RATE_PAUSES + 1
    assert sleeps == [605.0] * artifacts.GH_RATE_PAUSES


def test_gh_retry_rate_limit_pauses_are_bounded(monkeypatch):
    import subprocess

    import pytest
    from nfl_model_publish import artifacts

    limited = (1, "HTTP 403: API rate limit exceeded for user ID 1.")
    calls, _ = _fake_gh(monkeypatch, [limited] * (artifacts.GH_RATE_PAUSES + 1))
    with pytest.raises(subprocess.CalledProcessError):
        artifacts.gh_retry(["release", "view", "t"])
    assert len(calls) == artifacts.GH_RATE_PAUSES + 1


def test_an_upload_waits_for_the_reset_when_the_budget_is_low(monkeypatch):
    from nfl_model_publish import artifacts

    calls, sleeps = _fake_gh(monkeypatch, [(0, ""), (0, "")])
    monkeypatch.setattr(artifacts.time, "time", lambda: 1000.0)
    monkeypatch.setattr(artifacts, "_core_budget", lambda: (artifacts.GH_RESERVE - 1, 1100))
    artifacts.gh_retry(["release", "upload", "t", "f", "--clobber"])
    assert sleeps == [105.0] and len(calls) == 1
    sleeps.clear()
    monkeypatch.setattr(artifacts, "_core_budget", lambda: (artifacts.GH_RESERVE, 1100))
    artifacts.gh_retry(["release", "upload", "t", "f", "--clobber"])
    assert sleeps == [] and len(calls) == 2


def test_default_runners_retry(monkeypatch):
    """The default runners of stages 06-08 / ESPN publish and of the pbp manifest both retry."""
    from nfl_model_publish import pbp_manifest
    from nfl_model_publish.artifacts import _gh_runner

    calls, _ = _fake_gh(monkeypatch, [(1, "HTTP 502"), (0, "")])
    _gh_runner(["release", "upload", "t", "f", "--clobber"])
    assert len(calls) == 2
    calls, _ = _fake_gh(monkeypatch, [(1, "connection reset by peer"), (0, "")])
    assert pbp_manifest._gh(["release", "view", "t"]) == "ok"
    assert len(calls) == 2


# ---------------------------------------------------------------------------
# "release not found" is also what gh says of a release that exists when the REST half of its lookup
# failed (budget spent, 5xx): only REST's own 404 may be believed
# ---------------------------------------------------------------------------

_NOT_FOUND = (1, "release not found")
_LIMITED = (1, "gh: API rate limit exceeded for user ID 1. (HTTP 403)")
_VIEW = ["release", "view", "t", "--repo", "o/r"]
_PROBE = ["gh", "api", "repos/o/r/releases/tags/t", "--silent"]


def test_not_found_at_the_limit_waits_for_the_reset(monkeypatch):
    from nfl_model_publish import artifacts

    calls, sleeps = _fake_gh(monkeypatch, [_NOT_FOUND, _LIMITED, (0, "")])
    monkeypatch.setattr(artifacts.time, "time", lambda: 1000.0)
    monkeypatch.setattr(artifacts, "_core_budget", lambda: (0, 1600))  # resets in 600 s
    assert artifacts._gh_release_exists("t", "o/r") is True
    assert calls[1] == _PROBE
    assert sleeps == [605.0] and len(calls) == 3


def test_a_release_that_is_really_missing_fails_at_once(monkeypatch):
    from nfl_model_publish.artifacts import _gh_release_exists

    calls, sleeps = _fake_gh(monkeypatch, [_NOT_FOUND, (1, "gh: Not Found (HTTP 404)")])
    assert _gh_release_exists("t", "o/r") is False
    assert len(calls) == 2 and sleeps == []


def test_not_found_is_never_believed_of_a_release_it_could_not_check(monkeypatch):
    """Still limited after every pause: raise the limit, never "missing" (that would create the tag)."""
    import subprocess

    import pytest
    from nfl_model_publish import artifacts

    calls, _ = _fake_gh(monkeypatch, [_NOT_FOUND, _LIMITED] * (artifacts.GH_RATE_PAUSES + 1))
    with pytest.raises(subprocess.CalledProcessError) as e:
        artifacts._gh_release_exists("t", "o/r")
    assert "rate limit" in e.value.stderr and "not found" not in e.value.stderr
    assert len(calls) == 2 * (artifacts.GH_RATE_PAUSES + 1)


def test_not_found_hiding_a_5xx_or_an_existing_release_is_retried(monkeypatch):
    from nfl_model_publish.artifacts import GH_BACKOFF_S, gh_retry

    # a 502 behind the first, the budget reset between the two calls of the second
    results = [_NOT_FOUND, (1, "gh: HTTP 502"), _NOT_FOUND, (0, ""), (0, "")]
    calls, sleeps = _fake_gh(monkeypatch, results)
    assert gh_retry(_VIEW) == "ok"
    assert len(calls) == 5 and sleeps == [GH_BACKOFF_S, 2 * GH_BACKOFF_S]


def test_an_upload_told_not_found_checks_its_own_tag(monkeypatch):
    from nfl_model_publish.artifacts import gh_retry

    for flag in ("--repo", "-R"):
        calls, _ = _fake_gh(monkeypatch, [_NOT_FOUND, _LIMITED, (0, "")])
        assert gh_retry(["release", "upload", "t", "f.parquet", flag, "o/r", "--clobber"]) == "ok"
        assert calls[1] == _PROBE


def test_a_check_that_times_out_is_not_taken_for_missing(monkeypatch):
    import subprocess

    from nfl_model_publish import artifacts

    _fake_gh(monkeypatch, [_NOT_FOUND, (0, "")])
    replay = artifacts.subprocess.run
    hung = [True]

    def run(cmd, **kw):
        if cmd == _PROBE and hung.pop():
            raise subprocess.TimeoutExpired(cmd, 60)
        return replay(cmd, **kw)

    monkeypatch.setattr(artifacts.subprocess, "run", run)
    assert artifacts._gh_release_exists("t", "o/r") is True and hung == []
