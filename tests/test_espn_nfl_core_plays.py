"""The six games of October 10, 2004 rebuilt from ESPN's core play lists.

The fixtures are nfl-raw's saved summaries of the six, which stop after 13 to 20 plays. No network.
"""

import copy
import gzip
import json
from pathlib import Path

import pytest
from nfl_espn_build import core_plays, process
from nfl_espn_build.ingest import EspnStore

ROOT = Path(__file__).parent / "fixtures" / "espn_nfl_2004"
STORE = EspnStore(str(ROOT))
#: event -> (away score, home score), drives, plays, last period
WHOLE = {
    241010006: ((26, 10), 29, 177, 4),
    241010011: ((14, 35), 30, 178, 4),
    241010017: ((10, 24), 30, 187, 4),
    241010018: ((20, 17), 28, 171, 4),
    241010023: ((23, 34), 35, 186, 4),
    241010034: ((34, 28), 34, 214, 5),
}


def _saved(event: int) -> dict:
    with gzip.open(ROOT / "raw" / "2004" / f"{event}.json.gz", "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _drives(event: int) -> dict[int, dict]:
    return {int(d["id"][9:]): d for d in STORE.summary(2004, event)["drives"]["previous"]}


@pytest.mark.parametrize("event", sorted(core_plays.GAMES))
def test_the_whole_game_is_there(event):
    score, n_drives, n_plays, last_period = WHOLE[event]
    drives = _drives(event)
    plays = [p for d in drives.values() for p in d["plays"]]
    ids = [int(p["id"]) for p in plays]
    assert (len(drives), len(plays)) == (n_drives, n_plays)
    assert ids == sorted(set(ids))
    assert (plays[-1]["awayScore"], plays[-1]["homeScore"]) == score
    assert plays[-1]["period"]["number"] == last_period
    assert plays[-1]["text"] == "End of the game."
    # every score of the summary's own list is a play of the drives
    assert {p["id"] for p in _saved(event)["scoringPlays"]} <= {p["id"] for p in plays}


@pytest.mark.parametrize("event", sorted(core_plays.GAMES))
def test_espns_own_drives_and_plays_come_back(event):
    own, drives = _saved(event)["drives"]["previous"], _drives(event)
    for drive in own:
        for play in drive["plays"]:
            # the same play but for the host of its participant links
            new = next(p for p in drives[int(drive["id"][9:])]["plays"] if p["id"] == play["id"])
            assert {**new, "teamParticipants": 0} == {**play, "teamParticipants": 0}
    # ESPN's last drive record was cut off with the plays; each one before it was complete
    for drive in own[:-1]:
        got = drives[int(drive["id"][9:])]
        assert {**got, "plays": 0} == {**drive, "plays": 0}


@pytest.mark.parametrize(
    ("event", "drive", "team", "result", "plays", "yards"),
    [
        (241010006, 7, "6", "PASSING TD", 11, 55),  # opens with a quarter marker, is a real drive
        (241010011, 27, "13", "INT", 2, 8),  # the next drive is the return touchdown
        (241010011, 28, "11", "INT TD", 1, 16),  # the scoring team's, not the passer's
        (241010018, 13, "27", "FUMBLE RETURN TD", 1, 23),
        (
            241010018,
            22,
            "18",
            "PASSING TD",
            10,
            77,
        ),  # ESPN split it at a turnover on downs that never was
        (241010018, 21, "27", "MISSED FG", 6, 37),
        # the last snap before the kick was somewhere else: the drive ends there, as in most of ESPN's own
        (241010017, 11, "17", "MISSED FG", 6, 19),
        (241010006, 21, "6", "MISSED FG", 8, 38),
        (241010017, 26, "15", "POSS. ON DOWNS", 12, 54),  # its last row is a New England penalty
        (241010034, 36, "16", "PASSING TD", 6, 81),  # overtime
    ],
)
def test_derived_drives(event, drive, team, result, plays, yards):
    got = _drives(event)[drive]
    assert (got["team"]["id"], got["result"]) == (team, result)
    assert (got["offensivePlays"], got["yards"]) == (plays, yards)


def _record(d: dict) -> list:
    ends = [[d[k]["text"], d[k]["yardLine"], d[k]["period"]["number"]] for k in ("start", "end")]
    clocks = [d[k]["clock"]["displayValue"] for k in ("start", "end")]
    took = d["timeElapsed"]["displayValue"]
    return [
        d["team"]["id"],
        d["result"],
        d["offensivePlays"],
        d["yards"],
        d["isScore"],
        *ends,
        *clocks,
        took,
    ]


def test_every_derived_drive_keeps_its_record():
    """All six games' drives as built on December 26, 2026, when the rules were checked against ESPN's own
    drives of 2004. A change here is a change in the published files: look at it, then save the new records.
    """
    want = json.loads((ROOT / "core_drives.json").read_text(encoding="utf-8"))
    got = {str(g): {str(n): _record(d) for n, d in _drives(g).items()} for g in core_plays.GAMES}
    assert got == want


def test_a_drive_over_a_quarter_break_keeps_its_length():
    # 0:20 of the third quarter to 11:10 of the fourth
    assert _drives(241010017)[26]["timeElapsed"] == {"displayValue": "4:10"}


def test_the_three_corrections():
    plays = {p["id"]: p for g in core_plays.GAMES for d in _drives(g).values() for p in d["plays"]}
    raw = {p["id"]: p for items in core_plays._lists().values() for p in items}
    # our play-by-play: 2nd & 7 at the IND 7, 1st & 10 at the NE 46, then 1st and 2nd down at the TB 3
    for play_id, yard_line, text in (
        ("2410100110808", 7, "2nd & 7 at IND 7"),
        ("2410100173001", 46, "1st & 10 at NE 46"),
    ):
        start = plays[play_id]["start"]
        assert start["yardLine"] == raw[play_id]["start"]["yardLine"] + 1 == yard_line
        assert start["downDistanceText"] == text
        assert text == f"{start['shortDownDistanceText']} at {start['possessionText']}"
        assert start["shortDownDistanceText"].endswith(f"& {start['distance']}")
    incompletion, touchdown = plays["2410100182211"], plays["2410100182301"]
    assert "turnover" in raw["2410100182211"]["text"] and "turnover" not in incompletion["text"]
    assert [(p["start"]["down"], p["start"]["yardLine"]) for p in (incompletion, touchdown)] == [
        (1, 97),
        (2, 97),
    ]
    penalty = plays["2410100182210"]
    assert penalty["end"]["yardsToEndzone"] == incompletion["end"]["yardsToEndzone"] == 3
    assert incompletion["end"]["team"]["id"] == touchdown["start"]["team"]["id"] == "18"
    # and nothing else is touched
    changed = {
        i
        for i, p in plays.items()
        if any(p[k] != raw[i][k] for k in ("text", "homeScore", "awayScore", "statYardage"))
        or any(
            p[s].get(k) != raw[i][s].get(k)
            for s in ("start", "end")
            for k in ("down", "distance", "yardLine")
        )
    }
    assert changed == {f"24101001{n}" for n in ("10808", "73001", "82210", "82211", "82301")}


def test_half_opening_kickoffs_stay_out_as_in_every_2004_summary():
    # 16 is only "End of the 2nd quarter."; 00, 17 and 33 are the kickoffs that start a half or overtime
    assert not {0, 16, 17} & set(_drives(241010006))
    assert not {0, 11, 33} & set(_drives(241010034))


def test_other_games_and_whole_summaries_are_left_alone():
    saved = _saved(241010006)
    assert core_plays.restore(saved, 241010001) is saved
    whole = STORE.summary(2004, 241010006)
    assert core_plays.restore(whole, 241010006) is whole


def test_a_list_of_another_score_is_refused():
    saved = copy.deepcopy(_saved(241010006))
    saved["header"]["competitions"][0]["competitors"][0]["score"] = "11"
    with pytest.raises(ValueError, match="another score"):
        core_plays.restore(saved, 241010006)


def test_the_game_builds_and_a_cached_stub_does_not_stand(tmp_path):
    event = 241010034
    ev = {"espn_event_id": event, "game_id": "2004_05_MIN_HOU"}
    assert process._process_one((str(ROOT), 2004, ev, str(tmp_path))) == (event, "processed")
    path = process.final_path(tmp_path, 2004, event)
    final = process.read_final(path)
    assert process.final_is_current(path)
    assert final["qa"].get("status") != process.NO_PLAYS_FRAME
    assert max(p["period.number"] for p in final["plays"]) == 5
    process.write_final(path, {k: v for k, v in final.items() if k != "core_rev"})
    assert not process.final_is_current(path)
    with pytest.raises(ValueError, match="stale"):
        process.load_season_finals(
            tmp_path, 2004
        )  # not strict: a cut must not lose the game quietly
    # the stamp is asked of these games only
    process.write_final(path, {**{k: v for k, v in final.items() if k != "core_rev"}, "id": 1})
    assert process.final_is_current(path)
