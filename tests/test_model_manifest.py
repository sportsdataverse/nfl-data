"""models/manifest.yaml is the single home for the model list (Track C step 2).

Per-row biting guards: the manifest, models/REGISTRY.md, the publish routing
maps, and the numbered nfl_model_build stage scripts must all agree. Deleting
a model from any one of them goes red here.
"""

import re
from importlib import import_module
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "models" / "manifest.yaml"
REGISTRY = ROOT / "models" / "REGISTRY.md"
STAGES_DIR = ROOT / "python"

# every model publishes to the one nfl_model_artifacts bundle (nfl_4th_down_models is frozen)
KNOWN_TAGS = {"nfl_model_artifacts"}

# Registry rows for artifacts NOT trained in this repo (honest TODO rows) --
# excluded from the reverse check deliberately; adding one here is a decision.
EXTERNAL_ARTIFACTS = {"qbr_model.ubj"}


def _suites() -> dict:
    return yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["suites"]


def _stage_files() -> list[Path]:
    return sorted(STAGES_DIR.glob("nfl_model_[0-9][0-9]_*.py"))


def test_manifest_parses_with_two_suites():
    assert set(_suites()) == {"play_level", "decision_models"}


def test_every_model_has_artifact_stage_known_tag_and_feature_file():
    for suite, spec in _suites().items():
        for model, m in spec["models"].items():
            assert m["artifact"], f"{suite}/{model} missing artifact"
            assert m["release_tag"] in KNOWN_TAGS, f"{suite}/{model} unknown tag"
            stage = ROOT / m["stage"]
            assert stage.is_file(), f"{suite}/{model} stage script missing: {m['stage']}"
            assert stage.stem.endswith(f"_{model}"), f"{suite}/{model} stage name mismatch"
            if model != "punt":  # distribution artifact, no feature set
                feat = ROOT / m["features"]
                assert feat.is_file(), f"{suite}/{model} missing {m['features']}"


def test_stage_scripts_and_manifest_agree_bidirectionally():
    stage_models = {p.stem.split("_", 3)[3] for p in _stage_files()}
    manifest_models = {m for spec in _suites().values() for m in spec["models"]}
    assert stage_models == manifest_models, (
        f"stage-only={stage_models - manifest_models}, "
        f"manifest-only={manifest_models - stage_models}"
    )


def test_stage_modules_import_and_expose_main():
    for p in _stage_files():
        mod = import_module(p.stem)
        assert callable(getattr(mod, "main", None)), f"{p.stem} has no main()"


def test_registry_and_manifest_agree_per_artifact():
    registry = REGISTRY.read_text(encoding="utf-8")
    manifest_artifacts = {
        m["artifact"] for spec in _suites().values() for m in spec["models"].values()
    }
    # every manifest artifact is a registry row...
    for art in sorted(manifest_artifacts):
        assert art in registry, f"manifest artifact {art} has no REGISTRY.md row"
    # ...and every artifact-looking token in the registry is in the manifest
    # (a model added to the registry without a manifest entry goes red too).
    for art in set(re.findall(r"[a-z0-9_]+\.(?:ubj|parquet)", registry)):
        if "pbp" not in art and art not in EXTERNAL_ARTIFACTS:
            assert art in manifest_artifacts, f"registry names {art}, manifest does not"


def test_decision_models_match_publish_routing():
    from nfl_model_publish.decision_models_artifacts import (
        DECISION_MODELS_BUNDLE_ARTIFACTS,
        DECISION_MODELS_RELEASE_MAP,
    )

    routed = set(DECISION_MODELS_RELEASE_MAP) | set(DECISION_MODELS_BUNDLE_ARTIFACTS)
    manifest = {m["artifact"] for m in _suites()["decision_models"]["models"].values()}
    assert manifest == routed, (
        "decision_models manifest and publish routing diverged: "
        f"manifest-only={manifest - routed}, routing-only={routed - manifest}"
    )


DATA_STAGES_DIR = ROOT / "python"


def _data_pipelines() -> dict:
    return yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["data_pipelines"]


def test_data_stages_and_manifest_agree_bidirectionally():
    files = {p.stem for p in DATA_STAGES_DIR.glob("nfl_data_[0-9][0-9]_*.py")}
    manifest = {Path(m["stage"]).stem for m in _data_pipelines().values()}
    assert files == manifest, f"files-only={files - manifest}, manifest-only={manifest - files}"
    for name, m in _data_pipelines().items():
        assert (ROOT / m["stage"]).is_file(), f"{name} stage script missing"
        # a stage with no cron yet says so with ``workflow: null``
        if m["workflow"] is not None:
            assert (ROOT / ".github" / "workflows" / m["workflow"]).is_file(), (
                f"{name} workflow missing"
            )


def test_data_stage_modules_import_and_expose_main():
    for p in sorted(DATA_STAGES_DIR.glob("nfl_data_[0-9][0-9]_*.py")):
        mod = import_module(p.stem)
        assert callable(getattr(mod, "main", None)), f"{p.stem} has no main()"


def test_ep_training_and_gate_seasons_match_the_code_and_are_disjoint():
    from model_training.play_level.constants import EP_GATE_SEASONS, EP_TRAINING_SEASONS

    ep = _suites()["play_level"]["models"]["ep"]
    assert tuple(ep["training_seasons"]) == EP_TRAINING_SEASONS
    assert ep["gate_seasons"] == EP_GATE_SEASONS
    lo, hi = EP_TRAINING_SEASONS
    assert not [s for s in ep["gate_seasons"] if lo <= s <= hi], "EP gate seasons must be held out of training"
    assert (ROOT / ep["gate_record"]).is_file(), f"missing {ep['gate_record']}"


def test_ep_gate_record_matches_the_code_and_passes_its_ceilings():
    """The committed record is ep_oracle_record's output for today's seasons, oracle and ceilings; rerun it when any moves."""
    import json

    from model_training.play_level.constants import (
        EP_ERA_SEASONS,
        EP_GATE_SEASONS,
        EP_TRAINING_SEASONS,
    )
    from model_training.play_level.validate import (
        EP_BIAS_THRESHOLD,
        EP_ERA_BIAS_THRESHOLD,
        EP_ERA_MAE_THRESHOLD,
        EP_FILL_PART,
        EP_FILL_PIN_AGREEMENT,
        EP_MAE_THRESHOLD,
        EP_MIN_PLAYS,
        EP_MIN_SEASON_PLAYS,
        EP_ORACLE_PIN_AGREEMENT,
        EP_ORACLE_PIN_SHA256,
        EP_ORACLE_SHA256,
        EP_RULE_PARTS,
        EP_RULE_PIN_AGREEMENT_MAX,
        ep_gate_ceilings,
    )

    rec = json.loads((ROOT / _suites()["play_level"]["models"]["ep"]["gate_record"]).read_text(encoding="utf-8"))
    assert rec["candidate"]["card"]["training_seasons"] == list(EP_TRAINING_SEASONS)
    assert rec["oracle"]["sha256"] == EP_ORACLE_SHA256 and rec["oracle"]["pin_sha256"] == EP_ORACLE_PIN_SHA256
    assert rec["gate"]["ceilings"] == ep_gate_ceilings()
    assert rec["candidate"]["card"]["gate"]["oracle_sha256"] == EP_ORACLE_SHA256
    assert rec["candidate"]["card"]["gate"]["ceilings"] == ep_gate_ceilings()
    # each ceiling is the worst committed season rounded up to the next 0.01: a re-record cannot raise one quietly
    import math

    def roof(xs):
        return math.ceil(round(100 * max(xs), 6)) / 100

    held = [*rec["gate"]["seasons"].values(), rec["gate"]["pooled"]]
    era = list(rec["gate"]["era_seasons"].values())
    assert EP_MAE_THRESHOLD == roof(r["mae"] for r in held)
    assert EP_BIAS_THRESHOLD == roof(abs(r["bias"]) for r in held)
    assert EP_ERA_MAE_THRESHOLD == roof(r["mae"] for r in era)
    assert EP_ERA_BIAS_THRESHOLD == roof(abs(r["bias"]) for r in era)
    # and the oracle met its pin check on every season the record scored
    for season, parts in rec["oracle_vs_pin"].items():
        for part, row in parts.items():
            if part == "model":
                assert row["pin_agreement"] >= EP_ORACLE_PIN_AGREEMENT, (season, row)
            elif part == EP_FILL_PART:
                assert row["pin_equals_next"] >= EP_FILL_PIN_AGREEMENT, (season, row)
            else:
                assert part in EP_RULE_PARTS and row["pin_agreement"] <= EP_RULE_PIN_AGREEMENT_MAX, (season, row)
    assert [int(s) for s in rec["gate"]["seasons"]] == EP_GATE_SEASONS
    assert [int(s) for s in rec["gate"]["era_seasons"]] == EP_ERA_SEASONS
    assert rec["gate"]["pooled"]["plays"] >= EP_MIN_PLAYS
    for row in [*rec["gate"]["seasons"].values(), rec["gate"]["pooled"]]:
        assert row["r"] >= 0.98 and row["mae"] <= EP_MAE_THRESHOLD and abs(row["bias"]) <= EP_BIAS_THRESHOLD, row
    for row in rec["gate"]["era_seasons"].values():
        assert row["r"] >= 0.98 and row["mae"] <= EP_ERA_MAE_THRESHOLD and abs(row["bias"]) <= EP_ERA_BIAS_THRESHOLD, row
    for row in [*rec["gate"]["seasons"].values(), *rec["gate"]["era_seasons"].values()]:
        assert row["plays"] >= EP_MIN_SEASON_PLAYS, row
    assert not rec["code_commit"].endswith("-dirty")
    assert rec["gate"]["verdict"] == "PASS"
    assert rec["candidate"]["card"]["gate"]["verdict"] == "PASS"  # the stamp the bundle requires


def test_the_ep_dry_run_trains_inside_the_ep_window():
    """The pipeline's stage-01 dry run must train inside EP_TRAINING_SEASONS, or stage 01 raises."""
    from model_training.play_level.constants import EP_TRAINING_SEASONS

    wf = (ROOT / ".github" / "workflows" / "nfl_model_pipeline.yml").read_text(encoding="utf-8")
    block = wf[wf.index("nfl_model_01_*)"):]
    block = block[: block.index(";;")]
    lo, hi = (int(s) for s in re.search(r"--seasons (\d{4}) (\d{4})", block).groups())
    assert EP_TRAINING_SEASONS[0] <= lo <= hi <= EP_TRAINING_SEASONS[1]
