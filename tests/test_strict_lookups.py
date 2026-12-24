"""Under SDV_PY_MODELS_STRICT (both reprocess scripts) a schedule or roster that cannot be read fails the season."""

import re
from pathlib import Path

import pytest
import sportsdataverse.nfl as sdv_nfl
from native_pbp import cli
from nfl_espn_build import process

ROOT = Path(__file__).resolve().parents[1]


def _offline(*args, **kwargs):
    raise ConnectionError("offline")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    for name in ("load_nfl_schedule", "load_nfl_rosters", "load_nfl_weekly_rosters"):
        monkeypatch.setattr(sdv_nfl, name, _offline)
    process.schedule_lines.cache_clear()
    yield
    process.schedule_lines.cache_clear()


@pytest.mark.parametrize(
    "lookup", [cli._build_schedule_lookup, cli._build_jersey_lookup, process.schedule_lines]
)
def test_a_failed_lookup_raises_only_when_strict(monkeypatch, recwarn, lookup):
    monkeypatch.delenv("SDV_PY_MODELS_STRICT", raising=False)
    assert not lookup(2024)
    process.schedule_lines.cache_clear()
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    with pytest.raises(ConnectionError):
        lookup(2024)


@pytest.mark.parametrize("script", ["reprocess_espn_nfl.sh", "reprocess_nfl_model_pbp.sh"])
def test_the_reprocess_scripts_are_strict_and_run_from_main(script):
    text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
    guard = text.index('[ "$(git branch --show-current)" = main ] || fail')
    assert re.search(r"^export .*SDV_PY_MODELS_STRICT=1", text, re.M)
    assert text.index("fail() {") < guard < text.index("git push -q origin HEAD")
