"""Stages 12-14 (``nfl_team_summaries.team_boards``) on two real 2024 games.

``tests/fixtures/model_pbp/model_pbp_2024.parquet`` holds 2024_01_BAL_KC and 2024_18_CIN_PIT whole (see that
folder's README): four teams, one game each, so stage 12's opponent fit has nobody to rate yet.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from nfl_team_summaries import team_boards as stage
from nfl_team_summaries.build import _teams_lookup
from nfl_team_summaries.team_boards import BOARDS, build_season, gate

PBP_DIR = Path(__file__).parent / "fixtures" / "model_pbp"
ESPN = dict(_teams_lookup().select("pos_team", "team_id").iter_rows())


@pytest.fixture(scope="module")
def st() -> pl.DataFrame:
    out = build_season(BOARDS["special_teams_phase"], 2024, PBP_DIR)
    assert out is not None
    return out


@pytest.fixture(scope="module")
def prof() -> pl.DataFrame:
    out = build_season(BOARDS["team_week_profile"], 2024, PBP_DIR)
    assert out is not None
    return out


def test_tags_and_stems() -> None:
    assert {b.tag: (b.stage, b.stem) for b in BOARDS.values()} == {
        "nfl_adjusted_breakdowns": ("12", "adjusted_breakdowns"),
        "nfl_special_teams_phase": ("13", "special_teams_phase"),
        "nfl_team_week_profile": ("14", "team_week_profile"),
    }


def test_team_board_identity_columns(st: pl.DataFrame) -> None:
    assert st.columns[:6] == [
        "season",
        "team_id",
        "pos_team",
        "team_name",
        "conference",
        "division",
    ]
    assert st.schema["team_id"] == pl.Int64 and st.schema["season"] == pl.Int64
    assert sorted(st["pos_team"].to_list()) == ["BAL", "CIN", "KC", "PIT"]
    assert all(ESPN[r["pos_team"]] == r["team_id"] for r in st.iter_rows(named=True))
    assert st["team_name"].null_count() == 0 and (st["season"] == 2024).all()


def test_profile_ids_and_four_rows_a_game(prof: pl.DataFrame) -> None:
    assert prof.height == 8
    assert prof.columns[:9] == [
        "season",
        "week",
        "season_type",
        "nflverse_game_id",
        "team_id",
        "team",
        "opponent_id",
        "opponent",
        "side",
    ]
    assert all(
        ESPN[r["team"]] == r["team_id"] and ESPN[r["opponent"]] == r["opponent_id"]
        for r in prof.iter_rows(named=True)
    )
    # a first game: nothing to date
    assert prof["epa_per_play_std"].null_count() == 8 and (prof["games_std"] == 0).all()


def test_breakdowns_write_nothing_before_any_team_has_two_games() -> None:
    assert build_season(BOARDS["adjusted_breakdowns"], 2024, PBP_DIR) is None


def test_gate_raises_on_a_repeated_key_or_a_missing_team(
    st: pl.DataFrame, prof: pl.DataFrame
) -> None:
    pbp = pl.read_parquet(PBP_DIR / "model_pbp_2024.parquet")
    with pytest.raises(ValueError, match="duplicate"):
        gate(BOARDS["special_teams_phase"], pl.concat([st, st.head(1)]), pbp)
    with pytest.raises(ValueError, match="3 rows for 4 teams"):
        gate(BOARDS["special_teams_phase"], st.head(3), pbp)
    with pytest.raises(ValueError, match="6 rows for 2 games"):
        gate(BOARDS["team_week_profile"], prof.head(6), pbp)


def test_cli_writes_three_formats_and_publishes_only_when_asked(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[dict] = []

    def fake_publish(sets, *, tag, repo, dry_run):
        calls.append(
            {"files": [f.name for files in sets for f in files], "tag": tag, "dry_run": dry_run}
        )
        return {"uploaded": [], "skipped": []}

    monkeypatch.setattr("nfl_model_publish.seasons.publish", fake_publish)
    argv = ["--seasons", "2024", "--pbp-dir", str(PBP_DIR), "--out", str(tmp_path)]
    assert stage.main("special_teams_phase", argv) == 0
    names = sorted(p.name for p in (tmp_path / "nfl_special_teams_phase").iterdir())
    assert names == [f"special_teams_phase_2024.{e}" for e in ("csv.gz", "parquet", "rds")]
    assert calls == []
    assert stage.main("special_teams_phase", [*argv, "--publish", "--dry-run"]) == 0
    assert calls == [
        {
            "files": [
                "special_teams_phase_2024.rds",
                "special_teams_phase_2024.csv.gz",
                "special_teams_phase_2024.parquet",
            ],
            "tag": "nfl_special_teams_phase",
            "dry_run": True,
        }
    ]
