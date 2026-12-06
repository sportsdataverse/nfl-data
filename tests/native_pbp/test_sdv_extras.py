"""``native_pbp.cli._add_sdv_extras``: the SDV extension columns reach the backfilled 1999-2002 rows too."""

from __future__ import annotations

import sys

import polars as pl
import pytest
from native_pbp.cli import _add_sdv_extras


def test_backfilled_nflverse_rows_get_the_extras():
    pytest.importorskip("sportsdataverse.nfl.shield_pbp.extras")
    # nflverse's 2002 text (a backfilled thin game) puts the jersey number before the crew name
    df = pl.DataFrame(
        {
            "game_id": ["2002_01_BAL_CAR"],
            "desc": [
                "J.Feely 31 yard field goal is GOOD, Center-77-E.Albright, Holder-4-B.Barker."
            ],
            "play_type": ["field_goal"],
        }
    )
    out = _add_sdv_extras(df)
    assert out.select("holder_player_name", "long_snapper_player_name").row(0) == (
        "B.Barker",
        "E.Albright",
    )


def test_an_older_sportsdataverse_builds_without_them_and_says_so(monkeypatch):
    monkeypatch.setitem(
        sys.modules, "sportsdataverse.nfl.shield_pbp.extras", None
    )  # import raises ImportError
    df = pl.DataFrame({"game_id": ["g"], "desc": ["x"]})
    with pytest.warns(UserWarning, match="predates shield_pbp.extras"):
        assert _add_sdv_extras(df).equals(df)
