"""Reviewed Shield identities. See scripts/capture_1999_identities.py and tests/fixtures/miami_2012.md."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import polars as pl

_LEDGER = Path(__file__).with_name("shield_1999.csv")
_TEXT = ("desc", "desc_with_jersey_numbers")
_KEYS = ["game_id", "play_id"]
_PLACEHOLDER = ("XX-0000001", "K.Abdul-Jabbar")


def _columns() -> list[str]:
    columns = [*_KEYS, *_TEXT, "qb_scramble"]
    for role in ("passer", "rusher", "receiver", "td"):
        columns.extend((f"{role}_player_id", f"{role}_player_name"))
        if role != "td":
            columns.extend((role, f"{role}_id"))
    return columns


def context(row: dict) -> str:
    """Bind the reviewed token replacements to both unedited descriptions and scramble flag."""
    return hashlib.sha256(
        "\0".join([*(row[c] or "" for c in _TEXT), str(row["qb_scramble"])]).encode()
    ).hexdigest()


def _alias(role: str, row: dict) -> str:
    return "passer" if role == "rusher" and row["qb_scramble"] == 1 else role


def _repair(row: dict, entry: dict, mentions: dict) -> None:
    role, jersey = entry["role"], entry["jersey"]
    pid, name = entry["player_id"], entry["player_name"]
    id_col, name_col = f"{role}_player_id", f"{role}_player_name"
    old = row[id_col], row[name_col]
    if old not in ((None, None), _PLACEHOLDER):
        raise ValueError(f"Unexpected {role} identity on {row['game_id']} {row['play_id']}")

    # The same number can tackle the ball carrier. Leave parenthesized defenders
    # alone, including R.Rice (#28) tackling M.Faulk (#28) in STL at DET.
    token = old[1] or f"[{jersey}]"
    if token in mentions:
        # A scoring catch or run names the same player in two roles.
        if mentions[token] != (pid, name):
            raise ValueError(f"Ambiguous {token} on {row['game_id']} {row['play_id']}")
    else:
        mentions[token] = (pid, name)
        _replace_mention(row, token, name, jersey)
    row[id_col], row[name_col] = pid, name
    if role == "td":
        return
    # nflfastR #536: a charted scramble has a rusher stat and a passer alias.
    alias = _alias(role, row)
    if (row[f"{alias}_id"], row[alias]) not in (old, (None, None), (pid, name)):
        raise ValueError(f"Conflicting {alias} alias on {row['game_id']} {row['play_id']}")
    row[f"{alias}_id"], row[alias] = pid, name


def _replace_mention(row: dict, token: str, name: str, jersey: int) -> None:
    pattern = re.compile(r"\([^()]*\)|" + re.escape(token))
    for column in _TEXT:
        replacement = name if column == "desc" or token == _PLACEHOLDER[1] else f"{jersey}-{name}"
        updated = pattern.sub(lambda m: replacement if m[0] == token else m[0], row[column])
        if updated == row[column]:
            raise ValueError(f"Missing {token} in {column} on {row['game_id']} {row['play_id']}")
        row[column] = updated


def restore_1999_identities(df: pl.DataFrame) -> pl.DataFrame:
    """Patch only audited plays after season-wide name resolution.

    Feeding these identities back into the team-season mode lookup makes
    Faulk's lone throw supply a passer ID on five unrelated charted runs.
    Partial builds may contain any subset of the reviewed games.
    """
    if df.is_empty():
        return df
    ledger = pl.read_csv(_LEDGER)
    selected = df.join(ledger.select(_KEYS), on=_KEYS, how="semi")
    if selected.is_empty():
        return df
    if selected.n_unique(_KEYS) != selected.height:
        raise ValueError("Duplicate 1999 Shield play key")
    selected = selected.select(_columns())
    repairs = ledger.rows_by_key(_KEYS, named=True)
    rows = selected.to_dicts()
    for row in rows:
        key = row["game_id"], row["play_id"]
        entries = repairs[key]
        signature = context(row)
        mentions: dict[str, tuple[str, str]] = {}
        for entry in entries:
            if entry["context"] != signature:
                raise ValueError(f"1999 Shield play changed, review {key} before rebuilding")
            _repair(row, entry, mentions)
    return df.update(pl.DataFrame(rows, schema=selected.schema), on=_KEYS)


def identity_problems(parquet_dir: str | Path) -> list[str]:
    """Require every reviewed play and role at publication, even for game-complete files."""
    path = Path(parquet_dir) / "model_pbp_1999.parquet"
    if not path.exists():
        return []
    ledger = pl.read_csv(_LEDGER)
    if ledger.height != 444 or ledger.n_unique([*_KEYS, "role"]) != 444:
        return ["1999: expected 444 distinct reviewed Shield roles"]
    plays = pl.read_parquet(path, columns=_columns()).join(
        ledger.select(_KEYS), on=_KEYS, how="semi"
    )
    expected = ledger.n_unique(_KEYS)
    found = plays.n_unique(_KEYS)
    if found != expected or plays.height != found:
        return [
            f"1999: expected {expected} reviewed Shield plays, found {found} distinct in {plays.height} rows"
        ]
    rows = plays.rows_by_key(_KEYS, named=True, unique=True)
    problems = []
    for entry in ledger.iter_rows(named=True):
        game, play, role = entry["game_id"], entry["play_id"], entry["role"]
        row = rows[game, play]
        player = entry["player_id"], entry["player_name"]
        alias = _alias(role, row)
        if (
            (row[f"{role}_player_id"], row[f"{role}_player_name"]) != player
            or (role != "td" and (row[f"{alias}_id"], row[alias]) != player)
            or any(entry["player_name"] not in (row[c] or "") for c in _TEXT)
        ):
            problems.append(f"1999: missing reviewed {role} identity on {game} {play}")
    return problems


_MARLON_MOORE = "00-0027356"
_MATT_MOORE = "00-0025708"


def restore_2012_miami_rushers(df: pl.DataFrame) -> pl.DataFrame:
    """Correct two #14 runs after the season vote, before aliases and jersey joins.

    Four Matt Moore kneels outvote Marlon's one credited rush for M.Moore.
    The other #14 run was nullified. Keep the source stat fields untouched.
    """
    if df.is_empty():
        return df

    # game, play, play type, credited rusher, attempt, rushing yards, penalty
    reviewed = (
        ("2012_06_STL_MIA", 1428, "no_play", None, 0, None, 1),
        ("2012_12_SEA_MIA", 2798, "run", _MARLON_MOORE, 1, 9, 0),
    )
    for game, play, kind, player, attempt, yards, penalty in reviewed:
        if game not in df["game_id"]:
            continue
        key = (pl.col("game_id") == game) & (pl.col("play_id") == play)
        reason = "Defensive Offside" if penalty else None
        alias = (pl.col("rusher") == "M.Moore") & pl.col("rusher_id").is_in(
            [_MATT_MOORE, _MARLON_MOORE]
        )
        if player is None:
            # A partial season containing only the nullified run has no stat ID
            # to vote for. The cleaner drops both aliases in that case.
            alias = alias | (pl.col("rusher").is_null() & pl.col("rusher_id").is_null())
        valid = (
            (pl.col("season") == 2012)
            & (pl.col("posteam") == "MIA")
            & alias
            & pl.col("desc_with_jersey_numbers").str.contains(
                r"^\(\d+:\d{2}\) 14-M\.Moore left end "
            )
            & (pl.col("play_type") == kind)
            & pl.col("rusher_player_id").eq_missing(pl.lit(player))
            & (pl.col("rush_attempt") == attempt)
            & pl.col("rushing_yards").eq_missing(yards)
            & (pl.col("penalty") == penalty)
            & pl.col("penalty_type").eq_missing(pl.lit(reason))
        )
        target = df.filter(key)
        if target.height != 1 or target.filter(valid).is_empty():
            raise ValueError(f"Review changed Miami rusher evidence for {game} play {play}")
        df = df.with_columns(
            pl.when(key).then(pl.lit("M.Moore")).otherwise(pl.col("rusher")).alias("rusher"),
            pl.when(key)
            .then(pl.lit(_MARLON_MOORE))
            .otherwise(pl.col("rusher_id"))
            .alias("rusher_id"),
        )
    return df
