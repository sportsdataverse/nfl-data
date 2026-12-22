"""Check season usage boards against the corresponding per-game cuts before publishing.

Also works offline against already downloaded releases. No writes or network fetches.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import polars as pl
from polars.testing import assert_frame_equal

from nfl_espn_build.config import REGISTRY, USAGE_ADV_ORDER, USAGE_LEADERBOARD_ORDER
from nfl_espn_build.tendencies import FRANCHISE_TEAM_IDS

DETAIL_BY_BOARD = dict(zip(USAGE_LEADERBOARD_ORDER, USAGE_ADV_ORDER, strict=True))


def _players(detail: pl.DataFrame, board: pl.DataFrame) -> None:
    """Independent of the SDK rollup. Denominators cover games that player appeared in."""

    # Missing ESPN ids are common in historical credit rows. Keep names distinct within a team.
    def key(row: dict) -> tuple:
        pid = row["player_id"]
        return row["pos_team_id"], pid, row["player_name"] if pid is None else None

    players: dict[tuple, dict] = {}
    for row in detail.iter_rows(named=True):
        if any(row[field] is None for field in ("opportunities", "touches", "team_touches")):
            raise ValueError("incomplete player counts")
        games = players.setdefault(key(row), {})
        if row["game_id"] in games:
            raise ValueError("duplicate player credit in a game")
        games[row["game_id"]] = row

    for row in board.iter_rows(named=True):
        games = players.pop(key(row), None)
        if not games or len(games) != row["games"]:
            raise ValueError("unexpected player or game count")
        for field in ("touches", "opportunities", "team_touches"):
            if sum(g[field] for g in games.values()) != row[field]:
                raise ValueError(f"incorrect player {field}")
        share = row["touch_share"]
        if row["team_touches"] > 0:
            expected = row["touches"] / row["team_touches"]
            if share is None or not math.isclose(expected, share, rel_tol=0, abs_tol=1e-12):
                raise ValueError("incorrect player touch_share")
        elif share is not None:
            raise ValueError("touch_share without team touches")
    if players:
        raise ValueError("missing players")


def verify_board(
    name: str,
    season: int,
    detail: pl.DataFrame,
    board: pl.DataFrame,
    exhibitions: tuple[int, ...] = (),
) -> None:
    """Verify the actual cut, including all aggregates whose row count might stay unchanged."""
    if not detail.height and not board.height:
        return
    if not detail.height:
        raise ValueError("leaderboard without per-game rows")
    if (
        detail["season"].unique().to_list() != [season]
        or detail["season_type"].null_count()
        or detail["game_id"].null_count()
    ):
        raise ValueError("wrong season or missing game identity")
    team = "def_pos_team" if "def_pos_team_id" in detail.columns else "pos_team"
    team_id = f"{team}_id"
    # The published per-game files retain preseason and Pro Bowl rows. A non-franchise
    # opponent also disqualifies the other side of an exhibition.
    other = detail.filter(~pl.col(team_id).is_in(list(FRANCHISE_TEAM_IDS)))
    excluded = [*exhibitions, *other["game_id"].unique().to_list()]
    counted = detail.filter(
        pl.col("season_type").is_in([2, 3]) & ~pl.col("game_id").is_in(excluded)
    )
    if not counted.height and not board.height:
        return  # e.g. no blocked kicks or only preseason games
    if not counted.height or not board.height:
        raise ValueError("counted rows and leaderboard disagree on empty season")
    if board["games"].null_count() or board["games"].sum() != counted.height:
        raise ValueError("total game count disagrees with per-game credits")
    if name == "usage_players":
        _players(counted, board)

    from sportsdataverse.football.usage_box import aggregate_usage_box

    # Undo resolve_team_names: the SDK groups by the original team id, never a display name.
    def by_id(frame: pl.DataFrame) -> pl.DataFrame:
        return frame.drop(team).rename({team_id: team})

    expected = aggregate_usage_box(REGISTRY[name].usage_section, [by_id(counted)])
    keys = [
        team,
        *(
            k
            for k in ("player_id", "player_name", "position_group", "script")
            if k in expected.columns
        ),
    ]
    try:
        assert_frame_equal(
            by_id(board).sort(keys),
            expected.sort(keys),
            check_column_order=False,
            check_dtypes=False,
            abs_tol=1e-9,
            rel_tol=1e-9,
        )
    except AssertionError as exc:
        raise ValueError(str(exc).splitlines()[0]) from exc


def main() -> int:
    """Audit all eleven local release pairs, reporting every failing section."""
    from nfl_espn_build.build import output_path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="per-game release directory")
    parser.add_argument("--boards", type=Path, help="season releases (default: --out)")
    parser.add_argument("-s", "--season", type=int, required=True)
    args = parser.parse_args()
    failed = False
    for name, source in DETAIL_BY_BOARD.items():
        try:
            detail = pl.read_parquet(output_path(REGISTRY[source], args.season, args.out))
            path = output_path(REGISTRY[name], args.season, args.boards or args.out)
            board = pl.read_parquet(path) if path.exists() else pl.DataFrame()
            verify_board(name, args.season, detail, board)
        except (ValueError, KeyError, OSError, pl.exceptions.PolarsError) as exc:
            print(f"FAIL {args.season} {name}: {exc}")
            failed = True
        else:
            print(f"OK {args.season} {name}: {board.height} season rows")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
