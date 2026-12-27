"""The ESPN build hands the NFL's snap clocks to the processor (2014 on).

Game: the vendored 2025 DAL-PHI (``fixtures/espn_nfl``). ``SNAPS`` is nflverse's ``qtr`` / ``time`` on
its eight scoring plays, read 2026-12-27; ESPN stamps each of them 3 to 12 seconds later.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
import sportsdataverse.nfl as sdv_nfl
from nfl_espn_build import cli, nfl_feed, phi_was, process
from nfl_espn_build.ingest import EspnStore
from sportsdataverse.errors import NoDataError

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


def _unpublished(season):
    raise NoDataError("no such asset")


def test_the_feeds_clocks_reach_the_processor(season):
    final, seen, _ = season(lambda s: {GAME_ID: ROWS})
    assert seen == [SNAPS] and final["snap_clocks"] == 8
    got = {p["id"]: (p["clock.minutes"], p["clock.seconds"]) for p in final["plays"]}
    want = {int(f"{EVENT}{pid}"): (int(t[:2]), int(t[3:])) for pid, (_, t) in SNAPS.items()}
    assert {i: got[i] for i in want} == want


@pytest.mark.parametrize("feed", [lambda s: {}, lambda s: {"2025_01_KC_LAC": ROWS}, _unpublished])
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
    # a feed that cannot be read later, or lost rows, does not cost the game its clocks
    fewer = {pid: ROWS[pid] for pid in list(ROWS)[:5]}
    for feed in (_unreadable, _unpublished, lambda s: {GAME_ID: fewer}):
        final, _, tally = season(feed)
        assert final["snap_clocks"] == 8 and tally["cached"] == 1
    assert len(seen) == 2


def test_more_or_corrected_clocks_rebuild_the_final(season):
    late = ROWS | {547: ROWS[547] | {"time": "05:58"}}
    feeds = [
        {pid: late[pid] for pid in list(ROWS)[:5]},
        late,
        ROWS,
    ]  # five clocks, eight, one corrected
    for n, rows in enumerate(feeds, 1):
        final, seen, _ = season(lambda s, rows=rows: {GAME_ID: rows})
        assert len(seen) == n and final["snap_clocks"] == len(rows) == len(seen[-1])
    assert seen[-1][547] == (1, "06:01")


def test_strict_requires_a_mapped_final_to_have_clocks_even_with_a_cache(
    season, monkeypatch, tmp_path
):
    final, seen, _ = season(lambda s: {})
    assert final["snap_clocks"] == 0
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    _, _, tally = season(lambda s: {"2025_01_KC_LAC": ROWS})
    assert tally.get("failed") == 1 and len(seen) == 1
    with pytest.raises(ValueError, match="missing or stale snap clocks"):
        process.load_season_finals(tmp_path, 2025, store=EspnStore(str(FIX)))
    final, _, tally = season(lambda s: {GAME_ID: ROWS})
    assert tally["processed"] == 1 and final["snap_clocks"] == 8


def test_strict_rechecks_the_cache_against_the_current_feed(season, monkeypatch, tmp_path):
    final, _, _ = season(lambda s: {GAME_ID: ROWS})
    store = EspnStore(str(FIX))
    path = process.final_path(tmp_path, 2025, EVENT)
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    assert process.load_season_finals(tmp_path, 2025, store=store)[0]["snap_clocks"] == 8
    process.write_final(path, final | {"snap_clocks_rev": None})
    with pytest.raises(ValueError, match="stale snap clocks"):
        process.load_season_finals(tmp_path, 2025, store=store)
    process.write_final(path, final)
    fewer = {k: v for k, v in ROWS.items() if k != 247}
    monkeypatch.setattr(nfl_feed, "feed_rows", lambda s: {GAME_ID: fewer})
    assert not process.final_is_current(path, nfl_feed.snap_clocks(2025)[GAME_ID])
    with pytest.raises(ValueError, match="stale snap clocks"):
        process.load_season_finals(tmp_path, 2025, store=store)


def test_a_strict_cut_requires_scoring_matches_and_keeps_partial_coverage(
    season, monkeypatch, tmp_path, caplog
):
    store = EspnStore(str(FIX))
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    # The real DAL-PHI opening kickoff cannot attest to a single scoring clock.
    kickoff = {40: {"play_id": 40, "qtr": 1, "time": "15:00"}}
    season(lambda s: {GAME_ID: kickoff})
    with pytest.raises(ValueError, match="no matching scoring snap clocks"):
        process.load_season_finals(tmp_path, 2025, store=store)
    subset = {pid: row for pid, row in ROWS.items() if pid != 247}
    season(lambda s: {GAME_ID: subset})
    assert process.load_season_finals(tmp_path, 2025, store=store)[0]["snap_clocks"] == 7
    assert "1 of 8 scores lack a matching NFL snap clock" in caplog.text


def test_the_oak_sea_exception_requires_its_scores_and_matching_quarters(caplog):
    # nfl-raw b60cbd17, 2014/400554385.json.gz. All scoring IDs and a matched
    # non-scoring play per period, with times from model_pbp_2014.parquet.
    scores = [
        (101908901, 1, 9, 10),
        (101959201, 1, 4, 7),
        (101999901, 1, 0, 0),
        (102877501, 2, 12, 24),
        (102994501, 2, 0, 54),
        (103864701, 3, 13, 52),
        (103974101, 3, 2, 58),
        (104854901, 4, 14, 50),
        (104908001, 4, 9, 19),
        (104999903, 4, 1, 52),
    ]
    anchors = [(54, 1, 15, 0), (1005, 2, 15, 0), (2361, 3, 15, 0), (3372, 4, 15, 0)]
    plays = [
        {
            "id": int(f"400554385{pid}"),
            "period.number": qtr,
            "clock.minutes": mins,
            "clock.seconds": secs,
            "scoringPlay": scoring,
        }
        for rows, scoring in [(scores, True), (anchors, False)]
        for pid, qtr, mins, secs in rows
    ]
    clocks = {pid: (qtr, "15:00") for pid, qtr, _, _ in anchors}
    args = (400554385, "2014_09_OAK_SEA")
    assert nfl_feed.score_clocks_covered(*args, {"plays": plays}, clocks)
    assert "10 of 10 scores lack a matching NFL snap clock" in caplog.text
    assert not nfl_feed.score_clocks_covered(*args, {"plays": plays}, {54: clocks[54]})
    assert not nfl_feed.score_clocks_covered(*args, {"plays": plays[1:]}, clocks)


def test_lost_flags_require_independent_evidence_of_a_scoreless_game():
    # Captured scoreless header only. This postponed event is separately excluded by the store.
    store = EspnStore(str(FIX.parent / "espn_recovery"))
    header = store.summary(2014, 400554331)["header"]
    assert nfl_feed.score_clocks_covered(400554331, "", {"header": header}, {})

    # 2023 MIN-LV had just one score, a field goal with 2:00 at the snap.
    args = (401547588, "2023_14_MIN_LV")
    clocks = {3852: (4, "02:00")}
    score = {
        "id": 4015475883852,
        "period.number": 4,
        "clock.minutes": 2,
        "clock.seconds": 0,
        "scoringPlay": True,
        "homeScore": 0,
        "awayScore": 3,
    }
    assert nfl_feed.score_clocks_covered(*args, {"plays": [score]}, clocks)
    assert not nfl_feed.score_clocks_covered(*args, {"plays": []}, clocks)
    for lost in (False, None):
        final = {"plays": [score | {"scoringPlay": lost}]}
        assert not nfl_feed.score_clocks_covered(*args, final, clocks)
        assert not nfl_feed.score_clocks_covered(*args, final | {"header": header}, clocks)
    summary = EspnStore(str(FIX)).summary(2025, EVENT)
    assert not nfl_feed.score_clocks_covered(EVENT, GAME_ID, {"header": summary["header"]}, SNAPS)


def test_ambiguous_and_malformed_rows_leave_other_clocks_intact(monkeypatch):
    # Replay the eight DAL-PHI feed rows with one duplicated key and one malformed clock.
    rows = [row | {"game_id": GAME_ID} for row in ROWS.values()]
    rows.append(rows[0] | {"time": None})
    rows[1]["time"] = "05:61"
    rows[2]["qtr"] = 99.0
    monkeypatch.setattr(sdv_nfl, "load_nfl_pbp", lambda *a, **kw: pl.DataFrame(rows))
    nfl_feed.feed_rows.cache_clear()
    try:
        clocks = nfl_feed.snap_clocks(2025)
        assert clocks[GAME_ID] == {k: v for k, v in SNAPS.items() if k not in (247, 547, 907)}
    finally:
        nfl_feed.feed_rows.cache_clear()


def test_a_published_feed_with_no_usable_times_follows_the_outage_path(season, monkeypatch):
    malformed = {pid: row | {"time": "15:99"} for pid, row in ROWS.items()}
    final, _, tally = season(lambda s: {GAME_ID: malformed})
    assert final["snap_clocks"] == 0 and tally["no_clocks"] == 1
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    _, _, tally = season(lambda s: {GAME_ID: malformed})
    assert tally["failed"] == 1


def test_the_order_of_the_clocks_does_not_change_their_hash():
    assert nfl_feed.clocks_rev(SNAPS) == nfl_feed.clocks_rev(dict(reversed(SNAPS.items())))
    assert nfl_feed.clocks_rev({}) is None


@pytest.mark.parametrize(("strict", "code"), [("", cli.HELD_EXIT), ("1", 1)])
def test_an_unreadable_season_builds_on_espns_clock_unless_strict(
    tmp_path, monkeypatch, strict, code
):
    asked = []

    def feed(season):
        asked.append(season)
        return _unreadable(season) if season == 2025 else {}

    monkeypatch.setattr(nfl_feed, "feed_rows", feed)
    monkeypatch.setattr(process, "schedule_lines", lambda season: {})
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", strict)
    dirs = ["--cache-dir", str(tmp_path / "c"), "--out", str(tmp_path / "o"), "--raw-dir", str(FIX)]
    assert cli.main(["--dataset", "team_box", "-s", "2025", "-e", "2026", *dirs]) == code
    assert asked == [2025, 2026]  # the next season still runs
    assert bool(list(tmp_path.rglob("team_box_2025.parquet"))) == (not strict)


def test_an_unpublished_season_raises_only_in_a_strict_run(monkeypatch):
    monkeypatch.setattr(nfl_feed, "feed_rows", _unpublished)
    monkeypatch.delenv("SDV_PY_MODELS_STRICT", raising=False)
    assert nfl_feed.snap_clocks(2025) == {}
    monkeypatch.setenv("SDV_PY_MODELS_STRICT", "1")
    assert nfl_feed.snap_clocks(2013) == {}  # never read before 2014
    with pytest.raises(NoDataError):
        nfl_feed.snap_clocks(2014)


def test_the_recovered_phi_was_game_gets_its_clocks_too(monkeypatch):
    class Stop(Exception):
        pass

    def spy(*args, **kwargs):
        raise Stop(kwargs["snap_clocks"])

    monkeypatch.setattr(sdv_nfl, "NFLPlayProcess", spy)
    store = EspnStore(str(FIX.parent / "espn_recovery"))
    summary, plays = store.summary(2014, phi_was.EVENT), store.plays(2014, phi_was.EVENT)
    with pytest.raises(Stop) as got:
        process.build_final(summary, plays, phi_was.EVENT, clocks=SNAPS)
    assert got.value.args == (SNAPS,)
