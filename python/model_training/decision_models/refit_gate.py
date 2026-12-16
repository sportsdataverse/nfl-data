"""NFL fourth-down refit gate, registration R1 (``models/fourth_down/PREREG_fd_wp_refit_r1.md``).

Refits the fourth-down yards model (``fd_model.ubj``) and the nfl4th decision WP (``wp_model.ubj``) on
the pipeline's seasons minus its 2022-2023 holdout, scores each refit and the shipped booster on that
holdout, and decides each model on non-inferiority (the rule cfbfastR-cfb-data's ``refit_r3`` applies):
the 97.5th percentile of a game-clustered bootstrap of mean(Brier_R1 - Brier_A) is below 0.0005, and
that of (cal_err_R1 - cal_err_A) is below 0.005.

One look. ``run`` refuses when the gate record exists, and refuses any input whose sha256 is not the
registered one (the 27 nflverse pbp files, the two shipped boosters, the pre-registration). It writes
``status: started`` before it reads the holdout, so an interrupted run still counts as the look.

    python -m model_training.decision_models.refit_gate run --pbp-dir <nflverse pbp dir> \\
        --shipped-fd fd_model.ubj --shipped-wp wp_model.ubj --artifact-dir <dir for the refits>

Registration R2 (``PREREG_wp_refit_r2.md``): ``wp-r2`` scores the R1 WP candidate, as fit, against the shipped
WP on the frozen 2026 regular-season games (``wp_refit_r2_games.json``), under the same rule and the same
one-look guards.

    python -m model_training.decision_models.refit_gate wp-r2 --pbp-2026 play_by_play_2026.parquet \\
        --shipped-wp wp_model.ubj --candidate-wp <the R1 wp_model.ubj>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Sequence, Tuple

import numpy as np
import polars as pl
import xgboost as xgb

from ..xgb_device import xgb_device
from .constants import FD_FEATURES, FD_HYPERPARAMS, FD_NUM_CLASSES, WP_FEATURES, WP_HYPERPARAMS
from .features import make_model_mutations, prepare_fd_data, prepare_wp_data
from .trainer import train_fd, train_wp

__all__ = [
    "BRIER_MARGIN",
    "CAL_MARGIN",
    "HOLDOUT_SEASONS",
    "TRAIN_SEASONS",
    "cal_err",
    "decide",
    "fd_rows",
    "first_down_event",
    "p_first_down",
    "paired",
    "run",
    "run_r2",
    "wp_rows",
    "wp_source_rows",
]

# --- the registration, frozen (PREREG_fd_wp_refit_r1.md section 2-4). Not read from pipeline.py on
# purpose: a later change to the pipeline's spans must not move a registered gate.
PREREG = "PREREG_fd_wp_refit_r1.md"
#: sha256 of the pre-registration as committed (ccebe3d5), line endings normalised to LF.
PREREG_SHA256 = "2aa6754dc81c608630af73aa73d80f1e74ee261eadf47f47f34b2320652aee71"
GATE = "fd_wp_refit_r1.gate.json"
HOLDOUT_SEASONS: Tuple[int, ...] = (2022, 2023)
TRAIN_SEASONS: Tuple[int, ...] = tuple(s for s in range(1999, 2026) if s not in HOLDOUT_SEASONS)
SHIPPED_SHA256 = {
    "fd": "74020522809537e67a01e058215631c00fd4379d0c4e7db51386ccc5eec05f9d",
    "wp": "56444fc03114dccd9f01fae791408b8eac6636503614b5310359c1a3ae74da1f",
}
PBP_SHA256: Dict[int, str] = {
    1999: "dcf640fd18e4cdea03dba14c733bbcbd89796f100c509249b6ba5e3cff9e904c",
    2000: "595c3b0eefeb91afd6f08c629669823b31e63c34304c98faed09adf4fbd54706",
    2001: "59744592891e1725c7a273614be24fbd4366d6a56862bfbf52024b35a9510879",
    2002: "7cfad162c45427842240620921ea426da4bd5a32d18a7f3406b7f739a7242914",
    2003: "91359ac9f33fa64e35a2ab6bf78647c4c1114f1cf1d88db1b6cecf54afdd3343",
    2004: "ed20c84ae8eb7910a6a25fa3f355672f1b599f12376d980b134a521c570604ce",
    2005: "dd7ebebadfc5ef6e82f716bb9166af15c1afb3d63de50b23d1467ba1ace61961",
    2006: "362337403148a1c572bf514e6d40e493a74b31141e94982b7f1a95e1b073022f",
    2007: "3d9c577060c5cb444c7325e0002417f9a3906043afc9be7f73e47fc6b5dec93d",
    2008: "52533ee2d92f3cc3cb89b5ef9b091d584f338c16a0527681df5787d296fc917a",
    2009: "85545c8bb5f636f362a15ec0569dcec6194b4ef3527949772140ae3ae4869758",
    2010: "3a1da7777f977004aed57e5411923a8acc4faca2a8ca128e62ccf62d0532362a",
    2011: "16d5d0e11149d584ddb06c335f9fba33c1d64d7e677176ae910c5ae32d6ed962",
    2012: "e6f2018c4bd53e0dae2a685c13ed858a3aa730b190cf0668fed1f04db4a1b33c",
    2013: "6f3a05653e679c57aa08b24389ea1d8bb6a435d8de0651d3d39d9e86125eac49",
    2014: "c328019809a5b28c473c1c2cd7b5822a9cf0eb7d0548f2adfa8c6c5c2abc259f",
    2015: "88e7e4aa8284ce74bcd7dac513ea1f6cfcd37c5dbe70597328ebc5006f7c86b7",
    2016: "38d95978904775106a5687e35595049da688df73b820c7f654631aacc28edf2a",
    2017: "0d7f3508ce655da12672c92341159e058640f80b3d8f0c8b1b649b77e4b520e2",
    2018: "f7094b6b7e823a7fbd77702200a96596ca8ae838764eb43237df2b4f2f3006dc",
    2019: "c336c366cdbc64eed18ada671a8dbe916051ea975f87ca2c454827633ed5353d",
    2020: "05542194fdf3eed4b99d52847bba784bea3bea77448efa3b3acd6b640b5ab554",
    2021: "525f86e44e53ca39d51931816b464e76a3522491e295af957dc397ad458aa4e4",
    2022: "4c5cb1a1659ee858fcef2fbe33f5cbf5de6c9a3e4d2cd9ed89209092ff0b4d63",
    2023: "110cff7521eb00d6c93b9b9fce34676687158b069e917b93943518fd8b0db053",
    2024: "01c6467c21672ef192dcd1cff42604be378dcda4fa7476f3d0f7c0e509775a3f",
    2025: "4137176d4fd558c95a9d857509452ac22c1b3d043a963471aff5fb66c666c7ce",
}
N_BOOT = 2000
SEED = 0
UPPER_PCT = 97.5  # one candidate against one baseline, per model
BRIER_MARGIN = 0.0005
CAL_MARGIN = 0.005
CAL_BIN = 0.05
FLOORS = {"fd": (10_000, 480), "wp": (50_000, 500)}  # (rows, games) below which a model cannot pass
#: The six play types ``cal_data.rds`` holds (1999-2019, 789,994 rows).
WP_PLAY_TYPES = ("pass", "run", "punt", "no_play", "field_goal", "qb_spike")
FD_LABEL_OFFSET = 10
GAINS = np.arange(FD_NUM_CLASSES) - FD_LABEL_OFFSET
MODEL_FILES = {"fd": "fd_model.ubj", "wp": "wp_model.ubj"}


def sha256(path: Path) -> str:
    """Hex sha256 of a file's bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def text_sha256(path: Path) -> str:
    """Hex sha256 of a text file with CRLF normalised to LF (a checkout's line endings must not matter)."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def pbp_path(pbp_dir: Path, season: int) -> Path:
    return Path(pbp_dir) / f"play_by_play_{season}.parquet"


def read_season(path: Path) -> pl.DataFrame:
    """One nflverse pbp season, read as sdv-py ``load_nfl_pbp(source="nflverse")`` reads it."""
    try:
        return pl.read_parquet(path)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:  # noqa: BLE001 -- polars' arrow import panics on R vctrs metadata (pyo3 PanicException)
        import pyarrow.parquet as pq

        table = pq.read_table(path)
        return pl.from_arrow(
            table.replace_schema_metadata(None).cast(table.schema.remove_metadata())
        )


def fd_rows(pbp: pl.DataFrame, keep: Sequence[str] = ("game_id", "season")) -> pl.DataFrame:
    """The pipeline's fd frame (``prepare_fd_data(make_model_mutations(pbp))``) plus ``keep``."""
    return prepare_fd_data(make_model_mutations(pbp), keep=keep)


def wp_source_rows(pbp: pl.DataFrame) -> pl.DataFrame:
    """nflverse pbp cut to the shape of nfl4th's ``cal_data.rds``, with its ``Winner`` column.

    Regular season, a down, one of the six play types ``cal_data`` holds; ``Winner`` is the home team
    when ``result > 0``, the away team when ``result < 0`` and ``"TIE"`` on a tie (``prepare_wp_data``
    drops ties). Weeks are not capped at 17: the regular season has 18 from 2021.
    """
    return pbp.filter(
        (pl.col("season_type") == "REG")
        & pl.col("down").is_not_null()
        & pl.col("play_type").is_in(list(WP_PLAY_TYPES))
        & pl.col("result").is_not_null()
    ).with_columns(
        pl.when(pl.col("result") > 0)
        .then(pl.col("home_team"))
        .when(pl.col("result") < 0)
        .then(pl.col("away_team"))
        .otherwise(pl.lit("TIE"))
        .alias("Winner")
    )


def wp_rows(pbp: pl.DataFrame, keep: Sequence[str] = ("game_id", "season")) -> pl.DataFrame:
    """The WP frame: :func:`wp_source_rows` through ``prepare_wp_data``, plus ``keep``."""
    return prepare_wp_data(wp_source_rows(pbp), keep=keep)


def build_frames(pbp_dir: Path, seasons: Iterable[int]) -> Dict[str, pl.DataFrame]:
    """``{"fd": ..., "wp": ...}`` for ``seasons``, built one season at a time and stacked.

    Both builders are row-local (``prepare_wp_data``'s first-defteam join is per game), so this equals
    the pipeline's stack-then-build without holding ~30 seasons of 370 columns in memory.
    """
    parts: Dict[str, list] = {"fd": [], "wp": []}
    for s in seasons:
        pbp = read_season(pbp_path(pbp_dir, s))
        parts["fd"].append(fd_rows(pbp))
        parts["wp"].append(wp_rows(pbp))
        del pbp
    return {m: pl.concat(v, how="diagonal_relaxed") for m, v in parts.items()}


def p_first_down(probs: np.ndarray, ydstogo: np.ndarray) -> np.ndarray:
    """P(gain >= ydstogo) from the 76-class yards distribution."""
    return (probs * (GAINS[None, :] >= np.asarray(ydstogo)[:, None])).sum(axis=1)


def first_down_event(labels: np.ndarray, ydstogo: np.ndarray) -> np.ndarray:
    """1.0 where the realised gain (label minus the offset) reaches ``ydstogo``."""
    return ((np.asarray(labels) - FD_LABEL_OFFSET) >= np.asarray(ydstogo)).astype(float)


def _bins(p: np.ndarray) -> np.ndarray:
    return np.round(np.asarray(p, dtype=float) / CAL_BIN).astype(np.int64)


def _cal_err_from(n: np.ndarray, ev: np.ndarray) -> float:
    ok = n > 0
    rate = ev[ok] / n[ok]
    centres = np.nonzero(ok)[0] * CAL_BIN
    return float((n[ok] * np.abs(centres - rate)).sum() / n.sum())


def cal_err(p: np.ndarray, y: np.ndarray) -> float:
    """Play-weighted mean |bin - event rate| over 0.05-wide bins of the predicted rate."""
    b = _bins(p)
    return _cal_err_from(np.bincount(b).astype(float), np.bincount(b, weights=np.asarray(y, float)))


def paired(
    y, p, q, games, *, n_boot: int = N_BOOT, seed: int = SEED, upper_pct: float = UPPER_PCT
) -> dict:
    """Game-clustered percentile bootstrap of Brier(p) - Brier(q) and cal_err(p) - cal_err(q).

    Each draw resamples games with replacement (``rng.integers(0, n_games, n_games)``, as
    cfbfastR-cfb-data's ``rebuild_gate.paired``) and weights every game's rows by how often it was
    drawn. The statistics are sums over rows, so this equals concatenating the drawn games' rows; it
    is computed from per-game totals instead, which keeps 2,000 draws over ~100,000 rows fast.
    """
    y, p, q = (np.asarray(a, dtype=float) for a in (y, p, q))
    _, g = np.unique(np.asarray(games), return_inverse=True)
    n_g = int(g.max()) + 1
    nb = int(max(_bins(p).max(), _bins(q).max())) + 1
    d = (p - y) ** 2 - (q - y) ** 2
    rows_g = np.bincount(g, minlength=n_g).astype(float)
    d_g = np.bincount(g, weights=d, minlength=n_g)

    def per_game(x):  # (n_g, nb) row counts and event sums per game and bin
        idx = g * nb + _bins(x)
        cnt = np.bincount(idx, minlength=n_g * nb).reshape(n_g, nb).astype(float)
        ev = np.bincount(idx, weights=y, minlength=n_g * nb).reshape(n_g, nb)
        return cnt, ev

    pc, pe = per_game(p)
    qc, qe = per_game(q)
    rng = np.random.default_rng(seed)
    bd, bc = np.empty(n_boot), np.empty(n_boot)
    for i in range(n_boot):
        w = np.bincount(rng.integers(0, n_g, n_g), minlength=n_g).astype(float)
        bd[i] = (w @ d_g) / (w @ rows_g)
        bc[i] = _cal_err_from(w @ pc, w @ pe) - _cal_err_from(w @ qc, w @ qe)
    return {
        "brier_diff": float(d.mean()),
        "brier_diff_lo": float(np.percentile(bd, 100 - upper_pct)),
        "brier_diff_hi": float(np.percentile(bd, upper_pct)),
        "cal_err_diff": cal_err(p, y) - cal_err(q, y),
        "cal_err_diff_lo": float(np.percentile(bc, 100 - upper_pct)),
        "cal_err_diff_hi": float(np.percentile(bc, upper_pct)),
    }


def decide(pair: dict) -> bool:
    """R1's rule: non-inferior to the shipped booster on Brier (margin 0.0005) and calibration (0.005)."""
    return pair["brier_diff_hi"] < BRIER_MARGIN and pair["cal_err_diff_hi"] < CAL_MARGIN


def _inputs(pbp_dir: Path, shipped: Dict[str, Path], prereg: Path) -> Dict[str, str]:
    got = {f"pbp_{s}": sha256(pbp_path(pbp_dir, s)) for s in sorted(PBP_SHA256)}
    got |= {f"shipped_{m}": sha256(p) for m, p in shipped.items()}
    got["prereg"] = text_sha256(prereg)
    return got


def _expected() -> Dict[str, str]:
    exp = {f"pbp_{s}": v for s, v in sorted(PBP_SHA256.items())}
    exp |= {f"shipped_{m}": v for m, v in SHIPPED_SHA256.items()}
    exp["prereg"] = PREREG_SHA256
    return exp


def _code_commit() -> dict:
    """The checkout the look ran from: HEAD and whether the gate's own files were edited past it."""
    import subprocess

    root = Path(__file__).resolve().parents[3]
    try:
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        dirty = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "status",
                "--porcelain",
                "--",
                "python/model_training/decision_models",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return {"head": None, "decision_models_dirty": None}
    return {"head": head.stdout.strip(), "decision_models_dirty": bool(dirty.stdout.strip())}


def _log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}] {msg}", flush=True)


def _write(path: Path, record: dict) -> None:
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")


def _claim(path: Path, record: dict) -> bool:
    """Create the gate record exclusively (``O_EXCL``): ``False`` when another run already holds it.

    The ``exists()`` check before hashing the inputs is only a fast refusal; two runs that both pass it
    race here, and exactly one creates the file.
    """
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, indent=2) + "\n")
    except FileExistsError:
        print(f"{path} was claimed by another run")
        return False
    return True


def _score(
    model: str, booster: xgb.Booster, frame: pl.DataFrame
) -> Tuple[np.ndarray, np.ndarray, dict]:
    """``(p, event, stats)`` of one arm on one model's holdout frame."""
    if model == "fd":
        X = frame.select(FD_FEATURES).to_numpy()
        probs = booster.predict(xgb.DMatrix(X, feature_names=FD_FEATURES)).reshape(
            -1, FD_NUM_CLASSES
        )
        ytg = frame["ydstogo"].to_numpy()
        labels = frame["label"].to_numpy()
        p, event = p_first_down(probs, ytg), first_down_event(labels, ytg)
        logloss = float(-np.mean(np.log(np.clip(probs[np.arange(len(labels)), labels], 1e-15, 1))))
    else:
        X = frame.select(WP_FEATURES).to_numpy()
        p = booster.predict(xgb.DMatrix(X, feature_names=WP_FEATURES)).astype(np.float64)
        event = frame["label"].to_numpy().astype(float)
        pc = np.clip(
            p, 1e-15, 1 - 1e-15
        )  # in float64: float32 rounds 1 - 1e-15 to 1 and log(0) is infinite
        logloss = float(-np.mean(event * np.log(pc) + (1 - event) * np.log(1 - pc)))
    stats = {
        "brier": float(np.mean((p - event) ** 2)),
        "cal_err": cal_err(p, event),
        "logloss": logloss,
        "mean_p": float(np.mean(p)),
    }
    return p, event, stats


def _fit_and_save(model: str, train: pl.DataFrame, artifact_dir: Path) -> Tuple[xgb.Booster, str]:
    """Fit R1 with the pipeline's trainer and save it with a card naming the registration."""
    from model_training.play_level.model_card import write_model_card

    fit, features, params = (
        (train_fd, FD_FEATURES, FD_HYPERPARAMS)
        if model == "fd"
        else (train_wp, WP_FEATURES, WP_HYPERPARAMS)
    )
    booster = fit(train.select([*features, "label"]))
    path = artifact_dir / MODEL_FILES[model]
    booster.save_model(str(path))
    write_model_card(
        path,
        model_type=model,
        features=features,
        label="label",
        seasons=TRAIN_SEASONS,
        n_rows=train.height,
        hyperparams=dict(params),
        source="nflverse pbp (sha256-pinned), registration R1",
        extra={
            # the WP always fits on CPU (train_wp refuses a GPU); fd follows NFL_XGB_DEVICE
            "xgb_device": "cpu" if model == "wp" else xgb_device(),
            "training_seasons_list": list(TRAIN_SEASONS),
            "excluded_seasons": list(HOLDOUT_SEASONS),
            "prereg": f"models/fourth_down/{PREREG}",
            "gate": f"models/fourth_down/{GATE}",
        },
    )
    return booster, sha256(path)


def run(
    pbp_dir: Path, shipped_fd: Path, shipped_wp: Path, out_dir: Path, artifact_dir: Path
) -> int:
    """The registered look: 0 when both refits pass, 3 when either does not, 2 when refused."""
    out_dir, artifact_dir = Path(out_dir), Path(artifact_dir)
    gate = out_dir / GATE
    if gate.exists():
        print(f"{gate} exists: R1 has run; another refit needs a new pre-registration")
        return 2
    shipped = {"fd": Path(shipped_fd), "wp": Path(shipped_wp)}
    got, exp = _inputs(Path(pbp_dir), shipped, out_dir / PREREG), _expected()
    if got != exp:
        print(
            "inputs differ from the R1 pre-registration:",
            sorted(k for k in exp if got.get(k) != exp[k]),
        )
        return 2
    # a refit is saved into artifact_dir before arm A is loaded: it must not land on a shipped input
    clash = sorted(
        m
        for m, path in shipped.items()
        if (artifact_dir / MODEL_FILES[m]).resolve() == path.resolve()
    )
    if clash:
        print(
            f"--artifact-dir would overwrite the shipped booster(s) {clash}: choose another directory"
        )
        return 2
    code = _code_commit()
    # claim the one look before reading the holdout: a run that dies part-way leaves this record, and the
    # guard above refuses a second attempt (an interrupted look is still a look)
    started = {
        "prereg": PREREG,
        "status": "started",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "inputs_sha256": got,
        "code": code,
    }
    if not _claim(gate, started):
        return 2

    _log("look claimed; reading the holdout")
    hold = build_frames(Path(pbp_dir), HOLDOUT_SEASONS)
    record: dict = {
        "prereg": PREREG,
        "status": "complete",
        "rule": f"per model, non-inferiority vs the shipped booster: upper {UPPER_PCT} pct of mean(Brier_R1 - Brier_A) "
        f"< {BRIER_MARGIN} and of (cal_err_R1 - cal_err_A) < {CAL_MARGIN}; game-clustered bootstrap "
        f"B={N_BOOT}, seed {SEED}",
        "inputs_sha256": got,
        "code": code,
        "started_utc": json.loads(gate.read_text(encoding="utf-8"))["started_utc"],
        "train_seasons": list(TRAIN_SEASONS),
        "holdout_seasons": list(HOLDOUT_SEASONS),
        "models": {},
        "run_utc": datetime.now(timezone.utc).isoformat(),
    }
    floors_ok = {}
    for m, frame in hold.items():
        n_games = int(frame["game_id"].n_unique())
        min_rows, min_games = FLOORS[m]
        floors_ok[m] = frame.height >= min_rows and n_games >= min_games
        record["models"][m] = {
            "n_plays": frame.height,
            "n_games": n_games,
            "below_floor": not floors_ok[m],
        }
        if frame["label"].null_count():
            raise ValueError(f"{m} holdout has {frame['label'].null_count()} null labels")

    _log(
        f"holdout rows: fd {hold['fd'].height:,}, wp {hold['wp'].height:,}; reading the training seasons"
    )
    train = build_frames(Path(pbp_dir), TRAIN_SEASONS)
    for m in ("fd", "wp"):
        hold_games = set(hold[m]["game_id"].unique().to_list())
        leaked = train[m].filter(pl.col("game_id").is_in(list(hold_games))).height
        leaked_seasons = sorted(set(train[m]["season"].unique().to_list()) & set(HOLDOUT_SEASONS))
        assert leaked == 0 and not leaked_seasons, f"{m}: {leaked} training rows are holdout games"
        if train[m]["label"].null_count():
            raise ValueError(f"{m} training frame has {train[m]['label'].null_count()} null labels")

    artifact_dir.mkdir(parents=True, exist_ok=True)
    passed_all = True
    for m in ("fd", "wp"):
        _log(f"{m}: fitting R1 on {train[m].height:,} rows")
        r1, r1_sha = _fit_and_save(m, train[m], artifact_dir)
        _log(f"{m}: R1 saved, sha256 {r1_sha[:12]}; scoring both arms")
        a = xgb.Booster()
        a.load_model(str(shipped[m]))
        p_a, event, stats_a = _score(m, a, hold[m])
        p_r, _, stats_r = _score(m, r1, hold[m])
        pair = paired(event, p_r, p_a, hold[m]["game_id"].to_numpy())
        passed = floors_ok[m] and decide(pair)
        passed_all &= passed
        record["models"][m] |= {
            "event_rate": float(event.mean()),
            "n_training_rows": train[m].height,
            "arms": {
                "A": {"sha256": SHIPPED_SHA256[m], **stats_a},
                "R1": {"sha256": r1_sha, **stats_r},
            },
            "paired": {"R1-A": pair},
            "passed": passed,
        }
    record["passed"] = passed_all
    _write(gate, record)
    print(
        json.dumps(
            {m: {k: v for k, v in r.items() if k != "arms"} for m, r in record["models"].items()},
            indent=2,
        )
    )
    return 0 if passed_all else 3


# --- registration R2 (PREREG_wp_refit_r2.md): the R1 WP candidate against the shipped WP on 2026 -------------
PREREG_R2 = "PREREG_wp_refit_r2.md"
#: sha256 of PREREG_wp_refit_r2.md as committed (2a04d24b), LF line endings.
PREREG_R2_SHA256 = "b1f617825bdddc8a4cfb53f4ac60a68c008d0cb1452c3f3cecfcaadb2c4935c8"
GATE_R2 = "wp_refit_r2.gate.json"
GAMES_R2 = "wp_refit_r2_games.json"
GAMES_R2_SHA256 = "e5611cf0c73c45c6f394d56bcfb306407dbc3732c8624f744553867ae399d7db"
PBP_2026_SHA256 = "5421e13e5396cceea5cb28b196f4e34d17bfdab53382460f627fc7fd551f6b27"
#: the R1 WP candidate (fd_wp_refit_r1.gate.json models.wp.arms.R1.sha256), scored as fit
R1_WP_SHA256 = "912dacb9d8c106faac271d600c42d8dc08014561599ee3ed0fc7b66c4b9de21c"


def _expected_r2() -> Dict[str, str]:
    return {
        "pbp_2026": PBP_2026_SHA256,
        "games": GAMES_R2_SHA256,
        "shipped_wp": SHIPPED_SHA256["wp"],
        "candidate_wp": R1_WP_SHA256,
        "prereg": PREREG_R2_SHA256,
    }


def _inputs_r2(
    pbp_2026: Path, shipped_wp: Path, candidate_wp: Path, out_dir: Path
) -> Dict[str, str]:
    return {
        "pbp_2026": sha256(pbp_2026),
        "games": sha256(out_dir / GAMES_R2),
        "shipped_wp": sha256(shipped_wp),
        "candidate_wp": sha256(candidate_wp),
        "prereg": text_sha256(out_dir / PREREG_R2),
    }


def run_r2(pbp_2026: Path, shipped_wp: Path, candidate_wp: Path, out_dir: Path) -> int:
    """R2's one look: 0 when the R1 WP candidate passes on the frozen 2026 games, 3 when not, 2 when refused."""
    out_dir = Path(out_dir)
    gate = out_dir / GATE_R2
    if gate.exists():
        print(f"{gate} exists: R2 has run; another look needs a new pre-registration")
        return 2
    got, exp = (
        _inputs_r2(Path(pbp_2026), Path(shipped_wp), Path(candidate_wp), out_dir),
        _expected_r2(),
    )
    if got != exp:
        print(
            "inputs differ from the R2 pre-registration:",
            sorted(k for k in exp if got.get(k) != exp[k]),
        )
        return 2
    code = _code_commit()
    started = {
        "prereg": PREREG_R2,
        "status": "started",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "inputs_sha256": got,
        "code": code,
    }
    if not _claim(gate, started):
        return 2
    _log("R2 look claimed; scoring the frozen 2026 games")

    games = json.loads((out_dir / GAMES_R2).read_text(encoding="utf-8"))["game_ids"]
    pbp = read_season(Path(pbp_2026)).filter(pl.col("game_id").is_in(games))
    frame = wp_rows(pbp, keep=("game_id", "season", "week"))
    if frame["label"].null_count():
        raise ValueError(f"R2 frame has {frame['label'].null_count()} null labels")
    ties = set(pbp.filter(pl.col("result") == 0)["game_id"].unique().to_list())
    missing = sorted(set(games) - ties - set(frame["game_id"].unique().to_list()))
    boosters = {}
    for arm, path in (("A", shipped_wp), ("R1", candidate_wp)):
        boosters[arm] = xgb.Booster()
        boosters[arm].load_model(str(path))
    p_a, event, stats_a = _score("wp", boosters["A"], frame)
    p_r, _, stats_r = _score("wp", boosters["R1"], frame)
    pair = paired(event, p_r, p_a, frame["game_id"].to_numpy())
    passed = not missing and decide(pair)
    record = {
        "prereg": PREREG_R2,
        "status": "complete",
        "rule": f"non-inferiority vs the shipped WP: upper {UPPER_PCT} pct of mean(Brier_R1 - Brier_A) < {BRIER_MARGIN} "
        f"and of (cal_err_R1 - cal_err_A) < {CAL_MARGIN}; game-clustered bootstrap B={N_BOOT}, seed {SEED}",
        "inputs_sha256": got,
        "code": code,
        "started_utc": json.loads(gate.read_text(encoding="utf-8"))["started_utc"],
        "run_utc": datetime.now(timezone.utc).isoformat(),
        "n_games_frozen": len(games),
        "n_ties": len(ties),
        "missing_games": missing,
        "n_plays": frame.height,
        "n_games": int(frame["game_id"].n_unique()),
        "plays_by_week": {
            str(k): v for k, v in frame.group_by("week").len().sort("week").iter_rows()
        },
        "event_rate": float(event.mean()),
        "arms": {
            "A": {"sha256": SHIPPED_SHA256["wp"], **stats_a},
            "R1": {"sha256": R1_WP_SHA256, **stats_r},
        },
        "paired": {"R1-A": pair},
        "passed": passed,
    }
    _write(gate, record)
    print(
        json.dumps(
            {k: record[k] for k in ("n_plays", "n_games", "missing_games", "paired", "passed")},
            indent=2,
        )
    )
    return 0 if passed else 3


def main(argv=None) -> int:
    root = Path(__file__).resolve().parents[3]
    ap = argparse.ArgumentParser(prog="refit_gate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser(
        "run", help="R1: refit fd and the decision WP, gate each once on non-inferiority"
    )
    r.add_argument(
        "--pbp-dir",
        type=Path,
        required=True,
        help="the 27 pinned play_by_play_{season}.parquet files",
    )
    r.add_argument("--shipped-fd", type=Path, required=True)
    r.add_argument("--shipped-wp", type=Path, required=True)
    r.add_argument("--out-dir", type=Path, default=root / "models" / "fourth_down")
    r.add_argument(
        "--artifact-dir",
        type=Path,
        required=True,
        help="where the refits and their cards are written",
    )
    r2 = sub.add_parser(
        "wp-r2",
        help="R2: score the R1 WP candidate against the shipped WP on the frozen 2026 games, once",
    )
    r2.add_argument(
        "--pbp-2026", type=Path, required=True, help="the pinned play_by_play_2026.parquet"
    )
    r2.add_argument("--shipped-wp", type=Path, required=True)
    r2.add_argument(
        "--candidate-wp", type=Path, required=True, help="the R1 WP candidate (912dacb9...)"
    )
    r2.add_argument("--out-dir", type=Path, default=root / "models" / "fourth_down")
    a = ap.parse_args(argv)
    if a.cmd == "wp-r2":
        return run_r2(a.pbp_2026, a.shipped_wp, a.candidate_wp, a.out_dir)
    return run(a.pbp_dir, a.shipped_fd, a.shipped_wp, a.out_dir, a.artifact_dir)


if __name__ == "__main__":
    sys.exit(main())
