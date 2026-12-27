"""What an unattended reprocess must not do: publish a season built without an input it could not read
(SDV_PY_MODELS_STRICT), read a network error as "no such release", or leave a finished season unpushed."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import polars as pl
import pytest
import sportsdataverse.nfl as sdv_nfl
from native_pbp import cli
from nfl_espn_build import process, tendencies
from nfl_team_summaries import __main__ as summaries
from nfl_team_summaries.input import _schedule

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ["reprocess_espn_nfl.sh", "reprocess_nfl_model_pbp.sh"]


def _offline(*args, **kwargs):
    raise ConnectionError("offline")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    for name in ("load_nfl_schedule", "load_nfl_rosters", "load_nfl_weekly_rosters"):
        monkeypatch.setattr(sdv_nfl, name, _offline)
    monkeypatch.delenv("SDV_PY_MODELS_STRICT", raising=False)
    process.schedule_lines.cache_clear()
    yield
    process.schedule_lines.cache_clear()


def _empty(got) -> bool:
    return got is None or len(got) == 0


@pytest.mark.parametrize(
    "lookup",
    [
        cli._build_schedule_lookup,
        cli._build_jersey_lookup,
        process.schedule_lines,
        tendencies.coach_games,
        lambda season: _schedule(season, None),
    ],
    ids=["native schedule", "jerseys", "espn lines", "coaches", "neutral site"],
)
def test_a_failed_lookup_raises_only_when_strict(monkeypatch, recwarn, lookup):
    assert _empty(lookup(2024))
    process.schedule_lines.cache_clear()
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(ConnectionError):
        lookup(2024)


@pytest.mark.parametrize(
    "lookup", [cli._build_schedule_lookup, process.schedule_lines, tendencies.coach_games]
)
def test_a_schedule_without_its_columns_raises_only_when_strict(monkeypatch, lookup):
    monkeypatch.setattr(
        sdv_nfl, "load_nfl_schedule", lambda *a, **k: pl.DataFrame({"game_id": ["2024_01_A_B"]})
    )
    lookup(2024)
    process.schedule_lines.cache_clear()
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(ValueError, match="2024"):
        lookup(2024)


def test_a_failed_paper_index_stops_a_strict_run_before_any_upload(monkeypatch, tmp_path):
    from nfl_model_publish import artifacts

    uploads = []
    frame = pl.DataFrame({"game_id": ["g"], "game_date": ["2024-09-08"]})
    monkeypatch.setattr(artifacts, "upload_artifacts", lambda *a, **k: uploads.append(a) or {})
    monkeypatch.setattr(summaries, "load_model_pbp", lambda *a, **k: frame)
    monkeypatch.setattr(summaries, "prepare_plays", lambda *a, **k: frame)
    monkeypatch.setattr(summaries, "filter_season_types", lambda *a, **k: frame)
    monkeypatch.setattr(summaries, "load_rosters", lambda *a, **k: None)
    monkeypatch.setattr(summaries, "build_team_summaries", lambda *a, **k: {})
    monkeypatch.setattr(summaries, "season_games", _offline)
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(ConnectionError):
        summaries.main(["--seasons", "2024", "--out", str(tmp_path), "--publish"])
    assert uploads == []


def test_failed_opponent_splits_stop_a_strict_run_before_any_upload(monkeypatch, tmp_path):
    from nfl_model_publish import artifacts

    uploads = []
    frame = pl.DataFrame({"game_id": ["g"], "game_date": ["2024-09-08"]})
    monkeypatch.setattr(artifacts, "upload_artifacts", lambda *a, **k: uploads.append(a) or {"uploaded": 1})
    for name in ("load_model_pbp", "prepare_plays", "filter_season_types", "attach_luck"):
        monkeypatch.setattr(summaries, name, lambda *a, **k: frame)
    monkeypatch.setattr(summaries, "load_rosters", lambda *a, **k: None)
    monkeypatch.setattr(summaries, "season_games", lambda *a, **k: None)
    monkeypatch.setattr(summaries, "build_team_summaries", lambda *a, **k: dict.fromkeys(summaries.TABLES, frame))
    monkeypatch.setattr(summaries, "load_espn_game_ids", _offline)
    argv = ["--seasons", "2024", "--out", str(tmp_path), "--publish"]
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(ConnectionError):
        summaries.main(argv)
    assert uploads == []
    # the daily job is not strict: its seven tables go out and the run still fails
    monkeypatch.delenv("SDV_PY_MODELS_STRICT")
    assert summaries.main(argv) == 1
    assert len(uploads) == len(summaries.TABLES)


def _gh(monkeypatch, *answers):
    from nfl_model_publish import artifacts

    left = list(answers)
    monkeypatch.setattr(artifacts.time, "sleep", lambda s: None)

    def run(args, **kwargs):
        code, err = left.pop(0)
        return subprocess.CompletedProcess(args, code, "{}" if code == 0 else "", err)

    monkeypatch.setattr(artifacts.subprocess, "run", run)
    return artifacts._gh_release_exists, left


def test_only_release_not_found_means_the_release_is_missing(monkeypatch):
    exists, _ = _gh(monkeypatch, (1, "release not found"), (1, "gh: Not Found (HTTP 404)"))
    assert exists("t", "o/r") is False
    exists, _ = _gh(monkeypatch, (1, "HTTP 401: Bad credentials"))
    with pytest.raises(subprocess.CalledProcessError):
        exists("t", "o/r")


@pytest.mark.parametrize(
    "error",
    [
        "error connecting to api.github.com\ncheck your internet connection",
        "dial tcp: lookup api.github.com: no such host",
        "HTTP 502: Bad Gateway",
    ],
)
def test_the_release_check_retries_a_dropped_connection(monkeypatch, error):
    exists, left = _gh(monkeypatch, (1, error), (0, ""))
    assert exists("t", "o/r") is True and left == []


@pytest.mark.parametrize("script", SCRIPTS)
def test_the_reprocess_scripts_are_strict_and_run_from_main(script):
    text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
    guard = text.index('[ "$(git branch --show-current)" = main ] || fail')
    assert re.search(r"^export .*SDV_PY_MODELS_STRICT=1", text, re.M)
    assert text.index("fail() {") < guard < text.index("git push -q origin HEAD")


def _bash() -> str | None:
    """Git's bash on Windows, where a bare ``bash`` may be the WSL launcher."""
    if os.name != "nt":
        return shutil.which("bash")
    git = shutil.which("git")
    roots = Path(git).resolve().parents if git else ()
    return next((str(p / "bin/bash.exe") for p in roots if (p / "bin/bash.exe").is_file()), None)


def _git(*args, cwd):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
    return subprocess.run(
        ["git", *who, *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def work(tmp_path):
    """A clone holding one published season, up to date with its origin."""
    _git("init", "-q", "--bare", "-b", "main", "origin.git", cwd=tmp_path)
    _git("clone", "-q", "origin.git", "work", cwd=tmp_path)
    work = tmp_path / "work"
    _git("checkout", "-q", "-B", "main", cwd=work)
    for name in ("nfl/espn/pbp/pbp_2026.parquet", "nfl/passing/passing_2026.parquet"):
        (work / name).parent.mkdir(parents=True)
        (work / name).write_text("season")
    _git("config", "user.name", "t", cwd=work)
    _git("config", "user.email", "t@example.com", cwd=work)
    _git("config", "core.hooksPath", "/dev/null", cwd=work)
    _git("add", "nfl", cwd=work)
    _git("commit", "-q", "-m", "base", cwd=work)
    _git("push", "-q", "origin", "HEAD:main", cwd=work)
    return work


def _commit_step(script: str, work: Path) -> subprocess.CompletedProcess:
    """The script's own lines from the lock to the end of the push, for season 2026."""
    text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
    start = text.index('  flock -w 3600 9 || fail "$Y')
    last = 'fail "$Y push rejected 3 times"\n  fi\n'
    head = (
        "Y=2026; W=none; OUT=nfl/espn; built=0; ts() { date; }; flock() { :; }; sleep() { :; }\n"
        'fail() { echo "FAIL: $*"; exit 1; }\nexec 9>../lock\n'
    )
    block = head + text[start : text.index(last) + len(last)] + "echo finished\n"
    return subprocess.run([_bash(), "-c", block], cwd=work, capture_output=True, text=True)


needs_bash = pytest.mark.skipif(_bash() is None, reason="needs bash")


@needs_bash
@pytest.mark.parametrize("script", SCRIPTS)
def test_a_rerun_pushes_the_commit_a_rejected_push_left_behind(work, script):
    """The rerun builds the same data, so it stages nothing: the earlier commit must still go out."""
    _git("commit", "-q", "--allow-empty", "-m", "season left behind", cwd=work)
    run = _commit_step(script, work)
    assert run.returncode == 0 and "no tracked change" in run.stdout, run.stdout + run.stderr
    assert _git("rev-parse", "main", cwd=work.parent / "origin.git") == _git(
        "rev-parse", "HEAD", cwd=work
    )


@needs_bash
@pytest.mark.parametrize("script", SCRIPTS)
def test_a_new_season_is_committed_and_pushed(work, script):
    for f in work.glob("nfl/**/*_2026.parquet"):
        f.write_text("rebuilt")
    run = _commit_step(script, work)
    assert run.returncode == 0, run.stdout + run.stderr
    assert _git("log", "-1", "--format=%s", "main", cwd=work.parent / "origin.git").endswith(
        "[skip ci]"
    )


@needs_bash
@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("trouble", ["index locked", "no origin/main", "another branch"])
def test_a_season_that_cannot_reach_main_is_not_finished(work, script, trouble):
    for f in work.glob("nfl/**/*_2026.parquet"):
        f.write_text("rebuilt")
    if trouble == "index locked":
        (work / ".git/index.lock").touch()
    elif trouble == "no origin/main":
        _git("update-ref", "-d", "refs/remotes/origin/main", cwd=work)
    else:
        _git("checkout", "-q", "-b", "other", cwd=work)
    run = _commit_step(script, work)
    assert run.returncode == 1 and "finished" not in run.stdout, run.stdout + run.stderr
    assert _git("branch", "--list", cwd=work.parent / "origin.git") == "* main"
