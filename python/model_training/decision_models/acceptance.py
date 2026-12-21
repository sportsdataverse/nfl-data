"""One full-span decision for train-all and the local sdv-py packaging step."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

MODELS = ("xpass", "fd", "two_pt", "fg", "wp", "punt")
SOFT_GATES = frozenset({"two_pt"})
RECORD = "decision_validation.json"


def failed_gates(results: dict) -> list[str]:
    """The two-point fidelity target is soft, but its regression floor is hard."""
    failures = []
    for name in MODELS:
        row = results.get(name) or {}
        if row.get("skipped") or not isinstance(row.get("gate_pass"), bool):
            failures.append(f"{name} missing gate")
        elif name not in SOFT_GATES and not row["gate_pass"]:
            failures.append(name)
        if name != "punt" and row.get("feature_names_ok") is not True:
            failures.append(f"{name} feature contract")
    corr = (results.get("two_pt") or {}).get("correlation")
    if type(corr) not in (float, int) or not math.isfinite(corr) or not 0.85 <= corr <= 1:
        failures.append("two_pt regression floor (0.85)")
    return failures


def record_validation(out_dir: Path, results: dict, rounds: int | None) -> None:
    """Bind a local full-suite run to the six outputs, including rejected runs."""
    artifacts = results["artifacts"]
    record = {
        "full_run": rounds is None,
        "metrics": {name: results[name] for name in MODELS},
        "sha256": {
            artifacts[name].name: hashlib.sha256(artifacts[name].read_bytes()).hexdigest()
            for name in MODELS
        },
    }
    (out_dir / RECORD).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def require_accepted(out_dir: Path, digests: dict[str, str]) -> None:
    """Reject legacy, interrupted, smoke, failing and stale runs before copying."""
    path = out_dir / RECORD
    if not path.is_file():
        raise ValueError("Missing decision validation record. Run train-all first.")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("full_run") is not True:
        raise ValueError("Copy requires a completed full run without --nrounds")
    if len(digests) != len(MODELS) or record.get("sha256") != digests:
        raise ValueError("Artifacts do not match the validated suite. Run train-all again.")
    failures = failed_gates(record.get("metrics") or {})
    if failures:
        raise ValueError(f"Decision models failed validation: {failures}")
