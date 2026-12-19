"""Restore the one missing 2014 PHI at WAS drive tree from captured records.

Core supplies the plays and drive membership. The NFL gamebook supplies the
drive facts missing even from the individual Core drive endpoints. This is
deliberately not a generic fallback for feeds with no play-by-play.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

EVENT = 400554366
GAME = "2014_16_PHI_WAS"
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
                "team": teams[team],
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
    competition = {**comp, "playByPlaySource": "espn_core_gamebook"}
    return {
        **summary,
        "header": {**header, "competitions": [competition]},
        "drives": {"previous": drives},
    }
