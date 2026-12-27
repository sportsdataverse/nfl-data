"""Stage 10 (``nfl_team_adjustment_ledger``) on the committed 2024 season.

Real data: ``nfl/model_pbp/model_pbp_2024.parquet`` and the ``nfl/team_summaries/team_summaries_2024.parquet``
stage 06 built from it (the reprocess commits the two together). No network: the schedule's neutral-site
flags come from the pbp's own ``location`` column, and the ESPN game crosswalk is a stand-in id per game
(the crosswalk is a plain join here; the real one is nfl-raw's ``crosswalk/games.json``).
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import polars as pl
import pytest
from nfl_model_publish.artifacts import _RELEASE_BODY, PKG_FUNCTION
from nfl_team_summaries import ledger as stage
from nfl_team_summaries.input import prepare_plays
from nfl_team_summaries.ledger import OUTPUT_SCHEMA, TAG, TOLERANCE, build_ledger, reconcile

ROOT = Path(__file__).resolve().parents[1]
PBP_DIR = ROOT / "nfl" / "model_pbp"
SUMMARIES_DIR = ROOT / "nfl" / "team_summaries"
YR = 2024


def _crosswalk(pbp: pl.DataFrame) -> pl.DataFrame:
    ids = pbp["game_id"].unique().sort()
    return pl.DataFrame(
        {"nflverse_game_id": ids, "game_id": pl.int_range(1, ids.len() + 1, eager=True)},
        schema={"nflverse_game_id": pl.Utf8, "game_id": pl.Int64},
    )


def _stub_cli(monkeypatch, plays, xwalk, sched=None):
    """No network: the crosswalk, the schedule and prepare_plays's output are the fixture's."""
    monkeypatch.setattr(stage, "load_espn_game_ids", lambda: xwalk)
    monkeypatch.setattr(stage, "load_schedule", lambda yr: sched)
    monkeypatch.setattr(stage, "prepare_plays", lambda pbp, yr, season_types, schedule_fn: plays)


@pytest.fixture(scope="module")
def season() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    pbp = pl.read_parquet(PBP_DIR / f"model_pbp_{YR}.parquet")
    sched = pbp.select("game_id", "location").unique()
    plays = prepare_plays(pbp, YR, schedule_fn=lambda seasons: sched)
    return plays, _crosswalk(pbp), pl.read_parquet(SUMMARIES_DIR / f"team_summaries_{YR}.parquet")


@pytest.fixture(scope="module")
def ledger(season) -> pl.DataFrame:
    plays, xwalk, _ = season
    return build_ledger(plays, YR, xwalk)


def test_ledger_adds_up_to_the_published_summaries(ledger, season):
    """The gate: every team's contributions sum to stage 06's net_adj_epa, over the same 32 teams."""
    assert reconcile(ledger, season[2], label="2024") <= 1e-12
    assert ledger["team_id"].n_unique() == 32


def test_ledger_shape(ledger):
    assert dict(ledger.schema) == OUTPUT_SCHEMA
    # every REG game twice (one row per side); 2024 has 272 regular-season games
    assert ledger.height == 2 * 272
    assert ledger["season_type"].unique().to_list() == [2]
    assert ledger["game_id"].null_count() == 0
    assert (
        ledger.select(
            (
                (pl.col("raw_contribution") + pl.col("schedule_contribution"))
                - pl.col("contribution")
            )
            .abs()
            .max()
        ).item()
        < 1e-12
    )
    assert set(ledger["site"].unique()) == {"home", "away", "neutral"}


def test_reconcile_refuses_a_ledger_that_does_not_add_up(ledger, season):
    summaries = season[2]
    off = summaries.with_columns(
        net_adj_epa=pl.when(pl.col("pos_team") == "KC")
        .then(pl.col("net_adj_epa") + 10 * TOLERANCE)
        .otherwise(pl.col("net_adj_epa"))
    )
    with pytest.raises(ValueError, match="miss team_summaries"):
        reconcile(ledger, off, label="2024")
    with pytest.raises(ValueError, match="rate different teams"):
        reconcile(ledger, summaries.filter(pl.col("pos_team") != "KC"), label="2024")


def test_a_game_with_no_espn_id_fails_from_2002(season):
    plays, xwalk, _ = season
    short = xwalk.filter(pl.col("nflverse_game_id") != "2024_01_BAL_KC")
    with pytest.raises(ValueError, match="no ESPN event id"):
        build_ledger(plays, YR, short)


def test_cli_writes_three_formats_and_skips_a_season_that_fails(tmp_path, monkeypatch, season):
    plays, xwalk, summaries = season
    _stub_cli(monkeypatch, plays, xwalk)
    out = tmp_path / "out"
    good = ["--seasons", str(YR), "--pbp-dir", str(PBP_DIR), "--out", str(out)]
    assert stage.main([*good, "--summaries-dir", str(SUMMARIES_DIR)]) == 0
    written = sorted(p.name for p in (out / TAG).iterdir())
    assert written == [f"team_adjustment_ledger_{YR}.{ext}" for ext in ("csv.gz", "parquet", "rds")]
    meta = pl.read_parquet_metadata(out / TAG / f"team_adjustment_ledger_{YR}.parquet")
    assert meta["season"] == str(YR) and meta["processing_version"]

    bad = tmp_path / "bad"
    bad.mkdir()
    summaries.with_columns(pl.col("net_adj_epa") + 1).write_parquet(
        bad / f"team_summaries_{YR}.parquet"
    )
    out2 = tmp_path / "out2"
    argv = [
        "--seasons",
        str(YR),
        "--pbp-dir",
        str(PBP_DIR),
        "--out",
        str(out2),
        "--summaries-dir",
        str(bad),
    ]
    assert stage.main(argv) == 1
    assert not (out2 / TAG).exists()


def test_a_game_with_no_espn_id_is_allowed_before_2002(season):
    """1999-2001: nfl-raw's crosswalk misses some games (ESPN's library starts in 2002); null ids."""
    plays, xwalk, _ = season
    short = xwalk.filter(pl.col("nflverse_game_id") != "2024_01_BAL_KC")
    led = build_ledger(plays.with_columns(season=pl.lit(2001)), 2001, short)
    assert led.filter(pl.col("nflverse_game_id") == "2024_01_BAL_KC")["game_id"].null_count() == 2
    assert led["season"].unique().to_list() == [2001]


def test_a_failed_schedule_read_fails_the_season(tmp_path, monkeypatch, season):
    """Stage 06 falls back to "no neutral game" on a failed schedule read; the ledger must not."""
    plays, xwalk, _ = season
    _stub_cli(monkeypatch, plays, xwalk)

    def boom(yr):
        raise OSError("schedule unavailable")

    monkeypatch.setattr(stage, "load_schedule", boom)
    out = tmp_path / "out"
    argv = ["--seasons", str(YR), "--pbp-dir", str(PBP_DIR), "--out", str(out)]
    assert stage.main([*argv, "--summaries-dir", str(SUMMARIES_DIR)]) == 1
    assert not (out / TAG).exists()


def test_reconcile_refuses_two_empty_tables(ledger, season):
    with pytest.raises(ValueError, match="nothing to reconcile"):
        reconcile(ledger.clear(), season[2].clear(), label="2024")


def test_week_one_writes_nothing_and_is_not_a_failure(tmp_path, monkeypatch, season):
    """After week 1 no team has two games: an empty ledger against unrated summaries is a skip."""
    plays, xwalk, summaries = season
    week1 = plays.filter(pl.col("week") == 1)
    _stub_cli(monkeypatch, week1, xwalk)
    sdir = tmp_path / "summaries"
    sdir.mkdir()
    summaries.with_columns(net_adj_epa=pl.lit(None, dtype=pl.Float64)).write_parquet(
        sdir / f"team_summaries_{YR}.parquet"
    )
    out = tmp_path / "out"
    argv = ["--seasons", str(YR), "--pbp-dir", str(PBP_DIR), "--out", str(out)]
    assert stage.main([*argv, "--summaries-dir", str(sdir)]) == 0
    assert not (out / TAG).exists()


def test_a_full_ledger_against_unrated_summaries_fails(tmp_path, monkeypatch, season):
    """The week-1 skip needs BOTH tables empty: rated games with no net_adj_epa is a broken stage 06."""
    plays, xwalk, summaries = season
    _stub_cli(monkeypatch, plays, xwalk)
    sdir = tmp_path / "summaries"
    sdir.mkdir()
    summaries.with_columns(net_adj_epa=pl.lit(None, dtype=pl.Float64)).write_parquet(
        sdir / f"team_summaries_{YR}.parquet"
    )
    out = tmp_path / "out"
    argv = ["--seasons", str(YR), "--pbp-dir", str(PBP_DIR), "--out", str(out)]
    assert stage.main([*argv, "--summaries-dir", str(sdir)]) == 1
    assert not (out / TAG).exists()


def test_publish_uploads_the_seasons_then_the_manifest_of_their_parquets(
    tmp_path, monkeypatch, ledger
):
    """The manifest row is read from each season's parquet, and goes up after the season files."""
    import nfl_model_publish.artifacts as artifacts
    import nfl_model_publish.pbp_manifest as pbp_manifest
    import nfl_model_publish.seasons as seasons
    from nfl_model_publish.pbp_manifest import MANIFEST_SCHEMA

    files = seasons.write_formats(
        ledger,
        tmp_path,
        f"team_adjustment_ledger_{YR}",
        metadata={"season": str(YR), "processing_version": "test+1", "generated_at_utc": "now"},
    )
    calls = []
    monkeypatch.setattr(
        seasons,
        "publish",
        lambda sets, tag, repo, dry_run: (
            calls.append(("publish", tag, sets)) or {"uploaded": [], "skipped": []}
        ),
    )
    monkeypatch.setattr(
        pbp_manifest, "fetch_manifest", lambda tag, repo, name: pl.DataFrame(schema=MANIFEST_SCHEMA)
    )
    monkeypatch.setattr(artifacts, "gh_retry", lambda args: calls.append(("gh", args)))
    stage._publish([files], "someone/else", dry_run=False)
    assert [c[0] for c in calls] == ["publish", "gh"]
    assert calls[0][1] == TAG
    gh = calls[1][1]
    assert gh[:3] == ["release", "upload", TAG] and gh[-3:] == [
        "--repo",
        "someone/else",
        "--clobber",
    ]
    manifest = pl.read_csv(gh[3])
    assert manifest.select("season", "row_count", "processing_version").rows() == [
        (YR, 544, "test+1")
    ]


def test_manifest_row_describes_the_written_parquet(tmp_path, ledger):
    from nfl_model_publish.pbp_manifest import MANIFEST_SCHEMA, upsert
    from nfl_model_publish.seasons import write_formats

    written = write_formats(
        ledger,
        tmp_path,
        f"team_adjustment_ledger_{YR}",
        metadata={"season": str(YR), "processing_version": "test+1", "generated_at_utc": "now"},
    )
    parquet = next(p for p in written if p.suffix == ".parquet")
    row = upsert(pl.DataFrame(schema=MANIFEST_SCHEMA), [parquet]).row(0, named=True)
    assert (row["season"], row["row_count"], row["processing_version"]) == (YR, 544, "test+1")


def test_check_reports_schema_drift_and_a_wrong_manifest_count(monkeypatch, ledger, season):
    summaries = season[2]
    urls = []

    def read(url):
        urls.append(url)
        if url.endswith(f"team_summaries_{YR}.parquet"):
            return summaries
        return ledger if f"_{YR}." in url else ledger.drop("game_influence")

    monkeypatch.setattr(stage, "_read_url", read)
    monkeypatch.setattr(
        "nfl_model_publish.pbp_manifest.fetch_manifest",
        lambda tag, repo, name: pl.DataFrame({"season": [YR, 2023], "row_count": [544, 1]}),
    )
    assert stage.check([YR], repo="someone/else") == []
    assert all(u.startswith("https://github.com/someone/else/") for u in urls)
    problems = stage.check([2023])
    assert len(problems) == 1 and "schema" in problems[0]

    monkeypatch.setattr(
        "nfl_model_publish.pbp_manifest.fetch_manifest",
        lambda tag, repo, name: pl.DataFrame({"season": [YR], "row_count": [543]}),
    )
    assert stage.check([YR]) == [f"{YR}: manifest row_count 543 != 544"]


def test_tag_is_registered_for_release_notes_and_sidecars():
    assert TAG in _RELEASE_BODY and TAG in PKG_FUNCTION
    assert (ROOT / PKG_FUNCTION[TAG]).exists()


NL = chr(10)


def _command(text: str, start: int) -> tuple[str, int]:
    """The logical shell command at ``start`` (backslash continuations joined) and where it ends."""
    parts, pos = [], start
    while True:
        end = text.index(NL, pos)
        line = text[pos:end]
        parts.append(line.rstrip().rstrip("\\").strip())
        pos = end + 1
        if not line.rstrip().endswith("\\"):
            return " ".join(parts), pos


def _at(text: str, pattern: str) -> int:
    m = re.search(pattern, text, re.M)
    assert m, pattern
    return m.start()


def test_reprocess_rebuilds_the_ledger_after_the_summaries_and_before_the_manifest_row():
    # a summaries republish without a ledger rerun leaves `--check` failing; the season's manifest
    # row is its "done" mark, so the ledger runs between stage 06's publish and that row, and never
    # after a failed 06: strict, a splits / luck failure uploaded nothing, and a failed upload left two builds
    text = (ROOT / "scripts" / "reprocess_nfl_model_pbp.sh").read_text(encoding="utf-8")
    s06 = _at(text, r"^\s*py nfl_data_06_team_summaries ")
    s08 = _at(text, r"^\s*py nfl_data_08_defense_vs_position ")
    s10 = _at(text, r'^\s*py nfl_data_10_team_adjustment_ledger --seasons "\$Y"')
    row = _at(text, r"^\s*py nfl_model_publish pbp-manifest --parquet-dir")
    assert s06 < s08 < s10 < row
    assert "SDV_PY_MODELS_STRICT=1" in text[:s06]

    for start in (s06, s10):
        call, _ = _command(text, start)
        assert "--publish" in call and '--pbp-dir "$W/model_pbp"' in call
        assert re.search(r'\|\| fail "', call)
    # the season alone would stop at the SCHEMA_REV gate, and a FORCE=1 season already reads as current
    assert "FORCE=${FORCE:-0} SEASONS='$LEFT' bash scripts/reprocess_nfl_model_pbp.sh" in _command(text, s06)[0]
    ledger_call, _ = _command(text, s10)
    # reconciled against the release asset stage 06 just uploaded, as in the cron
    assert "--summaries-dir" not in ledger_call

    gate = _at(text, r"^\s*py nfl_model_publish pbp-manifest --check")
    final = _at(text, r'^\s*py nfl_data_10_team_adjustment_ledger --seasons "1999:\$CUR" --check')
    assert gate < final
    assert "|| fail" in _command(text, final)[0]


def test_check_lets_a_season_without_a_ledger_pass_only_when_nothing_is_rated(monkeypatch, season):
    summaries = season[2]
    published: dict[str, pl.DataFrame | None] = {}

    def read(url):
        if "/nfl_team_summaries/" in url:
            got = published["summaries"]
            if got is None:
                raise stage.AssetMissing(url)
            return got
        raise stage.AssetMissing(url)  # no ledger asset for the season

    monkeypatch.setattr(stage, "_read_url", read)
    monkeypatch.setattr(
        "nfl_model_publish.pbp_manifest.fetch_manifest",
        lambda tag, repo, name: pl.DataFrame({"season": [YR], "row_count": [544]}),
    )
    published["summaries"] = None  # spring: the season has not started
    assert stage.check([2026]) == []
    published["summaries"] = summaries.with_columns(pl.lit(None, pl.Float64).alias("net_adj_epa"))
    assert stage.check([2026]) == []  # week 1: no team rated, stage 10 wrote nothing
    published["summaries"] = summaries
    assert stage.check([YR]) == [f"{YR}: no ledger asset, but nfl_team_summaries rates teams"]


def test_read_url_retries_transient_failures_and_reports_a_missing_asset(monkeypatch):
    import requests

    buf = io.BytesIO()
    pl.DataFrame({"a": [1]}).write_parquet(buf)

    class Resp:
        def __init__(self, status, content=b""):
            self.status_code, self.content, self.headers = status, content, {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(str(self.status_code))

    def queue(*outcomes):
        calls = iter(outcomes)

        def get(url, timeout):
            got = next(calls)
            if isinstance(got, Exception):
                raise got
            return got

        monkeypatch.setattr(requests, "get", get)

    monkeypatch.setattr("nfl_team_summaries.release_asset.time.sleep", lambda s: None)
    queue(requests.ConnectionError("reset"), Resp(503), Resp(200, buf.getvalue()))
    assert stage._read_url("u").to_dict(as_series=False) == {"a": [1]}
    queue(Resp(404))
    with pytest.raises(stage.AssetMissing):
        stage._read_url("u")
    queue(Resp(503), Resp(503), Resp(503))
    with pytest.raises(requests.HTTPError):
        stage._read_url("u")
