"""Rebuild the reviewed 1999 Shield identity ledger from a local nfl-raw checkout.

Run with the nfl/ directory containing raw/ and box_scores/. The nightly HTTP
cache includes only raw/, so the build consumes the audited extract offline.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from native_pbp.identities import context
from sportsdataverse.nfl.shield_pbp.build import build_pbp
from sportsdataverse.nfl.shield_pbp.stat_ids import STAT_ID_EFFECTS

GAMES = (
    "1999_01_DAL_WAS",
    "1999_07_CIN_IND",
    "1999_08_CLE_NO",
    "1999_09_STL_DET",
    "1999_10_BAL_JAX",
    "1999_11_BAL_CIN",
)
FLAGS = {
    "passer": "pass_attempt",
    "rusher": "rush_attempt",
    "receiver": "complete_pass",
    "td": "touchdown",
}
ROLES = {f"{role}_player_id": role for role in FLAGS}


def capture(root: Path, game: str):
    raw = json.loads((root / "raw" / "1999" / f"{game}.json").read_bytes())
    box = json.loads((root / "box_scores" / "1999" / f"{game}.json").read_bytes())
    if box["game_id"] != game or box["shield_game_id"] != raw["id"]:
        raise ValueError(f"{game}: box and play feed disagree")

    candidates = {}
    for side in ("homeTeam", "awayTeam"):
        team = box["player_statistics"][side]
        for player in team["players"]:
            key = (team["teamId"], player["gsisPlayerJerseyNumber"])
            candidates.setdefault(key, []).append(player)

    plays = {p["playId"]: p for p in raw["driveChart"]["plays"] if not p.get("playDeleted")}
    for row in build_pbp(raw, game_id=game).iter_rows(named=True):
        play_id = row["play_id"]
        # Mirror sum_play_stats' last write per role. The initial touchdown stat
        # on a scoring pass can name the passer instead of the scorer.
        sources = {}
        for stat in plays[play_id].get("stats") or []:
            for column, token in STAT_ID_EFFECTS.get(int(stat["statType"]), []):
                if column in ROLES and token.startswith("PID"):
                    sources[ROLES[column]] = stat
        for role, stat in sources.items():
            if row[FLAGS[role]] != 1:
                continue
            old = stat["gsisPlayerId"], stat["gsisPlayerName"]
            if old not in ((None, None), ("XX-0000001", "K.Abdul-Jabbar")):
                continue
            if old != (row[f"{role}_player_id"], row[f"{role}_player_name"]):
                raise ValueError(f"{game} {play_id}: {role} disagrees with final stat")
            jersey = stat["gsisPlayerJerseyNumber"]
            matches = candidates.get((stat["teamId"], jersey), [])
            if not jersey or not stat["teamId"] or len(matches) != 1:
                raise ValueError(f"{game} {play_id}: unresolved {role} jersey {jersey}")
            player = matches[0]
            pid, name = player["gsisPlayerId"], player["gsisPlayerName"]
            if not pid or pid.startswith("XX-") or not name:
                raise ValueError(f"{game} {play_id}: incomplete box identity")
            yield game, play_id, role, int(jersey), pid, name, context(row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = sorted(row for game in GAMES for row in capture(args.root, game))
    if len(rows) != 444 or len({row[:3] for row in rows}) != 444:
        raise ValueError("1999 role coverage changed, review before updating the ledger")
    with args.output.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            ("game_id", "play_id", "role", "jersey", "player_id", "player_name", "context")
        )
        writer.writerows(rows)
