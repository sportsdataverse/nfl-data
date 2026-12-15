"""EP oracle r2: gate an EP booster against the published pre-#618 nflfastR EP model and write the record.

Every number in ``models/ep/ep_oracle_r2.gate.json`` (and the r2 tables in ``models/oracles/README.md``) comes
from this script::

    PYTHONPATH=python python -m model_training.play_level.ep_oracle_record \\
        --ep-model <ep_model.ubj with its .json card> --data-dir <dir of pbp_{season}.parquet> \\
        --data-source "<where the pbp files came from>" --out models/ep/ep_oracle_r2.gate.json

It stamps the verdict into the booster's card (``validate.stamp_ep_card``, as stage 01 and ``ep_refit`` do), so the
record carries the card the bundle would read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict

from .constants import EP_ERA_SEASONS, EP_GATE_SEASONS
from .ep_refit import _commit
from .validate import _gate_row


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _parts(res: Dict[str, Any]) -> Dict[str, Any]:
    return {
        p: {k: (v if k == "plays" else round(v, 4)) for k, v in d.items()}
        for p, d in res.get("parts", {}).items()
    }


def run(ep_model: Path, data_dir: Path, data_source: str) -> Dict[str, Any]:
    """Gate ``ep_model`` with :func:`validate.run_ep_gate` and return the record."""
    from . import validate as v

    seasons = sorted({*EP_GATE_SEASONS, *EP_ERA_SEASONS})
    frame, _ = v._load_pbp_for_validation(
        seasons, data_dir
    )  # refuses an oracle/pin disagreement itself
    agreement = v._check_oracle_against_pin(frame)
    g = v.run_ep_gate(ep_model, data_dir=data_dir)
    v.stamp_ep_card(ep_model, g)
    return {
        "status": "complete",
        "code_commit": _commit(),
        "rule": (
            f"EP vs the published pre-#618 nflfastR EP model on held-out seasons {EP_GATE_SEASONS}, each alone "
            f"(>= {v.EP_MIN_SEASON_PLAYS:,} plays) and pooled (>= {v.EP_MIN_PLAYS:,}): r >= {g['r_min']}, MAE <= "
            f"{v.EP_MAE_THRESHOLD}, |bias| <= {v.EP_BIAS_THRESHOLD}; era seasons {EP_ERA_SEASONS} each alone: MAE <= "
            f"{v.EP_ERA_MAE_THRESHOLD}, |bias| <= {v.EP_ERA_BIAS_THRESHOLD}. Before any model is scored, the oracle "
            f"must reproduce the pinned pre-#618 ep (|diff| <= {v.EP_ORACLE_PIN_TOL}) on >= "
            f"{v.EP_ORACLE_PIN_AGREEMENT:.1%} of each season's model plays and on <= "
            f"{v.EP_RULE_PIN_AGREEMENT_MAX:.0%} of its {list(v.EP_RULE_PARTS)} plays, and on its {v.EP_FILL_PART} "
            f"plays the pinned ep must equal the next pinned play's on >= {v.EP_FILL_PIN_AGREEMENT:.0%}"
        ),
        "oracle": {
            "url": v.EP_ORACLE_URL,
            "sha256": v.EP_ORACLE_SHA256,
            "published": v.EP_ORACLE_PUBLISHED,
            "pin_sha256": v.EP_ORACLE_PIN_SHA256,
        },
        "candidate": {
            "booster_sha256": _sha(ep_model),
            "card": json.loads(Path(ep_model).with_suffix(".json").read_text(encoding="utf-8")),
        },
        "data_source": data_source,
        "inputs_sha256": {f"pbp_{s}": _sha(Path(data_dir) / f"pbp_{s}.parquet") for s in seasons},
        "oracle_vs_pin": {str(s): a for s, a in agreement.items()},
        "gate": {
            "verdict": "PASS" if g["gate_pass"] else "FAIL",
            "ceilings": v.ep_gate_ceilings(g["r_min"]),
            "pooled": {**_gate_row(g), "parts": _parts(g)},
            "seasons": {
                str(s): {**_gate_row(r), "parts": _parts(r)} for s, r in g["by_season"].items()
            },
            "era_seasons": {
                str(s): {**_gate_row(r), "parts": _parts(r)} for s, r in g["era"].items()
            },
            "live_ep": {
                k: (round(x, 4) if isinstance(x, float) else x)
                for k, x in g.get("live_ep", {}).items()
            },
        },
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ep-model", type=Path, required=True)
    ap.add_argument("--data-dir", type=Path, required=True)
    ap.add_argument("--data-source", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    rec = run(a.ep_model, a.data_dir, a.data_source)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, indent=2) + "\n")
    print(f"[ep_oracle_record] {rec['gate']['verdict']} -> {a.out}")


if __name__ == "__main__":
    main()
