"""Run ``NFLPlayProcess`` over a stored game and cache the *final* payload.

``nfl-raw`` is scraping-only, so the processor runs here: the committed ESPN
summary feeds ``espn_nfl_pbp(summary=...)`` and the committed core play items
feed ``play_participants_from_items`` (names resolved from the summary's own
box score, no network). The result is the same shape ``cfbfastR-cfb-raw``
commits as ``cfb/json/final/{game_id}.json`` -- plays, ``advBoxScore``,
drives, box score, header, odds, win probability -- plus the NFL identity
(``season`` / ``season_type`` / ``week`` / ``nflverse_game_id`` /
``shield_game_id``) and the wide ``play_participants`` rows.

Finals are cached gzipped under ``{cache_dir}/{season}/{event_id}.json.gz``
stamped with :func:`nfl_espn_build.config.processing_version`; a stale stamp
(new sdv-py, new ``SCHEMA_REV``) or ``--reprocess`` rebuilds them. Only a
completed game (``status.type.state == "post"``) is cached: a pregame shell or
an in-progress capture would freeze the season's dataset at that state.
"""

from __future__ import annotations

import functools
import gzip
import json
import logging
import multiprocessing as mp
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from polars.exceptions import PanicException

from nfl_espn_build import core_plays, phi_was
from nfl_espn_build.config import processing_version, strict_inputs
from nfl_espn_build.ingest import EspnStore
from nfl_espn_build.nfl_feed import (
    FEED_REV,
    FEED_TEXT_SEASONS,
    TEXT_SOURCE,
    apply_feed_text,
    clocks_rev,
    score_clocks_covered,
    snap_clocks,
)
from nfl_espn_build.qa import NO_PLAYS_FRAME, qa_row

log = logging.getLogger(__name__)

#: summary keys carried into the final verbatim (media dropped)
_KEEP = (
    "plays",
    "advBoxScore",
    "drives",
    "boxscore",
    "header",
    "gameInfo",
    "teamInfo",
    "leaders",
    "standings",
    "scoringPlays",
    "pickcenter",
    "winprobability",
    "timeouts",
    "playByPlaySource",
    "homeTeamSpread",
    "gameSpread",
    "gameSpreadAvailable",
    "overUnder",
)


def status_state(summary: dict[str, Any]) -> str | None:
    try:
        return summary["header"]["competitions"][0]["status"]["type"]["state"]
    except (KeyError, IndexError, TypeError):
        return None


def _home_away_ids(summary: dict[str, Any]) -> tuple[int | None, int | None]:
    home = away = None
    try:
        comps = summary["header"]["competitions"][0]["competitors"]
    except (KeyError, IndexError, TypeError):
        return None, None
    for c in comps or []:
        tid = (c.get("team") or {}).get("id")
        if c.get("homeAway") == "home":
            home = int(tid) if tid is not None else None
        elif c.get("homeAway") == "away":
            away = int(tid) if tid is not None else None
    return home, away


@functools.lru_cache(maxsize=4)
def schedule_lines(season: int) -> dict[str, tuple[float | None, float | None]]:
    """``{espn_event_id | nflverse game_id: (spread_line, total_line)}`` from the nflverse schedule.

    ESPN's summary ``pickcenter`` is empty before ~2013 and again for most
    2023-2025 games, and the core odds feed has nothing before the mid-2010s;
    the nflverse schedule carries the closing line back to 1999 (and the ESPN
    event id since 2001). Cached per process (workers are spawned processes).
    ``{}`` when the schedule cannot be read, so a game falls back to its
    summary's pickcenter and then the processor defaults. With ``SDV_PY_MODELS_STRICT``
    set (the reprocess script) the error is raised and the game fails instead.
    """
    try:
        from sportsdataverse.nfl import load_nfl_schedule

        sched = load_nfl_schedule(seasons=[int(season)])
    except Exception as exc:  # noqa: BLE001 -- network / release availability
        if strict_inputs():
            raise
        log.warning("season %s: nflverse schedule unavailable (%r); no odds override", season, exc)
        return {}
    out: dict[str, tuple[float | None, float | None]] = {}
    cols = [c for c in ("game_id", "espn", "spread_line", "total_line") if c in sched.columns]
    if {"spread_line", "total_line"} - set(cols):
        if strict_inputs():
            raise ValueError(f"nflverse schedule for {season} has no spread_line / total_line")
        return {}
    for row in sched.select(cols).iter_rows(named=True):
        val = (row.get("spread_line"), row.get("total_line"))
        for key in (row.get("game_id"), row.get("espn")):
            if key not in (None, ""):
                out[str(key)] = val
    return out


def odds_override_for(
    season: int, event_id: int, nflverse_game_id: str | None = None
) -> dict[str, Any] | None:
    """The processor's ``odds_override`` for a game, or ``None`` when no line is known.

    nflverse ``spread_line`` is positive when the home team is favored;
    the processor takes the magnitude plus a ``homeFavorite`` flag.
    """
    lines = schedule_lines(int(season))
    hit = lines.get(str(event_id))
    if hit is None and nflverse_game_id:
        hit = lines.get(str(nflverse_game_id))
    if hit is None or hit[0] is None:
        return None
    spread, total = hit
    return {
        "gameSpread": abs(float(spread)),
        "overUnder": float(total) if total is not None else 55.5,
        "homeFavorite": float(spread) > 0,
        "gameSpreadAvailable": True,
    }


def build_final(
    summary: dict[str, Any],
    plays_items: list[dict[str, Any]] | None,
    event_id: int,
    *,
    nflverse_game_id: str | None = None,
    shield_game_id: str | None = None,
    odds_override: dict[str, Any] | None = None,
    clocks: dict[int, tuple[int, str]] | None = None,
    box_only: bool = False,
) -> dict[str, Any] | None:
    """Process one stored game; ``None`` when the game has not completed.

    ``box_only`` skips the processor for a stub game (plays without text): the
    final keeps the summary's box score, drives and header, carries no plays,
    and gets the ``no_plays_frame`` QA verdict, as a truncated feed does.
    """
    if status_state(summary) != "post":
        return None
    if box_only:
        result: dict[str, Any] = {k: v for k, v in summary.items() if k != "plays"} | {
            "week": (summary.get("header") or {}).get("week")
        }
        parts = None
        plays_frame = None
        odds_source = None
    else:
        from sportsdataverse.football.play_participants import (
            athlete_lookup_from_summary,
            play_participants_from_items,
        )
        from sportsdataverse.nfl import NFLPlayProcess

        parts = play_participants_from_items(
            plays_items or [], event_id, athlete_lookup=athlete_lookup_from_summary(summary)
        )
        if (
            event_id == phi_was.EVENT
            and summary["header"]["competitions"][0].get("playByPlaySource") == phi_was.SOURCE
        ):
            result, plays_frame, odds_source = phi_was.process_ordered(
                summary, parts, odds_override, clocks
            )
        else:
            proc = NFLPlayProcess(
                gameId=event_id,
                participants=parts if parts.height else None,
                join_participants=False,
                odds_override=odds_override,
                snap_clocks=clocks,  # ignored by a sportsdataverse-py from before the argument
            )
            proc.espn_nfl_pbp(summary=summary)
            result = proc.run_processing_pipeline()
            plays_frame = proc.plays_frame
            odds_source = getattr(proc, "odds_source", None)

    season_block = result.get("season") or {}
    if not isinstance(season_block, dict):
        season_block = {"year": season_block}
    home_id, away_id = _home_away_ids(summary)
    final: dict[str, Any] = {k: result[k] for k in _KEEP if k in result}
    final.update(
        id=int(event_id),
        gameId=int(event_id),
        season=int(season_block.get("year") or summary["header"]["season"]["year"]),
        season_type=int(season_block.get("type") or summary["header"]["season"].get("type") or 2),
        week=result.get("week"),
        homeTeamId=home_id,
        awayTeamId=away_id,
        nflverse_game_id=nflverse_game_id,
        shield_game_id=shield_game_id,
        processing_version=processing_version(),
        odds_source=odds_source,
        count=len(result.get("plays") or []),
        play_participants=parts.to_dicts() if parts is not None and parts.height else [],
        box_only=box_only,
        snap_clocks=len(clocks or {}),
        snap_clocks_rev=clocks_rev(clocks),
    )
    # the report-only QA verdict rides in the final, so every dataset cut --
    # including a `--no-process` rebuild -- reads it instead of re-validating
    final["qa"] = qa_row(
        plays_frame,
        processing_version=processing_version(),
        summary=final,
        box=final.get("advBoxScore"),
        header=final.get("header"),
    )
    return final


def final_path(cache_dir: str | Path, season: int, event_id: int) -> Path:
    return Path(cache_dir) / str(season) / f"{event_id}.json.gz"


def write_final(path: Path, final: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as fh:
        json.dump(final, fh, separators=(",", ":"), ensure_ascii=False, default=str)
    tmp.replace(path)


def read_final(path: Path) -> dict[str, Any] | None:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _recovery_is_current(final: dict[str, Any]) -> bool:
    return final.get("id") != phi_was.EVENT or (
        final.get("playByPlaySource") == phi_was.SOURCE and not final.get("box_only")
    )


def final_is_current(path: Path, clocks: dict[int, tuple[int, str]] | None = None) -> bool:
    """True when a cached final exists and carries the current processing version.

    A box-only final never is: it costs no processor run to rebuild, and the rebuild
    re-checks the summary, so a game whose play text arrives later gets processed.
    Nor is a feed-season final from before the NFL feed's fill or from an older one
    (``FEED_REV``); a feed that fails to load raises, so no final is written without it.
    Nor is a final built with other snap clocks than the NFL's ``clocks`` now, unless a daily run had more
    (a feed that lost some does not cost the game its clocks).
    Nor is one of the :data:`core_plays.GAMES` built before its play list was restored.
    """
    if not path.exists():
        return False
    final = read_final(path)
    return (
        bool(final)
        and final.get("processing_version") == processing_version()
        and _recovery_is_current(final)
        and not final.get("box_only")
        and (final.get("season") not in FEED_TEXT_SEASONS or final.get("feed_rev") == FEED_REV)
        and (
            (not strict_inputs() and (final.get("snap_clocks") or 0) > len(clocks or {}))
            or (
                (final.get("snap_clocks") or 0) == len(clocks or {})
                and final.get("snap_clocks_rev") == clocks_rev(clocks)
            )
        )
        and _core_is_current(final)
    )


def _core_is_current(final: dict[str, Any]) -> bool:
    """Whether a game rebuilt from ESPN's core play lists was built with the current ones."""
    return (
        final.get("id") not in core_plays.GAMES or final.get("core_rev") == core_plays.CORE_REV
    )


def summary_has_play_text(summary: dict[str, Any]) -> bool:
    """Whether any drive play carries ``text``: ESPN's oldest games ship stub plays without it.

    ``drives`` is a mapping with ``previous`` (and sometimes ``current``, a
    drive or a list of drives) or, in some captures, a bare list of drives.
    """
    drives = summary.get("drives") or {}
    if isinstance(drives, dict):
        groups: list[Any] = list(drives.get("previous") or [])
        current = drives.get("current")
        groups += current if isinstance(current, list) else ([current] if current else [])
    else:
        groups = list(drives)
    for drive in groups:
        if not isinstance(drive, dict):
            continue
        for play in drive.get("plays") or []:
            if isinstance(play, dict) and play.get("text"):
                return True
    return False


def summary_has_box_score(summary: dict[str, Any]) -> bool:
    """Whether a completed game's box score carries team statistics (a box-only final is worth keeping).

    False for a postponed shell (``state`` ``post`` but ``completed`` false, 0-0, empty box)
    and for an empty event such as ``241106007`` (header season 1988, no statistics).
    """
    try:
        status = summary["header"]["competitions"][0]["status"]["type"]
    except (KeyError, IndexError, TypeError):
        return False
    teams = (summary.get("boxscore") or {}).get("teams") or []
    return bool(status.get("completed")) and any(t.get("statistics") for t in teams)


def _process_one(args: tuple[str, int, dict[str, Any], str]) -> tuple[int, str]:
    """Worker: read, process, cache one event. Returns ``(event_id, status)``.

    A feed season's games (2005-2008, :mod:`nfl_espn_build.nfl_feed`) first get their
    play text from the NFL feed where ESPN has no GSIS-style description, then are processed like any other game.

    ``"stub"`` is a completed game whose plays still carry no text (the 2003 OAK-TEN
    and 2005 NYG-NO games, the 2008 AFC Championship): the processor cannot
    parse it, so it gets a box-only final (box score, drives,
    header; no plays) and a warning, not a failure that would hold back the
    season's other games. Its game is in team_box / player_box / drives / qa,
    never in pbp or the play-derived datasets.

    ``"partial"`` is a completed game with a truncated play feed (15 games of
    2002, 2003 and 2007; ``230907009`` is 17 plays over 4 drives): the processor
    builds no play frame from it, but its box score is complete, so the final
    is written with a ``no_plays_frame`` QA verdict. Like ``"stub"`` it is a
    label, never a failure.
    """
    root, season, ev, cache_dir = args
    store = EspnStore(root)
    event_id = int(ev["espn_event_id"])
    try:
        summary = store.summary(season, event_id)
        if summary is None:
            return event_id, "missing"
        # 2005-2008: ESPN's plays carry no text, a label or a scoring summary; the NFL feed's descriptions fill it
        filled = apply_feed_text(summary, season, ev.get("game_id"))
        stub = status_state(summary) == "post" and not summary_has_play_text(summary)
        if stub and not summary_has_box_score(summary):
            # a postponed shell (state "post", completed false, 0-0) or an empty event: nothing to keep
            log.warning("season %s event %s: stub with no box score; skipped", season, event_id)
            final_path(cache_dir, season, event_id).unlink(missing_ok=True)
            return event_id, "stub"
        final = build_final(
            summary,
            None if stub else store.plays(season, event_id),
            event_id,
            nflverse_game_id=ev.get("game_id"),
            shield_game_id=ev.get("shield_game_id"),
            odds_override=None if stub else odds_override_for(season, event_id, ev.get("game_id")),
            clocks=ev.get("snap_clocks"),
            box_only=stub,
        )
        if final is None:
            return event_id, "not_final"
        final.update(
            text_source=TEXT_SOURCE if filled else "espn",
            feed_rev=FEED_REV if int(season) in FEED_TEXT_SEASONS else None,
        )
        if event_id in core_plays.GAMES:
            final["core_rev"] = core_plays.CORE_REV
        write_final(final_path(cache_dir, season, event_id), final)
        if stub:
            log.warning(
                "season %s event %s: stub plays (no text); box-only final", season, event_id
            )
            return event_id, "stub"
        if final["qa"].get("status") == NO_PLAYS_FRAME:
            log.warning(
                "season %s event %s: truncated feed (%s plays), no play frame; final kept, QA not run",
                season,
                event_id,
                final["count"],
            )
            return event_id, "partial"
        return event_id, "processed"
    # one bad game must not sink the season; a polars panic is a BaseException, so it needs its own name
    except (Exception, PanicException) as exc:  # noqa: BLE001
        log.error("season %s event %s failed: %r", season, event_id, exc)
        return event_id, "failed"


def process_season(
    store: EspnStore,
    season: int,
    cache_dir: str | Path,
    *,
    workers: int = 2,
    reprocess: bool = False,
) -> dict[str, int]:
    """Bring the season's cached finals up to date. Returns a status tally."""
    t0 = time.time()
    # read once here, not in each worker: the build reads the same season again from the loaders' cache
    unread = False
    try:
        clocks = snap_clocks(season)
    except Exception as exc:  # noqa: BLE001 -- network / release availability; the next season still runs
        log.error("season %s: snap clocks unreadable: %r", season, exc)
        if strict_inputs():
            return {"failed": 1}
        clocks, unread = {}, True  # a game built now keeps ESPN's clock on its scoring plays; the caller exits non-zero
    events = [ev | {"snap_clocks": clocks.get(ev.get("game_id"))} for ev in store.season_events(season)]
    if season >= 2014 and strict_inputs():
        missing = [
            ev["game_id"]
            for ev in events
            if ev.get("status") == "STATUS_FINAL"
            and ev.get("season_type") in (2, 3)
            and ev.get("game_id")
            and not ev["snap_clocks"]
        ]
        if missing:
            log.error("season %s: no usable snap clocks for %s", season, missing[:5])
            return {"failed": len(missing)}
    todo = [
        ev
        for ev in events
        if reprocess
        or not final_is_current(
            final_path(cache_dir, season, int(ev["espn_event_id"])), ev["snap_clocks"]
        )
    ]
    tally = {"listed": len(events), "cached": len(events) - len(todo)}
    if unread:
        tally["no_clocks"] = 1
    if not todo:
        log.info("season %s: %d finals current, nothing to process", season, len(events))
        return tally
    log.info(
        "season %s: processing %d of %d events (workers=%d)",
        season,
        len(todo),
        len(events),
        workers,
    )
    jobs = [(store.root, season, ev, str(cache_dir)) for ev in todo]
    if workers <= 1:
        results = [_process_one(j) for j in jobs]
    else:
        # spawn, never fork: polars + a forked pool deadlocks at 0% CPU
        ctx = mp.get_context("spawn")
        results = []
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
            futs = [pool.submit(_process_one, j) for j in jobs]
            for i, fut in enumerate(as_completed(futs), 1):
                results.append(fut.result())
                if i % 25 == 0 or i == len(futs):
                    log.info(
                        "season %s: %d/%d processed (%.0fs)", season, i, len(futs), time.time() - t0
                    )
    for _, status in results:
        tally[status] = tally.get(status, 0) + 1
    log.info("season %s done in %.0fs: %s", season, time.time() - t0, tally)
    return tally


#: ESPN statuses of a game that leaves no final, however long ago it was due
NOT_PLAYED = {"STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_SUSPENDED", "STATUS_FORFEIT"}
#: nfl-raw captures once a day, near 17-18 UTC: a run just before it sees yesterday's games unfinished
CAPTURE_LAG = timedelta(days=2)
#: fewer plays is a cut-off feed: 2009-2026 games have 133 or more (2009_08_JAX_TEN), ESPN's truncated
#: ones 0 to 51. The last of those is 2008_20_BAL_PIT, so no published season before 2009 is held to it
MIN_PLAYS, MIN_PLAYS_FIRST_SEASON = 100, 2009


def load_season_finals(
    cache_dir: str | Path, season: int, *, strict: bool = False, store: EspnStore | None = None
) -> list[dict[str, Any]]:
    """Every CURRENT-version cached final of ``season``, oldest event id first.

    A final left behind by an older sdv-py (a game whose reprocess failed) is
    skipped and counted, never mixed into a dataset cut. With strict=True, reject
    partial caches before the season boards and their own inputs can both omit a game.

    With ``store``, a game its crosswalk lists as ``STATUS_FINAL``, or in any other status but
    :data:`NOT_PLAYED` more than :data:`CAPTURE_LAG` after kickoff (the raw file is stuck), and
    the cache has no current final of is a ``ValueError`` in any season. So is, from
    :data:`MIN_PLAYS_FIRST_SEASON`, a regular-season or playoff game whose final has no plays frame
    or under :data:`MIN_PLAYS` plays that long after kickoff. Not asked for: a finished event with
    no nflverse id, play text or box score (eight Pro Bowls), which gets no final.
    """
    d = Path(cache_dir) / str(season)
    out, stale = [], 0
    for p in sorted(d.glob("*.json.gz")):
        final = read_final(p)
        if not final:
            if strict:
                raise ValueError(f"unreadable cached final {p.name}, reprocess {season}")
            continue
        # --no-process must never silently use or drop the old box-only
        # result. This game is required even for cuts without --gate-season.
        if not _recovery_is_current(final):
            raise ValueError(f"{phi_was.EVENT}: stale recovery source, reprocess 2014")
        if not _core_is_current(final):  # nor these: without them a cut would lose the whole game
            raise ValueError(f"{final['id']}: stale core play rebuild, reprocess {season}")
        if final.get("processing_version") != processing_version():
            stale += 1
            continue
        out.append(final)
    if stale and strict:
        raise ValueError(f"{stale} stale cached final(s), reprocess {season}")
    if stale:
        log.warning("season %s: %d stale cached final(s) skipped (reprocess them)", season, stale)
    if store is not None:
        have = {int(final["id"]): final for final in out}
        overdue = (datetime.now(UTC) - CAPTURE_LAG).strftime("%Y-%m-%dT%H:%MZ")
        lost = []
        events = store.season_events(season)
        if out and not any(ev.get("status") for ev in events):
            raise ValueError(f"no crosswalk rows for {season}: cannot tell if a game is missing")
        current_clocks = None
        if have and season >= 2014 and strict_inputs():
            try:
                current_clocks = snap_clocks(season)
            except Exception as exc:  # noqa: BLE001 -- hold this season as in process_season
                raise ValueError(f"{season}: unreadable NFL snap clocks") from exc
        for ev in events:
            event_id = int(ev["espn_event_id"])
            status, kickoff = ev.get("status"), ev.get("kickoff_utc")
            finished = status == "STATUS_FINAL"
            stuck = status not in NOT_PLAYED and kickoff and kickoff < overdue
            if final := have.get(event_id):
                plays = len(final.get("plays") or [])
                cut_off = plays < MIN_PLAYS or final["qa"].get("status") == NO_PLAYS_FRAME
                game = ev.get("game_id") and ev.get("season_type") in (2, 3)  # not a Pro Bowl
                # A strict --no-process cut can see a daily cache built during a feed outage.
                if game and (finished or stuck) and current_clocks is not None:
                    clocks = current_clocks.get(ev["game_id"])
                    if (
                        not clocks
                        or final.get("snap_clocks") != len(clocks)
                        or final.get("snap_clocks_rev") != clocks_rev(clocks)
                    ):
                        lost.append(f"{event_id} missing or stale snap clocks")
                        continue
                    if not score_clocks_covered(event_id, ev["game_id"], final.get("plays") or [], clocks):
                        lost.append(f"{event_id} no matching scoring snap clocks")
                        continue
                if cut_off and stuck and game and season >= MIN_PLAYS_FIRST_SEASON:
                    lost.append(f"{event_id} {plays} plays")
                continue
            if not (finished or stuck):
                continue
            if finished and not ev.get("game_id"):
                summary = store.summary(season, event_id)
                if summary and not (
                    summary_has_play_text(summary) or summary_has_box_score(summary)
                ):
                    continue
            lost.append(event_id if finished else f"{event_id} {status}")
        if lost:
            raise ValueError(
                f"{len(lost)} game(s) without a current cached final {lost[:5]}, reprocess "
                f"{season} (one with a status or a play count needs a new nfl-raw capture first: "
                "nfl_espn_01_summary_scrape.py --no-skip-existing, the daily run keeps finals)"
            )
    return out
