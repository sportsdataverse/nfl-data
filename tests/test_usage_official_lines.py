"""The usage cut settles its yards against ESPN's own player lines (sdv-py #1829).

``fixtures/usage_yards_401873139.json`` is sdv-py's ``nfl_usage_yards_401873139.json``: 43 processed plays of the
real 2026 New England at Kansas City final and the ESPN box lines of the players on them (captured 2026-12-22).
"""

import json
from pathlib import Path

from nfl_espn_build.build import UsageCache

SOURCE = json.loads(
    (Path(__file__).parent / "fixtures" / "usage_yards_401873139.json").read_text(encoding="utf-8")
)
#: box category -> (ESPN's key, the usage column it settles)
FIELDS = {
    "rushing": ("rushingYards", "rush_yards"),
    "receiving": ("receivingYards", "receiving_yards"),
}


def _yards(final: dict) -> dict[tuple[str, str], int]:
    """The usage cut's yards for every ESPN line in the fixture, keyed (athlete, category)."""
    players = {r["player_id"]: r for r in UsageCache("nfl").box(final)["player_usage"]}
    return {
        (line["athlete"], line["category"]): players[line["athlete_id"]][
            FIELDS[line["category"]][1]
        ]
        for line in SOURCE["players"]
    }


def test_the_cut_matches_espns_lines():
    official = {
        (line["athlete"], line["category"]): line[FIELDS[line["category"]][0]]
        for line in SOURCE["players"]
    }
    box = {"espn_players": SOURCE["players"]}
    assert _yards({"id": 401873139, "plays": SOURCE["plays"], "advBoxScore": box}) == official
    # four of them are wrong off the plays alone, which is what a final with no box still gives
    alone = _yards({"id": 401873139, "plays": SOURCE["plays"]})
    moved = [(alone[k], v) for k, v in official.items() if alone[k] != v]
    assert sorted(moved) == [(-1, 2), (14, 2), (33, 43), (43, 33)]
