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


def _unique_credits(detail: pl.DataFrame, team_id: str) -> None:
    """The SDK counts rows, so duplicate credits must be caught before recomputing."""
    keys = [pl.col("game_id"), pl.col(team_id)]
    if "player_id" in detail.columns:
        # Name and position are labels on identified players, not extra credits.
        keys.extend(
            [pl.col("player_id"), pl.when(pl.col("player_id").is_null()).then("player_name")]
        )
    else:
        keys.extend(pl.col(k) for k in ("position_group", "script") if k in detail.columns)
    if detail.select(keys).is_duplicated().any():
        raise ValueError("duplicate game credit")


def _players(detail: pl.DataFrame, board: pl.DataFrame) -> None:
    """Independent of the SDK rollup. Denominators cover games that player appeared in."""

    # Missing ESPN ids are common in historical credit rows. Keep names distinct within a team.
    def key(row: dict) -> tuple:
        pid = row["player_id"]
        return row["pos_team_id"], pid, row["player_name"] if pid is None else None

    players: dict[tuple, list] = {}
    for row in detail.iter_rows(named=True):
        if any(row[field] is None for field in ("opportunities", "touches", "team_touches")):
            raise ValueError("incomplete player counts")
        players.setdefault(key(row), []).append(row)

    for row in board.iter_rows(named=True):
        games = players.pop(key(row), None)
        if not games or len(games) != row["games"]:
            raise ValueError("unexpected player or game count")
        for field in ("touches", "opportunities", "team_touches"):
            if sum(g[field] for g in games) != row[field]:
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
    _unique_credits(detail, team_id)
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


def _verify_empty(source: str, season: int, out: Path, cache_dir: Path) -> None:
    """Prove a pair omitted by write_dataset is empty using the same games."""
    from nfl_espn_build.build import UsageCache, dataset_frame, output_path
    from nfl_espn_build.process import load_season_finals

    finals = load_season_finals(cache_dir, season, strict=True)
    team = REGISTRY["adv_team_usage"]
    reference = pl.read_parquet(output_path(team, season, out))
    ids = set(reference["game_id"])
    if not ids or len(ids) != len(finals) or ids != {int(g["id"]) for g in finals}:
        raise ValueError("cached games do not match the team usage release")
    cache = UsageCache()
    columns = ["season", "game_id", "season_type", "pos_team_id", "plays"]
    replay = dataset_frame(team, finals, cache)
    if not replay.height or not replay.select(columns).sort(columns).equals(
        reference.select(columns).sort(columns)
    ):
        raise ValueError("cached team credits do not match the team usage release")
    if dataset_frame(REGISTRY[source], finals, cache).height:
        raise ValueError("missing nonempty usage pair")


def main(argv: list[str] | None = None) -> int:
    """Audit all eleven local release pairs, reporting every failing section."""
    from nfl_espn_build.build import output_path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="per-game release directory")
    parser.add_argument("--boards", type=Path, help="season releases (default: --out)")
    parser.add_argument("-s", "--season", type=int, required=True)
    parser.add_argument(
        "--cache-dir", type=Path, help="verify omitted empty pairs from local finals"
    )
    args = parser.parse_args(argv)
    failed = False
    for name, source in DETAIL_BY_BOARD.items():
        try:
            source_path = output_path(REGISTRY[source], args.season, args.out)
            path = output_path(REGISTRY[name], args.season, args.boards or args.out)
            if args.cache_dir and not source_path.exists() and not path.exists():
                _verify_empty(source, args.season, args.out, args.cache_dir)
                print(f"OK {args.season} {name}: verified empty pair from cache")
                continue
            detail = pl.read_parquet(source_path)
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
