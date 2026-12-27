"""Bespoke per-game reshapers (the cfb-data ports, NFL final payload).

Each takes one final payload (see :mod:`nfl_espn_build.process`) and returns a
frame stamped with the game identity, or an empty frame when the block is
absent -- the generic ``flat_block_frame`` handles every other dataset.
"""

from __future__ import annotations

from typing import Any, Callable

import polars as pl

from nfl_espn_build.reshape import _norm_cell, stamp_identity


def _dig(node: Any, *keys: str) -> Any:
    for k in keys:
        if not isinstance(node, dict):
            return None
        node = node.get(k)
    return node


def _int(v: Any) -> int | None:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def _chr(v: Any) -> str | None:
    return None if v is None else str(v)


# --- pbp ------------------------------------------------------------------
#: Ids some finals carry as JSON strings. One such game turned the whole season
#: Utf8 at bind_games (2002-04, 2007), and sdv-db widened nfl.espn_pbp to text.
_PBP_INT_IDS = ("id", "sequenceNumber", "start.team.id", "end.team.id")


def reshape_pbp(game: dict[str, Any]) -> pl.DataFrame:
    """The processor's plays, one row per play, every column kept.

    ``NFLPlayProcess`` already emits the released column set (EPA/WP, series,
    box-score flags, dotted ``drive.*`` / ``start.*`` / ``end.*`` fields, player
    names + ids); this only normalizes cells, pins the play/team ids to Int64
    and stamps identity. Nothing is recomputed, so a re-run of the processor is
    the only way values change.
    """
    plays = game.get("plays") or []
    rows = [{k: _norm_cell(v) for k, v in p.items()} for p in plays if isinstance(p, dict)]
    if not rows:
        return pl.DataFrame()
    df = pl.from_dicts(rows, infer_schema_length=None)
    # strict: a non-numeric id fails the build instead of turning into a null
    df = df.with_columns(pl.col(c).cast(pl.Int64) for c in _PBP_INT_IDS if c in df.columns)
    # where each play's text came from: "nfl_gsis" (nfl_feed, 2005) or ESPN's own
    src = pl.col("text_source") if "text_source" in df.columns else pl.lit(None, pl.String)
    df = df.with_columns(src.cast(pl.String).fill_null("espn").alias("text_source"))
    # and whose air yards: "nfl", "espn", or null on a play without them (native_air_yards)
    src = pl.col("air_yards_source") if "air_yards_source" in df.columns else pl.lit(None)
    df = df.with_columns(src.cast(pl.String).alias("air_yards_source"))
    return stamp_identity(df, game, week=True)


# --- qa -------------------------------------------------------------------
def reshape_qa(game: dict[str, Any]) -> pl.DataFrame:
    """One row: the game's report-only validation verdict (see :mod:`nfl_espn_build.qa`).

    The row is computed at process time and cached in the final, so this is a
    lookup for every current final; a final that predates the stage is
    validated here instead.
    """
    from nfl_espn_build.config import processing_version
    from nfl_espn_build.qa import QA_SCHEMA, game_qa_row

    row = game_qa_row(game, processing_version=processing_version())
    df = pl.DataFrame([{k: row.get(k) for k in QA_SCHEMA}], schema=QA_SCHEMA)
    # the same identity stamp every other espn_nfl_* dataset carries, so the
    # QA rows join to them (week / season_type / nflverse_game_id)
    return stamp_identity(df, game, week=True)


# --- team_box -------------------------------------------------------------
def reshape_team_box(game: dict[str, Any]) -> pl.DataFrame:
    """Pivot ``boxscore.teams[].statistics`` (name -> displayValue) per team."""
    teams = _dig(game, "boxscore", "teams")
    if not teams:
        return pl.DataFrame()
    rows: list[dict[str, Any]] = []
    for t in teams:
        row: dict[str, Any] = {}
        for s in t.get("statistics") or []:
            name = s.get("name") or s.get("label") or "stat"
            dv = s.get("displayValue")
            if dv is None:
                dv = s.get("value")
            row[name] = _chr(dv)
        row["team_id"] = _int(_dig(t, "team", "id"))
        row["team_abbreviation"] = _dig(t, "team", "abbreviation")
        row["team_name"] = _dig(t, "team", "displayName")
        row["home_away"] = t.get("homeAway")
        rows.append(row)
    return stamp_identity(pl.from_dicts(rows, infer_schema_length=None), game, week=True)


# --- player_box -----------------------------------------------------------
# Some ESPN games (all of 2002-2005, at most 9 a season in 2006-2021, 50 in 2026) omit adjusted QBR from
# the passing values and labels, while the keys still include it. The last value is in the passer rating's place.
_PASSING_KEYS = [
    "completions/passingAttempts",
    "passingYards",
    "yardsPerPassAttempt",
    "passingTouchdowns",
    "interceptions",
    "sacks-sackYardsLost",
    "adjQBR",
    "QBRating",
]
_PASSING_WITHOUT_QBR = ["C/ATT", "YDS", "AVG", "TD", "INT", "SACKS", "RTG"]


def _passer_rating(vals: list[str]) -> str | None:
    """The last value, or None where it is not the NFL rating of the others (586 of 625 rows of 2013)."""
    try:
        comp, att = (int(x) for x in vals[0].split("/"))
        yards, td, ints, last = int(vals[1]), int(vals[3]), int(vals[4]), float(vals[-1])
    except (AttributeError, TypeError, ValueError):  # a blank or "--"
        return None
    parts = (
        ((comp / att - 0.3) * 5, (yards / att - 3) / 4, td / att * 20, 2.375 - ints / att * 25)
        if att
        else ()
    )
    rating = sum(min(max(p, 0), 2.375) for p in parts) / 6 * 100
    return vals[-1] if abs(rating - last) < 0.11 else None  # ESPN rounds or cuts to one decimal


def reshape_player_box(game: dict[str, Any]) -> pl.DataFrame:
    """One row per athlete per stat category; the category ``keys`` become columns."""
    groups = _dig(game, "boxscore", "players")
    if not groups:
        return pl.DataFrame()
    rows: list[dict[str, Any]] = []
    for grp in groups:
        tid = _int(_dig(grp, "team", "id"))
        for cat in grp.get("statistics") or []:
            keys = cat.get("keys") or []
            cname = cat.get("name")
            for a in cat.get("athletes") or []:
                vals = [_chr(x) for x in (a.get("stats") or [])]
                if len(keys) == len(vals) and len(keys) > 0:
                    row: dict[str, Any] = dict(zip(keys, vals))
                    if cname == "passing" and keys == _PASSING_KEYS:
                        row["QBRating"] = _passer_rating(vals)
                elif len(vals) > 0:
                    row = {f"stat_{i + 1}": v for i, v in enumerate(vals)}
                    if (
                        cname == "passing"
                        and keys == _PASSING_KEYS
                        and cat.get("labels") == _PASSING_WITHOUT_QBR
                        and len(vals) == len(_PASSING_WITHOUT_QBR)
                    ):
                        # Keep the positional fields as well for existing readers.
                        row.update(zip(keys, [*vals[:-1], None, _passer_rating(vals)], strict=True))
                else:
                    row = {}
                row["category"] = cname
                row["athlete_id"] = _int(_dig(a, "athlete", "id"))
                row["athlete_name"] = _dig(a, "athlete", "displayName")
                row["jersey"] = _dig(a, "athlete", "jersey")
                row["team_id"] = tid
                rows.append(row)
    if not rows:
        return pl.DataFrame()
    frame = pl.from_dicts(rows, infer_schema_length=None)
    # A cut made entirely from games without adjusted QBR, or with no right rating, keeps its usual string schema.
    empty = [c for c in ("adjQBR", "QBRating") if frame.schema.get(c) == pl.Null]
    frame = frame.with_columns(pl.col(empty).cast(pl.String)) if empty else frame
    return stamp_identity(frame, game, week=True)


# --- drives ---------------------------------------------------------------
def _drive_to_row(d: dict[str, Any]) -> dict[str, Any]:
    return {
        "drive_id": d.get("id"),
        "team_id": _int(_dig(d, "team", "id")),
        "result": d.get("result"),
        "display_result": d.get("displayResult"),
        "short_display_result": d.get("shortDisplayResult"),
        "description": d.get("description"),
        "yards": d.get("yards"),
        "offensive_plays": d.get("offensivePlays"),
        "is_score": d.get("isScore"),
        "start_period": _dig(d, "start", "period", "number"),
        "start_yard_line": _dig(d, "start", "yardLine"),
        "start_clock": _dig(d, "start", "clock", "displayValue"),
        "start_text": _dig(d, "start", "text"),
        "end_period": _dig(d, "end", "period", "number"),
        "end_yard_line": _dig(d, "end", "yardLine"),
        "end_clock": _dig(d, "end", "clock", "displayValue"),
        "time_elapsed": _dig(d, "timeElapsed", "displayValue"),
        "n_plays": len(d.get("plays") or []),
    }


def reshape_drives(game: dict[str, Any]) -> pl.DataFrame:
    """Unroll ``drives`` ({previous, current} or a bare list) to one row per drive."""
    dv = game.get("drives")
    if not dv:
        return pl.DataFrame()
    if isinstance(dv, dict) and ("previous" in dv or "current" in dv):
        all_drives = (dv.get("previous") or []) + (dv.get("current") or [])
    elif isinstance(dv, dict):
        all_drives = []
        for v in dv.values():
            all_drives.extend(v if isinstance(v, list) else [v])
    else:
        all_drives = []
        for v in dv:
            all_drives.extend(v if isinstance(v, list) else [v])
    all_drives = [d for d in all_drives if isinstance(d, dict) and d.get("id") is not None]
    if not all_drives:
        return pl.DataFrame()
    rows = [_drive_to_row(d) for d in all_drives]
    return stamp_identity(pl.from_dicts(rows, infer_schema_length=None), game, week=True)


RESHAPERS: dict[str, Callable[[dict[str, Any]], pl.DataFrame]] = {
    "pbp": reshape_pbp,
    "qa": reshape_qa,
    "team_box": reshape_team_box,
    "player_box": reshape_player_box,
    "drives": reshape_drives,
}
