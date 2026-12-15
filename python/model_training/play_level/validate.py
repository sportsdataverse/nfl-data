"""Parity gate for NFL EP/WP models.

Compares EP predictions against nflfastR's pre-#618 ``ep``, pinned in
``models/oracles/nflverse_ep_pre618.parquet`` and joined to the live nflverse PBP
(see :data:`EP_ORACLE_PIN`), and WP predictions against game outcomes.

Gate criteria (from HANDOFF.md):
    - EP: Pearson r ≥ 0.98, MAE ≤ 0.06 and |bias| ≤ 0.02 against the pinned ``ep``, in every gated season alone
      (≥ 35,000 plays each) and pooled over them (≥ 50,000 plays). The gated seasons default to
      :data:`constants.EP_GATE_SEASONS` (2022-2025) and must lie outside the training seasons of the booster's
      card, whose ``booster_sha256`` must match the booster. Every gated season is era4, so one season per era
      (:data:`constants.EP_ERA_SEASONS`, inside the training window) must also hold r ≥ 0.98, MAE ≤ 0.08 and
      |bias| ≤ 0.03. Never lower these to make a model pass; a ceiling moves only on a documented re-derivation
      from observed values.
    - WP: Brier score ≤ 0.20 on the gated seasons' plays (the WP boosters train on 1999-2025, so this is an
      in-sample check, not a holdout)
    - Feature names in saved model == EP_FEATURES / WP_SPREAD_FEATURES

Usage::

    uv run python -m model_training.play_level validate \\
        --ep-model models/ep_model.ubj \\
        --wp-model models/wp_spread.ubj

The booster sdv-py bundled on 2026-10-27 trained on 1999-2025, so this gate refuses it (its card would put the
gated seasons in-sample); scored anyway, every held-out season misses the bias floor (+0.048 to +0.051; see
``models/oracles/README.md``). The 1999-2019 refit (``models/ep/ep_refit_r1.gate.json``) passes each season.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import polars as pl

from .constants import (
    EP_CLASS_ORDER,
    EP_ERA_SEASONS,
    EP_FEATURES,
    EP_GATE_SEASONS,
    EP_LABEL_TO_SCORE,
    EP_ROOF_MAPPING,
    WP_SPREAD_FEATURES,
)

#: EP level ceilings and the play floors. Pearson r ignores a shift or a rescale, so the gate also bounds the
#: error. Each ceiling is the worst held-out season of the 1999-2019 refit rounded up to the next 0.01: MAE 0.0517 and
#: bias -0.0138 (2024), against the pin on 2022-2025, 165,790 plays (2026-12-15, ``models/ep/ep_refit_r1.gate.json``).
#: The ceilings they replace (MAE 0.10, |bias| 0.03) came the same way from the 1999-2025 refit's pooled, in-sample
#: MAE 0.0904 and bias +0.0288 (2026-10-27); every season from 2019 on failed them alone (bias +0.048 to +0.053), so
#: the gate holds each season to the ceilings and scores only seasons outside the training window
#: (:data:`EP_GATE_SEASONS`).
EP_MAE_THRESHOLD = 0.06
EP_BIAS_THRESHOLD = 0.02
#: Ceilings for the era seasons (:data:`EP_ERA_SEASONS`), which keep eras 0-3 gated: the refit's worst era season
#: rounded up the same way, 1999 at MAE 0.0711 and bias -0.0201 (2026-12-15). Neither is looser than the 0.10 / 0.03
#: every season was held to before.
EP_ERA_MAE_THRESHOLD = 0.08
EP_ERA_BIAS_THRESHOLD = 0.03
EP_MIN_PLAYS = 50_000
#: Fewest plays one gated season may have. The smallest seen is 39,099 (1999) and the smallest held-out 40,778 (2025),
#: so a short file (a truncated download) fails instead of gating a season on a few hundred plays.
EP_MIN_SEASON_PLAYS = 35_000

_ORACLE_DIR = Path(__file__).resolve().parents[3] / "models" / "oracles"

#: The EP oracle is pinned, not read from the live download. nflfastR #618 (merged 2026-11-16) values a score net of
#: the next possession's expected points, and #644 rebuilt its EP model; nflverse republished every season with both.
#: On 2016/2024/2025 the live ``ep`` moved on 99.5% of rows (2025: MAE 0.45, mean -0.39) and the class probabilities
#: on 89%, so no unaffected partition is left to assert, and E[points] over the new class probabilities still misses
#: the MAE floor (0.115) because they come from a different model. This model's labels (7/3/2 points) and the floors
#: above follow the pre-#618 definition, so the gate scores against ``(game_id, play_id, ep)`` from the 2026-06-17
#: nflverse download (provenance: ``models/oracles/README.md``). Features still come from the live download.
EP_ORACLE_PIN = _ORACLE_DIR / "nflverse_ep_pre618.parquet"
EP_ORACLE_PIN_SHA256 = "ad6ba793242f9893ec9fd81496f2b3a728dea5d4e654b37722593851db3eb9dc"
#: Least share of the live gate rows that must find a pinned ``ep``; measured 100.00% on 2016/2024/2025 (2026-12-14).
EP_ORACLE_MIN_MATCH = 0.99
_EP_ORACLE_KEYS = ["game_id", "play_id"]

# Point values indexed by class order (TD=7, Opp_TD=-7, FG=3, Safety=2, …, No_Score=0)
_EP_POINT_VALUES: np.ndarray = np.array(
    [EP_LABEL_TO_SCORE[cls] for cls in EP_CLASS_ORDER], dtype=np.float64
)


# ---------------------------------------------------------------------------
# Thin wrappers — monkeypatchable in tests
# ---------------------------------------------------------------------------

def _load_model(path: Path):
    """Load an XGBoost Booster from a .ubj file."""
    from xgboost import Booster
    b = Booster()
    b.load_model(str(path))
    return b


def _load_pbp_for_validation(
    seasons: List[int],
    data_dir: Path,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Return (ep_frame, wp_frame) filtered to plays with reference values."""
    from .features import _add_receive_2h_ko, _add_wp_aux, make_model_mutations
    from .ingest import load_local_pbp
    from .label import compute_winner

    df = load_local_pbp(seasons, data_dir=data_dir)
    df = make_model_mutations(df, nflfastr_roof=True)  # the EP frame's mapping; WP has no roof feature

    ep_df = _ep_oracle_frame(df, seasons)

    # WP frame: regulation plays with non-null wp reference and outcome label.
    # compute_winner adds the `wp_label` (posteam-won 0/1) column the gate scores
    # against — the training path computes it too; validation must mirror that.
    wp_df = df.filter(
        pl.col("qtr") <= 4
    )
    wp_df = _add_wp_aux(wp_df)
    wp_df = _add_receive_2h_ko(wp_df)
    wp_df = compute_winner(wp_df)
    wp_df = wp_df.filter(
        pl.col("wp").is_not_null()
        & pl.col("wp_label").is_not_null()
    ).select([*WP_SPREAD_FEATURES, "wp", pl.col("wp_label").alias("label")])

    return ep_df, wp_df


def _read_ep_oracle_pin() -> pl.DataFrame:
    """Read :data:`EP_ORACLE_PIN`, refusing a file whose sha256 is not :data:`EP_ORACLE_PIN_SHA256`."""
    import hashlib
    import io

    raw = EP_ORACLE_PIN.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != EP_ORACLE_PIN_SHA256:
        raise ValueError(f"{EP_ORACLE_PIN.name} sha256 {digest} != pinned {EP_ORACLE_PIN_SHA256}; the EP oracle moved")
    return pl.read_parquet(io.BytesIO(raw))


def _ep_oracle_frame(df: pl.DataFrame, seasons: List[int]) -> pl.DataFrame:
    """The EP gate frame: live features joined to the pinned pre-#618 ``ep`` (see :data:`EP_ORACLE_PIN`).

    Rows are the EP model's domain: scrimmage plays with a valid down and non-null yardline/timeouts. This matches
    nflfastR's cal_data filter (MODELS.R requires non-null yardline + timeouts) and excludes kickoffs/PATs
    (down == NA), which nflfastR does NOT score with the raw model: it substitutes features (yardline=75/80,
    down1=1) at inference (helper_add_ep_wp.R). The live ``ep`` is kept as ``ep_live`` so the gate can report how
    far the upstream column has drifted from the pin; it is never scored.

    Args:
        df: Live nflverse PBP after ``make_model_mutations``, with ``game_id`` and ``play_id``.
        seasons: Seasons being validated; each must be in the pin.

    Returns:
        ``[*EP_FEATURES, "ep", "ep_live", "season"]`` where ``ep`` is the pinned oracle value.

    Raises:
        ValueError: A season is not pinned, the key dtypes differ, or fewer than :data:`EP_ORACLE_MIN_MATCH` of the
            live domain rows find a pinned ``ep``.
    """
    pin = _read_ep_oracle_pin()
    missing = sorted(set(seasons) - set(pin["season"].unique().to_list()))
    if missing:
        raise ValueError(
            f"no pre-#618 EP oracle pinned for {missing}: nflverse's ep for those seasons nets the next possession "
            f"(nflfastR #618) and cannot gate this model; pinned seasons are {sorted(pin['season'].unique())}"
        )
    for key in _EP_ORACLE_KEYS:
        if df.schema[key] != pin.schema[key]:
            raise ValueError(f"EP oracle key {key!r}: live {df.schema[key]} vs pin {pin.schema[key]}")
    # The domain is the EP features' alone: the live ep is diagnostic, so a null there must not drop a row (1 of
    # 39,100 in 1999, none in 2012 or 2025); rows the pin lacks still count against the match rate.
    domain = df.filter(
        pl.col("yardline_100").is_not_null()
        & pl.col("posteam_timeouts_remaining").is_not_null()
        & pl.col("defteam_timeouts_remaining").is_not_null()
        & ((pl.col("down1") + pl.col("down2") + pl.col("down3") + pl.col("down4")) == 1)
    ).rename({"ep": "ep_live"})
    joined = domain.join(pin.select(*_EP_ORACLE_KEYS, "ep"), on=_EP_ORACLE_KEYS, how="left")
    matched = joined.filter(pl.col("ep").is_not_null())
    rate = matched.height / domain.height if domain.height else 0.0
    if rate < EP_ORACLE_MIN_MATCH:
        raise ValueError(
            f"only {rate:.2%} of {domain.height:,} live EP rows found a pinned ep (floor {EP_ORACLE_MIN_MATCH:.0%}); "
            "the nflverse keys changed or the pin is incomplete"
        )
    return matched.select([*EP_FEATURES, "ep", "ep_live", "season"])


def build_ep_oracle_pin(seasons: List[int], source_dir: Path, *, out: Path) -> str:
    """Write the pinned EP oracle from pre-#618 nflverse PBP and return its sha256.

    Run once, from a download made before nflfastR #618 (2026-11-16); a later download carries the new ``ep``.

    Args:
        seasons: Seasons to pin.
        source_dir: Directory of ``pbp_{season}.parquet`` nflverse downloads.
        out: Output parquet; no default, so a stray run cannot overwrite the committed pin.

    Returns:
        sha256 of the written file, to store in :data:`EP_ORACLE_PIN_SHA256`.
    """
    import hashlib

    frames = [
        pl.read_parquet(Path(source_dir) / f"pbp_{s}.parquet", columns=["season", *_EP_ORACLE_KEYS, "ep"])
        for s in seasons
    ]
    pin = pl.concat(frames).filter(pl.col("ep").is_not_null()).sort(_EP_ORACLE_KEYS)
    pin.write_parquet(out, compression="zstd", compression_level=19, statistics=False)
    return hashlib.sha256(Path(out).read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------

def pearson_correlation(x: np.ndarray, y: np.ndarray) -> float:
    """Compute Pearson r between two 1-D arrays.

    Args:
        x: First array.
        y: Second array (same length).

    Returns:
        Pearson correlation coefficient in [-1, 1].
    """
    xm, ym = x - x.mean(), y - y.mean()
    denom = np.sqrt((xm ** 2).sum() * (ym ** 2).sum())
    if denom == 0.0:
        return 0.0
    return float((xm * ym).sum() / denom)


def brier_score(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Mean squared error between binary outcomes and predicted probabilities.

    Args:
        y_true: Binary outcomes (0 / 1).
        y_pred: Predicted probabilities in [0, 1].

    Returns:
        Brier score in [0, 1]; lower is better.
    """
    return float(np.mean((y_pred - y_true) ** 2))


def _ep_expected_points(probs: np.ndarray) -> np.ndarray:
    """Convert (N, 7) class-probability matrix to expected-points scalar.

    Mirrors nflfastR's ``predict_ep()``: EP = sum_k(p_k * score_k), then
    clamp to [-10, 10].

    Args:
        probs: Array of shape (N, 7) from ``xgb_model.predict(DMatrix)``.

    Returns:
        1-D array of shape (N,) with EP values in [-10, 10].
    """
    ep = probs @ _EP_POINT_VALUES
    return np.clip(ep, -10.0, 10.0)


# ---------------------------------------------------------------------------
# Model validators
# ---------------------------------------------------------------------------

def validate_ep(
    model,
    df: pl.DataFrame,
    *,
    correlation_threshold: float = 0.98,
    mae_threshold: float = EP_MAE_THRESHOLD,
    bias_threshold: float = EP_BIAS_THRESHOLD,
    min_plays: int = EP_MIN_PLAYS,
) -> Dict[str, Any]:
    """Validate EP model predictions against nflfastR reference ``ep`` column.

    Args:
        model: Trained XGBoost Booster with ``EP_FEATURES`` feature names.
        df: Frame with ``EP_FEATURES`` columns + ``ep`` (nflfastR reference values).
        correlation_threshold: Minimum Pearson r to pass the gate (default 0.98).
        mae_threshold: Maximum mean |EP - nflfastR ep| (:data:`EP_MAE_THRESHOLD`).
        bias_threshold: Maximum |mean(EP - nflfastR ep)| (:data:`EP_BIAS_THRESHOLD`).
        min_plays: Fewest compared plays the gate accepts (:data:`EP_MIN_PLAYS`).

    Returns:
        Dict with keys ``correlation``, ``mae``, ``bias``, ``gate_pass``, ``n_plays``, and ``live_ep`` when ``df``
        carries ``ep_live`` (the live nflverse column: rows moved off the pin, mean shift, and this model's MAE and
        bias against it; reported, never gated).
    """
    from xgboost import DMatrix

    X = df.select(EP_FEATURES).to_numpy()
    dmat = DMatrix(X, feature_names=EP_FEATURES)
    probs = model.predict(dmat)
    if probs.ndim == 1:
        # reshape (N*7,) → (N,7) if XGBoost returns flat output
        probs = probs.reshape(-1, len(EP_CLASS_ORDER))

    our_ep = _ep_expected_points(probs)
    ref_ep = np.array(df["ep"].to_list(), dtype=np.float64)
    r = pearson_correlation(our_ep, ref_ep)
    mae = float(np.abs(our_ep - ref_ep).mean()) if len(df) else float("nan")
    bias = float((our_ep - ref_ep).mean()) if len(df) else float("nan")

    result = {
        "correlation": r,
        "mae": mae,
        "bias": bias,
        "gate_pass": bool(
            len(df) >= min_plays and r >= correlation_threshold and mae <= mae_threshold and abs(bias) <= bias_threshold
        ),
        "n_plays": len(df),
    }
    if "ep_live" in df.columns and len(df):
        # Reported, never gated: the rows where the live nflverse ep left the pin (#618 and later), and how this
        # model would score against the live column.
        live = np.array(df["ep_live"].to_list(), dtype=np.float64)  # null -> nan
        has = ~np.isnan(live)
        live, pin_ep, ours = live[has], ref_ep[has], our_ep[has]
        result["live_ep"] = {
            "n_moved": int((np.abs(live - pin_ep) > 1e-6).sum()),
            "n_null": int((~has).sum()),
            "live_minus_pin_mean": float((live - pin_ep).mean()) if has.any() else float("nan"),
            "mae": float(np.abs(ours - live).mean()) if has.any() else float("nan"),
            "bias": float((ours - live).mean()) if has.any() else float("nan"),
        }
    return result


def check_ep_roof_mapping(ep_model_path: Path) -> None:
    """Refuse an EP booster whose card does not record :data:`EP_ROOF_MAPPING`.

    The gate's frame scores EP with nflfastR's roof one-hots; a booster trained on the legacy mapping (closed = dome)
    would be fed a state it never saw on every closed or open roof, ~10% of plays, and could still clear r 0.98. A
    booster without a card (or a card without the key) predates the mapping and is refused too.
    """
    import json

    card = Path(ep_model_path).with_suffix(".json")
    mapping = json.loads(card.read_text(encoding="utf-8")).get("roof_mapping") if card.exists() else None
    if mapping != EP_ROOF_MAPPING:
        raise ValueError(
            f"{Path(ep_model_path).name} records roof_mapping={mapping!r} (card {card.name}); the EP gate and sdv-py "
            f"score EP with {EP_ROOF_MAPPING!r}. Retrain it with model_training.play_level, which writes the card."
        )


def check_ep_holdout(ep_model_path: Path, seasons: List[int]) -> None:
    """Refuse to gate ``seasons`` that the EP booster trained on, per its card's ``training_seasons`` range.

    The card records the inclusive ``[first, last]`` training season, so a season inside that range counts as
    in-sample even if a run skipped it. A booster without the range is refused: its holdout cannot be shown. So is
    a card whose ``booster_sha256`` is not the booster's: a stale card next to a retrained booster vouches for
    nothing.

    Raises:
        ValueError: The card has no ``training_seasons``, ``seasons`` is empty, a season is in the range, or the
            card's ``booster_sha256`` does not match the booster file.
    """
    import hashlib
    import json

    if not seasons:
        raise ValueError("the EP gate needs at least one season")
    card = Path(ep_model_path).with_suffix(".json")
    meta = json.loads(card.read_text(encoding="utf-8")) if card.exists() else {}
    span = meta.get("training_seasons")
    if not span or len(span) != 2:
        raise ValueError(f"{card.name} records no training_seasons range; the EP gate's holdout cannot be checked")
    inside = sorted(s for s in seasons if span[0] <= s <= span[1])
    if inside:
        raise ValueError(
            f"EP gate seasons {inside} are inside {Path(ep_model_path).name}'s training seasons {span[0]}-{span[1]}; "
            f"gate on held-out seasons (default {EP_GATE_SEASONS})"
        )
    booster = Path(ep_model_path)
    actual = hashlib.sha256(booster.read_bytes()).hexdigest() if booster.is_file() else None
    if actual is None or meta.get("booster_sha256") != actual:
        raise ValueError(
            f"{card.name} records booster_sha256={meta.get('booster_sha256')!r} but {booster.name} hashes to "
            f"{actual!r}; a card that is not this booster's cannot vouch for its training seasons"
        )


def validate_wp(
    model,
    df: pl.DataFrame,
    *,
    brier_threshold: float = 0.20,
) -> Dict[str, Any]:
    """Validate WP model predictions against actual game outcomes.

    Args:
        model: Trained XGBoost Booster with ``WP_SPREAD_FEATURES`` feature names.
        df: Frame with ``WP_SPREAD_FEATURES`` columns + ``label`` (0/1 actual outcome).
        brier_threshold: Maximum Brier score to pass the gate (default 0.20).

    Returns:
        Dict with keys ``brier_score``, ``gate_pass``, ``n_plays``.
    """
    from xgboost import DMatrix

    X = df.select(WP_SPREAD_FEATURES).to_numpy()
    dmat = DMatrix(X, feature_names=WP_SPREAD_FEATURES)
    y_pred = model.predict(dmat)
    y_true = np.array(df["label"].to_list(), dtype=np.float64)
    bs = brier_score(y_true, y_pred)

    return {
        "brier_score": bs,
        "gate_pass": bs <= brier_threshold,
        "n_plays": len(df),
    }


# ---------------------------------------------------------------------------
# Parity gate orchestrator
# ---------------------------------------------------------------------------

def _ep_by_season(model, df: pl.DataFrame, seasons: List[int], r_min: float, mae_max: float, bias_max: float,
                  tag: str = "") -> Dict[int, Dict[str, Any]]:
    """Score each season of ``df`` alone against the given ceilings and the per-season play floor."""
    out: Dict[int, Dict[str, Any]] = {}
    for season in seasons:
        res = validate_ep(
            model, df.filter(pl.col("season") == season), correlation_threshold=r_min,
            mae_threshold=mae_max, bias_threshold=bias_max, min_plays=EP_MIN_SEASON_PLAYS,
        )
        out[season] = res
        print(f"[validate]   EP {season}{tag}: {res['n_plays']:,} plays, r {res['correlation']:.4f}, "
              f"MAE {res['mae']:.4f}, bias {res['bias']:+.4f} → {'pass' if res['gate_pass'] else 'fail'}")
    return out


def ep_gate_ceilings(r_min: float = 0.98) -> Dict[str, float]:
    """The EP gate's floors and ceilings: a card's gate stamp records them, and the bundle wants today's."""
    return {"r_min": r_min, "mae": EP_MAE_THRESHOLD, "bias": EP_BIAS_THRESHOLD, "era_mae": EP_ERA_MAE_THRESHOLD,
            "era_bias": EP_ERA_BIAS_THRESHOLD, "min_plays": EP_MIN_PLAYS, "min_season_plays": EP_MIN_SEASON_PLAYS}


def _gate_row(d: Dict[str, Any]) -> Dict[str, Any]:
    """One EP gate result as the gate record and the card stamp store it."""
    return {"plays": int(d["n_plays"]), "r": round(d["correlation"], 4), "mae": round(d["mae"], 4),
            "bias": round(d["bias"], 4), "pass": bool(d["gate_pass"])}


def run_ep_gate(
    ep_model_path: Path,
    sample_seasons: List[int] | None = None,
    *,
    era_seasons: List[int] | None = None,
    data_dir: Path = Path("data"),
    ep_correlation_threshold: float = 0.98,
) -> Dict[str, Any]:
    """The EP half of :func:`run_parity_gate`, which stage 01 runs on the booster it trains.

    Args:
        ep_model_path: Path to ``ep_model.ubj`` (its card must name the booster's sha256 and training seasons).
        sample_seasons: Held-out seasons (default :data:`EP_GATE_SEASONS`); must include all of them.
        era_seasons: Seasons inside the training window held to :data:`EP_ERA_MAE_THRESHOLD` /
            :data:`EP_ERA_BIAS_THRESHOLD` (default :data:`EP_ERA_SEASONS`); must include all of them.
        data_dir: Directory containing ``pbp_{season}.parquet`` for every season scored.
        ep_correlation_threshold: Gate threshold for EP Pearson r (default 0.98).

    Returns:
        :func:`validate_ep`'s pooled result plus ``pooled_pass``, ``by_season``, ``era``, ``seasons`` and
        ``era_seasons``; ``gate_pass`` needs the pool, every season and every era season to pass.

    Raises:
        ValueError: a season inside the booster's training seasons, a card that is not the booster's, or a
            season list missing any default season.
    """
    sample_seasons = list(EP_GATE_SEASONS if sample_seasons is None else sample_seasons)
    era_seasons = list(EP_ERA_SEASONS if era_seasons is None else era_seasons)
    check_ep_roof_mapping(Path(ep_model_path))
    check_ep_holdout(Path(ep_model_path), sample_seasons)
    # a subset could drop the worst season and turn a FAIL into a PASS; more seasons only add checks
    short = sorted({*EP_GATE_SEASONS} - {*sample_seasons}) + sorted({*EP_ERA_SEASONS} - {*era_seasons})
    if short:
        raise ValueError(f"the EP gate scores every held-out season {EP_GATE_SEASONS} and the era seasons "
                         f"{EP_ERA_SEASONS}; missing {short}")
    ep_model = _load_model(Path(ep_model_path))

    ep_df, _ = _load_pbp_for_validation(sample_seasons, Path(data_dir))

    print(f"[validate] EP: {len(ep_df):,} reference plays from {sample_seasons}")
    ep_result = validate_ep(
        ep_model, ep_df, correlation_threshold=ep_correlation_threshold
    )
    print(f"[validate] EP pooled: correlation = {ep_result['correlation']:.4f} (≥ {ep_correlation_threshold}), "
          f"MAE = {ep_result['mae']:.4f} (≤ {EP_MAE_THRESHOLD}), bias = {ep_result['bias']:+.4f} "
          f"(|·| ≤ {EP_BIAS_THRESHOLD}) → {'pass' if ep_result['gate_pass'] else 'fail'}")
    # Gated: a pooled pass can hide a season that fails alone (see EP_MAE_THRESHOLD).
    by_season = _ep_by_season(ep_model, ep_df, sample_seasons, ep_correlation_threshold, EP_MAE_THRESHOLD,
                              EP_BIAS_THRESHOLD)
    # Gated too: every held-out season is era4, so one season per era keeps eras 0-3 under a gate.
    era_df, _ = _load_pbp_for_validation(era_seasons, Path(data_dir))
    era = _ep_by_season(ep_model, era_df, era_seasons, ep_correlation_threshold, EP_ERA_MAE_THRESHOLD,
                        EP_ERA_BIAS_THRESHOLD, tag=" (era)")
    ep_result["pooled_pass"] = ep_result["gate_pass"]
    ep_result["by_season"] = by_season
    ep_result["era"] = era
    ep_result["gate_pass"] = ep_result["pooled_pass"] and all(
        r["gate_pass"] for r in [*by_season.values(), *era.values()]
    )
    print(f"[validate] EP (pooled, every season, every era season) → {'PASS' if ep_result['gate_pass'] else 'FAIL'}")
    if "live_ep" in ep_result:
        live = ep_result["live_ep"]
        print(f"[validate] EP oracle: pinned pre-#618 ep; the live nflverse ep differs on {live['n_moved']:,} of "
              f"{ep_result['n_plays']:,} rows (mean {live['live_minus_pin_mean']:+.4f}); vs live: MAE "
              f"{live['mae']:.4f}, bias {live['bias']:+.4f} (reported, not gated)")
    ep_result["seasons"], ep_result["era_seasons"] = sample_seasons, era_seasons
    ep_result["r_min"] = ep_correlation_threshold
    return ep_result


def stamp_ep_card(ep_model_path: Path, ep_result: Dict[str, Any]) -> Dict[str, Any]:
    """Write :func:`run_ep_gate`'s verdict into the booster's card as ``gate`` and return it.

    The card already names the booster's sha256, which the bundle checks, so the stamp is this booster's; the
    bundle ships an EP booster only with a ``PASS`` stamp.
    """
    import json

    gate = {
        "verdict": "PASS" if ep_result["gate_pass"] else "FAIL",
        "ceilings": ep_gate_ceilings(ep_result["r_min"]),
        "pooled": _gate_row(ep_result),
        "seasons": {str(s): _gate_row(r) for s, r in ep_result["by_season"].items()},
        "era_seasons": {str(s): _gate_row(r) for s, r in ep_result["era"].items()},
        "oracle_pin_sha256": EP_ORACLE_PIN_SHA256,
    }
    card = Path(ep_model_path).with_suffix(".json")
    meta = json.loads(card.read_text(encoding="utf-8"))
    card.write_text(json.dumps({**meta, "gate": gate}, indent=2) + "\n", encoding="utf-8")
    return gate


def run_parity_gate(
    ep_model_path: Path,
    wp_model_path: Path,
    sample_seasons: List[int] | None = None,
    *,
    era_seasons: List[int] | None = None,
    data_dir: Path = Path("data"),
    ep_correlation_threshold: float = 0.98,
    wp_brier_threshold: float = 0.20,
) -> Dict[str, Any]:
    """Run the full EP + WP parity gate against nflfastR reference values.

    Args:
        ep_model_path: Path to ``ep_model.ubj``.
        wp_model_path: Path to ``wp_spread.ubj``.
        sample_seasons: Held-out seasons (default :data:`EP_GATE_SEASONS`, which it must include); each must be
            outside the EP booster's training seasons.
        era_seasons: Seasons inside the training window (default :data:`EP_ERA_SEASONS`, which it must include);
            see :func:`run_ep_gate`.
        data_dir: Directory containing ``pbp_{season}.parquet`` files.
        ep_correlation_threshold: Gate threshold for EP Pearson r (default 0.98).
        wp_brier_threshold: Gate threshold for WP Brier score (default 0.20).

    Returns:
        Dict with keys ``ep`` (EP result dict, whose ``gate_pass`` needs the pooled frame, every season and every
        era season to pass, with the per-season results under ``by_season`` and ``era``), ``wp`` (WP result
        dict), and ``overall_pass`` (True only when both gates pass).

    Example:
        Run the gate after training::

            from pathlib import Path
            from model_training.play_level.validate import run_parity_gate

            result = run_parity_gate(
                ep_model_path=Path("models/ep_model.ubj"),
                wp_model_path=Path("models/wp_spread.ubj"),
            )
            print("PASS" if result["overall_pass"] else "FAIL", result)
    """
    ep_result = run_ep_gate(ep_model_path, sample_seasons, era_seasons=era_seasons, data_dir=data_dir,
                            ep_correlation_threshold=ep_correlation_threshold)
    sample_seasons = ep_result["seasons"]
    wp_model = _load_model(Path(wp_model_path))
    # ponytail: reads the gate seasons a second time for the WP frame; share it if the extra minute matters
    _, wp_df = _load_pbp_for_validation(sample_seasons, Path(data_dir))

    print(f"[validate] WP: {len(wp_df):,} reference plays from {sample_seasons} (in-sample for the WP boosters)")
    wp_result = validate_wp(
        wp_model, wp_df, brier_threshold=wp_brier_threshold
    )
    print(f"[validate] WP Brier = {wp_result['brier_score']:.4f} "
          f"(threshold ≤ {wp_brier_threshold}) → {'PASS' if wp_result['gate_pass'] else 'FAIL'}")

    overall = ep_result["gate_pass"] and wp_result["gate_pass"]
    print(f"[validate] Overall: {'PASS ✓' if overall else 'FAIL ✗'}")

    return {
        "ep": ep_result,
        "wp": wp_result,
        "overall_pass": overall,
    }
# ---------------------------------------------------------------------------
# dakota — the derived EPA/CPOE composite (no artifact; gate its premise)
# ---------------------------------------------------------------------------
#: sdv-py ships dakota as a fixed linear blend
#: (``sportsdataverse/nfl/nfl_stats.py``): 0.816*EPA/dropback + 0.184*CPOE.
DAKOTA_LINEAR_COEFFICIENTS: "tuple[float, float]" = (0.816, 0.184)
#: Dropback minimum for a qualifying passer-season. 200 keeps ~26 passers per
#: season -- roughly the set of full-time starters.
DAKOTA_MIN_DROPBACKS: int = 200
#: Floors for the blend's PREMISE, measured on model_pbp 2006-2025 (488 qualifying
#: passer-season pairs, 2026-09-01): CPOE year-over-year r = 0.7031 vs EPA/play's
#: 0.4508, and dakota itself carries 0.6820 -- i.e. blending in the stable input
#: buys +0.2312 of year-to-year stability. Floors sit below the observed values so
#: they detect a regression in an input model; never lower them to make a build
#: pass. CPOE is only defined from 2006 (air-yards charting), so pre-2006 pairs
#: cannot enter this gate at all.
DAKOTA_CPOE_STABILITY_FLOOR: float = 0.60
DAKOTA_STABILITY_FLOOR: float = 0.58
DAKOTA_STABILITY_MARGIN_FLOOR: float = 0.15
#: Floor for agreement between the shipped linear blend and the published
#: nflfastR GAM it approximates (observed r = 0.8542 pooled; worst season pair
#: 0.8348). This is the number that should move when either input model is
#: retrained -- see the recalibration-cadence row in models/REGISTRY.md.
DAKOTA_GAM_FIDELITY_FLOOR: float = 0.80
#: Minimum pairs before the correlations mean anything.
DAKOTA_MIN_PAIRS: int = 100

def dakota_gam_predict(cpoe: np.ndarray, epa_per_play: np.ndarray) -> np.ndarray:
    """Evaluate the published nflfastR dakota GAM from its committed term curves.

    The upstream model is ``mgcv::gam(target ~ s(cpoe) + s(epa_per_play))`` where
    ``target`` is NEXT season's adjusted EPA/play. Because it is purely additive,
    ``dakota = intercept + f_cpoe(cpoe) + f_epa(epa_per_play)`` and linear
    interpolation on the exported partial-effect curves reproduces
    ``mgcv::predict.gam`` to floating-point noise (pinned by
    ``models/oracles/dakota_gam_check.csv``; measured max error 8.0e-06).

    Args:
        cpoe: CPOE per passer-season, percentage-point scale.
        epa_per_play: EPA per dropback per passer-season.

    Returns:
        GAM dakota values, same shape as the inputs.

    Raises:
        FileNotFoundError: If the committed oracle fixtures are missing.
    """
    terms = pl.read_csv(_ORACLE_DIR / "dakota_gam_terms.csv")
    intercept = float((_ORACLE_DIR / "dakota_gam_intercept.txt").read_text().strip())
    cpoe_curve = terms.filter(pl.col("term") == "cpoe").sort("x")
    epa_curve = terms.filter(pl.col("term") == "epa_per_play").sort("x")
    return (
        intercept
        + np.interp(np.asarray(cpoe, float), cpoe_curve["x"].to_numpy(), cpoe_curve["f"].to_numpy())
        + np.interp(np.asarray(epa_per_play, float), epa_curve["x"].to_numpy(), epa_curve["f"].to_numpy())
    )


def dakota_passer_seasons(pbp: pl.DataFrame, *, min_dropbacks: int = DAKOTA_MIN_DROPBACKS) -> pl.DataFrame:
    """Aggregate PBP to qualifying passer-seasons carrying dakota's two inputs.

    Args:
        pbp: PBP with ``season``, ``passer_player_id``, ``qb_epa``, ``cpoe``.
        min_dropbacks: Qualifying threshold.

    Returns:
        One row per (passer, season) with ``dropbacks`` / ``epa_play`` / ``cpoe``.
        Passer-seasons with no CPOE (pre-2006) are dropped -- a null CPOE folded
        to 0 would silently read as league-average accuracy.
    """
    return (
        pbp.filter(pl.col("qb_epa").is_not_null() & pl.col("passer_player_id").is_not_null())
        .group_by(["passer_player_id", "season"])
        .agg(
            pl.col("passer_player_name").first().alias("passer"),
            pl.len().alias("dropbacks"),
            pl.col("qb_epa").mean().alias("epa_play"),
            pl.col("cpoe").drop_nulls().mean().alias("cpoe"),
        )
        .filter((pl.col("dropbacks") >= min_dropbacks) & pl.col("cpoe").is_not_null())
    )


def validate_dakota(
    pbp: pl.DataFrame,
    *,
    min_dropbacks: int = DAKOTA_MIN_DROPBACKS,
    cpoe_stability_floor: float = DAKOTA_CPOE_STABILITY_FLOOR,
    stability_floor: float = DAKOTA_STABILITY_FLOOR,
    stability_margin_floor: float = DAKOTA_STABILITY_MARGIN_FLOOR,
    gam_fidelity_floor: float = DAKOTA_GAM_FIDELITY_FLOOR,
    min_pairs: int = DAKOTA_MIN_PAIRS,
) -> "Dict[str, Any]":
    """Gate dakota, which has no artifact of its own to validate.

    dakota is a derived metric -- a fixed linear blend of EPA/dropback and CPOE --
    so there is nothing to score against a holdout. What CAN be checked is the
    thing the blend exists for, and that is what this gates:

    1. **The premise.** Blending is only worth doing because CPOE is the more
       year-to-year stable input. If ``cpoe_yoy`` stops exceeding ``epa_yoy``,
       the blend has lost its reason to exist.
    2. **The payoff.** dakota must actually inherit that stability
       (``dakota_yoy``, and its margin over ``epa_yoy``).
    3. **Fidelity to the published model.** The shipped linear coefficients
       approximate an nflfastR GAM; ``gam_fidelity`` is how well they still track
       it. This is the number to re-read when ``ep`` or ``cp`` is retrained --
       dakota consumes both, and neither retrain touches these coefficients.

    Reported but deliberately NOT gated: ``forecast_r`` /
    ``forecast_r_gam`` / ``epa_forecast_r`` -- how well each predicts NEXT
    season's EPA/play. Measured on model_pbp, the linear blend does not beat raw
    EPA/play at that (0.3007 vs 0.4508; the GAM manages 0.4257). That is a real
    result and it is reported honestly, but it is a different estimand from the
    one the GAM was fit on (weighted WEEKLY rows, 5-attempt minimum), so it is a
    caveat on how the metric is described, not evidence the coefficients are
    wrong. Gating it would be gating a comparison this data cannot settle.

    Args:
        pbp: Multi-season PBP (``season``, ``passer_player_id``, ``qb_epa``,
            ``cpoe``). Needs >= 2 consecutive seasons from 2006 on.
        min_dropbacks: Qualifying dropback threshold per passer-season.
        cpoe_stability_floor: Floor on CPOE's year-over-year correlation.
        stability_floor: Floor on dakota's year-over-year correlation.
        stability_margin_floor: Floor on ``dakota_yoy - epa_yoy``.
        gam_fidelity_floor: Floor on corr(linear blend, published GAM).
        min_pairs: Minimum passer-season pairs for the gate to be meaningful.

    Returns:
        Dict of the measured quantities plus ``gate_pass``. A sample below
        ``min_pairs`` returns ``gate_pass`` False rather than a vacuous pass.
    """
    a, b = DAKOTA_LINEAR_COEFFICIENTS
    seasons = dakota_passer_seasons(pbp, min_dropbacks=min_dropbacks)
    nxt = seasons.select(
        pl.col("passer_player_id"),
        (pl.col("season") - 1).alias("season"),
        pl.col("epa_play").alias("epa_play_next"),
        pl.col("cpoe").alias("cpoe_next"),
    )
    pairs = seasons.join(nxt, on=["passer_player_id", "season"], how="inner")

    if pairs.height < min_pairs:
        return {
            "n_pairs": pairs.height,
            "gate_pass": False,
            "reason": f"only {pairs.height} passer-season pairs (need {min_pairs})",
        }

    epa = pairs["epa_play"].to_numpy()
    cpoe = pairs["cpoe"].to_numpy()
    epa_next = pairs["epa_play_next"].to_numpy()
    cpoe_next = pairs["cpoe_next"].to_numpy()
    dakota = a * epa + b * cpoe
    dakota_next = a * epa_next + b * cpoe_next
    gam = dakota_gam_predict(cpoe, epa)

    epa_yoy = pearson_correlation(epa, epa_next)
    cpoe_yoy = pearson_correlation(cpoe, cpoe_next)
    dakota_yoy = pearson_correlation(dakota, dakota_next)
    fidelity = pearson_correlation(dakota, gam)
    margin = dakota_yoy - epa_yoy

    return {
        "n_pairs": pairs.height,
        "n_passer_seasons": seasons.height,
        "epa_yoy": epa_yoy,
        "cpoe_yoy": cpoe_yoy,
        "dakota_yoy": dakota_yoy,
        "stability_margin": margin,
        "gam_fidelity": fidelity,
        "gam_mean_abs_diff": float(np.mean(np.abs(dakota - gam))),
        # Reported, not gated -- see the docstring.
        "forecast_r": pearson_correlation(dakota, epa_next),
        "forecast_r_gam": pearson_correlation(gam, epa_next),
        "epa_forecast_r": pearson_correlation(epa, epa_next),
        "gate_pass": bool(
            cpoe_yoy >= cpoe_stability_floor
            and dakota_yoy >= stability_floor
            and margin >= stability_margin_floor
            and fidelity >= gam_fidelity_floor
        ),
    }
