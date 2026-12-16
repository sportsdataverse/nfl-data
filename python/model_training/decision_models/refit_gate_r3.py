"""NFL xpass and fd refit gate, registration R3 (``models/fourth_down/PREREG_xpass_fd_refit_r3.md``).

Fits the two R3 candidates once on CPU (xpass on 1999-2025, fd on 2014-2025, the pipeline's trainers and
hyperparameters), runs each through its stage gate (correlation with the nfl4th_oracle booster on 2022-2023,
``validate.validate_xpass`` / ``validate.validate_fd`` as stages 06/07 run it), then scores each candidate and the
shipped booster once on the frozen 2026 games under R1's non-inferiority rule (``refit_gate.paired`` / ``decide``).

One look. ``run_r3`` refuses when the gate record exists, when NFL_XGB_DEVICE is not CPU, and when any registered
input differs from its sha256 (the 2026 pbp file, the frozen game list, the two shipped boosters, the
pre-registration; the oracle boosters are held to theirs by ``validate``). It claims the record before the fit, so an
interrupted run still counts as the look, and writes ``status: started`` with the candidates' sha256 and the stage
gate before it reads a 2026 row.

    python -m model_training.decision_models.refit_gate_r3 --pbp-2026 play_by_play_2026.parquet \\
        --shipped-xpass xpass_model.ubj --shipped-fd fd_model.ubj --artifact-dir <dir for the candidates>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Sequence, Tuple

import numpy as np
import polars as pl
import xgboost as xgb

from ..xgb_device import xgb_device
from . import refit_gate as RG
from . import validate as V
from .constants import FD_HYPERPARAMS, XPASS_FEATURES, XPASS_HYPERPARAMS
from .features import make_model_mutations, prepare_xpass_data
from .ingest import load_training_pbp
from .trainer import train_fd, train_xpass

__all__ = ["run_r3", "xpass_rows"]

# --- the registration, frozen (PREREG_xpass_fd_refit_r3.md sections 2-4); not read from pipeline.py on purpose
PREREG = "PREREG_xpass_fd_refit_r3.md"
#: sha256 of the pre-registration as amended before any fit, LF line endings.
PREREG_SHA256 = "0dee39463a0086b754bc54ecf0f0be21c02c4b569bc46cd2e53c62df6436cef7"
GATE = "xpass_fd_refit_r3.gate.json"
GAMES = "xpass_fd_refit_r3_games.json"
GAMES_SHA256 = "bc0ec24ed58263af78a17710731d3b79fc5439296c03d75df78dc900a579c238"
PBP_2026_SHA256 = "4db752372354ecec936b32361c8850706dcaea69cfc552058ea731b6a7696798"
SHIPPED_SHA256 = {
    "xpass": "3f593454c8f7a63f0b0ddb0e896b59e83528b7f4a3cc90f1c3e7d54a2b7f1047",
    "fd": "a14f3e1e71fbed464efa2eb49c3ba1cddaa4591266f14ba956ac903a2c9f0052",
}
TRAIN_SEASONS: Dict[str, Tuple[int, ...]] = {
    "xpass": tuple(range(1999, 2026)),
    "fd": tuple(range(2014, 2026)),
}
STAGE_SEASONS: Tuple[int, ...] = (2022, 2023)
STAGE_FLOOR = 0.99
MODEL_FILES = {"xpass": "xpass_model.ubj", "fd": "fd_model.ubj"}
#: The one look's reservation: a tag pushed to origin. A tag that exists is never overwritten by a plain
#: push, so of two checkouts racing to look, exactly one push succeeds.
LOOK_TAG = "nfl-xpass-fd-refit-r3-look"
#: The repo the look is reserved on, over HTTPS or SSH (a fork or a local mirror would reserve somewhere else).
REGISTRY_URL = re.compile(
    r"(https://([^/@]+@)?github\.com/|(ssh://)?git@github\.com[:/])sportsdataverse/nfl-data(\.git)?/?", re.I
)
#: Code the fits read besides decision_models (features, device, loaders) and the locked environment.
CODE_PATHS = ("python/model_training", "pyproject.toml", "uv.lock")


def xpass_rows(
    pbp: pl.DataFrame, keep: Sequence[str] = ("game_id", "season", "week")
) -> pl.DataFrame:
    """The stage 06 frame (``prepare_xpass_data(make_model_mutations(pbp))``) plus ``keep``."""
    return prepare_xpass_data(make_model_mutations(pbp), keep=keep)


def _frame(model: str, pbp: pl.DataFrame, keep: Sequence[str]) -> pl.DataFrame:
    """The stage 06 frame (xpass) or R1's ``fd_rows`` (fd), plus ``keep``: PREREG section 3."""
    return xpass_rows(pbp, keep) if model == "xpass" else RG.fd_rows(pbp, keep=keep)


def _training_frame(model: str, seasons: Sequence[int]) -> pl.DataFrame:
    """:func:`_frame` on ``load_training_pbp(seasons)`` (as stages 06/07 read it), with ``game_id`` and ``season``."""
    return _frame(model, load_training_pbp(list(seasons)), ("game_id", "season"))


def _fit(model: str, train: pl.DataFrame, artifact_dir: Path) -> xgb.Booster:
    """The pipeline's trainer and hyperparameters; saves the booster and its card into ``artifact_dir``."""
    fit = train_xpass if model == "xpass" else train_fd
    return fit(
        train,
        output_path=artifact_dir / MODEL_FILES[model],
        seasons=TRAIN_SEASONS[model],
        source="nflverse pbp via load_training_pbp, registration R3",
    )


def _stage_gate(model: str, booster: xgb.Booster, hold: pl.DataFrame) -> dict:
    """Stage 06/07's gate: correlation with the nfl4th_oracle booster on 2022-2023."""
    check = V.validate_xpass if model == "xpass" else V.validate_fd
    return check(booster, hold, threshold=STAGE_FLOOR)


def _read_2026(path: Path) -> pl.DataFrame:
    return RG.read_season(path)


_ROOT = Path(__file__).resolve().parents[3]


def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(_ROOT), *args], capture_output=True, text=True, check=check, timeout=300
    )


def _prior_looks() -> list:
    """Evidence of a look taken from another checkout: the reservation tag on origin, or any fetched commit
    touching the gate record. Raises ``CalledProcessError`` when origin can't be read (the caller refuses)."""
    _git("fetch", "-q", "--all")
    tag = _git("ls-remote", "--tags", "origin", f"refs/tags/{LOOK_TAG}").stdout.split()
    log = _git("log", "--all", "--format=%H", "--", f"models/fourth_down/{GATE}").stdout.split()
    return tag[:1] + log


def _remote_tag() -> str:
    """The object origin's :data:`LOOK_TAG` points at, or ``""``."""
    out = _git("ls-remote", "origin", f"refs/tags/{LOOK_TAG}", check=False).stdout.split()
    return out[0] if out else ""


def _claim_remote(head: str) -> bool:
    """Reserve the one look on origin; ``False`` when another checkout holds it or origin is not the registry repo.

    A push of a tag at a commit is a no-op success when the tag already points there, so two checkouts at the same
    HEAD would both "win". Each run therefore pushes its own annotated tag object (a fresh token in its message),
    which origin accepts only when the tag does not exist, and proceeds only when origin then holds that object.
    The check runs after a failed push too: a push the server took whose reply was lost is still this run's look.
    """
    import uuid

    for which in ("--all", "--push"):  # every fetch URL, and the push URL when it differs
        urls = _git("remote", "get-url", which, "origin").stdout.split()
        if not urls or not all(REGISTRY_URL.fullmatch(u) for u in urls):
            print("origin is not github.com/sportsdataverse/nfl-data: the look must be reserved there")
            return False
    token = f"R3 look {uuid.uuid4()} {datetime.now(timezone.utc).isoformat()}"
    made = _git("tag", "-a", "-m", token, LOOK_TAG, head, check=False)
    if made.returncode:
        print(f"a local {LOOK_TAG} exists (an earlier attempt?): {made.stderr.strip()}")
        return False
    mine = _git("rev-parse", f"refs/tags/{LOOK_TAG}").stdout.strip()
    push = _git("push", "origin", f"refs/tags/{LOOK_TAG}", check=False)
    held = _remote_tag()
    if held == mine:
        return True
    if held:  # the other checkout's tag is the record; drop the loser's
        _git("tag", "-d", LOOK_TAG, check=False)
        print(f"another checkout holds the look ({LOOK_TAG})")
    else:  # rejected, or taken but unreadable: the local tag is the only proof of which, so it stays
        print(
            f"could not confirm {LOOK_TAG} on origin: {push.stderr.strip()}\n"
            f"compare `git ls-remote origin refs/tags/{LOOK_TAG}` with {mine}; delete the local tag only if it is absent"
        )
    return False


def _lock_pins() -> Dict[str, str]:
    """``uv.lock``'s versions of the packages the fits run on (sportsdataverse: its git commit)."""
    import tomllib

    lock = tomllib.loads((_ROOT / "uv.lock").read_text(encoding="utf-8"))
    pins = {}
    for pkg in lock.get("package", []):
        if pkg["name"] in ("xgboost", "polars", "numpy"):
            pins[pkg["name"]] = pkg["version"]
        elif pkg["name"] == "sportsdataverse":
            pins["sportsdataverse"] = pkg.get("source", {}).get("git", "#").rsplit("#", 1)[-1]
    return pins


def _installed() -> Dict[str, str]:
    """The running environment's versions of the same packages (sportsdataverse: the git commit it came from)."""
    from importlib.metadata import distribution, version

    got = {name: version(name) for name in ("xgboost", "polars", "numpy")}
    direct = distribution("sportsdataverse").read_text("direct_url.json") or "{}"
    got["sportsdataverse"] = (
        json.loads(direct).get("vcs_info", {}).get("commit_id", version("sportsdataverse"))
    )
    return got


def _code_state() -> dict:
    """HEAD, whether any code the fits read is uncommitted or untracked, and whether the environment is the lock's."""
    try:
        head = _git("rev-parse", "HEAD").stdout.strip()
        dirty = _git(
            "status", "--porcelain", "--untracked-files=all", "--", *CODE_PATHS
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return {"head": None, "dirty": None, "paths": list(CODE_PATHS)}
    pins, got = _lock_pins(), _installed()
    return {
        "head": head,
        "dirty": bool(dirty),
        "paths": list(CODE_PATHS),
        "environment": got,
        "environment_off_lock": sorted(k for k in pins if got.get(k) != pins[k]),
    }


def _score(
    model: str, booster: xgb.Booster, frame: pl.DataFrame
) -> Tuple[np.ndarray, np.ndarray, dict]:
    """``(p, event, stats)``: P(dropback) for xpass, P(gain >= ydstogo) for fd."""
    if model == "fd":
        return RG._score("fd", booster, frame)
    p = booster.predict(
        xgb.DMatrix(frame.select(XPASS_FEATURES).to_numpy(), feature_names=XPASS_FEATURES)
    ).astype(
        np.float64
    )  # float32 rounds 1 - 1e-15 to 1, and log(0) would make the log loss infinite
    event = frame["label"].to_numpy().astype(float)
    pc = np.clip(p, 1e-15, 1 - 1e-15)
    return (
        p,
        event,
        {
            "brier": float(np.mean((p - event) ** 2)),
            "cal_err": RG.cal_err(p, event),
            "logloss": float(-np.mean(event * np.log(pc) + (1 - event) * np.log(1 - pc))),
            "mean_p": float(np.mean(p)),
        },
    )


def _frame_sha256(frame: pl.DataFrame, path: Path) -> str:
    """Write the training frame next to its booster and hash the file (pins exactly the rows that were fit)."""
    frame.write_parquet(path, compression="zstd", statistics=False)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inputs(pbp_2026: Path, shipped: Dict[str, Path], out_dir: Path) -> Dict[str, str]:
    got = {"pbp_2026": RG.sha256(pbp_2026), "games": RG.sha256(out_dir / GAMES)}
    got |= {f"shipped_{m}": RG.sha256(p) for m, p in shipped.items()}
    got["prereg"] = RG.text_sha256(out_dir / PREREG)
    return got


def _expected() -> Dict[str, str]:
    exp = {"pbp_2026": PBP_2026_SHA256, "games": GAMES_SHA256}
    exp |= {f"shipped_{m}": v for m, v in SHIPPED_SHA256.items()}
    exp["prereg"] = PREREG_SHA256
    return exp


def run_r3(
    pbp_2026: Path, shipped_xpass: Path, shipped_fd: Path, out_dir: Path, artifact_dir: Path
) -> int:
    """R3's one look: 0 when both candidates pass, 3 when either does not, 2 when refused."""
    out_dir, artifact_dir = Path(out_dir), Path(artifact_dir)
    gate = out_dir / GATE
    if gate.exists():
        print(f"{gate} exists: R3 has run; another look needs a new pre-registration")
        return 2
    try:
        prior = _prior_looks()
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"could not read origin to check for an earlier look ({exc}): nothing was consumed")
        return 2
    if prior:
        print(f"a gate record exists on another ref ({prior[0][:12]}): R3 has run elsewhere")
        return 2
    if xgb_device() != "cpu":
        print(f"NFL_XGB_DEVICE resolves to {xgb_device()!r}: R3 registers CPU fits; unset it")
        return 2
    code = _code_state()
    if code["head"] is None or code["dirty"] is not False:
        print(f"the gate must run from a clean, committed checkout of {list(CODE_PATHS)}: {code}")
        return 2
    if code["environment_off_lock"]:
        print(
            f"the environment is not uv.lock's for {code['environment_off_lock']}: run `uv sync` first"
        )
        return 2
    shipped = {"xpass": Path(shipped_xpass), "fd": Path(shipped_fd)}
    got, exp = _inputs(Path(pbp_2026), shipped, out_dir), _expected()
    if got != exp:
        print(
            "inputs differ from the R3 pre-registration:",
            sorted(k for k in exp if got.get(k) != exp[k]),
        )
        return 2
    # every file this run writes (boosters, cards, training frames) goes under artifact_dir, so no input may sit there
    read = [Path(pbp_2026), *shipped.values(), out_dir / GAMES, out_dir / PREREG]
    clash = sorted(str(p) for p in read if p.resolve().is_relative_to(artifact_dir.resolve()))
    if clash:
        print(f"--artifact-dir holds registered input(s) {clash}: choose another directory")
        return 2
    games = json.loads((out_dir / GAMES).read_text(encoding="utf-8"))["game_ids"]
    record: dict = {
        "prereg": PREREG,
        "status": "fitting",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "inputs_sha256": got,
        "oracle_sha256": {m: V.NFL4TH_ORACLE_SHA256[MODEL_FILES[m]] for m in MODEL_FILES},
        "code": code,
        "xgboost": xgb.__version__,
        "polars": pl.__version__,
        "device": "cpu",
        "seed": {"xpass": XPASS_HYPERPARAMS["seed"], "fd": FD_HYPERPARAMS["seed"]},
        "train_seasons": {m: list(s) for m, s in TRAIN_SEASONS.items()},
        "stage_seasons": list(STAGE_SEASONS),
        "models": {},
    }
    # claim the one look before the fit, first on origin (atomic across checkouts), then here: an interrupted
    # run leaves both and the guards refuse a retry. PREREG section 4: commit and push the record too.
    if not _claim_remote(code["head"]):
        return 2
    record["look_tag"] = LOOK_TAG
    if not RG._claim(gate, record):
        return 2
    RG._log(f"look reserved ({LOOK_TAG}) and claimed: commit and push {gate} now")

    artifact_dir.mkdir(parents=True, exist_ok=True)
    candidates: Dict[str, xgb.Booster] = {}
    for m in ("xpass", "fd"):
        RG._log(f"{m}: building the {TRAIN_SEASONS[m][0]}-{TRAIN_SEASONS[m][-1]} training frame")
        train = _training_frame(m, TRAIN_SEASONS[m])
        got_seasons = sorted(train["season"].unique().to_list())
        assert got_seasons == list(TRAIN_SEASONS[m]), f"{m}: trains on {got_seasons}"
        leaked = train.filter(pl.col("game_id").is_in(games)).height
        assert leaked == 0, f"{m}: {leaked} training rows are frozen 2026 games"
        frame_sha = _frame_sha256(train, artifact_dir / f"{m}_train_frame.parquet")
        RG._log(f"{m}: fitting R3 on {train.height:,} rows (cpu)")
        booster = candidates[m] = _fit(m, train.drop("game_id", "season"), artifact_dir)
        hold = _training_frame(m, STAGE_SEASONS).drop("game_id", "season")
        stage = _stage_gate(m, booster, hold)
        record["models"][m] = {
            "candidate_sha256": RG.sha256(artifact_dir / MODEL_FILES[m]),
            "n_training_rows": train.height,
            "training_rows_by_season": {
                str(k): v for k, v in train.group_by("season").len().sort("season").iter_rows()
            },
            "training_frame_sha256": frame_sha,
            "stage_gate": stage,
        }
        RG._log(
            f"{m}: sha256 {record['models'][m]['candidate_sha256'][:12]}, stage corr {stage['correlation']:.5f}"
        )
    record["status"] = "started"  # fits and stage gates recorded; no 2026 row read yet
    RG._write(gate, record)

    RG._log("reading the frozen 2026 games")
    pbp = _read_2026(Path(pbp_2026)).filter(pl.col("game_id").is_in(games))
    record["n_games_frozen"] = len(games)
    frames = {m: _frame(m, pbp, ("game_id", "season", "week")) for m in ("xpass", "fd")}
    absent = {
        m: sorted(set(games) - set(f["game_id"].unique().to_list())) for m, f in frames.items()
    }
    complete = not any(
        absent.values()
    )  # section 4: every frozen game in BOTH frames, or nothing passes
    record["complete"] = complete
    passed_all = True
    for m, frame in frames.items():
        if frame["label"].null_count():
            raise ValueError(f"{m} 2026 frame has {frame['label'].null_count()} null labels")
        missing = absent[m]
        a = xgb.Booster()
        a.load_model(str(shipped[m]))
        p_a, event, stats_a = _score(m, a, frame)
        p_r, _, stats_r = _score(m, candidates[m], frame)
        pair = RG.paired(event, p_r, p_a, frame["game_id"].to_numpy())
        stage_ok = bool(record["models"][m]["stage_gate"]["gate_pass"])
        passed = stage_ok and complete and RG.decide(pair)
        passed_all &= passed
        record["models"][m] |= {
            "n_plays": frame.height,
            "n_games": int(frame["game_id"].n_unique()),
            "missing_games": missing,
            "plays_by_week": {
                str(k): v for k, v in frame.group_by("week").len().sort("week").iter_rows()
            },
            "event_rate": float(event.mean()),
            "arms": {
                "A": {"sha256": SHIPPED_SHA256[m], **stats_a},
                "R3": {"sha256": record["models"][m]["candidate_sha256"], **stats_r},
            },
            "paired": {"R3-A": pair},
            "non_inferior": RG.decide(pair),
            "passed": passed,
        }
        RG._write(gate, record)  # each model's result survives a failure in the next
    record |= {
        "status": "complete",
        "rule": f"per model: stage gate corr >= {STAGE_FLOOR} on {list(STAGE_SEASONS)}, every frozen game present, "
        f"and upper {RG.UPPER_PCT} pct of mean(Brier_R3 - Brier_A) < {RG.BRIER_MARGIN} and of "
        f"(cal_err_R3 - cal_err_A) < {RG.CAL_MARGIN}; game-clustered bootstrap B={RG.N_BOOT}, seed {RG.SEED}",
        "run_utc": datetime.now(timezone.utc).isoformat(),
        "passed": passed_all,
    }
    RG._write(gate, record)
    print(
        json.dumps(
            {
                m: {k: r[k] for k in ("stage_gate", "paired", "passed")}
                for m, r in record["models"].items()
            },
            indent=2,
        )
    )
    return 0 if passed_all else 3


def main(argv=None) -> int:
    root = Path(__file__).resolve().parents[3]
    ap = argparse.ArgumentParser(prog="refit_gate_r3")
    ap.add_argument(
        "--pbp-2026", type=Path, required=True, help="the pinned play_by_play_2026.parquet"
    )
    ap.add_argument("--shipped-xpass", type=Path, required=True)
    ap.add_argument("--shipped-fd", type=Path, required=True)
    ap.add_argument(
        "--artifact-dir", type=Path, required=True, help="where the candidates and their cards go"
    )
    a = ap.parse_args(argv)
    # the record lives in this checkout's models/fourth_down, nowhere else: a copied prereg is not a new look
    out_dir = root / "models" / "fourth_down"
    return run_r3(a.pbp_2026, a.shipped_xpass, a.shipped_fd, out_dir, a.artifact_dir)


if __name__ == "__main__":
    sys.exit(main())
