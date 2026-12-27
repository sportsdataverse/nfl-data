"""Restore the one missing 2014 PHI at WAS drive tree from captured records.

Core supplies the plays and drive membership. The NFL gamebook supplies the
drive facts missing even from the individual Core drive endpoints. This is
deliberately not a generic fallback for feeds with no play-by-play.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

import polars as pl

EVENT = 400554366
GAME = "2014_16_PHI_WAS"
SOURCE = "espn_core_gamebook_v1"
# Gamebook Q2, 1:28 and native drive 9 agree on one late filing. Core has
# this ten-yard catch after the next two completions, at the wrong clock.
_ERTZ = 4005543661960
_AFTER_PENALTY = 4005543661873
_BEFORE_CATCH = 4005543661908
# The pinned processor sorts by numeric ID, not input position. Use a private
# ordering key between the adjacent real IDs during computation only.
_SORT_KEY = _AFTER_PENALTY + 1

# Canonical JSON hashes, independent of transport gzip and line endings.
_CORE = "53bf7636f25267a65eae33e8bd75e52226f0cb5f57a5501ce379e29dfe77a305"
_CHART = "18766042f8a26f4a93451fb2383db1f1b19dc2d4e7e1a32a2016230ee3502003"
_RESULTS = {
    "TD": "Touchdown",
    "FG": "Field Goal",
    "INT": "Interception",
    "PUNT": "Punt",
    "FUMBLE": "Fumble",
    "MISSED FG": "Missed FG",
    "END OF HALF": "End of Half",
    "END OF GAME": "End of Game",
}
_PLAY_KEYS = frozenset(
    "id sequenceNumber type text awayScore homeScore period clock scoringPlay priority "
    "modified wallclock teamParticipants isPenalty statYardage start end isTurnover "
    "scoringType pointAfterAttempt".split()
)


def _verify(payload: Any, expected: str, label: str) -> None:
    data = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"{EVENT}: missing or changed {label} in nfl-raw recovery")


def _ref_id(value: dict[str, str]) -> str:
    return value["$ref"].split("?")[0].rsplit("/", 1)[-1]


def _summary_play(item: dict[str, Any]) -> dict[str, Any]:
    play = {k: v for k, v in item.items() if k in _PLAY_KEYS}
    # Site summaries carry only the display clock. Core's extra numeric
    # value would otherwise introduce a season-wide clock.value column.
    play["clock"] = {"displayValue": item["clock"]["displayValue"]}
    for key in ("start", "end"):
        side = play[key]
        if side.get("team"):
            play[key] = {**side, "team": {"id": _ref_id(side["team"])}}
    if int(item["id"]) == _ERTZ:
        play["clock"] = {"displayValue": "1:28"}
        play["text"] = "(1:28) (Shotgun) " + play["text"].removeprefix("(1:34) ")
    return play


def _boundary(elapsed: int, yard_line: int, *, end: bool) -> dict[str, Any]:
    # At halftime the preceding drive ends at 0:00 and the next starts at 15:00.
    quarter = (elapsed - int(end)) // 900 + 1
    minutes, seconds = divmod(quarter * 900 - elapsed, 60)
    text = f"WSH {yard_line}" if yard_line < 50 else f"PHI {100 - yard_line}"
    return {
        "period": {"type": "quarter", "number": quarter},
        "clock": {"displayValue": f"{minutes}:{seconds:02}"},
        "yardLine": yard_line,
        "text": "50" if yard_line == 50 else text,
    }


def recover(
    summary: dict[str, Any], core: Any, chart: Any, participants: list[dict[str, Any]]
) -> dict[str, Any]:
    """Reconstruct a new in-memory summary. Fail closed on a stale capture."""
    _verify(core, _CORE, "Core plays")
    _verify(chart, _CHART, "drive chart")
    header = summary["header"]
    comp = header["competitions"][0]
    teams = {int(t["team"]["id"]): t["team"] for t in comp["competitors"]}
    scores = {t["homeAway"]: (int(t["team"]["id"]), int(t["score"])) for t in comp["competitors"]}
    if (
        header["season"]["year"] != 2014
        or header["season"]["type"] != 2
        or header["week"] != 16
        or int(header["id"]) != EVENT
        or int(comp["id"]) != EVENT
        or scores != {"home": (28, 27), "away": (21, 24)}
        or not comp["status"]["type"]["completed"]
    ):
        raise ValueError(f"{EVENT}: unexpected summary identity or result")
    items = core["items"]
    if [(p["id"], p["sequenceNumber"]) for p in items] != [
        (p["id"], p["sequenceNumber"]) for p in participants
    ]:
        raise ValueError(f"{EVENT}: archived participant IDs disagree with Core")

    def score(p: dict[str, Any]) -> tuple[str, int, int]:
        return p["id"], p["homeScore"], p["awayScore"]

    if [score(p) for p in items if p["scoringPlay"]] != [score(p) for p in summary["scoringPlays"]]:
        raise ValueError(f"{EVENT}: scoring plays disagree with the summary")
    groups: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        if item["type"]["text"] == "Coin Toss":
            continue
        groups.setdefault(_ref_id(item["drive"]), []).append(_summary_play(item))
    drives = []
    elapsed = 0
    for row in chart["drives"]:
        drive_id = f"{EVENT}{row['drive']}"
        plays = sorted(groups.pop(drive_id), key=lambda p: int(p["sequenceNumber"]))
        if row["drive"] == 9:
            late = next(p for p in plays if int(p["id"]) == _ERTZ)
            plays.remove(late)
            target = next(i for i, p in enumerate(plays) if int(p["id"]) == _BEFORE_CATCH)
            plays.insert(target, late)
        team = row["team"]
        start = row["start"]
        yards = row["gain"] + row["penalty"]
        stop = start + yards * (1 if team == 28 else -1)
        duration = row["duration"]
        minutes, seconds = map(int, duration.split(":"))
        finish = elapsed + minutes * 60 + seconds
        result = row["result"]
        scored = any(p["scoringPlay"] for p in plays)
        if scored != (result in {"TD", "FG"}):
            raise ValueError(f"{drive_id}: drive result disagrees with Core")
        n = row["plays"]
        drives.append(
            {
                "id": drive_id,
                "team": {**teams[team], "shortDisplayName": teams[team]["name"]},
                "plays": plays,
                "start": _boundary(elapsed, start, end=False),
                "end": _boundary(finish, stop, end=True),
                "yards": yards,
                "timeElapsed": {"displayValue": duration},
                "isScore": scored,
                "offensivePlays": n,
                "result": result,
                "shortDisplayResult": result,
                "displayResult": _RESULTS[result],
                "description": f"{n} play{'s' if n != 1 else ''}, {yards} yards, {duration}",
            }
        )
        elapsed = finish
    if elapsed != 3600 or groups:
        raise ValueError(f"{EVENT}: incomplete drive chart")
    # The site summary says "none" for its own feed. Identify this derived
    # play tree explicitly and leave the raw header unchanged.
    competition = {**comp, "playByPlaySource": SOURCE}
    return {
        **summary,
        "header": {**header, "competitions": [competition]},
        "drives": {"previous": drives},
    }


def _replace_key(frame: pl.DataFrame, column: str, before: int, after: int) -> pl.DataFrame:
    if (frame[column] == before).sum() != 1 or (frame[column] == after).any():
        raise ValueError(f"{EVENT}: unexpected {column} while ordering the Ertz catch")
    return frame.with_columns(pl.col(column).replace(before, after))


def process_ordered(
    summary: dict[str, Any],
    participants: pl.DataFrame,
    odds: dict[str, Any] | None,
    snap_clocks: dict[int, tuple[int, str]] | None = None,
):
    """Apply a private sort key without changing any exported ESPN identity."""
    from sportsdataverse.nfl import NFLPlayProcess

    working = deepcopy(summary)
    plays = working["drives"]["previous"][8]["plays"]
    if any(int(p["id"]) == _SORT_KEY for p in plays):
        raise ValueError(f"{EVENT}: sort key collision")
    at = next(i for i, p in enumerate(plays) if int(p["id"]) == _ERTZ)
    play = plays[at]
    play["id"] = str(_SORT_KEY)
    # End-spot repair uses the sequence rank independently of the ID sort.
    original_seq = int(play["sequenceNumber"])
    sort_seq = int(plays[at - 1]["sequenceNumber"]) + 1
    play["sequenceNumber"] = str(sort_seq)
    proc = NFLPlayProcess(
        gameId=EVENT,
        participants=_replace_key(participants, "play_id", _ERTZ, _SORT_KEY),
        join_participants=False,
        odds_override=odds,
        snap_clocks=snap_clocks,
    )
    proc.espn_nfl_pbp(summary=working)
    result = proc.run_processing_pipeline()
    frame = _replace_key(proc.plays_frame, "id", _SORT_KEY, _ERTZ)
    frame = _replace_key(frame, "sequenceNumber", sort_seq, original_seq)
    ids = frame["id"].to_list()
    index = ids.index(_ERTZ)
    if ids[index - 1 : index + 2] != [_AFTER_PENALTY, _ERTZ, _BEFORE_CATCH]:
        raise ValueError(f"{EVENT}: gamebook order lost in processor")
    result["plays"] = frame.to_dicts()
    result["drives"] = summary["drives"]
    return result, frame, proc.odds_source
