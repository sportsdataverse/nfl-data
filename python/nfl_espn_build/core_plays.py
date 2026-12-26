"""Whole play lists for the six games of October 10, 2004 whose ESPN summaries stop in the first quarter.

The saved summaries of :data:`GAMES` end after 13 to 20 plays. ESPN's core API still has every play, in the
same words and with the same ids, so ``data/core_plays_2004.json.gz`` keeps those lists as served
(``{event id: items}``, captured 2026-12-26) and :func:`restore` rebuilds the summary's drives from them.

ESPN's core drive list is cut off too, but a 2004 play id names its drive: event id, two digits of drive, two
of play (true of 8,219 of the 8,243 drives in the season's whole summaries). The drive's own fields (team,
result, spots, clock) are read from its plays, the way ESPN fills them in those summaries.
:func:`_correct` holds the few places where ESPN's list itself is wrong.
"""

from __future__ import annotations

import functools
import gzip
import json
from pathlib import Path
from typing import Any

from nfl_espn_build.nfl_feed import _drive_plays, _secs
from nfl_espn_build.phi_was import _summary_play

GAMES = frozenset({241010006, 241010011, 241010017, 241010018, 241010023, 241010034})
#: stamped on these games' finals; bump it when the rebuild changes so their cached finals rebuild
CORE_REV = 1
#: sdv-py builds no plays from a completed game under this many, so a summary with more is not cut off
_WHOLE = 50
_FILE = Path(__file__).parent / "data" / "core_plays_2004.json.gz"

#: play type -> ESPN's (result, displayResult) of the drive it ends
_RESULTS = {
    "Kickoff Return (Offense)": ("KICKOFF", "Kickoff"),
    "Punt Return": ("PUNT", "Punt"),
    "Pass Interception": ("INT", "Interception"),
    "Fumble Recovery (Opponent)": ("FUMBLE", "Fumble"),
    "Passing Touchdown": ("PASSING TD", "Passing TD"),
    "Rushing Touchdown": ("RUSHING TD", "Rushing TD"),
    "Interception Return Touchdown": ("INT TD", "Interception TD"),
    "Fumble Return Touchdown": ("FUMBLE RETURN TD", "Fumble Return Touchdown"),
    "Rush": ("RUSH", "Rush"),
    "Pass Completion": ("PASS COMPLETE", "Pass Complete"),
    "Pass Incompletion": ("INCOMPLETE", "Incomplete"),
    "Sack": ("SACK", "Sack"),
}
#: ESPN files a returned turnover as the scoring team's own drive; this is what it was to the team that lost the ball
_LOST = {
    "Interception Return Touchdown": _RESULTS["Pass Interception"],
    "Fumble Return Touchdown": _RESULTS["Fumble Recovery (Opponent)"],
}
_NOT_SNAPS = {"Kickoff Return (Offense)", "Punt Return", "Fumble Recovery (Opponent)"}
_MARKERS = ("Start of ", "End of ")
_STOPPAGES = {None, "End Period", "Timeout"}
#: these drives belong to the team that has the ball after the play that names them
_TAKEN = {"KICKOFF", "INT TD", "FUMBLE RETURN TD"}
#: ESPN ends these drives where the last play began, and those where the play before it began
_ENDS_AT_LAST = {"MADE FG", "POSS. ON DOWNS"}
_ENDS_BEFORE_LAST = {"PUNT", "INT", "FUMBLE", "MISSED FG"}
#: ESPN writes the spots with today's abbreviation, not the one the team had
_SPOT_NAMES = {"OAK": "LV"}
#: Two catches our own play-by-play starts a yard farther out. Both ended at the 1, but from ESPN's spot the
#: gain reaches the goal line, which sdv-py takes for a touchdown.
_STARTS = {
    "2410100110808": {
        "yardLine": 7,
        "distance": 7,
        "downDistanceText": "2nd & 7 at IND 7",
        "shortDownDistanceText": "2nd & 7",
        "possessionText": "IND 7",
    },
    "2410100173001": {
        "yardLine": 46,
        "downDistanceText": "1st & 10 at NE 46",
        "possessionText": "NE 46",
    },
}
#: the drive ESPN split in two (see :func:`_correct`)
_SAME_DRIVE = {"24101001823": "24101001822"}


@functools.lru_cache(maxsize=1)
def _lists() -> dict[str, list[dict[str, Any]]]:
    with gzip.open(_FILE, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _type(play: dict[str, Any]) -> str | None:
    return (play.get("type") or {}).get("text")


def _result(play: dict[str, Any]) -> tuple[str, str] | None:
    """The result a drive has if this play ends it; ``None`` for a try, penalty, timeout or marker."""
    if "field goal" in play["text"]:
        return ("MISSED FG", "Missed FG") if "no good" in play["text"] else ("MADE FG", "Made FG")
    if "turnover on downs" in play["text"]:
        return "POSS. ON DOWNS", "Poss. on downs"
    return _RESULTS.get(_type(play))


def _correct(plays: dict[str, dict[str, Any]]) -> None:
    """Fix, in place, the few plays where our own play-by-play shows ESPN's list wrong about a score or a drive.

    TB-NO, third quarter, 2:58: a Tampa Bay penalty on a field goal gave New Orleans a first down at the 3.
    ESPN kept it fourth down, so the next incompletion "turned the ball over" and the touchdown after it began
    a new drive at the wrong goal line.
    """
    for play_id, start in _STARTS.items():
        if play_id in plays:
            plays[play_id]["start"].update(start)
    if "2410100182211" in plays:
        penalty, incompletion, touchdown = (plays[f"241010018{n}"] for n in (2210, 2211, 2301))
        first, second = (
            {
                **incompletion["start"],
                "down": down,
                "downDistanceText": f"{nth} & 3 at TB 3",
                "shortDownDistanceText": f"{nth} & 3",
            }
            for down, nth in ((1, "1st"), (2, "2nd"))
        )
        penalty["end"] = {**first, "yardsToEndzone": 3}
        incompletion["start"] = first
        incompletion["end"] = {**second, "yardsToEndzone": 3}
        incompletion["text"] = "Aaron Brooks (NOR) pass incomplete."
        touchdown["start"] = second


def _left_out(plays: list[dict[str, Any]]) -> bool:
    """No 2004 summary has the kickoff that starts a half or overtime, or a drive of period markers only."""
    ends = {_result(p) for p in plays} - {None, _RESULTS["Kickoff Return (Offense)"]}
    return plays[0]["text"].startswith(_MARKERS) and not ends


def _drive(
    drive_id: str,
    plays: list[dict[str, Any]],
    following: dict[str, Any] | None,
    teams: dict[str, dict[str, Any]],
    home: str,
) -> dict[str, Any]:
    """ESPN's drive record for ``plays``; ``following`` is the next drive's first play."""
    first = next(p for p in plays if not p["text"].startswith(_MARKERS))
    ends = [p for p in plays if _result(p)]
    moves = [p for p in plays if p in ends or _type(p) not in _STOPPAGES]
    lost = _LOST.get(_type(following)) if following else None
    if not (lost or ends):
        raise ValueError(f"drive {drive_id}: no play says how it ended")
    last = moves[-1] if lost else ends[-1]
    result = lost or _result(last)
    kickoff = result[0] == "KICKOFF"
    team = last["end" if result[0] in _TAKEN else "start"]["team"]["id"]

    def boundary(play: dict[str, Any], yard_line: int) -> dict[str, Any]:
        names = (teams[t]["abbreviation"] for t in sorted(teams, key=lambda t: t != home))
        own, other = (_SPOT_NAMES.get(name, name) for name in names)
        spot = f"{own} {yard_line}" if yard_line < 50 else f"{other} {100 - yard_line}"
        return {
            "period": {"type": "quarter", "number": play["period"]["number"]},
            "clock": play["clock"],
            "yardLine": yard_line,
            "text": "50" if yard_line == 50 else spot,
        }

    start = 0 if kickoff else first["start"]["yardLine"]
    if result[0] in _ENDS_BEFORE_LAST and not lost:
        end = moves[-2:][0]["start"]["yardLine"]
    else:
        end = last["start" if result[0] in _ENDS_AT_LAST else "end"]["yardLine"]
    yards = 0 if kickoff else (end - start) * (1 if team == home else -1)
    quarters = last["period"]["number"] - first["period"]["number"]
    elapsed = (
        quarters * 900
        + _secs(first["clock"]["displayValue"])
        - _secs(last["clock"]["displayValue"])
    )
    n = 1 if kickoff else sum(_type(p) not in _NOT_SNAPS for p in ends) + bool(lost)
    took = f"{elapsed // 60}:{elapsed % 60:02}"
    drive = {
        "id": drive_id,
        "team": teams[team],
        "start": boundary(first, start),
        "end": boundary(last, end),
        "timeElapsed": {"displayValue": took},
        "yards": yards,
        "isScore": any(p["scoringPlay"] for p in plays),
        "offensivePlays": n,
        "result": result[0],
        "shortDisplayResult": result[0],
        "displayResult": result[1],
        "plays": plays,
    }
    if not kickoff:
        units = f"play{'s' * (n != 1)}", f"yard{'s' * (abs(yards) != 1)}"
        drive["description"] = f"{n} {units[0]}, {yards} {units[1]}, {took}"
    return drive


def restore(summary: dict[str, Any], event_id: int) -> dict[str, Any]:
    """The summary with every drive of the game; as it is for any other game, or once ESPN's own is whole."""
    if event_id not in GAMES or len(_drive_plays(summary)) >= _WHOLE:
        return summary
    items = sorted(_lists()[str(event_id)], key=lambda p: int(p["id"]))
    sides = {c["homeAway"]: c for c in summary["header"]["competitions"][0]["competitors"]}
    score = {side: int(c["score"]) for side, c in sides.items()}
    if score != {side: items[-1][f"{side}Score"] for side in score}:
        raise ValueError(f"{event_id}: the core plays end on another score than the summary")
    plays = {item["id"]: _summary_play(item) for item in items}
    _correct(plays)
    groups: dict[str, list[dict[str, Any]]] = {}
    for play_id, play in plays.items():
        drive_id = play_id[:-2]
        groups.setdefault(_SAME_DRIVE.get(drive_id, drive_id), []).append(play)
    groups = {k: v for k, v in groups.items() if not _left_out(v)}
    teams = {d["team"]["id"]: d["team"] for d in summary["drives"]["previous"]}
    home = sides["home"]["team"]["id"]
    heads = [group[0] for group in groups.values()][1:] + [None]
    drives = [
        _drive(drive_id, group, following, teams, home)
        for (drive_id, group), following in zip(groups.items(), heads, strict=True)
    ]
    return {**summary, "drives": {"previous": drives}}
