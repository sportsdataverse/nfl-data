"""The stage 06-09/11 oracles come from release ``nfl4th_oracle``, pinned by sha256 (ACC-2026-0351).

The real-file tests fetch the release assets once into ``python/.cache/nfl4th_oracle`` (CI caches them); the rest
fake the network. Provenance and the parity check: ``models/oracles/nfl4th_oracle/README.md``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import polars as pl
import pytest
from model_training.decision_models import validate as V
from model_training.decision_models.constants import TWO_PT_FEATURES

ROOT = Path(__file__).resolve().parents[1]
SMALL = ["two_pt_model.ubj", "fg_model_grid.parquet", "punt_data.parquet"]


@pytest.mark.parametrize("name", SMALL)
def test_the_release_asset_is_the_pinned_file(name):
    path = V.oracle_path(name)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == V.NFL4TH_ORACLE_SHA256[name]


def test_the_fg_grid_is_the_committed_nfl4th_gam_export():
    grid = pl.read_parquet(V.oracle_path("fg_model_grid.parquet"))
    csv = pl.read_csv(
        ROOT / "models" / "oracles" / "fg_model_grid_nfl4th.csv",
        schema_overrides={"fg_model_roof": pl.String},
    )
    assert grid.equals(csv) and grid.height == 396


def test_the_punt_oracle_is_nfl4ths_pre_303ce9d_distribution():
    punt = pl.read_parquet(V.oracle_path("punt_data.parquet"))
    assert (
        punt.columns == ["yardline_100", "yardline_after", "pct", "muff"] and punt.height == 5_483
    )
    sums = punt.group_by("yardline_100").agg(pl.col("pct").sum())["pct"]
    assert ((sums - 1).abs() < 1e-9).all() and punt["yardline_100"].min() == 31


def test_the_two_pt_oracle_scores_its_nine_features():
    booster = V.load_oracle_booster(V.oracle_path("two_pt_model.ubj"), len(TWO_PT_FEATURES))
    assert booster.num_features() == len(TWO_PT_FEATURES)


def test_every_stage_oracle_reads_through_oracle_path():
    src = (ROOT / "python" / "model_training" / "decision_models" / "validate.py").read_text(
        encoding="utf-8"
    )
    assert 'ORACLE_DIR / "' not in src.replace('ORACLE_DIR / "official"', "").replace(
        'ORACLE_DIR / "wp_model.ubj"', ""
    )
    for name in V.NFL4TH_ORACLE_SHA256:
        assert f'oracle_path("{name}")' in src


class _Resp:
    def __init__(self, content: bytes):
        self.content = content

    def raise_for_status(self):
        return None


def test_oracle_dir_with_other_bytes_is_refused(monkeypatch, tmp_path):
    (tmp_path / "punt_data.parquet").write_bytes(b"a workstation copy that drifted")
    monkeypatch.setattr(V, "ORACLE_DIR", tmp_path)
    monkeypatch.delenv("NFL4TH_ORACLE_DIR", raising=False)  # _oracle_dir reads it at call time
    with pytest.raises(ValueError, match="not the pinned nfl4th oracle"):
        V.oracle_path("punt_data.parquet")


def test_a_stale_cache_is_fetched_again_and_other_bytes_refused(monkeypatch, tmp_path):
    import requests

    monkeypatch.setattr(V, "ORACLE_DIR", tmp_path / "none")
    monkeypatch.delenv("NFL4TH_ORACLE_DIR", raising=False)  # _oracle_dir reads it at call time
    monkeypatch.setattr(V, "NFL4TH_ORACLE_CACHE", tmp_path / "cache")
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "two_pt_model.ubj").write_bytes(b"torn")
    urls = []
    monkeypatch.setattr(
        requests, "get", lambda url, timeout: urls.append(url) or _Resp(b"re-uploaded")
    )
    with pytest.raises(ValueError, match="not the pinned nfl4th oracle"):
        V.oracle_path("two_pt_model.ubj")
    assert urls == [V.NFL4TH_ORACLE_URL.format(name="two_pt_model.ubj")]
    assert (
        tmp_path / "cache" / "two_pt_model.ubj"
    ).read_bytes() == b"torn"  # never replaced by other bytes


def test_a_fetch_with_the_pinned_bytes_lands_in_the_cache(monkeypatch, tmp_path):
    import requests

    payload = b"the oracle"
    monkeypatch.setitem(
        V.NFL4TH_ORACLE_SHA256, "punt_data.parquet", hashlib.sha256(payload).hexdigest()
    )
    monkeypatch.setattr(V, "ORACLE_DIR", tmp_path / "none")
    monkeypatch.delenv("NFL4TH_ORACLE_DIR", raising=False)  # _oracle_dir reads it at call time
    monkeypatch.setattr(V, "NFL4TH_ORACLE_CACHE", tmp_path / "cache")
    monkeypatch.setattr(requests, "get", lambda url, timeout: _Resp(payload))
    assert V.oracle_path("punt_data.parquet") == tmp_path / "cache" / "punt_data.parquet"
    assert (tmp_path / "cache" / "punt_data.parquet").read_bytes() == payload
    assert not list((tmp_path / "cache").glob("*.part"))


def test_an_unknown_oracle_name_is_refused():
    with pytest.raises(KeyError):
        V.oracle_path("wp_model.ubj")  # stage 10 reads nfl4th's own release (load_wp_oracle)


def test_a_5xx_is_retried_before_the_fetch_gives_up(monkeypatch, tmp_path):
    import requests

    payload = b"the oracle"
    monkeypatch.setitem(V.NFL4TH_ORACLE_SHA256, "punt_data.parquet", hashlib.sha256(payload).hexdigest())
    answers = [503, 502, 200]

    class Flaky(_Resp):
        def __init__(self):
            super().__init__(payload)
            self.status_code = answers.pop(0)

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(str(self.status_code))

    monkeypatch.setattr(requests, "get", lambda url, timeout: Flaky())
    assert V.fetch_nfl4th_oracle("punt_data.parquet", tmp_path / "p.parquet").read_bytes() == payload
    assert answers == []
    answers.extend([503, 503, 503])
    with pytest.raises(requests.HTTPError):
        V.fetch_nfl4th_oracle("punt_data.parquet", tmp_path / "q.parquet")
