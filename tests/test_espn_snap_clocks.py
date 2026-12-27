"""The ESPN build hands the NFL's snap clocks to the processor (2014 on).

Game: the vendored 2025 DAL-PHI (``fixtures/espn_nfl``). ``SNAPS`` is nflverse's ``qtr`` / ``time`` on
its eight scoring plays, read 2026-12-27; ESPN stamps each of them 3 to 12 seconds later.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import sportsdataverse.nfl as sdv_nfl
from nfl_espn_build import nfl_feed, process
from nfl_espn_build.ingest import EspnStore
from sportsdataverse.nfl import nfl_pbp

FIX = Path(__file__).parent / "fixtures" / "espn_nfl"
EVENT, GAME_ID = 401772510, "2025_01_DAL_PHI"
SNAPS = {
    247: (1, "11:52"),
    547: (1, "06:01"),
    907: (2, "15:00"),
    1233: (2, "06:58"),
    1531: (2, "02:38"),
    1782: (2, "00:56"),
    2091: (2, "00:03"),
    2377: (3, "08:35"),
}
ROWS = {pid: {"play_id": pid, "qtr": float(q), "time": t} for pid, (q, t) in SNAPS.items()}


@pytest.fixture
def season(tmp_path, monkeypatch):
    """Build the season with ``feed`` as the NFL's rows; returns (final, the processor's snap_clocks)."""
    seen: list = []

    class Spy(sdv_nfl.NFLPlayProcess):
        def __init__(self, *args, **kwargs):
            seen.append(kwargs.get("snap_clocks"))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(sdv_nfl, "NFLPlayProcess", Spy)
    monkeypatch.setattr(process, "schedule_lines", lambda season: {})
    monkeypatch.delenv("SDV_PY_MODELS_STRICT", raising=False)

    def build(feed):
        monkeypatch.setattr(nfl_feed, "feed_rows", feed)
        tally = process.process_season(EspnStore(str(FIX)), 2025, tmp_path, workers=1)
        return process.read_final(process.final_path(tmp_path, 2025, EVENT)), seen, tally

    return build


def _unreadable(season):
    raise OSError("release unavailable")


def test_the_feeds_clocks_reach_the_processor(season):
    final, seen, _ = season(lambda s: {GAME_ID: ROWS})
    assert seen == [SNAPS] and final["snap_clocks"] == 8
    if not hasattr(nfl_pbp, "_scoring_snap_clock"):
        pytest.skip("this sportsdataverse-py is older than snap_clocks= and ignores it")
    got = {p["id"]: (p["clock.minutes"], p["clock.seconds"]) for p in final["plays"]}
    want = {int(f"{EVENT}{pid}"): (int(t[:2]), int(t[3:])) for pid, (_, t) in SNAPS.items()}
    assert {i: got[i] for i in want} == want


@pytest.mark.parametrize("feed", [lambda s: {}, lambda s: {"2025_01_KC_LAC": ROWS}, _unreadable])
def test_a_game_without_feed_rows_builds_on_espns_clock(season, feed):
    final, seen, tally = season(feed)
    assert tally.get("processed") == 1 and not seen[0] and final["snap_clocks"] == 0
    td = next(p for p in final["plays"] if p["id"] == int(f"{EVENT}247"))
    assert (td["clock.minutes"], td["clock.seconds"]) == (11, 49)


def test_a_final_from_before_the_games_clocks_is_rebuilt_once(season):
    season(lambda s: {})
    assert season(lambda s: {GAME_ID: ROWS})[0]["snap_clocks"] == 8
    _, seen, tally = season(lambda s: {GAME_ID: ROWS})
    assert len(seen) == 2 and tally == {"listed": 1, "cached": 1}
    # a feed that cannot be read later does not cost the game its clocks
    assert season(_unreadable)[0]["snap_clocks"] == 8 and len(seen) == 2


def test_only_a_strict_run_fails_on_an_unreadable_feed(monkeypatch):
    monkeypatch.setattr(nfl_feed, "feed_rows", _unreadable)
    monkeypatch.delenv("SDV_PY_MODELS_STRICT", raising=False)
    assert nfl_feed.snap_clocks(2025) == {} == nfl_feed.snap_clocks(2013)
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    assert nfl_feed.snap_clocks(2013) == {}  # never read before 2014
    with pytest.raises(OSError):
        nfl_feed.snap_clocks(2025)
