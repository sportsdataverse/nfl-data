"""Reviewed 1999 Shield identities. See scripts/capture_1999_identities.py."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import polars as pl

_LEDGER = Path(__file__).with_name("shield_1999.csv")
_TEXT = ("desc", "desc_with_jersey_numbers")
_KEYS = ["game_id", "play_id"]
_PLACEHOLDER = ("XX-0000001", "K.Abdul-Jabbar")


def context(row: dict) -> str:
    """Bind the reviewed token replacements to both unedited descriptions and scramble flag."""
    return hashlib.sha256(
        "\0".join([*(row[c] or "" for c in _TEXT), str(row["qb_scramble"])]).encode()
    ).hexdigest()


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
    alias = "passer" if role == "rusher" and row["qb_scramble"] == 1 else role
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
    columns = [*_KEYS, *_TEXT, "qb_scramble"]
    for role in ("passer", "rusher", "receiver", "td"):
        columns.extend((f"{role}_player_id", f"{role}_player_name"))
        if role != "td":
            columns.extend((role, f"{role}_id"))
    selected = selected.select(columns)
    repairs = ledger.rows_by_key(_KEYS, named=True)
    rows = selected.to_dicts()
    for row in rows:
        key = row["game_id"], row["play_id"]
        entries = repairs[key]
        signature = context(row)
        mentions = {}
        for entry in entries:
            if entry["context"] != signature:
                raise ValueError(f"1999 Shield play changed, review {key} before rebuilding")
            _repair(row, entry, mentions)
    return df.update(pl.DataFrame(rows, schema=selected.schema), on=_KEYS)
