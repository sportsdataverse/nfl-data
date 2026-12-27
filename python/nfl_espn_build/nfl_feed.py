"""Play text from the NFL's own feed for ESPN seasons whose plays carry none.

ESPN's 2005 summaries ship stub plays: type, clock, down and distance,
``statYardage`` and scores, but no ``text`` (all but 17 games, and those carry a
single text play each). In 2006-2007 ESPN writes only a label ("Rush", "Pass Completion",
"Face Mask (15 Yards)") or a scoring summary on essentially every play (one 2007 play is
otherwise), in 2008 on ~38% of them. The processor parses players, yards splits, penalties and turnovers out of ``text``,
so this fills every play without a GSIS-style description (no ``J.Smith`` name token, see
:func:`_textless`) with the NFL's GSIS play
description (``desc`` in this repo's ``nfl_model_pbp`` release), the same text
format ESPN itself carries from 2009 on. ESPN's 2005-2008 ``sequenceNumber`` is the
GSIS ``play_id`` (98.8-99.9% of plays per season land on a GSIS row at the same
clock), so plays join exactly on ``(nflverse game_id, play_id)``; the
few whose ESPN sequence is off are placed by a window fallback (see
:func:`fill_play_text`). Every filled play is tagged ``text_source = "nfl_gsis"``
and ``reshape_pbp`` stamps ``"espn"`` on the rest.

Not filled: ``Timeout`` and end-of-period rows (``nfl_model_pbp`` drops the GSIS
timeout rows, so a feed-season timeout charges no team), and a play ESPN already gave
a GSIS-style description (its GSIS row is then never given to another play).
Dropped: the few 2005 rows with neither a type nor a GSIS match (``sequenceNumber``
"1" at 0:00 carrying the final score, which the processor would put first and spread
over the whole game).
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import re
from typing import Any

from nfl_espn_build.config import strict_inputs

log = logging.getLogger(__name__)

#: seasons whose ESPN plays get their text from the NFL feed
FEED_TEXT_SEASONS = frozenset({2005, 2006, 2007, 2008})
TEXT_SOURCE = "nfl_gsis"
#: stamped on a feed final; bump it when the fill logic changes so cached feed finals rebuild
FEED_REV = 4
#: seconds two clocks may differ and still be one play
_CLOCK_SLACK = 5
#: a game whose ESPN ids join fewer of its text-less plays than this numbers its plays its own way:
#: 2008 PHI-DAL 280915006 and the AFC Championship 290118023 carry ESPN's own small sequence numbers
#: (2..185, 2..203, gapped) and join none; every other game joins >= 96%. Such a game gets no text
#: at all rather than guesses from the window alone
_MIN_EXACT_SHARE = 0.5

#: ESPN play types with no GSIS play row to take text from
_NO_FEED_TYPES = frozenset(
    {"Timeout", "End Period", "End of Half", "End of Game", "Two-minute warning"}
)


def _secs(clock: str | None) -> int | None:
    try:
        m, s = str(clock).split(":")
        return int(m) * 60 + int(s)
    except (ValueError, AttributeError):
        return None


_LOAD_ERRORS: dict[int, Exception] = {}


@functools.lru_cache(maxsize=2)
def feed_rows(season: int) -> dict[str, dict[int, dict[str, Any]]]:
    """``{nflverse game_id: {play_id: row}}`` from the published ``nfl_model_pbp`` season, in game order.

    Cached per process (workers are spawned processes). Raises when the season
    cannot be read, so each game fails rather than building without its text;
    a failed load is remembered, so the worker's other games fail at once.
    """
    from sportsdataverse.nfl import load_nfl_pbp

    if season in _LOAD_ERRORS:
        raise _LOAD_ERRORS[season]
    try:
        df = load_nfl_pbp([int(season)], source="sdv")
    except Exception as exc:
        _LOAD_ERRORS[season] = exc
        raise
    if not df.height:
        raise ValueError(f"nfl_model_pbp {season}: no rows")
    out: dict[str, dict[int, dict[str, Any]]] = {}
    cols = (
        "game_id",
        "play_id",
        "time",
        "play_type",
        "desc",
        "down",
        "ydstogo",
        "yardline_100",
        "qtr",
    )
    if season >= 2014:
        # A clock needs no text. Exclude ambiguous play keys even when one copy has no time.
        import polars as pl

        df = df.select("game_id", "play_id", "qtr", "time")
        df = df.filter(~pl.struct("game_id", "play_id").is_duplicated())
        for row in df.drop_nulls().iter_rows(named=True):
            pid = row["play_id"]
            if isinstance(pid, (int, float)) and 0 < pid < 10**10 and pid == int(pid):
                out.setdefault(row["game_id"], {})[int(pid)] = row
        if not out:
            raise ValueError(f"nfl_model_pbp {season}: no unambiguous snap clocks")
        return out
    for r in df.select(cols).iter_rows(named=True):
        if r["play_id"] is not None and r["desc"]:
            out.setdefault(r["game_id"], {})[int(r["play_id"])] = r
    return out


def _drives(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """The summary's drives in game order (``previous`` then ``current``, or a bare list)."""
    drives = summary.get("drives") or {}
    if isinstance(drives, dict):
        groups: list[Any] = list(drives.get("previous") or [])
        current = drives.get("current")
        groups += current if isinstance(current, list) else ([current] if current else [])
    else:
        groups = list(drives)
    return [d for d in groups if isinstance(d, dict)]


def _drive_plays(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """The summary's drive plays in game order (the list the processor reads)."""
    return [p for d in _drives(summary) for p in (d.get("plays") or []) if isinstance(p, dict)]


def _down(v: Any) -> int | None:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None  # ESPN writes 0 or -1 where GSIS has none (kickoffs, tries)


def _seq(p: dict[str, Any]) -> int | None:
    try:
        return int(p.get("sequenceNumber"))
    except (TypeError, ValueError):
        return None


#: a GSIS play description names its players "J.Smith" / "Dh.Jones"; ESPN's 2005-2008 labels
#: ("Pass Completion", "Face Mask (15 Yards)") and scoring summaries ("Larry Johnson rush for a
#: 1 yard Touchdown.") never do; the lookahead keeps initials ("T.J. Duckett rush ...") out
_GSIS_NAME = re.compile(r"\b[A-Z][a-z]{0,2}\.(?![A-Z]\.)[A-Z]")


def _textless(p: dict[str, Any]) -> bool:
    """No GSIS-style description: no text, a label, or a scoring summary (2005-2008)."""
    return not _GSIS_NAME.search(str(p.get("text") or ""))


def fill_play_text(summary: dict[str, Any], rows: dict[int, dict[str, Any]]) -> int:
    """Fill each text-less drive play's ``text`` from its GSIS row, in place. Returns the count filled.

    ``rows`` is one game's GSIS rows in game order. Exact match: ESPN ``sequenceNumber``
    == GSIS ``play_id``, each row used once. Fallback, for a play left unmatched: the
    unused GSIS rows between the rows of its nearest matched neighbors, taken when exactly
    one fits and also has the play's down, distance and spot. Either way the GSIS row is a play
    whose clock agrees within ``_CLOCK_SLACK`` seconds; a play with no match keeps no
    text, as before. A play with neither a type nor a match is dropped from its drive.
    A game whose ids join fewer than ``_MIN_EXACT_SHARE`` of its plays is left untouched (0).
    """
    # timeouts and period ends have no GSIS play row (nfl_model_pbp drops them): never filled
    plays = [
        p
        for p in _drive_plays(summary)
        if _textless(p) and (p.get("type") or {}).get("text") not in _NO_FEED_TYPES
    ]

    def fits(p: dict[str, Any], pid: int, window: bool = False) -> bool:
        # a GSIS play (a play_type, or a dead-ball penalty's "(MM:SS) ..." text; not "END GAME" or the
        # captains) at the play's clock: an id that lands on another row shows in the clock.
        # shortcut: two plays at one clock (a 15:00 kickoff and snap) are told apart by id only
        r = rows[pid]
        a, b = _secs((p.get("clock") or {}).get("displayValue")), _secs(r.get("time"))
        is_play = bool(r.get("play_type")) or str(r.get("desc") or "").startswith("(")
        ok = is_play and a is not None and b is not None and abs(a - b) <= _CLOCK_SLACK
        if ok and window:
            # no id agrees, so the state must: a wide window can hold another play at that clock.
            # ESPN writes yardsToEndzone 0 at midfield; yardline_100 is the possession side's, as it is
            start = p.get("start") or {}
            down = _down(start.get("down"))
            spot = _down(start.get("yardsToEndzone")) or 50
            ok = down == _down(r.get("down")) and (
                down is None
                or (_down(start.get("distance")), spot)
                == (_down(r.get("ydstogo")), _down(r.get("yardline_100")))
            )
        return ok

    match: dict[int, int] = {}
    # a play ESPN gave real text keeps it, and its GSIS row is not another play's
    used = {_seq(p) for p in _drive_plays(summary) if not _textless(p)} - {None}
    for i, p in enumerate(plays):
        pid = _seq(p)
        if pid in rows and pid not in used and fits(p, pid):
            match[i] = pid
            used.add(pid)
    if len(match) < _MIN_EXACT_SHARE * len(plays):
        log.warning(
            "ESPN sequenceNumber joins %d of %d text-less plays to a GSIS play_id: play text not filled",
            len(match),
            len(plays),
        )
        return 0
    # GSIS play_ids are not always in game order (a corrected play keeps a later id): window by row order
    order = {pid: k for k, pid in enumerate(rows)}
    for i, p in enumerate(plays):
        if i in match:
            continue
        lo = next((order[match[j]] for j in range(i - 1, -1, -1) if j in match), -1)
        hi = next((order[match[j]] for j in range(i + 1, len(plays)) if j in match), len(order))
        cands = [
            pid for pid in rows if lo < order[pid] < hi and pid not in used and fits(p, pid, True)
        ]
        if len(cands) == 1:
            match[i] = cands[0]
            used.add(cands[0])
    for i, pid in match.items():
        plays[i]["text"] = rows[pid]["desc"]
        plays[i]["text_source"] = TEXT_SOURCE
        if rows[pid].get("qtr"):  # ESPN's 2005 quarter is off on ~1% of plays; GSIS has it right
            plays[i]["period"] = {**(plays[i].get("period") or {}), "number": int(rows[pid]["qtr"])}
    for d in _drives(summary):
        if d.get("plays"):
            d["plays"] = [
                p
                for p in d["plays"]
                if not isinstance(p, dict) or (p.get("type") or {}).get("text") or p.get("text")
            ]
    return len(match)


def snap_clocks(season: int) -> dict[str, dict[int, tuple[int, str]]]:
    """``{nflverse game_id: {play_id: (qtr, "MM:SS")}}``, the NFL's clock at each snap; ``{}`` before 2014.

    From 2014 on ESPN stamps a scoring play with the clock at its end, and the processor takes the
    snap clock from here (``NFLPlayProcess(snap_clocks=)``). Raises when the season cannot be read.
    A season that is not published yet (August to week 1) leaves ESPN's clock, but raises under
    ``SDV_PY_MODELS_STRICT``: a reprocess covers published seasons only.
    """
    from sportsdataverse.errors import NoDataError

    if int(season) < 2014:
        return {}
    try:
        games = feed_rows(int(season))
    except NoDataError as exc:
        if strict_inputs():
            raise
        log.warning("season %s: no snap clocks (%s); scoring plays keep ESPN's clock", season, exc)
        return {}
    clocks = {
        game: {
            pid: (int(r["qtr"]), r["time"])
            for pid, r in rows.items()
            if isinstance(r["qtr"], (int, float))
            and 1 <= r["qtr"] <= 6  # regulation and up to double overtime
            and r["qtr"] == int(r["qtr"])
            and isinstance(r["time"], str)
            and re.fullmatch(r"(?:(?:0?[0-9]|1[0-4]):[0-5][0-9]|15:00)", r["time"])
        }
        for game, rows in games.items()
    }
    if games and not any(clocks.values()):
        raise ValueError(f"nfl_model_pbp {season}: no usable snap clocks")
    return clocks


# ESPN gave the ten scores of 2014 OAK-SEA its own IDs. Verify the exact capture
# and independent non-scoring matches in each quarter before allowing text fallback.
_OAK_SEA_SCORES = {
    400554385101908901,
    400554385101959201,
    400554385101999901,
    400554385102877501,
    400554385102994501,
    400554385103864701,
    400554385103974101,
    400554385104854901,
    400554385104908001,
    400554385104999903,
}


def score_clocks_covered(
    event_id: int,
    game_id: str,
    final: dict[str, Any],
    clocks: dict[int, tuple[int, str]],
) -> bool:
    """Check the result of the processor's same-quarter and monotonic clock guards."""
    plays = final.get("plays") or []
    expected = {
        int(f"{event_id}{pid}"): (qtr, *map(int, clock.split(":")))
        for pid, (qtr, clock) in clocks.items()
    }
    scores, matched, periods = set(), set(), set()
    for play in plays:
        pid = play.get("id")
        start = (play.get("period.number"), play.get("clock.minutes"), play.get("clock.seconds"))
        if play.get("scoringPlay"):
            scores.add(pid)
            if expected.get(pid) == start:
                matched.add(pid)
        elif expected.get(pid) == start:
            periods.add(start[0])
    if not scores:
        from sportsdataverse.validation.pbp_invariants import header_final_score

        # Only an independently confirmed scoreless game needs no scoring flags.
        scoreboard = header_final_score(final)
        if (
            scoreboard == (0, 0)
            and not final.get("scoringPlays")
            and not any(
                play.get(key) not in (None, 0, "0")
                for play in plays
                for key in ("homeScore", "awayScore", "end.homeScore", "end.awayScore")
            )
        ):
            return True
        log.warning("event %s: no scoring flags, header score %s", event_id, scoreboard)
        return False
    if scores == matched:
        return True
    log.warning(
        "event %s (%s): %d of %d scores lack a matching NFL snap clock",
        event_id,
        game_id,
        len(scores - matched),
        len(scores),
    )
    return bool(matched) or (
        event_id == 400554385
        and game_id == "2014_09_OAK_SEA"
        and scores == _OAK_SEA_SCORES
        and periods == {1, 2, 3, 4}
    )


def clocks_rev(clocks: dict[int, tuple[int, str]] | None) -> str | None:
    """A short hash of one game's snap clocks, None without any."""
    if not clocks:
        return None
    return hashlib.sha256(json.dumps(sorted(clocks.items())).encode()).hexdigest()[:12]


def apply_feed_text(summary: dict[str, Any], season: int, nflverse_game_id: str | None) -> int:
    """Fill a feed season's play text in place; 0 for any other season or an unmapped game."""
    if int(season) not in FEED_TEXT_SEASONS:
        return 0
    rows = feed_rows(int(season)).get(nflverse_game_id or "")
    if not rows:
        log.warning(
            "season %s game %s: no nfl_model_pbp rows; play text not filled",
            season,
            nflverse_game_id,
        )
        return 0
    return fill_play_text(summary, rows)
