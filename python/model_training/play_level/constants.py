"""Feature contracts and hyperparameters for NFL EP/WP/CP models.

Canonical source: fastrmodels/data-raw/MODELS.R (Ben Baldwin, nflverse/fastrmodels)
Feature derivations: nflfastR/R/helper_add_ep_wp.R + helper_add_cp_cpoe.R
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# EP — expected points (multi:softprob, 7 classes)
# ---------------------------------------------------------------------------

EP_FEATURES: list[str] = [
    "half_seconds_remaining",
    "yardline_100",
    "home",
    "retractable",
    "dome",
    "outdoors",
    "ydstogo",
    "era0",
    "era1",
    "era2",
    "era3",
    "era4",
    "down1",
    "down2",
    "down3",
    "down4",
    "posteam_timeouts_remaining",
    "defteam_timeouts_remaining",
]

EP_NUM_CLASSES: int = 7

EP_LABEL_TO_SCORE: dict[str, float] = {
    "Touchdown": 7.0,
    "Opp_Touchdown": -7.0,
    "Field_Goal": 3.0,
    "Opp_Field_Goal": -3.0,
    "Safety": 2.0,
    "Opp_Safety": -2.0,
    "No_Score": 0.0,
}

# Class index order mirrors fastrmodels: 0=TD, 1=Opp_TD, 2=FG, 3=Opp_FG, 4=Safety, 5=Opp_Safety, 6=No_Score
EP_CLASS_ORDER: list[str] = [
    "Touchdown",
    "Opp_Touchdown",
    "Field_Goal",
    "Opp_Field_Goal",
    "Safety",
    "Opp_Safety",
    "No_Score",
]

#: The roof mapping the EP booster is trained on (``make_model_mutations(nflfastr_roof=True)``), recorded in its card;
#: the parity gate and sdv-py's applier score EP with the same one.
EP_ROOF_MAPPING = "nflfastr"

#: Inclusive season range the EP booster trains on: nflfastR's ``cal_data`` window (nflfastR-data
#: ``models/model_data.R``: REG 1999-2019), so ``era4`` (2018+) is fit on 2018-2019 as in the oracle. Training
#: through 2025 put every season from 2018 on +0.044 to +0.049 above the download's pre-#618 ep (the pin's source),
#: one shift for the whole era4 bucket. Adding 2020-2021 alone reproduces it: a 1999-2021 refit sat +0.048 above the
#: pin on held-out 2022-2025, with a holdout log loss of 1.2917 against 1.2909 for 1999-2019 (2026-12-15, not
#: significance-tested). Why those two seasons do it is not established. 2020-2021 are neither trained on nor gated:
#: the pin (``models/oracles/nflverse_ep_pre618.parquet``), exported once, has no rows for them, and the gate needs
#: it to check its oracle; extending it to them is a separate decision.
EP_TRAINING_SEASONS: tuple[int, int] = (1999, 2019)

#: Held-out seasons the EP parity gate scores, each alone and pooled (``validate.run_parity_gate``); disjoint from
#: :data:`EP_TRAINING_SEASONS` and all in the pre-#618 pin that checks the gate's oracle. ``models/manifest.yaml``
#: names the same list.
EP_GATE_SEASONS: list[int] = [2022, 2023, 2024, 2025]

#: One pinned season per era inside :data:`EP_TRAINING_SEASONS` (era0 1999, era1 2005, era2 2012, era3 2016, era4
#: 2019). Every held-out season is era4, so the gate also holds these to their own ceilings
#: (``validate.EP_ERA_MAE_THRESHOLD``): parity with nflfastR's fit on the seasons both trained on, not a holdout.
EP_ERA_SEASONS: list[int] = [1999, 2005, 2012, 2016, 2019]

EP_HYPERPARAMS: dict = {
    "objective": "multi:softprob",
    "num_class": EP_NUM_CLASSES,
    "eval_metric": "mlogloss",
    "eta": 0.025,
    "gamma": 1.0,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "max_depth": 5,
    "min_child_weight": 1,
    "nrounds": 525,
    "seed": 2013,
}

# ---------------------------------------------------------------------------
# Fitted constant shared by EVERY WP feature frame (spread and naive both read
# Diff_Time_Ratio; the decision-suite nfl4th wp reuses it): the clock-decay
# exponent in
#     spread_time     = posteam_spread     * exp(SPREAD_TIME_DECAY_EXPONENT * elapsed_share)
#     Diff_Time_Ratio = score_differential / exp(SPREAD_TIME_DECAY_EXPONENT * elapsed_share)
# nflfastR MODELS.R fixed it at -4. It travels with the artifact: every WP model
# card records it under derived_feature_constants.spread_time_decay_exponent,
# features/wp*_v1.yaml registers it, and tests/test_feature_sets.py asserts
# trainer == registry == applier (sdv-py model_vars.SPREAD_TIME_DECAY_EXPONENT).
# ---------------------------------------------------------------------------

SPREAD_TIME_DECAY_EXPONENT: float = -4.0

# ---------------------------------------------------------------------------
# WP-spread — win probability with spread (binary:logistic)
# ---------------------------------------------------------------------------

WP_SPREAD_FEATURES: list[str] = [
    "receive_2h_ko",
    "spread_time",
    "home",
    "half_seconds_remaining",
    "game_seconds_remaining",
    "Diff_Time_Ratio",
    "score_differential",
    "down",
    "ydstogo",
    "yardline_100",
    "posteam_timeouts_remaining",
    "defteam_timeouts_remaining",
]

WP_SPREAD_MONOTONE_CONSTRAINTS: tuple[int, ...] = (0, 0, 0, 0, 0, 1, 1, -1, -1, -1, 1, -1)

WP_SPREAD_HYPERPARAMS: dict = {
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "eta": 0.05,
    "gamma": 0.79012017,
    "subsample": 0.9224245,
    "colsample_bytree": 5 / 12,
    "max_depth": 5,
    "min_child_weight": 7,
    "nrounds": 534,
    "monotone_constraints": WP_SPREAD_MONOTONE_CONSTRAINTS,
}

# ---------------------------------------------------------------------------
# WP-naive — win probability without spread (binary:logistic)
# ---------------------------------------------------------------------------

WP_NAIVE_FEATURES: list[str] = [f for f in WP_SPREAD_FEATURES if f != "spread_time"]

WP_NAIVE_HYPERPARAMS: dict = {
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "eta": 0.2,
    "gamma": 0.0,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "max_depth": 4,
    "min_child_weight": 1,
    "nrounds": 65,
}

# ---------------------------------------------------------------------------
# CP — completion probability (binary:logistic, Zach Feldman)
# ---------------------------------------------------------------------------

CP_FEATURES: list[str] = [
    "air_yards",
    "yardline_100",
    "ydstogo",
    "down1",
    "down2",
    "down3",
    "down4",
    "air_is_zero",
    "pass_middle",
    "era2",
    "era3",
    "era4",
    "qb_hit",
    "home",
    "outdoors",
    "retractable",
    "dome",
    "distance_to_sticks",
]

CP_HYPERPARAMS: dict = {
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "eta": 0.025,
    "gamma": 5.0,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "max_depth": 4,
    "min_child_weight": 6,
    "nrounds": 560,
}

# ---------------------------------------------------------------------------
# xYAC — expected yards after catch (multi:softprob, 76 classes)
# ---------------------------------------------------------------------------
# Canonical source: nflverse-pbp/models/train_xyac_model.R. Same feature family as
# CP (a completed pass at the catch point) plus ``distance_to_goal`` (= yardline_100 -
# air_yards, the yardline at the catch). The label is a 76-class multinomial over
# clamped YAC buckets: clamp(yards_after_catch, -5, 70) + 5 → integers 0..75. The
# model gives, for each completed pass, the full distribution of plausible YAC values,
# from which xYAC EP and other YAC-aware metrics are derived.

XYAC_FEATURES: list[str] = [
    "air_yards",
    "yardline_100",
    "ydstogo",
    "distance_to_goal",
    "down1",
    "down2",
    "down3",
    "down4",
    "air_is_zero",
    "pass_middle",
    "era2",
    "era3",
    "era4",
    "qb_hit",
    "home",
    "outdoors",
    "retractable",
    "dome",
    "distance_to_sticks",
]

# 76 YAC buckets: clamp(yards_after_catch, -5, 70) shifted by +5 → [0, 75].
XYAC_NUM_CLASSES: int = 76

XYAC_HYPERPARAMS: dict = {
    "objective": "multi:softprob",
    "num_class": XYAC_NUM_CLASSES,
    "eval_metric": "mlogloss",
    "eta": 0.025,
    "gamma": 2.0,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "max_depth": 4,
    "min_child_weight": 1,
    "nrounds": 500,
    "seed": 2013,
}
