"""The check that the models ``--enrich`` downloads are the published ones, and its wiring.

``MANIFEST`` is the three downloaded models' entries of the ``nfl_model_artifacts`` release's
``MANIFEST.json`` as read on 2026-12-30. The model files are two real boosters the installed
sportsdataverse ships, standing for the published and the outdated ``wp_model.ubj``.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
import sportsdataverse.dl_utils as dl_utils
import yaml
from nfl_model_publish import cli, scoring_models
from nfl_model_publish.seasons import sha256
from sportsdataverse.nfl import ep_wp

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = {
    "assets": {
        "xyac_model.ubj": {
            "sha256": "0e0d96fad387c6cf710d3d9dd88f5b2d78b4d1b7afaffa1a34288971549e0585",
            "bytes": 33820621,
        },
        "fd_model.ubj": {
            "sha256": "a14f3e1e71fbed464efa2eb49c3ba1cddaa4591266f14ba956ac903a2c9f0052",
            "bytes": 68723519,
        },
        "wp_model.ubj": {
            "sha256": "912dacb9d8c106faac271d600c42d8dc08014561599ee3ed0fc7b66c4b9de21c",
            "bytes": 1241179,
        },
    }
}
NAME = "wp_model.ubj"
PUBLISHED = ep_wp._model_path("ot_wp_dur.ubj")
OUTDATED = ep_wp._model_path("cp_model.ubj")


@pytest.fixture
def cached(tmp_path, monkeypatch) -> Path:
    """An empty model cache; yields where ``NAME`` is kept in it."""
    monkeypatch.setattr(ep_wp, "_model_cache_dir", lambda: tmp_path)
    ep_wp._load_model.cache_clear()
    path = ep_wp._model_cache_path(NAME)
    path.parent.mkdir(parents=True)
    yield path
    ep_wp._load_model.cache_clear()  # drop boosters loaded from tmp_path


def _serve(monkeypatch, body: bytes) -> list[str]:
    """The release answers every download with ``body``; returns the URLs asked for."""
    asked: list[str] = []

    def download(url, **kwargs):
        asked.append(url)
        return SimpleNamespace(content=body, status_code=200, url=url, text="", headers={})

    monkeypatch.setattr(dl_utils, "download", download)
    return asked


def test_an_outdated_cached_model_is_downloaded_again(cached, monkeypatch):
    cached.write_bytes(OUTDATED.read_bytes())
    ep_wp._load_model(NAME)  # loaded once already, as in a process that scored before the check
    asked = _serve(monkeypatch, PUBLISHED.read_bytes())
    want = {NAME: sha256(PUBLISHED)}
    assert scoring_models.refresh(want) == [NAME]
    assert asked == [ep_wp._MODEL_URLS[NAME]] and sha256(cached) == want[NAME]
    assert scoring_models.refresh(want) == [] and len(asked) == 1  # a current copy is kept


@pytest.mark.parametrize(
    "body, error",
    [(OUTDATED.read_bytes(), ValueError), (b"<html>Not a model</html>", FileNotFoundError)],
    ids=["another-model", "not-a-model"],
)
def test_a_download_that_is_not_the_published_file_fails(cached, monkeypatch, body, error):
    _serve(monkeypatch, body)
    with pytest.raises(error):
        scoring_models.refresh({NAME: sha256(PUBLISHED)})
    assert not cached.exists()  # nothing for a later run to reuse


def test_the_cache_key_follows_the_published_bytes():
    digests = scoring_models.published_digests(MANIFEST)
    assert set(digests) == set(ep_wp._MODEL_URLS)
    key = scoring_models.cache_key(digests)
    assert re.fullmatch(r"sdv-nfl-models-[0-9a-f]{16}", key)
    assert key == scoring_models.cache_key(dict(reversed(digests.items())))
    assert key != scoring_models.cache_key({**digests, NAME: sha256(PUBLISHED)})


def test_a_model_the_manifest_does_not_list_is_refused():
    assets = {k: v for k, v in MANIFEST["assets"].items() if k != NAME}
    with pytest.raises(ValueError, match=NAME):
        scoring_models.published_digests({"assets": assets})


def test_the_command_prints_only_the_key_and_exits_1_on_a_bad_model(cached, monkeypatch, capsys):
    monkeypatch.setattr(scoring_models, "fetch_manifest", lambda: MANIFEST)
    asked = _serve(monkeypatch, OUTDATED.read_bytes())
    assert cli.main(["scoring-models", "--cache-key"]) == 0
    # the workflow puts this output straight into a cache key
    assert capsys.readouterr().out == (
        scoring_models.cache_key(scoring_models.published_digests(MANIFEST)) + "\n"
    )
    assert asked == []
    assert cli.main(["scoring-models"]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "release manifest says" in err and "Run the job again" in err


def test_an_unreadable_manifest_says_what_to_do_and_prints_no_key(monkeypatch, capsys):
    def refused():
        raise requests.HTTPError("403 Client Error: Forbidden for url: MANIFEST.json")

    monkeypatch.setattr(scoring_models, "fetch_manifest", refused)
    assert cli.main(["scoring-models", "--cache-key"]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "403" in err and "Run the job again" in err


def test_the_daily_build_checks_its_models_and_is_strict():
    path = ROOT / ".github" / "workflows" / "nfl_pbp_cron.yml"
    steps = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    steps = next(iter(steps.values()))["steps"]
    run = [s.get("run", "") for s in steps]
    key = next(i for i, r in enumerate(run) if "scoring-models --cache-key" in r)
    cache = next(i for i, s in enumerate(steps) if "actions/cache" in s.get("uses", ""))
    check = next(i for i, r in enumerate(run) if r.rstrip().endswith("scoring-models"))
    build = next(i for i, r in enumerate(run) if "nfl_data_02_model_pbp build" in r)
    assert key < cache < check < build
    assert steps[cache]["with"]["key"] == f"${{{{ steps.{steps[key]['id']}.outputs.key }}}}"
    assert steps[build]["env"]["SDV_PY_MODELS_STRICT"] == "1"
