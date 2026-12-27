"""Offline tests for ``nfl_espn_build`` over the vendored one-game fixture.

The fixture (``tests/fixtures/espn_nfl``) is laid out like nfl-raw's
``nfl/espn/`` so the real CLI runs over it unchanged. Processing the one game
takes ~8 s, so the processed cache is module-scoped and shared.
"""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from nfl_espn_build import build, config, process, publish, qa, reshapers, rolling
from nfl_espn_build import tendencies as tendencies_mod
from nfl_espn_build.cli import main
from nfl_espn_build.config import ALL_ORDER, REGISTRY, processing_version
from nfl_espn_build.ingest import EspnStore, resolve_raw_root
from polars.exceptions import PanicException

FIX = Path(__file__).parent / "fixtures" / "espn_nfl"
EVENT = 401772510


#: what the nflverse schedule says for the fixture game (PHI favored by 8.5, total 47.5)
FIXTURE_LINES = {"401772510": (8.5, 47.5), "2025_01_DAL_PHI": (8.5, 47.5)}
#: and its nflverse schedule row (sidelines + game context): PHI hosted DAL in week 1, won 24-20
FIXTURE_SCHEDULE = pl.DataFrame(
    {
        "game_id": ["2025_01_DAL_PHI"],
        "game_type": ["REG"],
        "week": [1],
        "location": ["Home"],
        "home_team": ["PHI"],
        "away_team": ["DAL"],
        "home_score": [24],
        "away_score": [20],
        "home_rest": [7],
        "away_rest": [7],
        "espn": [str(EVENT)],
        "home_coach": ["Nick Sirianni"],
        "away_coach": ["Brian Schottenheimer"],
    }
)
#: the real schedule lookup; the `built` fixture stubs the module attribute for the whole module
REAL_COACH_GAMES = tendencies_mod.coach_games


@pytest.fixture(scope="module", autouse=True)
def no_snap_clocks():
    """Offline: a season's snap clocks come from a release (tests/test_espn_snap_clocks.py covers them)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(process, "snap_clocks", lambda season: {})
        yield


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    # offline: the schedule lookup is stubbed so the build never hits a release URL
    mp = pytest.MonkeyPatch()
    mp.setattr(process, "schedule_lines", lambda season: FIXTURE_LINES if season == 2025 else {})
    # the drift gate reads the PUBLISHED season asset; offline it has none
    mp.setattr(qa, "published_frame", lambda *a, **k: None)
    mp.setattr(
        tendencies_mod,
        "coach_games",
        lambda season: (
            tendencies_mod.schedule_context(FIXTURE_SCHEDULE)
            if season == 2025
            else pl.DataFrame(schema=tendencies_mod.COACH_SCHEMA)
        ),
    )
    # rolling_windows' history seasons come from the published tag; offline there
    # is none (its game dates read the fixture crosswalk, no stub needed)
    mp.setattr(rolling, "fetch_history", lambda seasons, out: None)
    mp.setattr(rolling, "PBP_FLOOR", 2025)  # the fixture season is the whole history
    mp.setattr(rolling, "tag_seasons", lambda dataset: [])  # offline: nothing is published
    root = tmp_path_factory.mktemp("espn_nfl")
    cache, out = root / "cache", root / "out"
    rc = main(
        [
            "--dataset",
            "all",
            "-s",
            "2025",
            "--raw-dir",
            str(FIX),
            "--cache-dir",
            str(cache),
            "--out",
            str(out),
            "--workers",
            "1",
        ]
    )
    assert rc == 0
    yield cache, out
    mp.undo()


def test_store_reads_fixture_like_the_raw_library():
    store = EspnStore(resolve_raw_root(FIX))
    events = store.season_events(2025)
    assert [e["espn_event_id"] for e in events] == [EVENT]
    assert events[0]["game_id"] == "2025_01_DAL_PHI"
    assert store.summary(2025, EVENT)["header"]["season"]["year"] == 2025
    assert len(store.plays(2025, EVENT)) > 100
    assert store.summary(2025, 1) is None and store.plays(2025, 1) == []


def test_every_registry_dataset_is_written(built):
    cache, out = built
    for name in ALL_ORDER:
        spec = REGISTRY[name]
        path = build.output_path(spec, 2025, out)
        if name in ("adv_st_blocks", "usage_st_blocks") and not path.exists():
            continue  # no blocked kick in the fixture game: an empty cut is not written
        assert path.exists(), name
        df = pl.read_parquet(path)
        assert df.height > 0, name
        if spec.tendencies == "careers":  # one season-less file across every coach season
            assert "season" not in df.columns and df["seasons"].unique().to_list() == [1]
            continue
        if spec.aggregate or spec.tendencies or spec.rolling:  # season-level: no game identity
            assert "game_id" not in df.columns and df["season"].unique().to_list() == [2025]
            continue
        assert {"game_id", "season", "week", "nflverse_game_id"} <= set(df.columns), name
        assert df["game_id"].unique().to_list() == [EVENT]
        assert df["nflverse_game_id"].unique().to_list() == ["2025_01_DAL_PHI"]
    assert set(REGISTRY) == set(ALL_ORDER)


@pytest.mark.parametrize("reject_last_board", [False, True])
def test_yard_credit_dispatch_gates_both_boards_before_any_upload(
    built, tmp_path, monkeypatch, reject_last_board
):
    cache, _ = built
    sent, checked = [], []
    verify = build.verify_board

    def guard(name, season, detail, board, exhibitions):
        verify(name, season, detail, board, exhibitions)
        checked.append(name)
        if reject_last_board and name == "usage_position_groups":
            raise ValueError("second board rejected")

    def record(tag, files, **kwargs):
        assert checked == ["usage_players", "usage_position_groups"]
        assert kwargs["dry_run"]
        sent.append((tag, files))

    monkeypatch.setattr(build, "verify_board", guard)
    monkeypatch.setattr("nfl_espn_build.cli.publish_files", record)
    receipt = tmp_path / "completed"
    args = [
        "--dataset", "usage_yard_credits", "-s", "2025", "-e", "2025", "--no-process",
        "--raw-dir", str(FIX), "--cache-dir", str(cache), "--out", str(tmp_path),
        "--completed-pbp", str(receipt), "--publish", "--dry-run",
    ]
    rc = main(args)
    assert checked == ["usage_players", "usage_position_groups"]
    assert not receipt.read_bytes()
    if reject_last_board:
        assert rc != 0 and not sent
    else:
        assert rc == 0
        names = ["adv_player_usage", "adv_position_group_usage", "usage_players", "usage_position_groups"]
        assert sent == [
            (
                spec.tag,
                [build.output_path(spec, 2025, tmp_path), build.manifest_path(spec, tmp_path)],
            )
            for spec in (REGISTRY[name] for name in names)
        ]


def test_usage_datasets_and_leaderboards(built):
    _, out = built
    for name in ("adv_player_usage", "adv_tackles", "adv_team_usage", "adv_drive_scripting"):
        df = pl.read_parquet(build.output_path(REGISTRY[name], 2025, out))
        assert df.height > 0 and {"game_id", "season", "nflverse_game_id"} <= set(df.columns), name
    pu = pl.read_parquet(build.output_path(REGISTRY["adv_player_usage"], 2025, out))
    assert {
        "pos_team_id",
        "pos_team",
        "target_share",
        "fd_td_rate",
        "third_down_over_expected",
    } <= set(pu.columns)
    assert set(pu["pos_team"].drop_nulls().to_list()) == {"Philadelphia Eagles", "Dallas Cowboys"}
    tk = pl.read_parquet(build.output_path(REGISTRY["adv_tackles"], 2025, out))
    assert {"def_pos_team_id", "def_pos_team", "tackle_share", "position_group"} <= set(tk.columns)
    ds = pl.read_parquet(build.output_path(REGISTRY["adv_drive_scripting"], 2025, out))
    assert set(ds["script"].to_list()) == {"scripted", "non_scripted"}
    # season leaderboards: one row per identity, rates recomputed, no game_id
    lb = pl.read_parquet(build.output_path(REGISTRY["usage_players"], 2025, out))
    assert "game_id" not in lb.columns and (lb["games"] == 1).all() and lb.height == pu.height
    teams = pl.read_parquet(build.output_path(REGISTRY["usage_teams"], 2025, out))
    assert teams.height == 2 and "rz_points_per_trip" in teams.columns
    tk_lb = pl.read_parquet(build.output_path(REGISTRY["usage_tackles"], 2025, out))
    for team, g in tk_lb.group_by("def_pos_team_id"):
        assert abs(g["tackle_share"].sum() - 1.0) < 1e-9, team


def test_tendencies_per_team_coach_and_career(built):
    _, out = built
    team = pl.read_parquet(build.output_path(REGISTRY["team_tendencies"], 2025, out))
    assert team.height == 2 and "game_id" not in team.columns
    assert {
        "pos_team_id",
        "pos_team",
        "games",
        "plays",
        "sec_per_play_neutral",
        "pass_rate_neutral",
    } <= set(team.columns)
    assert {
        "go_rate",
        "fourth_agreement_rate",
        "rz_td_rate",
        "so_pts_per_trip",
        "def_epa_per_play",
    } <= set(team.columns)
    assert set(team["pos_team"].to_list()) == {"Philadelphia Eagles", "Dallas Cowboys"}
    assert (team["games"] == 1).all() and (team["plays"] > 40).all()
    coach = pl.read_parquet(build.output_path(REGISTRY["coach_tendencies"], 2025, out))
    assert coach.columns[:5] == ["season", "pos_team_id", "pos_team", "coach", "role"]
    assert set(coach["coach"].to_list()) == {"Nick Sirianni", "Brian Schottenheimer"}
    assert (coach["role"] == "HC").all()
    phi_team = team.filter(pl.col("pos_team") == "Philadelphia Eagles").row(0, named=True)
    phi_coach = coach.filter(pl.col("coach") == "Nick Sirianni").row(0, named=True)
    assert (
        phi_coach["plays"] == phi_team["plays"] and phi_coach["def_plays"] == phi_team["def_plays"]
    )
    assert abs(phi_coach["pass_rate"] - phi_team["pass_rate"]) < 1e-12
    careers = pl.read_parquet(build.output_path(REGISTRY["coach_careers"], 2025, out))
    assert build.output_path(REGISTRY["coach_careers"], 2025, out).name == "coach_careers.parquet"
    assert careers.columns[:6] == [
        "coach",
        "role",
        "teams",
        "seasons",
        "first_season",
        "last_season",
    ]
    row = careers.filter(pl.col("coach") == "Nick Sirianni").row(0, named=True)
    assert (
        row["teams"] == "Philadelphia Eagles"
        and row["seasons"] == 1
        and row["plays"] == phi_coach["plays"]
    )
    assert "pos_team_id" not in careers.columns


def test_careers_fetch_the_coach_history_a_ci_run_does_not_write(built, tmp_path, monkeypatch):
    # a scheduled run writes only the current season; the careers must still span 2002.. from the tag
    _, out = built
    cur = build.output_path(REGISTRY["coach_tendencies"], 2025, out)
    root = tmp_path / "out"
    (root / "coach_tendencies").mkdir(parents=True)
    (root / "coach_tendencies" / cur.name).write_bytes(cur.read_bytes())
    asked = []

    def fake_download(dataset, seasons, out_root):
        asked.append((dataset, list(seasons)))
        for s in seasons:  # the published 2024 season: the fixture's coaches, one season earlier
            p = rolling.season_path(dataset, s, out_root)
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.is_file():
                pl.read_parquet(cur).with_columns(pl.lit(s).alias("season")).write_parquet(p)

    monkeypatch.setattr(rolling, "PBP_FLOOR", 2024)
    monkeypatch.setattr(rolling, "download_missing", fake_download)
    careers = build.careers_frame(root, through=2025, written=frozenset({2025}))
    assert [(d, s) for d, s in asked] == [("coach_tendencies", [2024])]  # the season it wrote stays
    row = careers.filter(pl.col("coach") == "Nick Sirianni").row(0, named=True)
    assert row["seasons"] == 2 and row["first_season"] == 2024 and row["last_season"] == 2025


def test_a_past_season_range_still_publishes_careers_through_the_latest_season(
    built, tmp_path, monkeypatch
):
    # 2026-12-08: a -s 2005 -e 2008 republish cut the careers at 2008, dropping 2009-2026
    _, out = built
    cur = build.output_path(REGISTRY["coach_tendencies"], 2025, out)

    def fake_download(dataset, seasons, out_root):  # each published season: the fixture's coaches
        for s in seasons:
            p = rolling.season_path(dataset, s, out_root)
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.is_file():
                pl.read_parquet(cur).with_columns(pl.lit(s).alias("season")).write_parquet(p)

    sent: list[Path] = []
    # local copies the run did not write are not this run's: a stale (git-tracked) 2024 or 2026
    # must lose to the tag's, and a 2031 the tag never had is not history at all
    for s in (2024, 2026, 2031):
        stale = rolling.season_path("coach_tendencies", s, tmp_path / "out")
        stale.parent.mkdir(parents=True, exist_ok=True)
        pl.read_parquet(cur).with_columns(
            pl.lit(s).alias("season"), pl.lit("Stale Coach").alias("coach")
        ).write_parquet(stale)
    monkeypatch.setattr(rolling, "PBP_FLOOR", 2024)
    monkeypatch.setattr(rolling, "tag_seasons", lambda dataset: [2024, 2025, 2026])
    monkeypatch.setattr(rolling, "download_missing", fake_download)
    monkeypatch.setattr(
        "nfl_espn_build.cli.publish_files", lambda tag, files, **kw: sent.extend(files)
    )
    rc = main(
        [
            "--dataset",
            "coach_careers",
            "-s",
            "2024",
            "--no-process",
            "--raw-dir",
            str(FIX),
            "--cache-dir",
            str(tmp_path / "cache"),
            "--out",
            str(tmp_path / "out"),
            "--publish",
            "--dry-run",
        ]
    )
    assert rc == 0 and [f.name for f in sent] == ["coach_careers.parquet"]
    row = pl.read_parquet(sent[0]).filter(pl.col("coach") == "Nick Sirianni").row(0, named=True)
    assert row["seasons"] == 3 and row["first_season"] == 2024 and row["last_season"] == 2026
    assert "Stale Coach" not in pl.read_parquet(sent[0])["coach"].to_list()


def test_a_failed_tag_listing_fails_the_run_and_publishes_no_careers(built, tmp_path, monkeypatch):
    def boom(dataset):
        raise RuntimeError("could not list the espn_nfl_coach_tendencies tag: offline")

    _, out = built
    cur = build.output_path(REGISTRY["coach_tendencies"], 2025, out)

    def fake_download(dataset, seasons, out_root):  # with a working listing, 2024 would publish
        for s in seasons:
            p = rolling.season_path(dataset, s, out_root)
            p.parent.mkdir(parents=True, exist_ok=True)
            pl.read_parquet(cur).with_columns(pl.lit(s).alias("season")).write_parquet(p)

    sent: list[Path] = []
    monkeypatch.setattr(rolling, "PBP_FLOOR", 2024)
    monkeypatch.setattr(rolling, "download_missing", fake_download)
    monkeypatch.setattr(rolling, "tag_seasons", boom)
    monkeypatch.setattr(
        "nfl_espn_build.cli.publish_files", lambda tag, files, **kw: sent.extend(files)
    )
    args = ["--dataset", "coach_careers", "-s", "2024", "--no-process", "--raw-dir", str(FIX)]
    args += ["--cache-dir", str(tmp_path), "--out", str(tmp_path), "--publish", "--dry-run"]
    assert main(args) == 1 and sent == []


def test_careers_refuse_a_short_history(built, tmp_path, monkeypatch):
    _, out = built
    cur = build.output_path(REGISTRY["coach_tendencies"], 2025, out)
    (tmp_path / "coach_tendencies").mkdir()
    (tmp_path / "coach_tendencies" / cur.name).write_bytes(cur.read_bytes())
    monkeypatch.setattr(rolling, "PBP_FLOOR", 2024)
    monkeypatch.setattr(
        rolling, "download_missing", lambda dataset, seasons, out_root: None
    )  # gh failed
    with pytest.raises(RuntimeError, match=r"missing for \[2024\]"):
        build.careers_frame(tmp_path, through=2025, written=frozenset({2025}))
    # the build season itself may be absent (no final game yet): the history alone is summed
    monkeypatch.setattr(rolling, "PBP_FLOOR", 2025)
    careers = build.careers_frame(tmp_path, through=2026, written=frozenset({2025}))
    assert careers.filter(pl.col("coach") == "Nick Sirianni")["seasons"].to_list() == [1]
    # ...unless the tag has it: then its download failed, and the careers would stop a season short
    monkeypatch.setattr(rolling, "tag_seasons", lambda dataset: [2025, 2026])
    with pytest.raises(RuntimeError, match=r"missing for \[2026\]"):
        build.careers_frame(tmp_path, through=2026, written=frozenset({2025}))
    # ...but a season already on the tag after the build season is history, never optional
    monkeypatch.setattr(rolling, "tag_seasons", lambda dataset: [2025, 2027])
    with pytest.raises(RuntimeError, match=r"missing for \[2026, 2027\]"):
        build.careers_frame(tmp_path, through=2026, written=frozenset({2025}))


def test_season_plays_carry_home_team_and_exclude_preseason(built):
    cache, _ = built
    finals = process.load_season_finals(cache, 2025)
    plays = tendencies_mod.season_plays(finals)
    assert plays.height > 100 and {"homeTeamId", "seasonType", "season_type", "pos_team"} <= set(
        plays.columns
    )
    # a Pro Bowl (postseason, AFC/NFC as teams) never reaches the cached plays
    pro_bowl = [
        {**f, "plays": [{**p, "homeTeamId": 31, "awayTeamId": 32} for p in f["plays"]]}
        for f in finals
    ]
    assert tendencies_mod.season_plays(pro_bowl).height == 0
    for f in finals:
        f["plays"] = [{**p, "seasonType": 1} for p in f["plays"]]
        f["season_type"] = 1
    assert tendencies_mod.season_plays(finals).height == 0


def test_build_uses_the_stubbed_coach_lookup(built, monkeypatch):
    calls: list[int] = []

    def boom(season):
        calls.append(season)
        raise AssertionError("the build must resolve coach_games through the tendencies module")

    monkeypatch.setattr(tendencies_mod, "coach_games", boom)
    with pytest.raises(AssertionError):
        build.UsageCache("nfl").coaches(2025)
    assert calls == [2025]


def test_careers_are_cut_once_after_the_season_loop(built, monkeypatch):
    cache, out = built
    cuts: list[tuple[list[str], int]] = []
    real = build.build_season

    written: list[frozenset[int]] = []

    def spy(datasets, season, **kw):
        cuts.append((list(datasets), season))
        written.append(kw.get("coach_written", frozenset()))
        return real(datasets, season, **kw)

    monkeypatch.setattr("nfl_espn_build.cli.build_season", spy)
    rc = main(
        [
            "--dataset",
            "tendencies",
            "-s",
            "2024",
            "-e",
            "2025",
            "--no-process",
            "--raw-dir",
            str(FIX),
            "--cache-dir",
            str(cache),
            "--out",
            str(out),
        ]
    )
    assert rc == 0
    assert [c for c in cuts if "coach_careers" in c[0]] == [(["coach_careers"], 2025)]
    assert all("coach_careers" not in c[0] for c in cuts[:-1]) and len(cuts) == 3
    # 2024 has no finals, so no coach season: careers read only the run's 2025 from --out
    assert written[-1] == frozenset({2025})


@pytest.mark.parametrize(
    ("tally", "held"),
    [
        # partial + stub games are warnings: the season still builds and publishes
        ({"listed": 3, "processed": 1, "partial": 1, "stub": 1}, False),
        # one failed game holds back the season, and so the career table
        ({"listed": 3, "processed": 1, "partial": 1, "failed": 1}, True),
    ],
)
def test_only_a_failed_game_holds_back_the_season_and_careers(built, monkeypatch, tally, held):
    cache, out = built
    cuts: list[list[str]] = []
    sent: list[str] = []
    monkeypatch.setattr("nfl_espn_build.cli.process_season", lambda *a, **k: dict(tally))
    monkeypatch.setattr(
        "nfl_espn_build.cli.build_season",
        lambda datasets, season, **kw: (
            cuts.append(list(datasets)) or {d: out / f"{d}.parquet" for d in datasets}
        ),
    )
    monkeypatch.setattr(
        "nfl_espn_build.cli.publish_files", lambda tag, files, **kw: sent.append(tag)
    )
    rc = main(
        [
            "--dataset",
            "tendencies",
            "-s",
            "2025",
            "--raw-dir",
            str(FIX),
            "--cache-dir",
            str(cache),
            "--out",
            str(out),
            "--publish",
            "--dry-run",
        ]
    )
    if held:
        assert rc == 1 and cuts == [] and sent == []
    else:
        assert rc == 0
        assert cuts == [["team_tendencies", "coach_tendencies"], ["coach_careers"]]
        assert sent == [REGISTRY[d].tag for d in config.TENDENCIES_ORDER]


def test_pro_bowl_is_excluded_from_usage_leaderboards(built):
    cache, _ = built
    finals = process.load_season_finals(cache, 2025)
    pro_bowl = json.loads(json.dumps(finals[0]))
    for c in pro_bowl["header"]["competitions"][0]["competitors"]:
        c["team"]["id"] = "35" if c.get("homeAway") == "home" else "36"  # Team Carter vs Team Irvin
    assert build.is_exhibition(pro_bowl) and not build.is_exhibition(finals[0])
    assert not build.is_exhibition({})
    assert not build.is_exhibition(
        {"header": {"competitions": [{"competitors": [{"team": {}}, {"team": {"id": "10"}}]}]}}
    )
    alone = build.dataset_frame(REGISTRY["adv_team_usage"], finals)
    per_game = build.dataset_frame(REGISTRY["adv_team_usage"], finals + [pro_bowl])
    leaderboard = build.dataset_frame(REGISTRY["usage_teams"], finals + [pro_bowl])
    assert alone.height == 2 and per_game.height == 4  # per-game rows keep the Pro Bowl's two teams
    assert leaderboard.height == 2 and (leaderboard["games"] == 1).all()


def test_preseason_is_excluded_from_every_leaderboard(built):
    """nfl-raw holds the 2026 preseason: its per-game rows stay, its season numbers do not."""
    cache, _ = built
    finals = process.load_season_finals(cache, 2025)
    preseason = json.loads(json.dumps(finals[0]))
    preseason["season_type"] = 1
    postseason = json.loads(json.dumps(finals[0]))
    postseason["season_type"] = 3
    assert build.is_counted(finals[0]) and build.is_counted(postseason)
    assert not build.is_counted(preseason)
    per_game = build.dataset_frame(REGISTRY["adv_team_usage"], finals + [preseason])
    assert sorted(per_game["season_type"].to_list()) == [1, 1, 2, 2]
    leaderboards = [spec for spec in REGISTRY.values() if spec.aggregate]
    assert len(leaderboards) == 11
    for spec in leaderboards:
        alone = build.dataset_frame(spec, finals)
        assert build.dataset_frame(spec, finals + [preseason]).equals(alone), spec.dataset
        # August: nothing has counted yet, so there is no leaderboard to publish
        assert build.dataset_frame(spec, [preseason]).height == 0, spec.dataset
    both = build.dataset_frame(REGISTRY["usage_teams"], finals + [postseason])
    assert (both["games"] == 2).all()


def test_leaderboards_only_ignore_stale_detail_and_reject_wrong_counts(built, tmp_path, monkeypatch):
    cache, _ = built
    source = build.output_path(REGISTRY["adv_team_usage"], 2025, tmp_path)
    source.parent.mkdir(parents=True)
    source.write_bytes(b"an older run, never read by a leaderboard-only dispatch")
    sent = []
    monkeypatch.setattr(
        "nfl_espn_build.cli.publish_files", lambda tag, files, **kw: sent.append(tag)
    )
    args = [
        "--dataset", "usage_leaderboards", "-s", "2025", "--no-process",
        "--raw-dir", str(FIX), "--cache-dir", str(cache), "--out", str(tmp_path),
        "--publish", "--dry-run",
    ]
    assert main(args) == 0
    assert set(sent) == {
        REGISTRY[k].tag for k in config.USAGE_LEADERBOARD_ORDER
        if build.output_path(REGISTRY[k], 2025, tmp_path).exists()
    }
    sent.clear()
    original = build.dataset_frame

    def corrupted(spec, finals, usage):
        df = original(spec, finals, usage)
        return df.with_columns(pl.col("games") + 1) if spec.dataset == "usage_teams" else df

    monkeypatch.setattr(build, "dataset_frame", corrupted)
    assert main(args) == 1
    assert not sent  # the earlier player board could not escape before the later failure


def test_usage_refusal_keeps_only_completed_seasons_for_paper_index(built, tmp_path, monkeypatch):
    from nfl_espn_build import cli

    cache, _ = built
    out = tmp_path / "out"
    receipt = tmp_path / "completed"
    calls = []

    def checked(datasets, season, **kwargs):
        calls.append(season)
        if season == 2024:
            raise build.UsageGateError("bad board")
        return build.build_season(["pbp"], season, **kwargs)

    monkeypatch.setattr(cli, "build_season", checked)
    args = [
        "--dataset", "all", "-s", "2024", "-e", "2025", "--no-process", "--no-careers",
        "--raw-dir", str(FIX), "--cache-dir", str(cache), "--out", str(out),
        "--completed-pbp", str(receipt),
    ]
    assert main(args) == 1
    assert calls == [2024, 2025]
    assert receipt.read_text().splitlines() == ["2025"]
    with pytest.raises(FileExistsError):
        main(args)


def test_partial_cache_cannot_validate_its_own_partial_board(built, tmp_path):
    cache, _ = built
    current = process.load_season_finals(cache, 2025)[0]
    path = tmp_path / "cache" / "2025"
    path.mkdir(parents=True)
    process.write_final(path / f"{EVENT}.json.gz", current)
    process.write_final(path / "old.json.gz", {**current, "processing_version": "old"})
    with pytest.raises(ValueError, match="stale cached final"):
        build.build_season(["usage_players"], 2025, cache_dir=path.parent, out=tmp_path)


def test_pro_bowl_is_excluded_from_tendencies():
    df = pl.DataFrame(
        {
            "game_id": [1, 1, 2, 2, 3, 3, 4],
            "homeTeamId": [10, 10, 31, 31, 35, 35, 33],
            "awayTeamId": [20, 20, 32, 32, 36, 36, 34],
            "pos_team": [10, 20, 31, 32, 35, 36, 33],
        }
    )
    kept = tendencies_mod.exclude_exhibitions(df)
    assert kept["game_id"].to_list() == [
        1,
        1,
        4,
    ]  # AFC/NFC and Team Rice/Irvin drop; Ravens/Texans stay
    assert tendencies_mod.exclude_exhibitions(df.head(0)).height == 0
    assert (
        tendencies_mod.exclude_exhibitions(df.drop("homeTeamId", "awayTeamId")).height == df.height
    )


def test_attach_coaches_drops_unattributed_games():
    plays = pl.DataFrame(
        {
            "game_id": [1, 1, 2],
            "pos_team": [10, 20, 10],
            "homeTeamId": [10, 10, 30],
        }
    )
    # the plays carry no nflverse_game_id, so the (unique) ESPN id stands in
    coaches = pl.DataFrame(
        {
            "nflverse_game_id": ["2030_01_B_A"],
            "game_id": [1],
            "home_coach": ["Home HC"],
            "away_coach": ["Away HC"],
        },
        schema={
            "nflverse_game_id": pl.Utf8,
            "game_id": pl.Int64,
            "home_coach": pl.Utf8,
            "away_coach": pl.Utf8,
        },
    )
    out = tendencies_mod.attach_coaches(plays, coaches)
    assert out["coach"].to_list() == ["Home HC", "Away HC"]
    assert out["def_coach"].to_list() == ["Away HC", "Home HC"]
    empty = tendencies_mod.attach_coaches(plays, pl.DataFrame(schema=tendencies_mod.COACH_SCHEMA))
    assert empty.height == 0 and {"coach", "def_coach"} <= set(empty.columns)
    assert tendencies_mod.coach_tendencies(plays.head(0), coaches).height == 0
    # a season with no finals reshapes to a frame with NO columns; still no rows
    bare = tendencies_mod.attach_coaches(pl.DataFrame(), coaches)
    assert bare.height == 0 and {"coach", "def_coach"} <= set(bare.columns)
    assert tendencies_mod.coach_tendencies(pl.DataFrame(), coaches).height == 0
    assert tendencies_mod.coach_careers([]).height == 0


CTX = ("home", "away", "neutral_site", "after_bye", "opener", "one_score_game", "win", "tie")


def test_attach_context_from_nflverse_schedule_rows(caplog):
    # A (ESPN 10) vs B (ESPN 20): week 1 at a neutral site, A designated home off 13 days'
    # rest and winning 24-21; week 2 at B, a 17-17 tie. The plays carry no nflverse_game_id,
    # so each game resolves through its (unique) ESPN id.
    sched = pl.DataFrame(
        {
            "game_id": ["2030_01_B_A", "2030_02_A_B"],
            "game_type": ["REG", "REG"],
            "week": [1, 2],
            "location": ["Neutral", "Home"],
            "home_team": ["A", "B"],
            "away_team": ["B", "A"],
            "home_score": [24, 17],
            "away_score": [21, 17],
            "home_rest": [13, 7],
            "away_rest": [7, 7],
            "espn": ["1", "2"],
            "home_coach": ["A HC", "B HC"],
            "away_coach": ["B HC", "A HC"],
        }
    )
    plays = pl.DataFrame(
        {"game_id": [1, 1, 2, 2], "pos_team": [10, 20, 20, 10], "homeTeamId": [10, 10, 20, 20]}
    )
    games = tendencies_mod.schedule_context(sched)
    out = tendencies_mod.attach_context(plays, games)
    assert out.columns[:3] == plays.columns and out.height == plays.height
    ctx = [c for c in out.columns if c.startswith(("ctx_", "def_ctx_"))]
    assert sorted(ctx) == sorted([f"{p}{c}" for p in ("ctx_", "def_ctx_") for c in CTX])
    assert all(out.schema[c] == pl.Boolean for c in ctx)  # tendencies() rejects anything else
    rows = {(r["game_id"], r["pos_team"]): r for r in out.iter_rows(named=True)}
    # the neutral site is both teams', and then neither is home nor away
    for team in (10, 20):
        r = rows[(1, team)]
        assert r["ctx_neutral_site"] and r["def_ctx_neutral_site"]
        assert not (r["ctx_home"] or r["ctx_away"] or r["def_ctx_home"] or r["def_ctx_away"])
    # after a bye = the TEAM's rest (A's 13, not B's 7)
    assert rows[(1, 10)]["ctx_after_bye"] and not rows[(1, 20)]["ctx_after_bye"]
    assert rows[(1, 10)]["ctx_win"] and not rows[(1, 20)]["ctx_win"]
    # both openers are week 1; the week-2 tie is one score, home/away, and a win for nobody
    assert all(rows[(1, t)]["ctx_opener"] and not rows[(2, t)]["ctx_opener"] for t in (10, 20))
    assert rows[(2, 20)]["ctx_home"] and rows[(2, 10)]["ctx_away"]
    assert not rows[(2, 20)]["ctx_away"] and not rows[(2, 10)]["ctx_home"]
    assert all(r["ctx_one_score_game"] and r["def_ctx_one_score_game"] for r in rows.values())
    assert not any(rows[(2, t)]["ctx_win"] or rows[(2, t)]["def_ctx_win"] for t in (10, 20))
    assert all(rows[(2, t)]["ctx_tie"] and rows[(2, t)]["def_ctx_tie"] for t in (10, 20))
    assert not any(rows[(1, t)]["ctx_tie"] or rows[(1, t)]["def_ctx_tie"] for t in (10, 20))
    # the defense twins are the defending team's own context: the opponent offense's ctx_
    for (game, team), r in rows.items():
        opp = rows[(game, 30 - team)]
        assert {c: r[f"def_ctx_{c}"] for c in CTX} == {c: opp[f"ctx_{c}"] for c in CTX}
    # a game missing from the schedule keeps its plays, Boolean and never true, and says so
    with caplog.at_level("WARNING", logger=tendencies_mod.__name__):
        lone = tendencies_mod.attach_context(plays.with_columns(game_id=pl.lit(9)), games)
    assert "1 game(s) not in the nflverse schedule" in caplog.text
    assert lone.height == 4
    assert not any(lone.select(pl.col("^(def_)?ctx_.*$").fill_null(False).any()).row(0))
    # an unattributable snap (null pos_team) gets null side context, never the away team's
    blind = tendencies_mod.attach_context(
        pl.DataFrame(
            {"game_id": [2], "pos_team": [None], "homeTeamId": [20]},
            schema={"game_id": pl.Int64, "pos_team": pl.Int64, "homeTeamId": pl.Int64},
        ),
        games,
    ).row(0, named=True)
    side = ("home", "away", "after_bye", "opener", "win")
    assert all(blind[f"{p}{c}"] is None for p in ("ctx_", "def_ctx_") for c in side)
    assert blind["ctx_one_score_game"] and not blind["ctx_neutral_site"]  # the game's own


def _schedule(**cols):
    """nflverse schedule rows: every column the context reads, overridable per test."""
    n = len(cols["game_id"])
    base = {
        "game_type": ["REG"] * n,
        "location": ["Home"] * n,
        "home_rest": [7] * n,
        "away_rest": [7] * n,
        "home_coach": ["H HC"] * n,
        "away_coach": ["A HC"] * n,
    }
    return pl.DataFrame({**base, **cols})


def test_schedule_context_edges():
    games = tendencies_mod.schedule_context(
        _schedule(
            game_id=["2030_01_B_A", "2030_02_A_B", "2030_19_A_B"],
            game_type=["REG", "REG", "WC"],
            week=[1, 2, 19],
            home_team=["A", "B", "B"],
            away_team=["B", "A", "A"],
            # an 8-point game, an unplayed one, a 9-point playoff game
            home_score=[24, None, 30],
            away_score=[16, None, 21],
            # 12 days before a regular-season game is a bye; 14 before a playoff game is not
            home_rest=[12, 7, 14],
            away_rest=[7, 7, 14],
            espn=["1", "2", "3"],
        )
    )
    assert dict(games.schema) == tendencies_mod.COACH_SCHEMA
    g = {r["nflverse_game_id"]: r for r in games.iter_rows(named=True)}
    reg, unplayed, wc = g["2030_01_B_A"], g["2030_02_A_B"], g["2030_19_A_B"]
    assert reg["one_score_game"] and not wc["one_score_game"]  # margin 8 in, 9 out
    assert reg["home_after_bye"] and not reg["away_after_bye"]
    assert not (wc["home_after_bye"] or wc["away_after_bye"])
    assert reg["home_opener"] and reg["away_opener"] and not wc["home_opener"]
    assert reg["home_win"] and not reg["away_win"]
    # no score yet: neither a win nor a one-score game
    assert not (unplayed["home_win"] or unplayed["away_win"] or unplayed["one_score_game"])


def test_schedule_rows_are_keyed_by_nflverse_game_id(caplog):
    # nflverse lists ESPN id 231027024 for THREE 2003 games; ESPN's own 231027024 is MIA @ SD
    # (moved to Tempe by the wildfires), 231026012 is BUF @ KC. The crosswalk's nflverse id
    # on the plays picks the right row; a repeated ESPN id is never used as a fallback.
    sched = _schedule(
        game_id=["2003_08_BUF_KC", "2003_08_MIA_SD", "2003_11_KC_CIN"],
        week=[8, 8, 11],
        location=["Home", "Neutral", "Home"],
        home_team=["KC", "SD", "CIN"],
        away_team=["BUF", "MIA", "KC"],
        home_score=[38, 10, 24],
        away_score=[5, 26, 19],
        home_rest=[6, 8, 7],
        away_rest=[7, 8, 7],
        espn=["231027024", "231027024", "231027024"],
        home_coach=["Dick Vermeil", "Marty Schottenheimer", "Marvin Lewis"],
        away_coach=["Gregg Williams", "Dave Wannstedt", "Dick Vermeil"],
    )
    games = tendencies_mod.schedule_context(sched)
    plays = pl.DataFrame(
        {
            "game_id": [231027024, 231027024, 231026012, 231026012, 231027024],
            "nflverse_game_id": ["2003_08_MIA_SD"] * 2 + ["2003_08_BUF_KC"] * 2 + [None],
            "pos_team": [15, 24, 12, 2, 24],
            "homeTeamId": [24, 24, 12, 12, 24],
        }
    )
    with caplog.at_level("WARNING", logger=tendencies_mod.__name__):
        out = tendencies_mod.attach_context(plays, games)
    rows = out.rows(named=True)
    mia, sd, kc, buf, blind = rows
    assert mia["ctx_neutral_site"] and sd["ctx_neutral_site"] and not sd["ctx_home"]
    assert mia["ctx_win"] and not sd["ctx_win"] and not mia["ctx_one_score_game"]
    assert kc["ctx_home"] and kc["ctx_win"] and buf["ctx_away"] and not kc["ctx_neutral_site"]
    # the play with no nflverse id and a repeated ESPN id gets no context rather than a guess
    assert not any(v for k, v in blind.items() if "ctx_" in k)
    assert "1 game(s) not in the nflverse schedule" in caplog.text
    coached = tendencies_mod.attach_coaches(plays, games)
    assert coached["coach"].to_list() == [
        "Dave Wannstedt",
        "Marty Schottenheimer",
        "Dick Vermeil",
        "Gregg Williams",
    ]
    # a schedule repeating an nflverse game id cannot be joined at all
    with pytest.raises(pl.exceptions.ComputeError):
        tendencies_mod.attach_context(plays, pl.concat([games, games.head(1)]))


def test_unavailable_schedule_warns_and_emits_no_context(built, monkeypatch, caplog):
    import sportsdataverse.nfl as sdv_nfl

    def down(*a, **k):
        raise ConnectionError("release unavailable")

    monkeypatch.setattr(sdv_nfl, "load_nfl_schedule", down)
    with caplog.at_level("WARNING", logger=tendencies_mod.__name__):
        games = REAL_COACH_GAMES(2025)
    assert games.height == 0 and "schedule unavailable" in caplog.text
    cache, _ = built
    plays = tendencies_mod.season_plays(process.load_season_finals(cache, 2025))
    assert not [c for c in tendencies_mod.attach_context(plays, games).columns if "ctx_" in c]
    team = tendencies_mod.team_tendencies(plays, games)
    assert team.height == 2
    assert not [c for c in team.columns if any(k in c for k in ("_home", "_away", "opener", "bye"))]


def test_partial_schedule_keeps_the_coaches(built, monkeypatch, caplog):
    import sportsdataverse.nfl as sdv_nfl

    monkeypatch.setattr(
        sdv_nfl, "load_nfl_schedule", lambda *a, **k: FIXTURE_SCHEDULE.drop("home_rest")
    )
    with caplog.at_level("WARNING", logger=tendencies_mod.__name__):
        games = REAL_COACH_GAMES(2025)
        cache, _ = built
        plays = tendencies_mod.season_plays(process.load_season_finals(cache, 2025))
        bare = tendencies_mod.attach_context(plays, games)
    assert games.height == 1 and "home_rest" in caplog.text
    assert not [c for c in bare.columns if "ctx_" in c]
    coach = tendencies_mod.coach_tendencies(plays, games)
    assert set(coach["coach"].to_list()) == {"Nick Sirianni", "Brian Schottenheimer"}
    assert "games_home" not in coach.columns


def test_tendencies_carry_game_context(built):
    _, out = built
    team = pl.read_parquet(build.output_path(REGISTRY["team_tendencies"], 2025, out))
    phi = team.filter(pl.col("pos_team") == "Philadelphia Eagles").row(0, named=True)
    dal = team.filter(pl.col("pos_team") == "Dallas Cowboys").row(0, named=True)
    # PHI hosted the opener and won it 24-20 (one score); DAL lost it on the road
    assert (phi["games_home"], phi["wins_home"], phi["plays_home"]) == (1, 1, phi["plays"])
    assert (phi["games_away"], phi["games_neutral_site"], phi["games_after_bye"]) == (0, 0, 0)
    assert phi["wins_opener"] == phi["wins_one_score_game"] == 1
    assert (dal["games_away"], dal["wins_away"], dal["games_opener"]) == (1, 0, 1)
    # def_ reads the DEFENDING team's context: PHI's defense was at home, DAL's away
    assert (phi["def_games_home"], phi["def_wins_home"], phi["def_games_away"]) == (1, 1, 0)
    assert (dal["def_games_away"], dal["def_wins_away"], dal["def_games_home"]) == (1, 0, 0)
    assert not [c for c in team.columns if "vs_ranked" in c]  # no NFL rank source
    coach = pl.read_parquet(build.output_path(REGISTRY["coach_tendencies"], 2025, out))
    sirianni = coach.filter(pl.col("coach") == "Nick Sirianni").row(0, named=True)
    assert (sirianni["games_home"], sirianni["wins_home"]) == (1, 1)


def test_pbp_carries_the_processor_columns(built):
    _, out = built
    df = pl.read_parquet(build.output_path(REGISTRY["pbp"], 2025, out))
    # the Paper Index / advanced-box inputs game-on-paper reads
    for col in (
        "EPA",
        "EPA_success",
        "EPA_explosive",
        "havoc",
        "scrimmage_play",
        "drive.id",
        "start.yardsToEndzone",
        "pos_score_pts",
        "scoring_opp",
        "passer_player_id",
        "rusher_player_name",
        "wp_before",
    ):
        assert col in df.columns, col
    assert df.filter(pl.col("scrimmage_play") == True).height > 100  # noqa: E712
    assert df["season_type"].unique().to_list() == [2]
    # ids surface as <col>_id and the name-shaped column carries the name (cfb convention)
    assert set(df["pos_team_id"].drop_nulls().to_list()) == {21, 6}
    assert set(df["pos_team"].drop_nulls().to_list()) == {"Philadelphia Eagles", "Dallas Cowboys"}
    assert df.columns.index("pos_team_id") + 1 == df.columns.index("pos_team")
    assert df.select(pl.col("EPA").is_null().mean()).item() < 0.2
    assert {df.schema[c] for c in reshapers._PBP_INT_IDS} == {pl.Int64}


def test_pbp_ids_stay_int64_when_a_final_carries_strings():
    # one string-id game used to make the season Utf8 at bind_games (2002-04, 2007)
    def game(gid, play):
        return {"id": gid, "season": 2007, "week": 1, "plays": [play]}

    as_str = {
        "id": "2709060100101",
        "sequenceNumber": "1",
        "start.team.id": "19",
        "end.team.id": None,
    }
    as_int = {"id": 2709090200101, "sequenceNumber": 1, "start.team.id": 6, "end.team.id": 6}
    df = build.bind_games(
        [
            reshapers.reshape_pbp(game(270906010, as_str)),
            reshapers.reshape_pbp(game(270909020, as_int)),
        ]
    )
    assert {df.schema[c] for c in reshapers._PBP_INT_IDS} == {pl.Int64}
    assert df["id"].to_list() == [2709060100101, 2709090200101]
    with pytest.raises(pl.exceptions.InvalidOperationError):
        reshapers.reshape_pbp(game(1, {**as_str, "id": "not-an-id"}))


def test_adv_and_box_shapes(built):
    _, out = built
    team = pl.read_parquet(build.output_path(REGISTRY["adv_team"], 2025, out))
    assert team.height == 2 and {"pos_team", "pos_team_id"} <= set(team.columns)
    assert sorted(team["pos_team_id"].to_list()) == [6, 21]
    box = pl.read_parquet(build.output_path(REGISTRY["team_box"], 2025, out))
    assert set(box["home_away"].to_list()) == {"home", "away"}
    players = pl.read_parquet(build.output_path(REGISTRY["player_box"], 2025, out))
    assert {"passing", "rushing", "receiving"} <= set(players["category"].to_list())
    drives = pl.read_parquet(build.output_path(REGISTRY["drives"], 2025, out))
    assert drives["drive_id"].n_unique() == drives.height
    parts = pl.read_parquet(build.output_path(REGISTRY["play_participants"], 2025, out))
    assert "passer_player_id" in parts.columns and parts["play_id"].n_unique() == parts.height


def test_cache_is_reused_and_stamped(built):
    cache, _ = built
    path = process.final_path(cache, 2025, EVENT)
    final = process.read_final(path)
    assert final["processing_version"] == processing_version()
    assert final["nflverse_game_id"] == "2025_01_DAL_PHI" and final["homeTeamId"] == 21
    assert final["odds_source"] == "injected"
    plays = final["plays"]
    assert (plays[0]["homeFavorite"], plays[0]["gameSpread"], plays[0]["overUnder"]) == (
        True,
        8.5,
        47.5,
    )
    assert process.final_is_current(path)
    store = EspnStore(str(FIX))
    tally = process.process_season(store, 2025, cache, workers=1)
    assert tally == {"listed": 1, "cached": 1}
    # a stale stamp is reprocessed on the next run (restored after: the cache is module-shared)
    current = final["processing_version"]
    final["processing_version"] = "0.0.0+0"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(final, fh)
    assert not process.final_is_current(path)
    final["processing_version"] = current
    process.write_final(path, final)
    assert process.final_is_current(path)


def test_processing_version_carries_the_schema_rev_and_the_sdv_git_sha(monkeypatch):
    monkeypatch.setattr(config, "_sdv_git_sha", lambda: "abcd1234")
    stamp = config.processing_version()
    assert stamp.endswith(f"+abcd1234.{config.SCHEMA_REV}")
    # a PyPI install has no sha; the rev is still there
    monkeypatch.setattr(config, "_sdv_git_sha", lambda: "")
    assert config.processing_version().endswith(f"+{config.SCHEMA_REV}")
    # a lock bump alone (same release, new commit) must move the stamp, or a
    # reprocess would skip every already-cached final
    monkeypatch.setattr(config, "_sdv_git_sha", lambda: "deadbeef")
    assert config.processing_version() != stamp


def test_every_written_parquet_and_manifest_carries_the_stamp(built):
    _, out = built
    for name in ALL_ORDER:
        spec = REGISTRY[name]
        path = build.output_path(spec, 2025, out)
        if not path.exists():
            continue  # an empty cut is not written (no blocked kick in the fixture)
        meta = pl.read_parquet_metadata(path)
        assert meta["processing_version"] == processing_version(), name
        assert meta["dataset"] == spec.dataset, name
        assert meta["season"] == ("" if spec.tendencies == "careers" else "2025"), name
        man = build.manifest_path(spec, out)
        if spec.tendencies == "careers":  # season-less file, no per-season row
            assert not man.exists()
            continue
        rows = pl.read_csv(man)
        assert rows["season"].to_list() == [2025], name
        assert rows["row_count"].to_list() == [pl.read_parquet(path).height], name
        assert rows["processing_version"].to_list() == [processing_version()], name


def test_manifest_row_is_upserted_and_dropped_with_the_cut(built, tmp_path):
    cache, _ = built
    spec = REGISTRY["drives"]
    out = tmp_path / "out"
    for _ in range(2):  # a rerun replaces the season's row, never appends one
        build.build_season(["drives"], 2025, cache_dir=cache, out=out)
    man = build.manifest_path(spec, out)
    assert pl.read_csv(man)["season"].to_list() == [2025]
    # a hand-written older season stays; only the rebuilt one is replaced
    build._upsert_manifest(spec, 2024, 7, out)
    build.build_season(["drives"], 2025, cache_dir=cache, out=out)
    assert pl.read_csv(man)["season"].to_list() == [2024, 2025]
    # a season whose cut goes empty loses its row, and the last row takes the file
    build.write_dataset(pl.DataFrame(), spec, 2025, out)
    assert pl.read_csv(man)["season"].to_list() == [2024]
    build.write_dataset(pl.DataFrame(), spec, 2024, out)
    assert not man.exists()


def test_publish_sends_the_manifest_with_the_season_parquet(built, tmp_path, monkeypatch):
    cache, _ = built
    out = tmp_path / "out"
    calls: list[list] = []
    monkeypatch.setattr(publish, "_gh_release_exists", lambda tag, repo: True)
    monkeypatch.setattr(publish, "_gh_runner", calls.append)
    uploaded: list[pl.DataFrame] = []
    monkeypatch.setattr(
        publish, "fetch_manifest", lambda tag, repo, gh=None, name=None: _published_manifest()
    )

    def runner(args):
        calls.append(args)
        if args[:2] == ["release", "upload"] and args[3].endswith(".csv"):
            uploaded.append(pl.read_csv(args[3], schema_overrides=build.MANIFEST_SCHEMA))

    monkeypatch.setattr(publish, "_gh_runner", runner)
    rc = main(
        [
            "--dataset",
            "drives",
            "-s",
            "2025",
            "--raw-dir",
            str(FIX),
            "--cache-dir",
            str(cache),
            "--out",
            str(out),
            "--no-process",
            "--publish",
        ]
    )
    assert rc == 0
    sent = [Path(c[3]).name for c in calls if c[:2] == ["release", "upload"]]
    assert sent == ["drives_2025.parquet", "espn_nfl_drives_in_data_repo.csv"]
    # a fresh checkout's one-season manifest is merged into the published one, not uploaded over it
    (man,) = uploaded
    assert man["season"].to_list() == list(range(2002, 2027))
    row = man.filter(pl.col("season") == 2025).row(0, named=True)
    assert row["processing_version"] == processing_version()
    pub = _published_manifest().filter(pl.col("season") != 2025)
    assert man.filter(pl.col("season") != 2025).equals(pub)


MANIFEST_FIX = (
    Path(__file__).parent / "fixtures" / "espn_nfl_manifest" / "espn_nfl_pbp_in_data_repo.csv"
)


def _published_manifest() -> pl.DataFrame:
    """The espn_nfl_pbp manifest as the tag carried it after the 2002-2026 rebuild of 2026-11-24 (25 rows)."""
    return pl.read_csv(MANIFEST_FIX, schema_overrides=build.MANIFEST_SCHEMA)


def _fake_gh(assets: set[str], fail: bool = False):
    def gh(args):
        if fail:
            raise RuntimeError("gh: HTTP 502")
        if args[:2] == ["release", "view"]:
            return json.dumps({"assets": [{"name": a} for a in sorted(assets)]})
        if args[:2] == ["release", "download"]:
            dest = Path(args[args.index("--dir") + 1]) / args[args.index("--pattern") + 1]
            dest.write_bytes(MANIFEST_FIX.read_bytes())
            return ""
        raise AssertionError(args)

    return gh


def _local_manifest(tmp_path: Path, season: int, rows: int) -> Path:
    path = tmp_path / "espn_nfl_pbp_in_data_repo.csv"
    pl.DataFrame(
        {
            "season": [season],
            "row_count": [rows],
            "processing_version": ["0.2.0b1+bba09519.14"],
            "generated_at_utc": ["2026-11-27 05:00:00 UTC"],
        },
        schema=build.MANIFEST_SCHEMA,
    ).write_csv(path)
    return path


def test_merge_keeps_every_published_season_and_replaces_only_this_one(tmp_path):
    local = _local_manifest(tmp_path, 2026, 37913)
    gh = _fake_gh({"espn_nfl_pbp_in_data_repo.csv", "play_by_play_2026.parquet"})
    publish.merge_published_manifest(
        local, 2026, "espn_nfl_pbp", gh=gh, exists_check=lambda t, r: True
    )
    man = pl.read_csv(local, schema_overrides=build.MANIFEST_SCHEMA)
    assert man.height == 25 and man["season"].to_list() == list(range(2002, 2027))
    assert man.filter(pl.col("season") == 2026)["row_count"].item() == 37913
    assert (
        man.filter(pl.col("season") == 2026)["processing_version"].item() == "0.2.0b1+bba09519.14"
    )
    assert man.filter(pl.col("season") < 2026).equals(
        _published_manifest().filter(pl.col("season") < 2026)
    )


def test_merge_raises_on_a_failed_read_and_leaves_the_local_file(tmp_path):
    local = _local_manifest(tmp_path, 2026, 37913)
    before = local.read_bytes()
    with pytest.raises(RuntimeError, match="502"):
        publish.merge_published_manifest(
            local,
            2026,
            "espn_nfl_pbp",
            gh=_fake_gh(set(), fail=True),
            exists_check=lambda t, r: True,
        )
    assert local.read_bytes() == before


def test_merge_keeps_the_local_file_for_a_new_tag_or_a_tag_without_a_manifest(tmp_path):
    local = _local_manifest(tmp_path, 2026, 37913)
    before = local.read_bytes()
    publish.merge_published_manifest(
        local, 2026, "espn_nfl_new", gh=_fake_gh(set()), exists_check=lambda t, r: False
    )
    assert local.read_bytes() == before
    publish.merge_published_manifest(
        local, 2026, "espn_nfl_pbp", gh=_fake_gh(set()), exists_check=lambda t, r: True
    )
    assert pl.read_csv(local)["season"].to_list() == [2026]


def test_build_reads_the_current_crosswalk_not_the_cached_id(built, tmp_path):
    cache, _ = built
    fake = tmp_path / "raw"
    (fake / "crosswalk").mkdir(parents=True)
    rows = json.loads((FIX / "crosswalk" / "games.json").read_text())
    rows[0]["game_id"] = "2025_01_XXX_YYY"
    (fake / "crosswalk" / "games.json").write_text(json.dumps(rows))
    written = build.build_season(
        ["drives"], 2025, cache_dir=cache, out=tmp_path / "out", store=EspnStore(str(fake))
    )
    df = pl.read_parquet(written["drives"])
    assert df["nflverse_game_id"].unique().to_list() == ["2025_01_XXX_YYY"]
    # the cached final itself is untouched
    assert (
        process.read_final(process.final_path(cache, 2025, EVENT))["nflverse_game_id"]
        == "2025_01_DAL_PHI"
    )


def test_odds_override_from_schedule_lines(monkeypatch):
    monkeypatch.setattr(
        process,
        "schedule_lines",
        lambda season: {"1": (-3.0, 41.0), "2": (None, 44.0), "g3": (6.5, None)},
    )
    assert process.odds_override_for(2025, 1) == {
        "gameSpread": 3.0,
        "overUnder": 41.0,
        "homeFavorite": False,
        "gameSpreadAvailable": True,
    }
    assert process.odds_override_for(2025, 2) is None  # no line known
    assert process.odds_override_for(2025, 9, "g3")["overUnder"] == 55.5  # nflverse id fallback
    assert process.odds_override_for(2025, 9) is None


def _fixture_summary() -> dict:
    with gzip.open(FIX / "raw" / "2025" / f"{EVENT}.json.gz", "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _raw_root(tmp_path: Path, summary: dict) -> Path:
    """A one-game raw library holding ``summary`` (and no core play items) for the fixture event."""
    root = tmp_path / "raw"
    for sub in ("raw", "plays"):
        (root / sub / "2025").mkdir(parents=True)
    with gzip.open(root / "raw" / "2025" / f"{EVENT}.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(summary, fh)
    with gzip.open(root / "plays" / "2025" / f"{EVENT}.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"items": []}, fh)
    (root / "crosswalk").mkdir()
    (root / "crosswalk" / "games.json").write_text((FIX / "crosswalk" / "games.json").read_text())
    return root


def test_stub_plays_keep_a_box_only_final(tmp_path, monkeypatch):
    """A completed game whose plays carry no text (2005) is a warning, never a season failure,
    and its box score, drives and QA row still reach the per-game cuts; pbp does not."""
    monkeypatch.setattr(process, "schedule_lines", lambda season: {})
    summary = _fixture_summary()
    for drive in summary["drives"]["previous"]:
        for play in drive["plays"]:
            play.pop("text", None)
    root = _raw_root(tmp_path, summary)
    assert not process.summary_has_play_text(summary)
    assert not process.summary_has_play_text({"drives": [{"plays": [{"id": 1}]}]})
    assert process.summary_has_play_text(
        {"drives": {"current": [{"plays": [{"text": "Kickoff"}]}]}}
    )
    cache = tmp_path / "cache"
    event_id, status = process._process_one((str(root), 2025, {"espn_event_id": EVENT}, str(cache)))
    assert (event_id, status) == (EVENT, "stub")
    (final,) = process.load_season_finals(cache, 2025)
    assert final["count"] == 0 and not final.get("plays") and final["play_participants"] == []
    assert final["week"] is not None and final["week"] == summary["header"]["week"]
    assert final["season"] == 2025 and final["box_only"]
    assert final["qa"]["status"] == qa.NO_PLAYS_FRAME and final["qa"]["game_id"] == EVENT
    assert reshapers.reshape_team_box(final).height == 2
    assert reshapers.reshape_player_box(final).height > 0
    assert reshapers.reshape_drives(final).height == len(summary["drives"]["previous"])
    assert reshapers.reshape_pbp(final).height == 0
    # the box cuts of a box-only final match a processed final's, column for column and dtype for dtype
    processed = process.build_final(_fixture_summary(), [], EVENT)
    assert not processed["box_only"] and process.summary_has_box_score(summary)
    for cut in (reshapers.reshape_team_box, reshapers.reshape_player_box, reshapers.reshape_drives):
        assert cut(final).schema == cut(processed).schema
        assert cut(final).equals(cut(processed))
    # a box-only final is never "current": the next run re-checks the summary for play text
    assert not process.final_is_current(process.final_path(cache, 2025, EVENT))
    # every dataset cut tolerates a play-less final (usage box, tendencies, adv blocks)
    monkeypatch.setattr(
        tendencies_mod,
        "coach_games",
        lambda season: pl.DataFrame(schema=tendencies_mod.COACH_SCHEMA),
    )
    usage = build.UsageCache("nfl")
    for name, spec in REGISTRY.items():
        if spec.tendencies == "careers" or spec.rolling:
            continue
        build.dataset_frame(spec, [final], usage)
    tally = process.process_season(EspnStore(str(root)), 2025, cache, workers=1, reprocess=True)
    assert tally.get("stub") == 1 and not tally.get("failed")


def test_postponed_stub_keeps_no_final(tmp_path):
    """A postponed shell (state post, completed false, empty box) never becomes a box-only final."""
    summary = _fixture_summary()
    for drive in summary["drives"]["previous"]:
        for play in drive["plays"]:
            play.pop("text", None)
    summary["header"]["competitions"][0]["status"]["type"]["completed"] = False
    for team in summary["boxscore"]["teams"]:
        team["statistics"] = []
    assert not process.summary_has_box_score(summary)
    root = _raw_root(tmp_path, summary)
    cache = tmp_path / "cache"
    stale = process.final_path(cache, 2025, EVENT)
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    event_id, status = process._process_one((str(root), 2025, {"espn_event_id": EVENT}, str(cache)))
    assert (event_id, status) == (EVENT, "stub")
    assert not stale.exists() and process.load_season_finals(cache, 2025) == []


PRO_BOWL = 401831718


def _library(tmp_path: Path, **listed: dict) -> EspnStore:
    """The fixture game's library with the 2025 Pro Bowl's real summary and the crosswalk rows ``listed``."""
    root = _raw_root(tmp_path, _fixture_summary())
    pro_bowl = Path(__file__).parent / "fixtures" / "espn_nfl_pro_bowl" / f"{PRO_BOWL}.json.gz"
    (root / "raw" / "2025" / pro_bowl.name).write_bytes(pro_bowl.read_bytes())
    listing = root / "crosswalk" / "games.json"
    (game,) = json.loads(listing.read_text())
    listed = {f"e{PRO_BOWL}": {"game_id": None}, **listed}
    rows = [game] + [{**game, "espn_event_id": int(i[1:]), **row} for i, row in listed.items()]
    listing.write_text(json.dumps(rows))
    return EspnStore(str(root))


def _due(status: str, hours: float) -> dict:
    """The crosswalk fields of a game in ``status`` whose kickoff was ``hours`` ago."""
    kickoff = datetime.now(UTC) - timedelta(hours=hours)
    return {"status": status, "kickoff_utc": kickoff.strftime("%Y-%m-%dT%H:%MZ")}


@pytest.mark.parametrize("strict", [False, True])
def test_a_cache_without_a_listed_finished_game_is_refused(built, tmp_path, strict):
    cache, _ = built
    store = _library(tmp_path, e401772511={})  # listed as finished; no summary, no final
    with pytest.raises(ValueError, match=r"^1 game\(s\) without .*401772511.*reprocess 2025"):
        process.load_season_finals(cache, 2025, strict=strict, store=store)
    with pytest.raises(ValueError, match=f"{EVENT}, 401772511"):
        process.load_season_finals(tmp_path / "empty", 2025, strict=strict, store=store)


def test_a_season_missing_a_finished_game_is_not_built(built, tmp_path):
    cache, _ = built
    store = _library(tmp_path, e401772511={})
    for dataset in ("drives", "usage_players"):  # a per-game cut and a season board
        with pytest.raises(build.UsageGateError, match="401772511"):
            build.build_season([dataset], 2025, cache_dir=cache, out=tmp_path / "out", store=store)
    assert not (tmp_path / "out").exists()


def test_careers_still_run_when_the_last_season_is_refused(built, tmp_path, monkeypatch):
    """They read the coach seasons, not the finals of the season just refused."""
    cache, out = built
    store = _library(tmp_path, e401772511={})
    sent: list[Path] = []
    monkeypatch.setattr(rolling, "tag_seasons", lambda dataset: [2025])
    cur = build.output_path(REGISTRY["coach_tendencies"], 2025, out)

    def fake_download(dataset, seasons, out_root):
        for s in seasons:
            p = rolling.season_path(dataset, s, out_root)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(cur.read_bytes())

    monkeypatch.setattr(rolling, "download_missing", fake_download)
    monkeypatch.setattr(
        "nfl_espn_build.cli.publish_files", lambda tag, files, **kw: sent.extend(files)
    )
    args = ["--dataset", "tendencies", "-s", "2025", "--no-process", "--raw-dir", store.root]
    args += ["--cache-dir", str(cache), "--out", str(tmp_path / "out"), "--publish", "--dry-run"]
    assert main(args) == 1  # red for the refused season
    assert [f.name for f in sent] == ["coach_careers.parquet"]


def test_a_real_game_espn_emptied_is_refused(built, tmp_path):
    """No play text and no box score excuses only an event with no nflverse id (a Pro Bowl)."""
    cache, _ = built
    store = _library(tmp_path, **{f"e{PRO_BOWL}": {"game_id": "2025_18_DAL_PHI"}})
    with pytest.raises(ValueError, match=f"^1 game.*{PRO_BOWL}"):
        process.load_season_finals(cache, 2025, store=store)


@pytest.mark.parametrize("status", ["STATUS_SCHEDULED", "STATUS_IN_PROGRESS", "STATUS_DELAYED"])
def test_a_game_stuck_on_an_unfinished_file_is_refused(built, tmp_path, status):
    """nfl-raw stood still from 2026-10-26 to 2026-11-04: week 8 stayed ``STATUS_SCHEDULED``."""
    cache, _ = built
    store = _library(tmp_path, e401772511=_due(status, 49))
    with pytest.raises(ValueError, match=f"401772511 {status}.*new nfl-raw capture"):
        process.load_season_finals(cache, 2025, store=store)


def test_games_that_owe_no_final_do_not_stop_the_season(built, tmp_path):
    """The 2025 Pro Bowl has nothing to cache; the others are not over, were not played, or ended after
    the last daily capture. 47 hours covers a run just before it and a midnight (TBD) kickoff."""
    cache, _ = built
    never = ("POSTPONED", "CANCELED", "SUSPENDED", "FORFEIT")
    store = _library(
        tmp_path,
        e401772511=_due("STATUS_SCHEDULED", -24),
        e401772512=_due("STATUS_SCHEDULED", 47),
        e401772513=_due("STATUS_IN_PROGRESS", 27),
        **{f"e40177252{i}": _due(f"STATUS_{s}", 24 * 90) for i, s in enumerate(never)},
    )
    (final,) = process.load_season_finals(cache, 2025, strict=True, store=store)
    assert final["id"] == EVENT


@pytest.fixture(scope="module", params=[0, 1, 3])
def cut_off(request, tmp_path_factory):
    """The fixture game's final made from its first drives only (0, 9 and 35 plays)."""
    tmp = tmp_path_factory.mktemp("cut_off")
    summary = _fixture_summary()
    summary["drives"]["previous"] = summary["drives"]["previous"][: request.param]
    row = {"espn_event_id": EVENT, "game_id": "2025_01_DAL_PHI"}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(process, "schedule_lines", lambda season: {})
        process._process_one((str(_raw_root(tmp, summary)), 2025, row, str(tmp / "cache")))
    return tmp / "cache"


def _relisted(tmp_path: Path, **row) -> EspnStore:
    """The library with the fixture game's own crosswalk row changed."""
    store = _library(tmp_path)
    listing = Path(store.root) / "crosswalk" / "games.json"
    game, *others = json.loads(listing.read_text())
    listing.write_text(json.dumps([{**game, **row}, *others]))
    return store


def test_a_cut_off_final_is_refused(cut_off, tmp_path):
    with pytest.raises(ValueError, match=rf"'{EVENT} (0|9|35) plays'"):
        process.load_season_finals(cut_off, 2025, store=_library(tmp_path))


@pytest.mark.parametrize(
    "row",
    [
        _due("STATUS_FINAL", 47),  # not two days past kickoff yet
        {"season_type": 1},
        {"season_type": 3, "game_id": None},  # a Pro Bowl
    ],
)
def test_a_cut_off_final_that_is_new_or_no_game_is_accepted(cut_off, tmp_path, row):
    store = _relisted(tmp_path, **row)
    assert len(process.load_season_finals(cut_off, 2025, store=store)) == 1


def test_the_truncated_games_of_2002_to_2008_stay_accepted(cut_off, tmp_path):
    """ESPN's own library is cut off there (2003 week 1, 2008_20_BAL_PIT), and those seasons are published."""
    store = _relisted(tmp_path, season=2008, season_type=3)
    (cut_off / "2008").mkdir(exist_ok=True)
    for path in (cut_off / "2025").glob("*.json.gz"):
        (cut_off / "2008" / path.name).write_bytes(path.read_bytes())
    assert len(process.load_season_finals(cut_off, 2008, store=store)) == 1


def test_a_full_game_the_processor_could_not_frame_is_refused(built, tmp_path):
    cache, _ = built
    final = process.read_final(process.final_path(cache, 2025, EVENT))
    final["qa"] = {"status": process.NO_PLAYS_FRAME}
    path = process.final_path(tmp_path / "cache", 2025, EVENT)
    path.parent.mkdir(parents=True)
    process.write_final(path, final)
    with pytest.raises(ValueError, match=rf"'{EVENT} 1\d\d plays'"):
        process.load_season_finals(tmp_path / "cache", 2025, store=_library(tmp_path))


def test_a_framed_final_under_100_plays_is_refused(built, tmp_path):
    cache, _ = built
    final = process.read_final(process.final_path(cache, 2025, EVENT))
    path = process.final_path(tmp_path / "cache", 2025, EVENT)
    path.parent.mkdir(parents=True)
    store = _library(tmp_path)
    process.write_final(path, {**final, "plays": final["plays"][:100]})
    assert process.load_season_finals(tmp_path / "cache", 2025, store=store)
    process.write_final(path, {**final, "plays": final["plays"][:99]})
    with pytest.raises(ValueError, match=f"'{EVENT} 99 plays'"):
        process.load_season_finals(tmp_path / "cache", 2025, store=store)


def test_a_season_the_crosswalk_does_not_list_is_refused(built, tmp_path):
    store = _library(tmp_path)
    (Path(store.root) / "crosswalk" / "games.json").write_text("[]")
    with pytest.raises(ValueError, match="no crosswalk rows for 2025"):
        process.load_season_finals(built[0], 2025, store=store)


def test_the_crosswalk_is_read_once(tmp_path):
    store = _library(tmp_path)
    before = store.season_events(2025)
    (Path(store.root) / "crosswalk" / "games.json").write_text("[]")  # a push while the run goes on
    assert store.season_events(2025) == before


def test_a_polars_panic_fails_its_game_not_the_run(tmp_path, monkeypatch):
    """A Rust panic is no ``Exception``: 2005 BUF-NO (251002018) raised one and would have ended the backfill."""

    def panic(*args, **kwargs):
        raise PanicException("assertion `left == right` failed")

    monkeypatch.setattr(process, "schedule_lines", lambda season: {})
    monkeypatch.setattr(process, "build_final", panic)
    root = _raw_root(tmp_path, _fixture_summary())
    ev = {"espn_event_id": EVENT}
    assert process._process_one((str(root), 2025, ev, str(tmp_path / "cache"))) == (EVENT, "failed")


def test_truncated_feed_is_kept_as_partial_not_failed(tmp_path, monkeypatch):
    """A completed game whose play feed is truncated keeps its final; the QA says why it is unscored.

    2003 week 1 ships 17 plays over 4 drives beside a complete box score: sdv-py's
    corrupt-pbp check hands back the raw plays with no ``plays_frame``, which the
    report-only QA must tolerate instead of failing the game (and so the season).
    """
    monkeypatch.setattr(process, "schedule_lines", lambda season: {})
    summary = _fixture_summary()
    summary["drives"]["previous"] = summary["drives"]["previous"][:3]  # 35 plays, all with text
    assert process.summary_has_play_text(summary)
    root = _raw_root(tmp_path, summary)
    cache = tmp_path / "cache"
    event_id, status = process._process_one((str(root), 2025, {"espn_event_id": EVENT}, str(cache)))
    assert (event_id, status) == (EVENT, "partial")
    assert process.final_is_current(process.final_path(cache, 2025, EVENT))
    (final,) = process.load_season_finals(cache, 2025)
    assert final["count"] == 35 and final["boxscore"]["teams"]
    assert final["qa"]["status"] == qa.NO_PLAYS_FRAME
    assert final["qa"]["game_id"] == EVENT and final["qa"]["season"] == 2025
    assert final["qa"]["ok"] is None and final["qa"]["n_errors"] is None
    # the published QA row keeps the schema: identity set, verdict null
    row = reshapers.reshape_qa(final).row(0, named=True)
    assert row["game_id"] == EVENT and row["ok"] is None
    # and the game's real box score still reaches the per-game cuts
    assert reshapers.reshape_team_box(final).height == 2
    tally = process.process_season(EspnStore(str(root)), 2025, cache, workers=1, reprocess=True)
    assert tally.get("partial") == 1 and not tally.get("failed")


def test_pregame_summary_is_not_cached():
    summary = json.load(gzip.open(FIX / "raw" / "2025" / f"{EVENT}.json.gz", "rt"))
    summary["header"]["competitions"][0]["status"]["type"]["state"] = "pre"
    assert process.build_final(summary, [], EVENT) is None


def test_publish_creates_release_once_and_uploads_per_file(tmp_path):
    a, b = tmp_path / "a.parquet", tmp_path / "b.parquet"
    a.write_bytes(b"x")
    b.write_bytes(b"y")
    calls: list[list] = []
    sent = publish.publish_files(
        "espn_nfl_pbp",
        [a, b, tmp_path / "missing.parquet"],
        repo="o/r",
        runner=calls.append,
        exists_check=lambda tag, repo: False,
    )
    assert sent == [a, b]
    assert calls[0][:3] == ["release", "create", "espn_nfl_pbp"]
    assert [c[2:4] for c in calls[1:]] == [["espn_nfl_pbp", str(a)], ["espn_nfl_pbp", str(b)]]
    assert all("--clobber" in c for c in calls[1:])
    assert publish.publish_files("t", [a], runner=calls.append, dry_run=True) == [a]
    assert len(calls) == 3


def test_stale_finals_are_skipped_and_empty_cuts_remove_old_output(tmp_path):
    cache = tmp_path / "cache"
    (cache / "2025").mkdir(parents=True)
    process.write_final(cache / "2025" / "1.json.gz", {"id": 1, "processing_version": "0.0.0+0"})
    assert process.load_season_finals(cache, 2025) == []
    out = tmp_path / "out"
    stale = build.output_path(REGISTRY["drives"], 2025, out)
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    assert build.build_season(["drives"], 2025, cache_dir=cache, out=out) == {"drives": None}
    assert not stale.exists()


def test_resolve_team_names_keeps_the_shape_with_an_empty_lookup():
    df = pl.DataFrame({"x": [1], "pos_team": [21], "def_pos_team": [6]})
    empty = pl.DataFrame(schema={"team_id": pl.Int64, "team_name": pl.Utf8})
    out = build.resolve_team_names(df, empty)
    assert out.columns == ["x", "pos_team_id", "pos_team", "def_pos_team_id", "def_pos_team"]
    assert out.row(0) == (1, 21, None, 6, None)


def test_cli_rejects_a_bad_season_range_and_abbreviations():
    with pytest.raises(SystemExit):
        main(["--dataset", "drives", "-s", "2025", "-e", "2024"])
    with pytest.raises(SystemExit):
        main(["--dat", "drives", "-s", "2025"])


def test_shim_rejects_a_dataset_override():
    import _shim

    with pytest.raises(SystemExit, match="ambiguous"):
        _shim.run_dataset("pbp", ["--dataset", "drives", "-s", "2025"])


def test_usage_guard_requires_proof_for_missing_pairs(built, tmp_path, capsys):
    from nfl_espn_build import usage_guard

    # Dallas at Philadelphia had no blocked kick. Neither file was written.
    cache, out = built
    args = ["--out", str(out), "-s", "2025"]
    assert usage_guard.main(args) == 1
    assert "FAIL 2025 usage_st_blocks" in capsys.readouterr().out
    assert usage_guard.main([*args, "--cache-dir", str(tmp_path)]) == 1
    assert usage_guard.main([*args, "--cache-dir", str(cache)]) == 0

    # Simulate losing both files of a nonempty pair without touching the shared fixture.
    for source in ("adv_team_usage", "usage_teams"):
        path = build.output_path(REGISTRY[source], 2025, tmp_path)
        path.parent.mkdir(parents=True)
        path.write_bytes(build.output_path(REGISTRY[source], 2025, out).read_bytes())
    assert usage_guard.main(["--out", str(tmp_path), "-s", "2025", "--cache-dir", str(cache)]) == 1
    assert "FAIL 2025 usage_players" in capsys.readouterr().out


@pytest.mark.parametrize(
    "name", [n for n in config.USAGE_LEADERBOARD_ORDER if n != "usage_st_blocks"]
)
def test_duplicate_usage_credits_do_not_count_as_games(built, name):
    from nfl_espn_build.usage_guard import DETAIL_BY_BOARD, verify_board

    _, out = built
    detail = pl.read_parquet(build.output_path(REGISTRY[DETAIL_BY_BOARD[name]], 2025, out))
    board = pl.read_parquet(build.output_path(REGISTRY[name], 2025, out))
    # Even a matching sum of game counts cannot justify duplicate game credits.
    with pytest.raises(ValueError, match="duplicate"):
        doubled = board.with_columns(pl.col("games") * 2)
        verify_board(name, 2025, pl.concat([detail, detail]), doubled)


def test_air_yards_reach_only_the_datasets_that_wait_for_them(built):
    """``native_air_yards.DATASETS`` is what a failed native season holds back: a new reader must join it."""
    from nfl_espn_build.native_air_yards import BOXES, COLUMNS, DATASETS, VALUES
    from nfl_espn_build.usage_guard import DETAIL_BY_BOARD
    from sportsdataverse.analytics.rolling_windows import FOOTBALL_PBP_COLUMNS

    cache, _ = built
    before = process.load_season_finals(cache, 2025)
    after = process.load_season_finals(cache, 2025)
    for final in after:
        for play in final["plays"]:
            if play.get("pass_attempt"):
                play.update(dict.fromkeys((*VALUES, "air_yardsToEndzone"), 7), air_yards_source="nfl")
        for box in BOXES:
            for row in final["advBoxScore"][box]:
                row.update(dict.fromkeys(COLUMNS, 7))
    a, b = build.UsageCache("nfl"), build.UsageCache("nfl")
    # the careers read the written coach seasons and the windows the written plays: no final
    names = [n for n, s in REGISTRY.items() if not s.rolling and s.tendencies != "careers"]
    moved = {
        n
        for n in names
        if not build.dataset_frame(REGISTRY[n], before, a).equals(
            build.dataset_frame(REGISTRY[n], after, b)
        )
    }
    assert not any("air" in c or "catch" in c for c in FOOTBALL_PBP_COLUMNS)
    usage = {"adv_player_usage", "adv_position_group_usage"}
    usage |= {board for board, detail in DETAIL_BY_BOARD.items() if detail in usage}
    assert usage < DATASETS
    # an sdv-py before NFL target depth leaves the usage tables' three columns null either way
    assert moved in (DATASETS, DATASETS - usage)
