"""Replay the nflverse annual and weekly jersey rows in fixtures/jersey_rosters.json.

Projection of the 1999-2026 roster scan onto every non-null, non-integer
weekly jersey, its annual counterpart and two valid 2006 controls. Keep
duplicate source rows (Denver and the Jets, 2007) to exercise deduplication.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import polars as pl
import pytest
import sportsdataverse.nfl as nfl
from native_pbp.cli import _build_jersey_lookup
from sportsdataverse.errors import AssetFetchError, NoDataError

_ROSTERS = json.loads((Path(__file__).parents[1] / "fixtures" / "jersey_rosters.json").read_text())


@pytest.mark.parametrize("year", sorted(_ROSTERS))
def test_malformed_weekly_jersey_blocks_only_its_own_key(monkeypatch, year):
    roster = _ROSTERS[year]
    monkeypatch.setattr(nfl, "load_nfl_rosters", lambda years: pl.DataFrame(roster["annual"]))
    monkeypatch.setattr(
        nfl, "load_nfl_weekly_rosters", lambda years: pl.DataFrame(roster["weekly"])
    )

    lookup = _build_jersey_lookup(int(year))
    assert lookup is not None
    assert lookup.schema["jersey_number"] == pl.Int64
    assert lookup.n_unique(["gsis_id", "week"]) == lookup.height
    numbers = {(player, week): jersey for player, week, jersey in lookup.iter_rows()}
    for row in roster["annual"]:
        assert numbers[row["gsis_id"], None] == int(row["jersey_number"])
    for row in roster["weekly"]:
        value = row["jersey_number"]
        assert numbers[row["gsis_id"], row["week"]] == (int(value) if value.isdecimal() else None)
    if year == "2006":
        # Keep Whitley's Washington week 8 hit. Dropping it would borrow his season number.
        assert numbers["00-0022134", 8] is None
        assert numbers["00-0022134", 9] == 72
        assert numbers["00-0019596", 13] == 12


def _raise(exc):
    def load(years):
        raise exc

    return load


def test_a_strict_build_waits_for_no_roster_but_stops_on_a_failed_read(monkeypatch):
    """nflverse answers 404 for a season's roster until it publishes one (2027, on 2026-12-30).

    A past season's roster that is gone still stops: the season 2000 takes its numbers from it.
    """
    year = datetime.now(timezone.utc).year
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    monkeypatch.setattr(nfl, "load_nfl_rosters", _raise(NoDataError("404: no roster")))
    with pytest.warns(RuntimeWarning, match=f"roster lookup failed for {year}"):
        assert _build_jersey_lookup(year) is None
    with pytest.raises(NoDataError):
        _build_jersey_lookup(2000)
    monkeypatch.setattr(nfl, "load_nfl_rosters", _raise(AssetFetchError("503")))
    with pytest.raises(AssetFetchError):
        _build_jersey_lookup(year)
