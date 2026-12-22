"""Real ESPN usage rows captured 2026-12-22 before nfl-data #143's first recut.

sportsdataverse/sportsdataverse-data, espn_nfl_{adv_player_usage,usage_players},
2025 and 2026 season parquets. Whole rows: Buffalo's 4035004 and Green Bay's
two null-id credits (2025), Cincinnati's 11252 (2026). Both seasons have two
game types. Only the 2026 leaderboard wrongly includes a preseason game.
"""

import json
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build.usage_guard import verify_board


def _frames(season):
    rows = json.loads((Path(__file__).parent / "fixtures/espn_nfl_usage.json").read_text())
    return tuple(
        pl.from_dicts(rows[key]).filter(pl.col("season") == season)
        for key in ("adv_player_usage", "usage_players")
    )


def test_postseason_and_distinct_null_id_credits():
    games, board = _frames(2025)
    assert games["season_type"].unique().sort().to_list() == [2, 3]
    assert board["player_id"].null_count() == 2
    verify_board("usage_players", 2025, games, board)
    with pytest.raises(ValueError, match="game count"):
        verify_board("usage_players", 2025, games.filter(pl.col("season_type") == 2), board)


def test_stale_release_includes_2026_preseason():
    games, board = _frames(2026)
    assert games["season_type"].unique().sort().to_list() == [1, 2]
    with pytest.raises(ValueError, match="game count"):
        verify_board("usage_players", 2026, games, board)


@pytest.mark.parametrize(
    "field", ["games", "opportunities", "touches", "team_touches", "touch_share"]
)
def test_same_row_count_does_not_establish_parity(field):
    games, board = _frames(2025)
    corrupted = board.with_columns(pl.col(field) + 1)
    with pytest.raises(ValueError, match="game count|incorrect player"):
        verify_board("usage_players", 2025, games, corrupted)


def test_duplicate_game_credits():
    games, board = _frames(2025)
    # Preserve total row count to exercise the identity check independently of the sum.
    # A different display name must not split a known player into two identities.
    player = games.filter(pl.col("player_id").is_not_null()).head(1)
    renamed = player.with_columns(pl.col("player_name").str.to_uppercase())
    with pytest.raises(ValueError, match="duplicate game credit"):
        verify_board("usage_players", 2025, pl.concat([player, renamed, games.tail(2)]), board)
