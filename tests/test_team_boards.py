"""Stages 12-14 (``nfl_team_summaries.team_boards``) on two real 2024 games.

``tests/fixtures/model_pbp/model_pbp_2024.parquet`` holds 2024_01_BAL_KC and 2024_18_CIN_PIT whole (see that
folder's README): four teams, one game each, so stage 12's opponent fit has nobody to rate yet.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import polars as pl
import pytest
from nfl_model_publish.artifacts import _RELEASE_BODY, PKG_FUNCTION
from nfl_team_summaries import team_boards as stage
from nfl_team_summaries.build import _teams_lookup
from nfl_team_summaries.team_boards import BOARDS, build_season, gate

PBP_DIR = Path(__file__).parent / "fixtures" / "model_pbp"
ESPN = dict(_teams_lookup().select("pos_team", "team_id").iter_rows())
# stand-in ESPN event ids for the fixture's two games (the real ones come from nfl-raw's crosswalk)
XWALK = pl.DataFrame(
    {"nflverse_game_id": ["2024_01_BAL_KC", "2024_18_CIN_PIT"], "game_id": [1, 2]},
    schema={"nflverse_game_id": pl.String, "game_id": pl.Int64},
)


@pytest.fixture(scope="module")
def st() -> pl.DataFrame:
    out = build_season(BOARDS["special_teams_phase"], 2024, PBP_DIR)
    assert out is not None
    return out


@pytest.fixture(scope="module")
def prof() -> pl.DataFrame:
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(stage, "load_espn_game_ids", lambda: XWALK)
        out = build_season(BOARDS["team_week_profile"], 2024, PBP_DIR)
    assert out is not None
    return out


def test_tags_stems_and_release_registration() -> None:
    assert {b.tag: (b.stage, b.stem) for b in BOARDS.values()} == {
        "nfl_adjusted_breakdowns": ("12", "adjusted_breakdowns"),
        "nfl_special_teams_phase": ("13", "special_teams_phase"),
        "nfl_team_week_profile": ("14", "team_week_profile"),
    }
    for key, b in BOARDS.items():
        assert PKG_FUNCTION[b.tag] == f"python/nfl_data_{b.stage}_{key}.py"
        assert (Path(__file__).parents[1] / PKG_FUNCTION[b.tag]).exists()
        assert "1999" in _RELEASE_BODY[b.tag]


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


def test_profile_keys_ids_and_four_rows_a_game(prof: pl.DataFrame) -> None:
    assert prof.height == 8
    assert prof.columns[:10] == [
        "season",
        "week",
        "season_type",
        "game_id",
        "nflverse_game_id",
        "team_id",
        "team",
        "opponent_id",
        "opponent",
        "side",
    ]
    assert prof.schema["game_id"] == pl.Int64 and prof.schema["season_type"] == pl.Int64
    assert dict(prof.select("nflverse_game_id", "game_id").unique().iter_rows()) == dict(
        XWALK.iter_rows()
    )
    assert (prof["season_type"] == 2).all()
    assert all(
        ESPN[r["team"]] == r["team_id"] and ESPN[r["opponent"]] == r["opponent_id"]
        for r in prof.iter_rows(named=True)
    )
    # a first game: nothing to date
    assert prof["epa_per_play_std"].null_count() == 8 and (prof["games_std"] == 0).all()


def test_profile_raises_on_a_played_game_with_no_espn_id(monkeypatch) -> None:
    monkeypatch.setattr(stage, "load_espn_game_ids", lambda: XWALK.head(1))
    with pytest.raises(ValueError, match="no ESPN event id"):
        build_season(BOARDS["team_week_profile"], 2024, PBP_DIR)


def test_breakdowns_write_nothing_before_any_team_has_two_games() -> None:
    assert build_season(BOARDS["adjusted_breakdowns"], 2024, PBP_DIR) is None


def test_a_relocated_abbreviation_folds_onto_the_current_franchise(tmp_path: Path) -> None:
    """KC written as OAK (a franchise's old code) comes out as LV, one team with LV's ESPN id."""
    pbp = pl.read_parquet(PBP_DIR / "model_pbp_2024.parquet")
    old = pl.col(pl.String).replace({"KC": "OAK"})
    pbp.with_columns(old.name.keep()).write_parquet(tmp_path / "model_pbp_2024.parquet")
    out = build_season(BOARDS["special_teams_phase"], 2024, tmp_path)
    assert out is not None
    assert sorted(out["pos_team"].to_list()) == ["BAL", "CIN", "LV", "PIT"]
    assert out.filter(pl.col("pos_team") == "LV")["team_id"].item() == ESPN["LV"]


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
    with pytest.raises(ValueError, match="no opponent_id"):
        gate(BOARDS["team_week_profile"], prof.with_columns(opponent_id=None), pbp)


def test_breakdowns_gate_counts_only_teams_with_two_games() -> None:
    """Week 2's Thursday game: two teams have two games, the other 30 one; 12 rates the two."""
    plays = [("g1", "A"), ("g2", "A"), ("g1", "B"), ("g2", "B")] + [
        (f"w1_{t}", t) for t in "CDEFGH"
    ]
    pbp = pl.DataFrame(
        {"game_id": [g for g, _ in plays], "posteam": [t for _, t in plays]}
    ).with_columns(play_type=pl.lit("pass"), epa=pl.lit(0.1), down=pl.lit(1))
    two = pl.DataFrame({"team_id": [1, 2]})
    gate(BOARDS["adjusted_breakdowns"], two, pbp)
    with pytest.raises(ValueError, match="2 rows for 8 teams"):
        gate(BOARDS["special_teams_phase"], two, pbp)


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
    shutil.rmtree(tmp_path / "nfl_special_teams_phase")
    assert (
        stage.main("special_teams_phase", ["--seasons", "1990:1995", "--out", str(tmp_path)]) == 0
    )
    assert not (tmp_path / "nfl_special_teams_phase").exists()
