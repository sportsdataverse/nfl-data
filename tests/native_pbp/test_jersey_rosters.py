"""Replay the nflverse annual and weekly jersey rows in fixtures/jersey_rosters.json.

Projection of the 1999-2026 roster scan onto every non-null, non-integer
weekly jersey, its annual counterpart and two valid 2006 controls. Keep
duplicate source rows (Denver and the Jets, 2007) to exercise deduplication.
"""

import json
from pathlib import Path

import polars as pl
import pytest
import sportsdataverse.nfl as nfl
from native_pbp.cli import _build_jersey_lookup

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
