"""Stages 15 (``nfl_injuries``) and 16 (``nfl_officials``), on records saved 2027-01-02 from
NFL.com's injury feed, nfl-raw's game summaries and nflverse's officials file."""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl
import pytest
import yaml
from nfl_model_publish.artifacts import _RELEASE_BODY, PKG_FUNCTION
from nfl_model_publish.league_reports import (
    INJURIES_SCHEMA,
    OFFICIALS_SCHEMA,
    PRACTICE_DAYS,
    TABLES,
    build_injuries,
    build_officials,
    fill_crews,
    game_columns,
    injury_rows,
    main,
    official_rows,
)

ROOT = Path(__file__).parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "league_reports"


@pytest.fixture
def injuries() -> list[dict]:
    return json.loads((FIXTURES / "injuries_2025.json").read_text())


@pytest.fixture
def crews() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    fx = json.loads((FIXTURES / "officials_2017.json").read_text())
    rows = [
        r for g in fx["games"] for r in official_rows(g, fx["summaries"][str(g["espn_event_id"])])
    ]
    return (
        pl.DataFrame(rows, schema=OFFICIALS_SCHEMA),
        pl.DataFrame([game_columns(g) for g in fx["games"]]),
        pl.DataFrame(fx["nflverse"], infer_schema_length=None),
    )


def test_injury_rows_follow_nflverse_names_and_weeks(injuries):
    df = injury_rows(injuries)
    assert df.schema == pl.Schema(INJURIES_SCHEMA) and df.height == len(injuries)
    weeks = dict(df.filter(pl.col("game_type") != "REG").select("game_type", "week").iter_rows())
    assert weeks == {"WC": 19, "SB": 22}
    assert "ARI" in set(df["team"]) and "AZ" not in set(df["team"])
    assert set(df["report_status"].drop_nulls()) <= {"Out", "Questionable", "Doubtful"}
    assert "Did Not Participate In Practice" in set(df["practice_status"])
    assert df["practice_3_date"].drop_nulls().len() > 0


def test_playoff_weeks_start_at_18_before_2021(injuries):
    post = [{**x, "season": 2020} for x in injuries if x["seasonType"] == "POST"]
    assert set(injury_rows(post)["week"]) == {18, 21}


def test_more_practice_days_than_columns_stops_the_season(injuries):
    day = {"date": "2025-09-03", "status": "FULL"}
    with pytest.raises(ValueError, match="practice days"):
        injury_rows([{**injuries[0], "practiceDays": [day] * (PRACTICE_DAYS + 1)}])


def test_a_cut_off_answer_stops_the_season(monkeypatch, injuries):
    import sportsdataverse.nfl as nfl

    monkeypatch.setattr(nfl, "nfl_headers_gen", dict)
    answer = {"injuries": injuries[:1], "pagination": {"token": "more"}}
    monkeypatch.setattr(nfl, "nfl_injuries", lambda **_: answer)
    with pytest.raises(ValueError, match="read the rest"):
        build_injuries(2025)


def test_wrong_and_missing_crews_come_from_nflverse(crews):
    espn, games, nflverse = crews
    df = fill_crews(espn, games, nflverse)
    assert df.schema == pl.Schema(OFFICIALS_SCHEMA)
    by_game = df.group_by("nflverse_game_id").agg(
        pl.col("source").unique(), (pl.col("position") == "Referee").sum().alias("refs")
    )
    # one good crew of ESPN's, one that lists two people twice, one ESPN does not have
    assert sorted(s for (s,) in by_game["source"].to_list()) == ["espn", "nflverse", "nflverse"]
    assert by_game["refs"].to_list() == [1, 1, 1]
    assert not df.select("game_id", "official_name").is_duplicated().any()
    kept = df.filter(pl.col("source") == "espn")
    assert kept.height == 7 and kept["official_id"].drop_nulls().len() >= 5


def test_without_nflverse_the_crews_of_espn_stay(crews):
    espn, games, nflverse = crews
    df = fill_crews(espn, games, nflverse.clear())
    assert df.height == espn.height and set(df["source"]) == {"espn"}


def test_officials_without_the_game_index_stop_the_season(tmp_path):
    with pytest.raises(FileNotFoundError, match="crosswalk"):
        build_officials(2017, str(tmp_path))


def test_the_season_file_goes_to_the_tables_own_tag(monkeypatch, tmp_path, injuries):
    from nfl_model_publish import league_reports
    from nfl_team_summaries import team_boards

    sent = []
    monkeypatch.setattr(team_boards, "_publish", lambda board, sets, *_: sent.append((board, sets)))
    monkeypatch.setattr(league_reports, "build_injuries", lambda _: injury_rows(injuries))
    assert main("injuries", ["--seasons", "2025", "--out", str(tmp_path), "--publish"]) == 0
    [(board, [files])] = sent
    assert board.tag == "nfl_injuries"
    assert {f.name for f in files} == {f"injuries_2025.{x}" for x in ("rds", "csv.gz", "parquet")}


def test_both_tables_are_registered_and_scheduled():
    manifest = (ROOT / "models" / "manifest.yaml").read_text(encoding="utf-8")
    cron = ROOT / ".github" / "workflows" / "nfl_rosters_players_cron.yml"
    steps = yaml.safe_load(cron.read_text(encoding="utf-8"))["jobs"]["build-and-publish"]["steps"]
    for stage, (table, (tag, _, floor, _)) in zip(("15", "16"), TABLES.items(), strict=True):
        module = f"nfl_data_{stage}_{table}"
        assert PKG_FUNCTION[tag] == f"python/{module}.py" and (ROOT / PKG_FUNCTION[tag]).exists()
        assert str(floor) in _RELEASE_BODY[tag]
        assert f"stage: python/{module}.py" in manifest
        assert any(module in s.get("run", "") and "--publish" in s["run"] for s in steps)
