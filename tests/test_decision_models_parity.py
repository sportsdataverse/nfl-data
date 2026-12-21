"""Reproduce the four pre-expansion recipes with pinned real inputs.

Run pytest -m integration tests/test_decision_models_parity.py. NFL_REPRO_PBP_DIR
can point to the verified seasonal files. The current decision_models train-all
command retains its independent full-history gates.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import polars as pl
import pytest
import requests
import xgboost as xgb
from model_training.decision_models import features as F
from model_training.decision_models import validate as V

pytestmark = pytest.mark.integration
RECIPE = json.loads((Path(__file__).parent / "fixtures/decision_oracle.json").read_text())
COMPARISON = (2022, 2023)


@pytest.fixture(scope="module")
def captures(tmp_path_factory):
    """Verify inputs before fitting and leave local copies alone."""
    directory = os.environ.get("NFL_REPRO_PBP_DIR")
    cache = Path(directory) if directory else tmp_path_factory.mktemp("nflverse")
    paths = {}
    for year, digest in RECIPE["pbp_sha256"].items():
        path = cache / f"play_by_play_{year}.parquet"
        if not directory:
            url = "https://github.com/nflverse/nflverse-data/releases/download/pbp/" + path.name
            response = requests.get(url, timeout=180)
            response.raise_for_status()
            path.write_bytes(response.content)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, path.name
        paths[int(year)] = path
    return paths


def _frame(paths, years, model):
    prepare = {
        "xpass": F.prepare_xpass_data,
        "fd": F.prepare_fd_data,
        "two_pt": F.prepare_two_pt_data,
        "fg": F.prepare_fg_data,
    }[model]
    frames = []
    for year in years:
        season = F.make_model_mutations(pl.read_parquet(paths[year]))
        if model == "fg":
            frame = prepare(season, keep=("season",)).with_columns(
                (pl.col("season") >= 2020).cast(pl.Int32).alias("fg_era")
            )
        else:
            frame = prepare(season)
        frames.append(frame)
    return pl.concat(frames, how="diagonal_relaxed")


def _historical_fit(model, captures):
    # CPU-only replay of 586bd71f. No artifacts are saved or made eligible for publishing.
    spec = RECIPE["models"][model]
    frame = _frame(captures, range(spec["start"], spec["end"] + 1), model)
    assert frame.height == spec["rows"]
    params = spec["params"].copy()
    rounds = params.pop("nrounds")
    if model == "xpass":
        params["base_score"] = float(frame["label"].mean())
    if "monotone_constraints" in params:
        params["monotone_constraints"] = tuple(params["monotone_constraints"])
    cols = spec["features"]
    matrix = xgb.DMatrix(
        frame.select(cols).to_numpy(), label=frame["label"].to_numpy(), feature_names=cols
    )
    fit = xgb.train(params, matrix, num_boost_round=rounds)
    assert fit.feature_names == cols
    assert fit.num_boosted_rounds() == rounds
    return fit, frame


@pytest.mark.parametrize("model, rows", [("xpass", 66066), ("fd", 14816)])
def test_historical_held_out_predictions(captures, model, rows):
    assert RECIPE["models"][model]["end"] < min(COMPARISON)
    fit, _ = _historical_fit(model, captures)
    hold = _frame(captures, COMPARISON, model)
    assert hold.height == rows
    cols = fit.feature_names
    ref = V.load_oracle_booster(V.oracle_path(f"{model}_model.ubj"), len(cols))
    values = hold.select(cols).to_numpy()
    ours = fit.predict(xgb.DMatrix(values, feature_names=cols))
    oracle = ref.predict(xgb.DMatrix(values))
    if model == "fd":
        ours, oracle = V._mean_gain(ours), V._mean_gain(oracle)
    correlation = V.pearson_correlation(ours, oracle)
    print(model, correlation)
    assert correlation >= 0.99


def test_historical_two_point(captures):
    fit, data = _historical_fit("two_pt", captures)
    result = V.validate_two_pt(fit, data)
    print("two_pt", result)
    assert result["feature_names_ok"]
    # Historical regression floor. The 0.99 model fidelity target stays soft.
    assert result["correlation"] >= 0.85


def test_historical_fg(captures):
    fit, attempts = _historical_fit("fg", captures)
    cols = fit.feature_names
    cells = attempts.select(cols).cast({"yardline_100": pl.Int64}).unique()
    observed = V.fg_oracle_grid().join(cells, on=cols, how="inner", validate="1:1")
    assert observed.height == cells.height == 193
    predicted = fit.predict(xgb.DMatrix(observed.select(cols).to_numpy(), feature_names=cols))
    correlation = V.pearson_correlation(predicted, observed["prob"].to_numpy())
    print("fg", correlation)
    assert correlation >= 0.98


def test_current_wp(tmp_path):
    from model_training.decision_models.pipeline import fit_wp

    result, _ = fit_wp(tmp_path)
    assert result["feature_names_ok"]
    assert result["gate_pass"]


def test_current_punt(tmp_path):
    from model_training.decision_models.pipeline import fit_punt

    assert fit_punt(tmp_path)["weighted_mean_total_variation"] <= 0.10


def test_current_fg_scores_each_attempt_in_its_actual_era(captures):
    # Exercise both sides of the GAM's 2020 cut and the booster's 2018 cut
    # on the same observed kicks. An era4-only join would collapse 2018–19.
    from collections import defaultdict
    from statistics import mean

    from model_training.decision_models.constants import FG_FEATURES
    from model_training.decision_models.trainer import train_fg

    attempts = _frame(captures, range(2014, 2025), "fg")
    model = train_fg(attempts)
    result = V.validate_fg(model, attempts=attempts)
    actual = model.predict(
        xgb.DMatrix(attempts.select(FG_FEATURES).to_numpy(), feature_names=FG_FEATURES)
    )
    cells = defaultdict(list)
    for (yard, roof, season), prediction in zip(
        attempts.select("yardline_100", "fg_roof", "season").iter_rows(), actual, strict=True
    ):
        cells[yard, f"{roof}{int(season >= 2020)}"].append(float(prediction))
    grid = pl.read_parquet(V.oracle_path("fg_model_grid.parquet"))
    ref = {
        (y, r): p for y, r, p in grid.select("yardline_100", "fg_model_roof", "prob").iter_rows()
    }
    expected = V.pearson_correlation(
        [mean(values) for values in cells.values()], [ref[key] for key in cells]
    )
    assert result["n"] == len(cells) == 193
    assert result["correlation"] == pytest.approx(expected, abs=1e-10)
    assert result["gate_pass"] == (expected >= 0.98)
    with pytest.raises(ValueError, match="observed attempts"):
        V.validate_fg(model, attempts=attempts.head(0))
