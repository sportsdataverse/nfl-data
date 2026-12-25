"""Parity gate for NFL EP/WP models.

Compares EP predictions against nflfastR's pre-#618 EP model, the booster nflverse/fastrmodels published on
2025-05-12 (:data:`EP_ORACLE_URL`), scored on the same plays; checks that oracle against nflfastR's own pre-#618 ``ep``,
pinned in ``models/oracles/nflverse_ep_pre618.parquet`` (:data:`EP_ORACLE_PIN`); and scores WP predictions against
game outcomes.

Gate criteria (from HANDOFF.md):
    - EP: Pearson r ≥ 0.98, MAE ≤ 0.05 and |bias| ≤ 0.02 against the oracle's ``ep``, in every gated season
      alone (≥ 35,000 plays each) and pooled over them (≥ 50,000 plays). The gated seasons default to
      :data:`constants.EP_GATE_SEASONS` (2022-2025) and must lie outside the training seasons of the booster's
      card, whose ``booster_sha256`` must match the booster. Every gated season is era4, so one season per era
      (:data:`constants.EP_ERA_SEASONS`, inside the training window) must also hold r ≥ 0.98, MAE ≤ 0.06 and
      |bias| ≤ 0.03. Never lower these to make a model pass; a ceiling moves only on a documented re-derivation
      from observed values.
    - EP oracle: in every gated season the oracle must reproduce the pinned ``ep`` on the plays nflfastR scored
      with its model (:data:`EP_ORACLE_PIN_AGREEMENT`) and must not on the plays it scored by rule
      (:data:`EP_RULE_PARTS`), or the frame is refused before any model is scored.
    - WP: Brier score ≤ 0.20 on the gated seasons' plays (the WP boosters train on 1999-2025, so this is an
      in-sample check, not a holdout)
    - Feature names in saved model == EP_FEATURES / WP_SPREAD_FEATURES

Usage::

    uv run python -m model_training.play_level validate \\
        --ep-model models/ep_model.ubj \\
        --wp-model models/wp_spread.ubj

The booster sdv-py bundled on 2026-10-27 trained on 1999-2025, so this gate refuses it (its card would put the
gated seasons in-sample); scored anyway, every held-out season misses the bias floor (+0.048 to +0.051; see
``models/oracles/README.md``). The 1999-2019 refit (``models/ep/ep_refit_r1.gate.json``) passes each season
(``models/ep/ep_oracle_r2.gate.json``).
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
#: error. Each ceiling is the worst held-out season of the 1999-2019 refit (booster ``93d409a1``) rounded up to the
#: next 0.01. Against the published oracle (:data:`EP_ORACLE_URL`) that is MAE 0.0450 and bias -0.0146 (2024), on
#: 2022-2025, 165,790 plays (2026-12-15, ``models/ep/ep_oracle_r2.gate.json``), so MAE tightens from 0.06 to 0.05 and
#: bias stays 0.02. The 0.06 / 0.02 came the same way from the same booster against the pin (MAE 0.0517, bias
#: -0.0138; ``models/ep/ep_refit_r1.gate.json``), and the 0.10 / 0.03 before them from the 1999-2025 refit's pooled,
#: in-sample MAE 0.0904 and bias +0.0288 (2026-10-27); every season from 2019 on failed those alone (bias +0.048 to
#: +0.053), so the gate holds each season to the ceilings and scores only seasons outside the training window
#: (:data:`EP_GATE_SEASONS`).
EP_MAE_THRESHOLD = 0.05
EP_BIAS_THRESHOLD = 0.02
#: Ceilings for the era seasons (:data:`EP_ERA_SEASONS`), which keep eras 0-3 gated: the refit's worst era season
#: against the oracle rounded up the same way, 1999 at MAE 0.0501 and bias -0.0206 (2026-12-15), so MAE tightens
#: from 0.08 (1999 against the pin, 0.0711) to 0.06 and bias stays 0.03. Neither is looser than before.
EP_ERA_MAE_THRESHOLD = 0.06
EP_ERA_BIAS_THRESHOLD = 0.03
EP_MIN_PLAYS = 50_000
#: Fewest plays one gated season may have. The smallest seen is 39,099 (1999) and the smallest held-out 40,778 (2025),
#: so a short file (a truncated download) fails instead of gating a season on a few hundred plays.
EP_MIN_SEASON_PLAYS = 35_000

_ORACLE_DIR = Path(__file__).resolve().parents[3] / "models" / "oracles"

#: The EP oracle is nflfastR's pre-#618 EP model, scored here on the gate's plays: the booster nflverse/fastrmodels
#: publishes as release ``model_archive`` asset ``ep_model.ubj`` (GitHub asset id 253928625, uploaded
#: 2025-05-12T12:21:46Z, 18 months before nflfastR #618 merged on 2026-11-16), refused unless its sha256 is
#: :data:`EP_ORACLE_SHA256`. nflfastR applied this booster (``fastrmodels::ep_model``) until #644 replaced it, with
#: ``home`` set to 0 at a neutral site (:func:`nflfastr_ep_features`). An oracle gates only with a verifiable
#: publish time: the asset has one, the pin below does not (the June cache dropped nflverse's timestamp), so the pin
#: no longer gates a model. It checks the oracle instead (:data:`EP_ORACLE_PIN_AGREEMENT`), which is what carries
#: the ceilings, first measured against the pin, over to this oracle. nflverse's live ``ep`` cannot gate either:
#: #618 values a score net of the next possession and #644 rebuilt the model, so it moved on 99.5% of rows.
EP_ORACLE_URL = "https://github.com/nflverse/fastrmodels/releases/download/model_archive/ep_model.ubj"
#: The asset's GitHub id: ``repos/nflverse/fastrmodels/releases/assets/253928625`` answers its publish time and size.
EP_ORACLE_ASSET_ID = 253928625
EP_ORACLE_SHA256 = "6ad9af10bd5335b4d379b9f5c034e4dfc812f03e9c02c608708e1e1cc3ae0c2e"
#: The asset's ``updated_at`` (GitHub API ``repos/nflverse/fastrmodels/releases/assets/253928625``), recorded in the
#: card's gate stamp; a re-upload changes the bytes, which :data:`EP_ORACLE_SHA256` refuses.
EP_ORACLE_PUBLISHED = "2025-05-12T12:21:46Z"
#: Where :func:`load_ep_oracle` keeps the fetched booster: python/.cache, gitignored (9.7 MB).
EP_ORACLE_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "fastrmodels" / "ep_model.ubj"

#: nflfastR's own pre-#618 ``ep`` for nine seasons, ``(season, game_id, play_id, ep)`` from the 2026-06-17 nflverse
#: download (provenance: ``models/oracles/README.md``). It has no verifiable publish time, so it gates no model; it
#: checks the oracle's reconstruction (booster, class order, neutral-site rule) play by play.
EP_ORACLE_PIN = _ORACLE_DIR / "nflverse_ep_pre618.parquet"
EP_ORACLE_PIN_SHA256 = "ad6ba793242f9893ec9fd81496f2b3a728dea5d4e654b37722593851db3eb9dc"
#: Least share of the live gate rows that must find a pinned ``ep``; measured 100.00% on 2016/2024/2025 (2026-12-14).
EP_ORACLE_MIN_MATCH = 0.99
_EP_ORACLE_KEYS = ["game_id", "play_id"]
#: An oracle ``ep`` "reproduces" a pinned one within this (the pin stores float64; the oracle is float32 softmax).
EP_ORACLE_PIN_TOL = 1e-4
#: The plays nflfastR did not score with its EP model before #618 (``helper_add_ep_wp.R`` at nflfastR 7ce05bed;
#: unchanged at db8568ea, #618's parent): a field goal attempt mixes ``fastrmodels::fg_model``'s make probability
#: with the missed-kick state (line 310), and a kneel on the kneeling team's side of midfield is forced to No_Score
#: (412-418). The pinned ``ep`` is no model output there, so the oracle must NOT reproduce it on these parts.
EP_RULE_PARTS = ("fg_attempt", "own_side_kneel")
#: The third rule (``missing_i``, lines 472-480): a play with no ``play_type``, or a timeout ``no_play`` whose
#: ``desc`` names no play, gets ``ExpPts = NA`` and then the next play's ``ep`` (``nafill(type = "nocb")`` by game,
#: 529-539). On this part the pin must equal the next pinned play's ``ep`` in the game (:data:`EP_FILL_PIN_AGREEMENT`).
EP_FILL_PART = "next_play_fill"
#: Regex of ``missing_i``'s ``stri_detect_regex``: a timeout ``no_play`` whose ``desc`` matches it is a real play.
_EP_FILL_PLAY_WORDS = (
    " (pass|sacked|scramble|punts|up the middle|left end|left guard|left tackle|right end|right guard|right tackle) "
)
#: Least share of ``model``-part plays, per season, on which the oracle reproduces the pin; observed (2026-12-15)
#: 100.000% in every pinned season on the June features the pin came from, and at least 99.974% on the live ones
#: (2019), so the floor is 0.999. A class-order slip in the oracle puts it at 0%.
EP_ORACLE_PIN_AGREEMENT = 0.999
#: Least share of a season's ``next_play_fill`` plays whose pinned ``ep`` equals the next pinned play's: observed
#: 100% in every season but 2005 on the June features (8 of 9; 406 of 406 in 1999), rounded down to 0.01. The live
#: download gave most of these plays a ``play_type`` (one left in 2005 and 2012, none from 2016 on); 1999 keeps 406.
EP_FILL_PIN_AGREEMENT = 0.88
#: Most share of a season's rule-part plays on which the oracle may reproduce the pin: if it does on more, the
#: partition no longer isolates nflfastR's rules. On the June features at most 0.43% (2025 kneels, 1 of 232); on the
#: live ones 7.14% (2012 kneels, 16 of 224) and 4.85% (2005), because the post-#618 republish relabelled runs that
#: end in a kneel as ``qb_kneel`` after the pin was taken. Rounded up to the next 0.05: 0.10. Classing every play as
#: a rule play puts it at 96.8% on the 2016 fixture (``tests/test_ep_oracle_pin.py``). The model-part floor catches
#: the other slips there: no neutral-site rule 96.3%, field goals left in 97.3%, kneels on the wrong side 99.4%.
EP_RULE_PIN_AGREEMENT_MAX = 0.10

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
    # against — the training path computes it too, and drops the rows with no
    # team (compute_winner reads those as a loss); validation must mirror that.
    wp_df = df.filter(
        pl.col("qtr") <= 4
    )
    wp_df = _add_wp_aux(wp_df)
    wp_df = _add_receive_2h_ko(wp_df)
    wp_df = compute_winner(wp_df)
    wp_df = wp_df.filter(
        pl.col("wp").is_not_null()
        & pl.col("wp_label").is_not_null()
        & (pl.col("posteam").fill_null("") != "")
    ).select([*WP_SPREAD_FEATURES, "wp", pl.col("wp_label").alias("label")])

    return ep_df, wp_df


def _get_with_retry(requests, url: str, tries: int = 3):
    """``requests.get(url)``, retried on a connection error or a 5xx; the last failure raises."""
    for attempt in range(tries):
        try:
            r = requests.get(url, timeout=300)
            if getattr(r, "status_code", 200) < 500 or attempt == tries - 1:
                r.raise_for_status()
                return r
        except requests.ConnectionError:
            if attempt == tries - 1:
                raise
    raise AssertionError("unreachable")


def fetch_ep_oracle(dest: Path | None = None) -> Path:
    """Download fastrmodels' ``ep_model.ubj`` to ``dest`` (default :data:`EP_ORACLE_CACHE`); refuse a sha256 mismatch."""
    import hashlib

    import requests

    dest = EP_ORACLE_CACHE if dest is None else dest
    r = _get_with_retry(requests, EP_ORACLE_URL)
    got = hashlib.sha256(r.content).hexdigest()
    if got != EP_ORACLE_SHA256:
        raise ValueError(f"{EP_ORACLE_URL} has sha256 {got[:12]}, not the pinned EP oracle {EP_ORACLE_SHA256[:12]}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)  # atomic: a torn download never sits at ``dest``
    return dest


def load_ep_oracle():
    """The published pre-#618 nflfastR EP booster, fetched once into :data:`EP_ORACLE_CACHE`.

    Raises:
        ValueError: the file's sha256 is not :data:`EP_ORACLE_SHA256`.
    """
    import hashlib

    path = EP_ORACLE_CACHE if EP_ORACLE_CACHE.exists() else fetch_ep_oracle()
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if got != EP_ORACLE_SHA256 and path == EP_ORACLE_CACHE:
        path = fetch_ep_oracle()  # a stale or torn cache: fetch once more; fetch_ep_oracle refuses other bytes
        got = hashlib.sha256(path.read_bytes()).hexdigest()
    if got != EP_ORACLE_SHA256:
        raise ValueError(f"{path} is not the pinned EP oracle: sha256 {got[:12]}, want {EP_ORACLE_SHA256[:12]}")
    return _load_model(path)


def nflfastr_ep_features(df: pl.DataFrame) -> pl.DataFrame:
    """``df``'s EP features as nflfastR fed them to the booster before #618.

    ``get_preds_stacked`` (``helper_add_ep_wp.R`` line 148 at 7ce05bed) sets ``home`` to 0 at a neutral site and,
    through R's ``fifelse``, to NA where ``location`` is missing (no 1999-2025 row in the gate's domain has a missing
    ``location`` on 2026-12-15); this repo's features keep ``posteam == home_team`` there.
    """
    loc = pl.col("location")
    return df.with_columns(
        pl.when(loc.is_null()).then(None).when(loc == "Neutral").then(0.0).otherwise(pl.col("home")).alias("home")
    )


def ep_oracle_values(df: pl.DataFrame, oracle=None) -> np.ndarray:
    """The oracle's ``ep`` on ``df``'s plays: the published booster's E[points] on nflfastR's features."""
    from xgboost import DMatrix

    oracle = load_ep_oracle() if oracle is None else oracle
    X = nflfastr_ep_features(df).select(EP_FEATURES).to_numpy()  # a null home becomes NaN: xgboost's missing
    probs = oracle.predict(DMatrix(X, feature_names=EP_FEATURES))
    return _ep_expected_points(probs.reshape(-1, len(EP_CLASS_ORDER)))


def ep_part() -> pl.Expr:
    """Which part of the EP domain a play is in: ``model``, or the rule a pre-#618 nflfastR scored it by."""
    pt = pl.col("play_type")
    timeout_no_play = (pl.col("timeout") == 1) & (pt == "no_play") & ~pl.col("desc").str.contains(_EP_FILL_PLAY_WORDS)
    return (
        pl.when(pt.is_null() | timeout_no_play).then(pl.lit(EP_FILL_PART))  # set last in R, so it wins
        .when(pt == "field_goal").then(pl.lit("fg_attempt"))
        .when((pt == "qb_kneel") & (pl.col("yardline_100") > 50)).then(pl.lit("own_side_kneel"))
        .otherwise(pl.lit("model"))
    )


def _check_oracle_against_pin(frame: pl.DataFrame) -> Dict[int, Dict[str, Any]]:
    """Per season, how often the oracle reproduces the pin in each part; refuse a season outside the bounds.

    ``next_play_fill`` is checked against the pin itself instead: its pinned ``ep`` must equal the next pinned play's
    (``ep_pin_next``), which is how nflfastR filled it.

    Raises:
        ValueError: on the ``model`` part the oracle reproduces the pin on fewer than :data:`EP_ORACLE_PIN_AGREEMENT`,
            on a rule part on more than :data:`EP_RULE_PIN_AGREEMENT_MAX`, or on ``next_play_fill`` the pin equals the
            next play's on fewer than :data:`EP_FILL_PIN_AGREEMENT`.
    """
    stats = (
        frame.with_columns(
            ((pl.col("ep") - pl.col("ep_pin")).abs() <= EP_ORACLE_PIN_TOL).alias("_agree"),
            ((pl.col("ep_pin_next") - pl.col("ep_pin")).abs() <= EP_ORACLE_PIN_TOL).fill_null(False).alias("_fill"),
        )
        .group_by("season", "ep_part")
        .agg(pl.len().alias("n"), pl.col("_agree").mean().alias("agree"), pl.col("_fill").mean().alias("fill"))
        .sort("season", "ep_part")
    )
    out: Dict[int, Dict[str, Any]] = {}
    for season, part, n, agree, fill in stats.iter_rows():
        out.setdefault(int(season), {})[part] = {"plays": int(n), "pin_agreement": round(float(agree), 6)}
        if part == EP_FILL_PART:
            out[int(season)][part]["pin_equals_next"] = round(float(fill), 6)
            if fill < EP_FILL_PIN_AGREEMENT:
                raise ValueError(
                    f"the pinned ep equals the next play's on {fill:.2%} of {season}'s {n:,} {part} plays (floor "
                    f"{EP_FILL_PIN_AGREEMENT:.0%}): nflfastR filled those from the next play, so the partition is wrong"
                )
            continue
        if part == "model" and agree < EP_ORACLE_PIN_AGREEMENT:
            raise ValueError(
                f"the EP oracle reproduces the pinned pre-#618 ep on {agree:.4%} of {season}'s {n:,} model plays "
                f"(floor {EP_ORACLE_PIN_AGREEMENT:.1%}): the booster, its features or the pin is not what the "
                "ceilings were measured on"
            )
        if part != "model" and agree > EP_RULE_PIN_AGREEMENT_MAX:
            raise ValueError(
                f"the EP oracle reproduces the pinned ep on {agree:.2%} of {season}'s {n:,} {part} plays (at most "
                f"{EP_RULE_PIN_AGREEMENT_MAX:.0%}): nflfastR scored those by rule, so the partition is wrong"
            )
    return out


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
    """The EP gate frame: live features, the oracle's ``ep`` on them, and the pinned pre-#618 ``ep`` that checks it.

    Rows are the EP model's domain: scrimmage plays with a valid down and non-null yardline/timeouts. This matches
    nflfastR's cal_data filter (MODELS.R requires non-null yardline + timeouts) and excludes kickoffs/PATs
    (down == NA), which nflfastR does NOT score with the raw model: it substitutes features (yardline=75/80,
    down1=1) at inference (helper_add_ep_wp.R). ``ep`` is :func:`ep_oracle_values` (see :data:`EP_ORACLE_URL`);
    ``ep_pin`` the pinned value, which must agree with it part by part (:func:`_check_oracle_against_pin`); ``ep_live``
    the live column, reported for drift and never scored.

    Args:
        df: Live nflverse PBP after ``make_model_mutations``, with ``game_id``, ``play_id``, ``play_type``,
            ``timeout``, ``desc`` and ``location``.
        seasons: Seasons being validated; each must be in the pin.

    Returns:
        ``[*EP_FEATURES, "ep", "ep_pin", "ep_pin_next", "ep_live", "ep_part", "season"]``.

    Raises:
        ValueError: A season is not pinned, the key dtypes differ, fewer than :data:`EP_ORACLE_MIN_MATCH` of the
            live domain rows find a pinned ``ep``, or the oracle disagrees with the pin (:func:`_check_oracle_against_pin`).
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
    # nflfastR filled a next_play_fill play from the next play of its game: keep the next pinned ep to check that
    pin = pin.sort(_EP_ORACLE_KEYS).with_columns(pl.col("ep").shift(-1).over("game_id").alias("ep_pin_next"))
    joined = domain.join(
        pin.select(*_EP_ORACLE_KEYS, pl.col("ep").alias("ep_pin"), "ep_pin_next"), on=_EP_ORACLE_KEYS, how="left"
    )
    matched = joined.filter(pl.col("ep_pin").is_not_null())
    # per season: a pooled rate would let one season lose rows the others make up for
    for season in seasons:
        n_dom = domain.filter(pl.col("season") == season).height
        n_hit = matched.filter(pl.col("season") == season).height
        rate = n_hit / n_dom if n_dom else 0.0
        if rate < EP_ORACLE_MIN_MATCH:
            raise ValueError(
                f"only {rate:.2%} of {n_dom:,} live {season} EP rows found a pinned ep (floor "
                f"{EP_ORACLE_MIN_MATCH:.0%}); the nflverse keys changed or the pin is incomplete"
            )
    frame = matched.with_columns(pl.Series("ep", ep_oracle_values(matched), dtype=pl.Float64), ep_part().alias("ep_part"))
    _check_oracle_against_pin(frame)
    return frame.select([*EP_FEATURES, "ep", "ep_pin", "ep_pin_next", "ep_live", "ep_part", "season"])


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
        df: Frame with ``EP_FEATURES`` columns + ``ep`` (the oracle's values, :func:`_ep_oracle_frame`).
        correlation_threshold: Minimum Pearson r to pass the gate (default 0.98).
        mae_threshold: Maximum mean |EP - nflfastR ep| (:data:`EP_MAE_THRESHOLD`).
        bias_threshold: Maximum |mean(EP - nflfastR ep)| (:data:`EP_BIAS_THRESHOLD`).
        min_plays: Fewest compared plays the gate accepts (:data:`EP_MIN_PLAYS`).

    Returns:
        Dict with keys ``correlation``, ``mae``, ``bias``, ``gate_pass``, ``n_plays``; ``parts`` when ``df`` carries
        ``ep_part`` and ``ep_pin`` (per part: plays, and this model's MAE and bias against the oracle and against the
        pin); and ``live_ep`` when it carries ``ep_live`` (the live nflverse column: rows moved off the pin, mean
        shift, and this model's MAE and bias against it). ``parts`` and ``live_ep`` are reported, never gated.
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
    if {"ep_part", "ep_pin"} <= set(df.columns) and len(df):
        # Reported, never gated: how this model sits against the oracle and against nflfastR's pinned ep, by part.
        pin_all = df["ep_pin"].to_numpy().astype(np.float64)
        parts = df["ep_part"].to_numpy()
        result["parts"] = {
            str(p): {
                "plays": int(m.sum()),
                "mae": float(np.abs(our_ep[m] - ref_ep[m]).mean()),
                "bias": float((our_ep[m] - ref_ep[m]).mean()),
                "mae_vs_pin": float(np.abs(our_ep[m] - pin_all[m]).mean()),
                "bias_vs_pin": float((our_ep[m] - pin_all[m]).mean()),
            }
            for p in sorted(set(parts.tolist()))
            for m in [parts == p]
        }
    if "ep_live" in df.columns and len(df):
        # Reported, never gated: the rows where the live nflverse ep left the pin (#618 and later), and how this
        # model would score against the live column.
        live = np.array(df["ep_live"].to_list(), dtype=np.float64)  # null -> nan
        has = ~np.isnan(live)
        pin_col = "ep_pin" if "ep_pin" in df.columns else "ep"
        live, pin_ep, ours = live[has], df[pin_col].to_numpy().astype(np.float64)[has], our_ep[has]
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
    for part, p in ep_result.get("parts", {}).items():
        print(f"[validate] EP {part}: {p['plays']:,} plays, vs oracle MAE {p['mae']:.4f} bias {p['bias']:+.4f}; "
              f"vs pinned ep MAE {p['mae_vs_pin']:.4f} bias {p['bias_vs_pin']:+.4f} (reported, not gated)")
    if "live_ep" in ep_result:
        live = ep_result["live_ep"]
        print(f"[validate] EP oracle: fastrmodels ep_model.ubj ({EP_ORACLE_PUBLISHED}); the live nflverse ep differs "
              f"from the pinned pre-#618 ep on {live['n_moved']:,} of {ep_result['n_plays']:,} rows (mean "
              f"{live['live_minus_pin_mean']:+.4f}); vs live: MAE {live['mae']:.4f}, bias {live['bias']:+.4f} "
              "(reported, not gated)")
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
        "oracle_sha256": EP_ORACLE_SHA256,
        "oracle_published": EP_ORACLE_PUBLISHED,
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
#: Floors for the blend's PREMISE, measured on the republished model_pbp 2006-2025 (488 qualifying
#: passer-season pairs, 2026-12-15): CPOE year-over-year r = 0.4869 vs EPA/play's 0.4536, and dakota
#: itself carries 0.4929 -- blending in CPOE buys +0.0393 of year-to-year stability. Re-derived on the
#: owner's instruction (2026-12-15): the 2026-09-01 floors (0.60 / 0.58 / 0.15) came from a stale cache
#: whose cpoe was wrong (2024 cpoe mean -2.03 vs +0.83 republished). Each floor applies a rule consistent
#: with the 2026-09-01 floors (YoY: observed - 0.10, margin: 0.65 x observed, rounded down to 0.01; each
#: gives back its old floor from the old observation) to today's observation. play_level.dakota_record writes
#: old floor, new floor and observed value to models/dakota/dakota_gate.json, and a test pins these constants
#: to it. Both margins' 95% passer-bootstrap intervals include zero (same file): the floors catch a regression,
#: they do not establish the premise. Never lower them to make a build pass. CPOE is only
#: defined from 2006 (air-yards charting), so pre-2006 pairs cannot enter this gate at all.
DAKOTA_CPOE_STABILITY_FLOOR: float = 0.38
DAKOTA_STABILITY_FLOOR: float = 0.39
DAKOTA_STABILITY_MARGIN_FLOOR: float = 0.02
#: Floor on the premise itself, ``cpoe_yoy - epa_yoy`` (observed +0.0333 on the republished data): CPOE must stay the
#: stabler input. The 2026-09-01 gate implied it (its CPOE floor, 0.60, sat above EPA's 0.4508); a CPOE floor re-derived
#: below EPA's r no longer does, so it is gated on its own, by the margin rule (0.65 x observed, rounded down to 0.01).
DAKOTA_PREMISE_MARGIN_FLOOR: float = 0.02
#: Floor for agreement between the shipped linear blend and the published nflfastR GAM it approximates
#: (observed r = 0.9023 pooled on the republished data, 2026-12-15; 0.8542 with floor 0.80 on the stale
#: cache). Rule: observed - 0.05, rounded down to 0.05. This is the number that should move when either
#: input model is retrained -- see the recalibration-cadence row in models/REGISTRY.md.
DAKOTA_GAM_FIDELITY_FLOOR: float = 0.85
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


def dakota_pairs(pbp: pl.DataFrame, *, min_dropbacks: int = DAKOTA_MIN_DROPBACKS) -> pl.DataFrame:
    """Consecutive qualifying passer-seasons: one row per passer and season with that season's and the next's inputs.

    Columns: :func:`dakota_passer_seasons`'s plus ``epa_play_next`` / ``cpoe_next``. The gate and the record's
    bootstrap (``play_level.dakota_record``) both read these pairs, so their numbers describe the same sample.
    """
    seasons = dakota_passer_seasons(pbp, min_dropbacks=min_dropbacks)
    nxt = seasons.select(
        pl.col("passer_player_id"),
        (pl.col("season") - 1).alias("season"),
        pl.col("epa_play").alias("epa_play_next"),
        pl.col("cpoe").alias("cpoe_next"),
    )
    return seasons.join(nxt, on=["passer_player_id", "season"], how="inner")


def validate_dakota(
    pbp: pl.DataFrame,
    *,
    min_dropbacks: int = DAKOTA_MIN_DROPBACKS,
    cpoe_stability_floor: float = DAKOTA_CPOE_STABILITY_FLOOR,
    premise_margin_floor: float = DAKOTA_PREMISE_MARGIN_FLOOR,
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
    season's EPA/play. Measured on the republished model_pbp (2026-12-15), the linear blend does not beat raw
    EPA/play at that (0.4177 vs 0.4536; the GAM manages 0.4561). That is a real
    result and it is reported honestly, but it is a different estimand from the
    one the GAM was fit on (weighted WEEKLY rows, 5-attempt minimum), so it is a
    caveat on how the metric is described, not evidence the coefficients are
    wrong. Gating it would be gating a comparison this data cannot settle.

    Args:
        pbp: Multi-season PBP (``season``, ``passer_player_id``, ``qb_epa``,
            ``cpoe``). Needs >= 2 consecutive seasons from 2006 on.
        min_dropbacks: Qualifying dropback threshold per passer-season.
        cpoe_stability_floor: Floor on CPOE's year-over-year correlation.
        premise_margin_floor: Floor on ``cpoe_yoy - epa_yoy`` (CPOE stays the stabler input).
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
    pairs = dakota_pairs(pbp, min_dropbacks=min_dropbacks)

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
        "premise_margin": cpoe_yoy - epa_yoy,
        "gam_fidelity": fidelity,
        "gam_mean_abs_diff": float(np.mean(np.abs(dakota - gam))),
        # Reported, not gated -- see the docstring.
        "forecast_r": pearson_correlation(dakota, epa_next),
        "forecast_r_gam": pearson_correlation(gam, epa_next),
        "epa_forecast_r": pearson_correlation(epa, epa_next),
        "gate_pass": bool(
            cpoe_yoy >= cpoe_stability_floor
            and cpoe_yoy - epa_yoy >= premise_margin_floor
            and dakota_yoy >= stability_floor
            and margin >= stability_margin_floor
            and fidelity >= gam_fidelity_floor
        ),
    }
