"""Offline tests for ``nfl_espn_build.nfl_feed`` over a real 2005 text-less game.

The fixture (``tests/fixtures/espn_nfl_2005``) is ESPN event 250911002 (2005 week 1,
HOU @ BUF) and its ``nfl_model_pbp`` rows; see its README.
"""

from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build import nfl_feed, process, reshapers

FIX = Path(__file__).parent / "fixtures" / "espn_nfl_2005"
FIX_2025 = Path(__file__).parent / "fixtures" / "espn_nfl"
EVENT = 250911002
GAME_ID = "2005_01_HOU_BUF"


def _summary() -> dict:
    with gzip.open(FIX / "raw" / "2005" / f"{EVENT}.json.gz", "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _model_pbp() -> pl.DataFrame:
    return pl.read_parquet(FIX / "model_pbp_2005_HOU_BUF.parquet")


def _rows() -> dict[int, dict]:
    return {int(r["play_id"]): r for r in _model_pbp().iter_rows(named=True) if r["desc"]}


def test_fill_play_text_joins_espn_sequence_to_gsis_play_id():
    summary = _summary()
    plays = nfl_feed._drive_plays(summary)
    assert plays and not any(p.get("text") for p in plays)  # ESPN 2005: stub plays
    rows = _rows()
    off = next(p for p in plays if int(p["sequenceNumber"]) in rows)
    off["period"] = {**off["period"], "number": rows[int(off["sequenceNumber"])]["qtr"] % 4 + 1}
    n = nfl_feed.fill_play_text(summary, rows)
    filled = [p for p in plays if p.get("text")]
    assert off in filled  # ESPN's quarter is off by one on some plays; GSIS's replaces it
    assert n == len(filled) and n > 0.9 * sum(
        p["type"].get("text") not in nfl_feed._NO_FEED_TYPES for p in plays
    )
    for p in filled:
        assert p["text_source"] == nfl_feed.TEXT_SOURCE
        if int(p["sequenceNumber"]) in rows:
            assert p["text"] == rows[int(p["sequenceNumber"])]["desc"]
            assert p["period"]["number"] == rows[int(p["sequenceNumber"])]["qtr"]  # GSIS quarter
    # timeouts and period ends have no GSIS play row: never filled
    assert not any(p.get("text") for p in plays if p["type"].get("text") in nfl_feed._NO_FEED_TYPES)
    # a play that already has text keeps it
    again = nfl_feed.fill_play_text(summary, rows)
    assert again == 0


def test_fill_play_text_rejects_an_id_at_another_clock_and_falls_back_by_window():
    rows = _rows()
    summary = _summary()
    plays = [p for p in nfl_feed._drive_plays(summary) if int(p["sequenceNumber"]) in rows]
    rush = next(p for p in plays[10:] if p["type"].get("text") == "Rush")
    seq = int(rush["sequenceNumber"])
    # the id lands on a play 3+ minutes away (an off-by-one id onto another row): no exact match
    other = next(
        pid
        for pid, r in rows.items()
        if r["time"] and abs(nfl_feed._secs(r["time"]) - nfl_feed._secs(rows[seq]["time"])) > 180
    )
    rush["sequenceNumber"] = str(other)
    nfl_feed.fill_play_text(summary, rows)
    # ...the window fallback still finds the rush's own GSIS row between its matched neighbors
    assert rush["text"] == rows[seq]["desc"]

    # with no clock to tell the rows apart (both neighbors' ids broken), nothing is guessed
    summary = _summary()
    plays = nfl_feed._drive_plays(summary)
    for p in plays:
        p["sequenceNumber"] = "999999"
        p["clock"] = {"displayValue": "99:99"}
    assert nfl_feed.fill_play_text(summary, rows) == 0


def test_window_fallback_needs_the_plays_state_and_typeless_rows_are_dropped():
    rows = _rows()
    summary = _summary()
    plays = [p for p in nfl_feed._drive_plays(summary) if int(p["sequenceNumber"]) in rows]
    rush = next(p for p in plays[10:] if p["type"].get("text") == "Rush" and p["start"].get("down"))
    rush["sequenceNumber"] = "999999"
    rush["start"] = {
        **rush["start"],
        "down": rush["start"]["down"] % 4 + 1,
    }  # ESPN's state disagrees
    # ESPN's type-less row carrying the final score at 0:00 (2005_02_DET_CHI and five more)
    junk = {
        "sequenceNumber": "1",
        "clock": {"displayValue": "0:00"},
        "homeScore": 38,
        "awayScore": 6,
    }
    summary["drives"]["previous"][0]["plays"].insert(0, junk)
    nfl_feed.fill_play_text(summary, rows)
    assert not rush.get("text")
    assert junk not in nfl_feed._drive_plays(summary)
    assert all((p.get("type") or {}).get("text") for p in nfl_feed._drive_plays(summary))


def test_fill_play_text_uses_each_gsis_row_once_and_needs_a_clock():
    rows = _rows()
    summary = _summary()
    plays = [
        p
        for p in nfl_feed._drive_plays(summary)
        if int(p["sequenceNumber"]) in rows and p["type"].get("text") == "Rush"
    ]
    first, dupe, clockless = plays[3], plays[4], plays[5]
    # ESPN repeats a play id at the same clock: the row goes to the first play only
    dupe.update(sequenceNumber=first["sequenceNumber"], clock=dict(first["clock"]))
    clockless.pop("clock")
    nfl_feed.fill_play_text(summary, rows)
    assert first["text"] == rows[int(first["sequenceNumber"])]["desc"]
    assert dupe.get("text") != first["text"]
    assert not clockless.get("text")


def test_feed_rows_remembers_a_failed_load(monkeypatch):
    import sportsdataverse.nfl as sdv_nfl

    calls = []

    def boom(seasons, **kw):
        calls.append(seasons)
        raise OSError("release unreachable")

    monkeypatch.setattr(sdv_nfl, "load_nfl_pbp", boom)
    monkeypatch.setattr(nfl_feed, "_LOAD_ERRORS", {})
    nfl_feed.feed_rows.cache_clear()
    for _ in range(3):
        with pytest.raises(OSError):
            nfl_feed.feed_rows(1998)
    assert calls == [[1998]]
    nfl_feed.feed_rows.cache_clear()


def test_gate_counts_a_feed_season_game_as_expected(tmp_path, monkeypatch):
    import shutil

    from nfl_espn_build import gate

    monkeypatch.setattr(nfl_feed, "feed_rows", lambda season: {GAME_ID: _rows()})
    shutil.copytree(FIX, tmp_path / "nfl" / "espn")
    assert gate.expected_games(tmp_path, 2005) == ({EVENT}, 0, 0)
    assert gate.expected_games(tmp_path / "nfl" / "espn", 2005) == ({EVENT}, 0, 0)


def test_label_only_text_is_filled_and_real_text_keeps_its_row():
    # 2006-2008: ESPN writes real text on some plays and only the type label ("Rush") on others
    rows = _rows()
    summary = _summary()
    drive = next(
        d
        for d in summary["drives"]["previous"]
        if sum(
            int(p["sequenceNumber"]) in rows and p["type"].get("text") == "Rush" for p in d["plays"]
        )
        >= 2
    )
    rushes = [
        p
        for p in drive["plays"]
        if int(p["sequenceNumber"]) in rows and p["type"].get("text") == "Rush"
    ]
    labeled, real = rushes[0], rushes[1]
    labeled["text"] = "Rush "
    real["text"] = "J.Smith right end to BUF 30 for 4 yards (K.Jones)."
    # a text-less twin at the real play's clock and state whose id joins nothing: the window would
    # take the real play's GSIS row if that row were not already the real play's
    twin = {**copy.deepcopy(real), "sequenceNumber": "999999"}
    twin.pop("text")
    drive["plays"].insert(drive["plays"].index(real) + 1, twin)
    nfl_feed.fill_play_text(summary, rows)
    assert labeled["text"] == rows[int(labeled["sequenceNumber"])]["desc"]
    assert labeled["text_source"] == nfl_feed.TEXT_SOURCE
    assert real["text"].startswith("J.Smith") and "text_source" not in real
    assert not twin.get("text")


def test_a_game_whose_ids_do_not_join_is_left_untouched():
    # 2008 PHI-DAL and the AFC Championship carry ESPN's own small ids: the window alone would only guess
    rows = _rows()
    summary = _summary()
    for k, p in enumerate(nfl_feed._drive_plays(summary)):
        p["sequenceNumber"] = str(900000 + k)
    before = copy.deepcopy(summary)
    assert nfl_feed.fill_play_text(summary, rows) == 0
    assert summary == before


@pytest.mark.parametrize(
    ("text", "textless"),
    [
        (None, True),
        ("Rush", True),
        ("Pass Completion", True),  # ESPN 2006-2008 label on a "Pass" play
        ("Face Mask (15 Yards)", True),
        ("Larry Johnson rush for a 1 yard Touchdown.", True),  # ESPN scoring summary
        ("T.J. Duckett rush for a 1 yard Touchdown.", True),  # initials are not a GSIS name
        ("(14:55) L.Jordan left end to OAK 35 for 7 yards (E.Wilson, R.Seymour).", False),
        ("J.Elam extra point is GOOD, Center-M.Schneck, Holder-M.Koenen.", False),
        ("P.Hillis up the middle to CIN 35 for 2 yards (R.Maualuga; Dh.Jones).", False),
    ],
)
def test_textless_means_no_gsis_style_description(text, textless):
    assert nfl_feed._textless({"text": text, "type": {"text": "Pass"}}) is textless


def test_down_reads_espn_no_down_markers_as_none():
    assert [nfl_feed._down(v) for v in (-1, 0, None, "x", 3)] == [None, None, None, None, 3]


def test_apply_feed_text_only_in_feed_seasons(monkeypatch):
    calls = []
    monkeypatch.setattr(
        nfl_feed, "feed_rows", lambda season: calls.append(season) or {GAME_ID: _rows()}
    )
    assert nfl_feed.apply_feed_text(_summary(), 2009, GAME_ID) == 0 and calls == []
    assert nfl_feed.apply_feed_text(_summary(), 2006, GAME_ID) > 100 and calls == [2006]
    assert nfl_feed.apply_feed_text(_summary(), 2005, "2005_01_XXX_YYY") == 0
    assert nfl_feed.apply_feed_text(_summary(), 2005, GAME_ID) > 100


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.setattr(nfl_feed, "feed_rows", lambda season: {GAME_ID: _rows()})
    monkeypatch.setattr(process, "schedule_lines", lambda season: {})


def test_feed_season_game_is_processed_with_nfl_text(tmp_path, feed):
    cache = tmp_path / "cache"
    ev = {"espn_event_id": EVENT, "game_id": GAME_ID}
    assert process._process_one((str(FIX), 2005, ev, str(cache))) == (EVENT, "processed")
    path = process.final_path(cache, 2005, EVENT)
    final = process.read_final(path)
    assert final["text_source"] == nfl_feed.TEXT_SOURCE and not final["box_only"]
    assert process.final_is_current(path)

    pbp = reshapers.reshape_pbp(final)
    assert pbp.height > 100 and pbp.schema["text_source"] == pl.String
    assert set(pbp["text_source"].unique()) == {"nfl_gsis", "espn"}
    assert (
        pbp.filter(pl.col("text_source") == "espn")["type.text"]
        .is_in(list(nfl_feed._NO_FEED_TYPES))
        .mean()
        > 0.9
    )  # the ESPN-text rows are the timeouts and period ends

    # oracle: each rush's rusher and yards are the GSIS row's (the processor parses the 2005
    # text format); ESPN's skeleton is the row set, so a GSIS play ESPN lacks (a kneel at 1:18) is not here
    gsis = _model_pbp().filter(pl.col("rush_attempt") == 1).rename({"play_id": "sequenceNumber"})
    rushes = pbp.filter(pl.col("rush") == True, pl.col("text_source") == "nfl_gsis").join(  # noqa: E712
        gsis, on="sequenceNumber", how="inner", suffix="_gsis"
    )
    assert rushes.height >= 50
    assert (rushes["rusher_player_name"] == rushes["rusher_player_name_gsis"]).all()
    assert (rushes["yds_rushed"] == rushes["yards_gained"]).all()

    # the final score is the box score's
    comps = final["header"]["competitions"][0]["competitors"]
    home = next(int(c["score"]) for c in comps if c["homeAway"] == "home")
    away = next(int(c["score"]) for c in comps if c["homeAway"] == "away")
    assert (pbp["homeScore"][-1], pbp["awayScore"][-1]) == (home, away)


def test_feed_season_final_from_before_this_fill_is_not_current(tmp_path, feed):
    cache = tmp_path / "cache"
    ev = {"espn_event_id": EVENT, "game_id": GAME_ID}
    process._process_one((str(FIX), 2005, ev, str(cache)))
    path = process.final_path(cache, 2005, EVENT)
    final = process.read_final(path)
    assert process.final_is_current(path)
    # a game the feed left as it was (all real ESPN text, or ids that do not join) is current too
    process.write_final(path, {**final, "text_source": "espn"})
    assert process.final_is_current(path)
    stale = [
        {**final, "feed_rev": None},
        {**final, "feed_rev": nfl_feed.FEED_REV - 1},  # an older fill
        {k: v for k, v in final.items() if k not in ("text_source", "feed_rev")},  # pre-feed final
    ]
    for f in stale:
        process.write_final(path, f)
        assert not process.final_is_current(path)


def test_feed_season_game_the_feed_leaves_alone_is_current(tmp_path, feed, monkeypatch):
    # 2008: 151 games carry ESPN's own GSIS-style text on every play, so the fill reports 0;
    # stamped with the current FEED_REV, their finals are not rebuilt on every run
    real = nfl_feed.apply_feed_text
    monkeypatch.setattr(process, "apply_feed_text", lambda *a: real(*a) and 0)
    cache = tmp_path / "cache"
    process._process_one((str(FIX), 2005, {"espn_event_id": EVENT, "game_id": GAME_ID}, str(cache)))
    path = process.final_path(cache, 2005, EVENT)
    final = process.read_final(path)
    assert (final["text_source"], final["feed_rev"]) == ("espn", nfl_feed.FEED_REV)
    assert process.final_is_current(path)


def test_non_feed_season_pbp_is_stamped_espn(monkeypatch):
    monkeypatch.setattr(process, "schedule_lines", lambda season: {})
    with gzip.open(FIX_2025 / "raw" / "2025" / "401772510.json.gz", "rt", encoding="utf-8") as fh:
        summary = json.load(fh)
    final = process.build_final(copy.deepcopy(summary), [], 401772510)
    pbp = reshapers.reshape_pbp(final)
    assert pbp.height > 100 and pbp["text_source"].unique().to_list() == ["espn"]
