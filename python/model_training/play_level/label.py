"""Training label computation for NFL EP/WP models.

EP label: ``Next_Score_Half`` — what is the next score in the same game half,
from the perspective of the current possession team (7-class).

WP label: ``Winner`` — did the possession team win the game (binary).

Both are computed from nflverse PBP columns; no external .rds files required.
"""
from __future__ import annotations

from typing import Literal, Optional

import polars as pl

from .constants import (
    CP_FEATURES,
    EP_CLASS_ORDER,
    EP_FEATURES,
    WP_NAIVE_FEATURES,
    WP_SPREAD_FEATURES,
    XYAC_FEATURES,
    XYAC_NUM_CLASSES,
)
from .features import (
    era_features,
    make_model_mutations,
    prepare_cp_data,
    prepare_xyac_data,
)

# ---------------------------------------------------------------------------
# Class index mapping (Touchdown=0 … No_Score=6)
# ---------------------------------------------------------------------------

SCORE_LABEL_TO_CLASS: dict[str, int] = {label: i for i, label in enumerate(EP_CLASS_ORDER)}


# ---------------------------------------------------------------------------
# EP label: Next_Score_Half
# ---------------------------------------------------------------------------

def _score_type_and_team(sp: int, touchdown: int, td_team: Optional[str],
                          field_goal_result: Optional[str], safety: int,
                          posteam: str, defteam: str) -> tuple[str | None, str | None]:
    """Return (score_label, scoring_team) for a scoring play, or (None, None)."""
    if not sp:
        return None, None
    if touchdown and td_team:
        label = "Touchdown" if td_team == posteam else "Opp_Touchdown"
        return label, td_team
    if field_goal_result == "made":
        return "Field_Goal", posteam
    if safety:
        # Safety: posteam conceded it → defteam scored → Opp_Safety from posteam view
        return "Opp_Safety", defteam
    return None, None


def compute_next_score_half(df: pl.DataFrame) -> pl.DataFrame:
    """Add ``next_score_half`` and ``next_score_class`` columns.

    For each play, determines the next scoring event in the same (game_id, game_half),
    expressed relative to the CURRENT play's possession team (posteam).

    Args:
        df: nflverse PBP DataFrame (raw or partially processed).

    Returns:
        Input DataFrame with two additional columns:
            - ``next_score_half`` (Utf8): score label string (one of 7 classes).
            - ``next_score_class`` (Int32): integer class index 0–6.
    """
    # 1. On each scoring play, record the ABSOLUTE score type + scoring team. Perspective
    #    is applied later, relative to each play's OWN posteam. (The previous version baked
    #    the scoring play's perspective into the label and propagated it unchanged, which
    #    flipped the sign on every possession-change play and never produced Opp_Field_Goal
    #    or Safety. See the row-wise spec in _score_type_and_team.)
    # model_data.R: a score on a no_play (a penalty-nullified play) is not the next score
    scored = pl.col("sp") == 1
    if "play_type" in df.columns:
        scored = scored & (pl.col("play_type") != "no_play")
    df = df.with_columns([
        pl.when(scored & (pl.col("touchdown") == 1) & pl.col("td_team").is_not_null())
        .then(pl.lit("TD"))
        .when(scored & (pl.col("field_goal_result") == "made"))
        .then(pl.lit("FG"))
        .when(scored & (pl.col("safety") == 1))
        .then(pl.lit("Safety"))
        .otherwise(pl.lit(None).cast(pl.Utf8))
        .alias("_score_type"),
        pl.when(scored & (pl.col("touchdown") == 1) & pl.col("td_team").is_not_null())
        .then(pl.col("td_team"))                       # TD: the team that scored (offense or defense)
        .when(scored & (pl.col("field_goal_result") == "made"))
        .then(pl.col("posteam"))                       # made FG: kicked by the possession team
        .when(scored & (pl.col("safety") == 1))
        .then(pl.col("defteam"))                       # safety: scored by the defense (posteam conceded)
        .otherwise(pl.lit(None).cast(pl.Utf8))
        .alias("_score_team"),
    ])

    # On scoring plays also record the drive number — propagated below so each play knows
    # the drive of its next score (the EP sample weight's drive-distance term).
    df = df.with_columns(
        pl.when(pl.col("_score_type").is_not_null())
        .then(pl.col("fixed_drive"))
        .otherwise(None)
        .alias("_score_drive")
    )

    # 2. Within each (game_id, game_half), propagate the NEXT scoring play's type + team
    #    (+ drive) to all earlier plays: sort DESCENDING by play_id, then forward_fill (which
    #    now walks earliest-last, so each play inherits the nearest *future* score). The
    #    scoring play keeps its own score.
    df = df.sort(["game_id", "game_half", "play_id"], descending=[False, False, True])
    df = df.with_columns([
        pl.col("_score_type").forward_fill().over(["game_id", "game_half"]).alias("_next_type"),
        pl.col("_score_team").forward_fill().over(["game_id", "game_half"]).alias("_next_team"),
        pl.col("_score_drive").forward_fill().over(["game_id", "game_half"]).alias("_next_drive"),
    ])
    df = df.sort(["game_id", "game_half", "play_id"], descending=[False, False, False])

    # next_score_drive: the drive of the next score in the half. For No_Score plays (no
    # future score) use the half's last drive so drive-distance stays well-defined.
    df = df.with_columns(
        pl.col("_next_drive")
        .fill_null(pl.col("fixed_drive").max().over(["game_id", "game_half"]))
        .alias("next_score_drive")
    )

    # 3. Express the next score RELATIVE to each play's own posteam: same team -> the positive
    #    class, opponent -> the Opp_ class. No further score in the half -> No_Score.
    same = pl.col("_next_team") == pl.col("posteam")
    df = df.with_columns(
        pl.when(pl.col("_next_type").is_null()).then(pl.lit("No_Score"))
        .when(pl.col("_next_type") == "TD")
        .then(pl.when(same).then(pl.lit("Touchdown")).otherwise(pl.lit("Opp_Touchdown")))
        .when(pl.col("_next_type") == "FG")
        .then(pl.when(same).then(pl.lit("Field_Goal")).otherwise(pl.lit("Opp_Field_Goal")))
        .when(pl.col("_next_type") == "Safety")
        .then(pl.when(same).then(pl.lit("Safety")).otherwise(pl.lit("Opp_Safety")))
        .otherwise(pl.lit("No_Score"))
        .alias("next_score_half")
    )

    # 4. Map to the integer class index.
    no_score_class = SCORE_LABEL_TO_CLASS["No_Score"]
    df = df.with_columns(
        pl.col("next_score_half")
        .replace_strict(SCORE_LABEL_TO_CLASS, return_dtype=pl.Int32, default=no_score_class)
        .alias("next_score_class")
    )

    return df.drop(["_score_type", "_score_team", "_next_type", "_next_team"])


# ---------------------------------------------------------------------------
# WP label: Winner
# ---------------------------------------------------------------------------

def compute_winner(df: pl.DataFrame) -> pl.DataFrame:
    """Add ``winner`` (team abbreviation or null for tie) and ``wp_label`` (0/1/null) columns.

    ``wp_label = 1.0`` when ``posteam == winner``; ``0.0`` when ``defteam == winner``;
    ``null`` for tied games (excluded from WP training per nflfastR convention).

    Args:
        df: nflverse PBP DataFrame containing ``home_score``, ``away_score``,
            ``home_team``, and ``posteam``.

    Returns:
        Input DataFrame with ``winner`` and ``wp_label`` columns added.
    """
    # Compute winner per game_id (home wins if home_score > away_score)
    game_results = (
        df.group_by("game_id")
        .agg([
            pl.col("home_score").last(),
            pl.col("away_score").last(),
            pl.col("home_team").first(),
            # away_team = defteam when posteam==home_team, but easier to derive
        ])
        .with_columns(
            pl.when(pl.col("home_score") > pl.col("away_score"))
            .then(pl.col("home_team"))
            .when(pl.col("away_score") > pl.col("home_score"))
            .then(pl.lit(None).cast(pl.Utf8))  # we'll fix away_team below
            .otherwise(pl.lit(None).cast(pl.Utf8))  # tie
            .alias("winner_home_or_tie"),
            (pl.col("home_score") > pl.col("away_score")).alias("home_wins"),
            (pl.col("away_score") > pl.col("home_score")).alias("away_wins"),
        )
    )

    # To identify the away winner we need the away team. Derive from PBP:
    # away_team = first posteam where posteam != home_team
    away_team_map = (
        df.filter(pl.col("posteam") != pl.col("home_team"))
        .group_by("game_id")
        .agg(pl.col("posteam").first().alias("away_team"))
    )

    game_results = game_results.join(away_team_map, on="game_id", how="left")
    game_results = game_results.with_columns(
        pl.when(pl.col("home_wins"))
        .then(pl.col("home_team"))
        .when(pl.col("away_wins"))
        .then(pl.col("away_team"))
        .otherwise(pl.lit(None).cast(pl.Utf8))
        .alias("winner")
    ).select(["game_id", "winner"])

    # Join winner back onto play-level frame
    df = df.join(game_results, on="game_id", how="left", maintain_order="left")

    # wp_label: 1.0 if posteam won, 0.0 if posteam lost, null if tie
    df = df.with_columns(
        pl.when(pl.col("winner").is_null())
        .then(pl.lit(None).cast(pl.Float64))
        .when(pl.col("posteam") == pl.col("winner"))
        .then(pl.lit(1.0))
        .otherwise(pl.lit(0.0))
        .alias("wp_label")
    )

    return df


# ---------------------------------------------------------------------------
# Convenience builders
# ---------------------------------------------------------------------------

def _add_ep_sample_weights(df: pl.DataFrame) -> pl.DataFrame:
    """Add the nflscrapR/nflfastR EP sample-weight column ``weight`` (Total_W_Scaled).

    Down-weights plays that are far (in drives) from the next score and that occur in
    lopsided game states (garbage time), so the EP surface is fit on the informative
    plays. Requires ``next_score_drive`` (from compute_next_score_half), ``fixed_drive``
    and ``score_differential``. Normalisation is global over the supplied frame.
    """
    df = df.with_columns([
        (pl.col("next_score_drive") - pl.col("fixed_drive")).clip(lower_bound=0).alias("_dsd"),
        pl.col("score_differential").fill_null(0).abs().alias("_absdiff"),
    ])
    df = df.with_columns([
        pl.when(pl.col("_dsd").max() == pl.col("_dsd").min()).then(pl.lit(0.5))
        .otherwise((pl.col("_dsd").max() - pl.col("_dsd")) / (pl.col("_dsd").max() - pl.col("_dsd").min()))
        .alias("_dsd_w"),
        pl.when(pl.col("_absdiff").max() == pl.col("_absdiff").min()).then(pl.lit(0.5))
        .otherwise((pl.col("_absdiff").max() - pl.col("_absdiff")) / (pl.col("_absdiff").max() - pl.col("_absdiff").min()))
        .alias("_sd_w"),
    ])
    df = df.with_columns((pl.col("_dsd_w") + pl.col("_sd_w")).alias("_total_w"))
    df = df.with_columns(
        pl.when(pl.col("_total_w").max() == pl.col("_total_w").min()).then(pl.lit(1.0))
        .otherwise((pl.col("_total_w") - pl.col("_total_w").min())
                   / (pl.col("_total_w").max() - pl.col("_total_w").min()))
        .alias("weight")
    )
    return df.drop(["_dsd", "_absdiff", "_dsd_w", "_sd_w", "_total_w"])


#: Revision of :func:`build_training_frame`, stamped into every published ``nfl_pbp_train`` parquet.
#: Bump it with any change to the labels or ``make_model_mutations``: neither moves sdv-py's version
#: nor ``SCHEMA_REV``, so without it a republished frame would carry the old stamp.
TRAINING_FRAME_REV = 1


def build_training_frame(df: pl.DataFrame) -> pl.DataFrame:
    """The play-level training frame: ingested PBP with both labels and ``make_model_mutations()``.

    Every builder below starts here -- ``build_ep_training_set`` labels Next_Score_Half,
    ``build_wp_training_set`` the winner, and all of them apply ``make_model_mutations()`` -- then
    filters and selects its own rows and features. Each builder run on this frame returns what it
    returns on the ingested PBP (``tests/test_pbp_train_frame.py``), so the frame is published per
    season as ``nfl_pbp_train_{season}``. Two steps stay inside the builders because they cannot be
    per-season columns: the EP sample ``weight`` is normalised over the whole multi-season EP set,
    and EP maps the roof nflfastR's way (``nflfastr_roof=True``; the frame carries the default
    mapping WP / CP / xYAC train on).

    Rows keep the ingest order (``compute_winner`` joins with ``maintain_order="left"``; the ``_row``
    sort guards it). The frame also carries every ingest column, model outputs and outcomes included
    (``ep``, ``wp``, ``cp``, ``epa``, ``result``, final scores): they are not features, and the model
    outputs are in-sample for any season the shipped models were fit on.

    Args:
        df: Ingested PBP (nflverse dtypes), one or more seasons.

    Returns:
        ``df`` plus ``next_score_drive`` / ``next_score_half`` / ``next_score_class``,
        ``winner`` / ``wp_label`` and the mutation columns (home, roof, era, down one-hots).
    """
    out = compute_winner(compute_next_score_half(df.with_row_index("_row")))
    # the labellers' scratch columns all start with "_" (``_row`` included)
    return make_model_mutations(out.sort("_row")).drop(c for c in out.columns if c.startswith("_"))


def build_ep_training_set(
    df: pl.DataFrame, *, era: str = "nflfastr5", extra_cols: tuple[str, ...] = ()
) -> pl.DataFrame:
    """Full EP training set pipeline from raw nflverse PBP.

    1. Compute ``Next_Score_Half`` label (+ ``next_score_drive``).
    2. Add the nflscrapR/nflfastR sample ``weight`` (Total_W_Scaled).
    3. Apply ``make_model_mutations()`` (era/roof/down one-hots, home indicator).
    4. Filter to nflfastR's cal_data domain (non-null yardline + timeouts).
    5. Select ``EP_FEATURES + next_score_class + weight``.

    Args:
        df: Raw nflverse PBP frame (multiple seasons).
        era: Era bucketing (:data:`features.ERA_VARIANTS`); a variant adds ``era5``.
        extra_cols: Input columns to carry through (e.g. ``season``, ``ep`` for an evaluation frame).

    Returns:
        Training-ready DataFrame with EP_FEATURES columns + ``next_score_class`` + ``weight`` + ``extra_cols``.
    """
    df = compute_next_score_half(df)
    # nflfastR-data models/model_data.R: label every regular-season play, then train only on snaps with a down
    # (no kickoffs, PATs, two-point tries, timeouts or quarter ends), before the weights are normalised
    # (native_pbp frames carry no season_type / play_type / try results; there the down filter drops the tries)
    keep = [pl.col("down").is_not_null(), pl.col("game_seconds_remaining").is_not_null()]
    if "season_type" in df.columns:
        keep.append(pl.col("season_type") == "REG")
    if "play_type" in df.columns:
        keep.append(pl.col("play_type").is_in(["field_goal", "no_play", "pass", "punt", "run", "qb_spike"]))
    keep += [pl.col(c).is_null() for c in ("two_point_conv_result", "extra_point_result") if c in df.columns]
    df = df.filter(*keep)
    df = _add_ep_sample_weights(df)
    df = make_model_mutations(df, nflfastr_roof=True, era=era)
    # Match nflfastR's cal_data filter (MODELS.R): drop plays missing yardline or timeouts.
    df = df.filter(
        pl.col("yardline_100").is_not_null()
        & pl.col("posteam_timeouts_remaining").is_not_null()
        & pl.col("defteam_timeouts_remaining").is_not_null()
    )
    return df.select([*era_features(EP_FEATURES, era), "next_score_class", "weight", *extra_cols])


def build_wp_training_set(
    df: pl.DataFrame,
    *,
    variant: Literal["spread", "naive"] = "spread",
) -> pl.DataFrame:
    """Full WP training set pipeline from raw nflverse PBP.

    1. Compute ``Winner`` label + ``wp_label``.
    2. Apply ``make_model_mutations()``.
    3. Inline WP feature engineering (spread_time, Diff_Time_Ratio, receive_2h_ko).
    4. Filter regulation plays (qtr <= 4), and drop tied games (``wp_label`` null) and rows with no team:
       :func:`compute_winner` labels those a loss, and nflfastR's MODELS.R drops them (its label is NA there).

    Args:
        df: Raw nflverse PBP frame.
        variant: ``"spread"`` or ``"naive"``.

    Returns:
        Training-ready DataFrame with WP feature columns + ``label`` (0.0/1.0).
    """
    from .features import _add_receive_2h_ko, _add_wp_aux

    df = compute_winner(df)
    df = make_model_mutations(df)
    df = df.filter(pl.col("qtr") <= 4)
    df = _add_wp_aux(df)
    df = _add_receive_2h_ko(df)
    # Drop tied games (wp_label null) and rows with no team (null, or "" in nflverse 1999-2000) before selecting final columns
    df = df.filter(pl.col("wp_label").is_not_null() & (pl.col("posteam").fill_null("") != ""))
    feats = WP_SPREAD_FEATURES if variant == "spread" else WP_NAIVE_FEATURES
    return df.select([*feats, pl.col("wp_label").alias("label")])


#: First season the CP model trains on (see ``build_cp_training_set``): nflverse names a receiver on
#: incompletions from 2009, and the valid-pass filter needs one.
CP_FIRST_SEASON = 2009


def build_cp_training_set(df: pl.DataFrame, *, era: str = "nflfastr5") -> pl.DataFrame:
    """Full CP training set pipeline from raw nflverse PBP.

    1. Floor to season >= ``CP_FIRST_SEASON`` (2009). nflfastR's MODELS.R starts CP at 2006, the
       first season with air yards, but nflverse's pbp names no receiver on 2006-08 incompletions
       (0.2-0.4%, against 96% from 2009), and ``valid_pass`` needs one. Those seasons then entered
       training as completions alone (99.7% complete), and their era2 rows taught the model that
       2006-13 passes complete 8.5 points more often than they do: cp ran +0.085 against nflfastR
       on every 2006-13 pass, and CPOE as far below. From 2009 the 2006-13 error is 0.008.
    2. Apply ``make_model_mutations()`` (era/roof/down one-hots, home indicator).
    3. Apply ``prepare_cp_data()`` (air_is_zero, pass_middle, distance_to_sticks, valid_pass).
    4. Filter to valid passes only (``valid_pass == 1``).
    5. Select ``CP_FEATURES + complete_pass``.

    Args:
        df: Raw nflverse PBP frame containing pass play columns.
        era: Era bucketing (:data:`features.ERA_VARIANTS`); a variant adds ``era5``.

    Returns:
        Training-ready DataFrame with ``CP_FEATURES`` columns + ``complete_pass`` label.
    """
    df = df.filter(pl.col("season") >= CP_FIRST_SEASON)
    df = make_model_mutations(df, era=era)
    df = prepare_cp_data(df)
    df = df.filter(pl.col("valid_pass") == 1.0)
    return df.select([*era_features(CP_FEATURES, era), "complete_pass"])


def build_xyac_training_set(df: pl.DataFrame, *, era: str = "nflfastr5") -> pl.DataFrame:
    """Full xYAC training set pipeline from raw nflverse PBP.

    Faithful port of ``nflverse-pbp/models/train_xyac_model.R``. Same completed-pass
    feature family as CP plus ``distance_to_goal``; the label is a 76-class multinomial
    over clamped yards-after-catch buckets.

    1. Apply ``make_model_mutations()`` (era/roof/down one-hots, home indicator).
    2. Apply ``prepare_xyac_data()`` (CP mutations + ``distance_to_goal``; keeps
       ``yards_after_catch`` + ``complete_pass`` for filtering + labelling).
    3. Filter to the xYAC training domain (mirrors train_xyac_model.R):
         - ``season >= 2006`` (air_yards available from the CPOE era).
         - ``complete_pass == 1`` (YAC is only defined on completions).
         - ``yards_after_catch`` non-null and ``>= -20``.
         - ``air_yards`` non-null and in ``[-15, 70)``.
         - ``air_yards < yardline_100`` (catch spot not past the goal line).
         - ``pass_location`` non-null.
    4. Build ``label`` = ``clamp(yards_after_catch, -5, 70) + 5`` → integers ``0..75``.
    5. Select ``XYAC_FEATURES + label``.

    Args:
        df: Raw nflverse PBP frame containing pass play columns + ``yards_after_catch``.
        era: Era bucketing (:data:`features.ERA_VARIANTS`); a variant adds ``era5``.

    Returns:
        Training-ready DataFrame with ``XYAC_FEATURES`` columns + ``label`` (Int32, 0–75).
    """
    df = df.filter(pl.col("season") >= 2006)
    df = make_model_mutations(df, era=era)
    df = prepare_xyac_data(df)
    df = df.filter(
        (pl.col("complete_pass") == 1)
        & pl.col("yards_after_catch").is_not_null()
        & (pl.col("yards_after_catch") >= -20.0)
        & pl.col("air_yards").is_not_null()
        & (pl.col("air_yards") >= -15.0)
        & (pl.col("air_yards") < 70.0)
        & (pl.col("air_yards") < pl.col("yardline_100"))
        & pl.col("pass_location").is_not_null()
    )
    # label = clamp(yards_after_catch, -5, 70) + 5  → 0..75 (XYAC_NUM_CLASSES buckets).
    df = df.with_columns(
        (pl.col("yards_after_catch").clip(-5.0, 70.0) + 5.0)
        .round(0)
        .cast(pl.Int32)
        .clip(0, XYAC_NUM_CLASSES - 1)
        .alias("label")
    )
    return df.select([*era_features(XYAC_FEATURES, era), "label"])
