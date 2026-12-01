"""Feature engineering for NFL EP/WP/CP models.

Python translation of:
  nflfastR/R/helper_add_ep_wp.R  → make_model_mutations, prepare_wp_data, prepare_ep_data
  nflfastR/R/helper_add_cp_cpoe.R → prepare_cp_data

All functions accept and return polars DataFrames.
"""

from __future__ import annotations

import polars as pl

from .constants import (
    CP_FEATURES,
    EP_FEATURES,
    SPREAD_TIME_DECAY_EXPONENT,
    WP_NAIVE_FEATURES,
    WP_SPREAD_FEATURES,
    XYAC_FEATURES,
)

# Era boundary years (left-inclusive, right-exclusive) matching nflfastR's documented
# buckets: 1999-2001, 2002-2005, 2006-2013, 2014-2017, 2018+ (opensourcefootball EP/WP
# models post). Prior cutoffs (2001, 2019) misbucketed 2001 -> era1 and 2018 -> era3.
_ERA_BOUNDS: list[tuple[int, int, str]] = [
    (0, 2002, "era0"),  # 1999-2001 (pre-expansion)
    (2002, 2006, "era1"),  # 2002-2005 (pre-CPOE)
    (2006, 2014, "era2"),  # 2006-2013 (pre-LOB rules change)
    (2014, 2018, "era3"),  # 2014-2017
    (2018, 9999, "era4"),  # 2018+
]


def _era5_at(first: int) -> list[tuple[int, int, str]]:
    return [*_ERA_BOUNDS[:-1], (2018, first, "era4"), (first, 9999, "era5")]


#: era bucketings for the retrain comparison (compare-only; published models use ``nflfastr5``).
#: The era5 break years are the owner's two candidates (2026-11-24), tested against nflfastR's five.
ERA_VARIANTS: dict[str, list[tuple[int, int, str]]] = {
    "nflfastr5": _ERA_BOUNDS,
    "era5_2023": _era5_at(2023),
    "era5_2024": _era5_at(2024),
}


def era_features(features: list[str], era: str = "nflfastr5") -> list[str]:
    """``features`` with ``era5`` inserted after ``era4`` when the variant has a fifth break."""
    if era not in ERA_VARIANTS:
        raise ValueError(f"Unknown era variant {era!r}; expected one of {sorted(ERA_VARIANTS)}.")
    if era == "nflfastr5" or "era4" not in features:
        return list(features)
    i = features.index("era4") + 1
    return [*features[:i], "era5", *features[i:]]


def make_model_mutations(
    df: pl.DataFrame, *, nflfastr_roof: bool = False, era: str = "nflfastr5"
) -> pl.DataFrame:
    """Add all derived columns needed by EP, WP, and CP models.

    Mirrors nflfastR's ``make_model_mutations()`` + relevant parts of
    ``prepare_wp_data()`` for the columns computed at mutation time.

    Added columns (appended; existing columns unchanged):
        home, retractable, dome, outdoors,
        era0..era4, down1..down4

    ``nflfastr_roof=True`` maps the roof the way nflfastR's ``model_roof`` does (EP only, since #84).
    The default keeps the mapping CP, xYAC and the decision models were trained on, and that their
    sdv-py appliers still read; move one to the nflfastR mapping only together with its applier.

    ``era`` picks the era bucketing (:data:`ERA_VARIANTS`); an ``era5_*`` variant ends ``era4`` at
    its break and adds ``era5``. The default is nflfastR's five eras, which every published model uses.
    """
    # home indicator
    df = df.with_columns((pl.col("posteam") == pl.col("home_team")).cast(pl.Float64).alias("home"))

    if nflfastr_roof:
        # nflfastR's model_roof (helper_add_nflscrapr_mutations.R): a missing, open or closed roof is retractable,
        # so a retractable stadium is one state whatever the roof did that day
        model_roof = (
            pl.when(pl.col("roof").is_null() | pl.col("roof").is_in(["open", "closed"]))
            .then(pl.lit("retractable"))
            .otherwise(pl.col("roof"))
        )
        df = df.with_columns(
            (model_roof == "retractable").cast(pl.Float64).alias("retractable"),
            (model_roof == "dome").cast(pl.Float64).alias("dome"),
            (model_roof == "outdoors").cast(pl.Float64).alias("outdoors"),
        )
    else:
        # legacy: 'closed' and 'dome' both map to dome=1
        df = df.with_columns(
            (pl.col("roof") == "retractable").cast(pl.Float64).alias("retractable"),
            pl.when(pl.col("roof").is_in(["dome", "closed"]))
            .then(pl.lit(1.0))
            .otherwise(pl.lit(0.0))
            .alias("dome"),
            pl.when(~pl.col("roof").is_in(["retractable", "dome", "closed"]))
            .then(pl.lit(1.0))
            .otherwise(pl.lit(0.0))
            .alias("outdoors"),
        )

    # era buckets from season
    if era not in ERA_VARIANTS:
        raise ValueError(f"Unknown era variant {era!r}; expected one of {sorted(ERA_VARIANTS)}.")
    era_exprs = [
        pl.when((pl.col("season") >= lo) & (pl.col("season") < hi))
        .then(pl.lit(1.0))
        .otherwise(pl.lit(0.0))
        .alias(name)
        for lo, hi, name in ERA_VARIANTS[era]
    ]
    df = df.with_columns(era_exprs)

    # down one-hot
    df = df.with_columns(
        (pl.col("down") == 1).cast(pl.Float64).alias("down1"),
        (pl.col("down") == 2).cast(pl.Float64).alias("down2"),
        (pl.col("down") == 3).cast(pl.Float64).alias("down3"),
        (pl.col("down") == 4).cast(pl.Float64).alias("down4"),
    )

    return df


def _add_wp_aux(df: pl.DataFrame) -> pl.DataFrame:
    """Add WP-specific derived columns: elapsed_share, spread_time, Diff_Time_Ratio."""
    df = df.with_columns(
        ((3600.0 - pl.col("game_seconds_remaining")) / 3600.0).alias("elapsed_share")
    )
    # posteam_spread: if home, use spread_line (negative = favoured); if away, negate
    df = df.with_columns(
        pl.when(pl.col("home") == 1.0)
        .then(pl.col("spread_line"))
        .otherwise(-pl.col("spread_line"))
        .alias("posteam_spread")
    )
    # spread_time = posteam_spread * exp(SPREAD_TIME_DECAY_EXPONENT * elapsed_share) -- the fitted
    # constant lives in constants.py and is written into every WP model card.
    df = df.with_columns(
        (
            pl.col("posteam_spread") * (pl.col("elapsed_share") * SPREAD_TIME_DECAY_EXPONENT).exp()
        ).alias("spread_time")
    )
    # Diff_Time_Ratio = score_differential / exp(SPREAD_TIME_DECAY_EXPONENT * elapsed_share)
    df = df.with_columns(
        (
            pl.col("score_differential")
            / (pl.col("elapsed_share") * SPREAD_TIME_DECAY_EXPONENT).exp()
        ).alias("Diff_Time_Ratio")
    )
    return df


def _add_receive_2h_ko(df: pl.DataFrame) -> pl.DataFrame:
    """Add receive_2h_ko: 1 when posteam received the second-half kickoff.

    Logic mirrors nflfastR:
        grouped by game_id, find the first non-null defteam across all plays
        (this is the team that was defending on the opening play of the game —
        i.e. the team that kicked off → so they RECEIVE in the second half).
        receive_2h_ko = 1 iff (qtr <= 2) AND (posteam == first_defteam_in_game)
    """
    first_defteam = (
        df.filter(pl.col("defteam").is_not_null())
        .group_by("game_id")
        .agg(pl.col("defteam").first().alias("first_defteam"))
    )
    df = df.join(first_defteam, on="game_id", how="left", maintain_order="left")
    df = df.with_columns(
        pl.when((pl.col("qtr") <= 2) & (pl.col("posteam") == pl.col("first_defteam")))
        .then(pl.lit(1.0))
        .otherwise(pl.lit(0.0))
        .alias("receive_2h_ko")
    ).drop("first_defteam")
    return df


def prepare_ep_data(df: pl.DataFrame) -> pl.DataFrame:
    """Select and order columns for EP model inference / training.

    Args:
        df: DataFrame that has already been passed through ``make_model_mutations()``.

    Returns:
        DataFrame with exactly ``EP_FEATURES`` columns in canonical order.
    """
    return df.select(EP_FEATURES)


def prepare_wp_data(df: pl.DataFrame, *, variant: str = "spread") -> pl.DataFrame:
    """Select and order columns for WP model inference / training.

    Args:
        df: DataFrame that has already been passed through ``make_model_mutations()``.
        variant: ``"spread"`` (default) or ``"naive"``.

    Returns:
        DataFrame with exactly ``WP_SPREAD_FEATURES`` or ``WP_NAIVE_FEATURES`` columns.
        Plays with ``qtr > 4`` (overtime) are dropped — WP models are trained on
        regulation only.
    """
    df = df.filter(pl.col("qtr") <= 4)
    df = _add_wp_aux(df)
    df = _add_receive_2h_ko(df)
    feats = WP_SPREAD_FEATURES if variant == "spread" else WP_NAIVE_FEATURES
    return df.select(feats)


def prepare_cp_data(df: pl.DataFrame) -> pl.DataFrame:
    """Prepare CP model features + valid_pass flag.

    Args:
        df: DataFrame that has already been passed through ``make_model_mutations()``.

    Returns:
        DataFrame with ``CP_FEATURES`` columns + ``valid_pass`` (0.0 / 1.0).
        Callers should filter ``valid_pass == 1`` before training / inference.
    """
    df = df.with_columns(
        (pl.col("air_yards") == 0.0).cast(pl.Float64).alias("air_is_zero"),
        (pl.col("pass_location") == "middle").cast(pl.Float64).alias("pass_middle"),
        (pl.col("air_yards") - pl.col("ydstogo")).alias("distance_to_sticks"),
    )
    # valid_pass: complete|incomplete|interception AND air_yards in [-15, 70) AND has receiver + location
    df = df.with_columns(
        pl.when(
            (
                (pl.col("complete_pass") == 1)
                | (pl.col("incomplete_pass") == 1)
                | (pl.col("interception") == 1)
            )
            & pl.col("air_yards").is_not_null()
            & (pl.col("air_yards") >= -15.0)
            & (pl.col("air_yards") < 70.0)
            & (
                pl.col("receiver_player_id").is_not_null()
                | pl.col("receiver_player_name").is_not_null()
            )
            & pl.col("pass_location").is_not_null()
        )
        .then(pl.lit(1.0))
        .otherwise(pl.lit(0.0))
        .alias("valid_pass")
    )
    # Keep complete_pass (the CP label) when present so build_cp_training_set can
    # select it; absent at inference time, where only the features are needed.
    keep = [*CP_FEATURES, *(["era5"] if "era5" in df.columns else []), "valid_pass"]  # era5: an era variant
    if "complete_pass" in df.columns:
        keep.append("complete_pass")
    return df.select(keep)


def prepare_xyac_data(df: pl.DataFrame) -> pl.DataFrame:
    """Prepare xYAC model features.

    Mirrors :func:`prepare_cp_data` (the closest analog — same completed-pass feature
    family) and adds ``distance_to_goal`` (= ``yardline_100`` - ``air_yards``, i.e. the
    yardline at the catch point). Reuses the CP mutations: ``air_is_zero``,
    ``pass_middle``, ``distance_to_sticks``.

    Args:
        df: DataFrame that has already been passed through ``make_model_mutations()``.

    Returns:
        DataFrame with ``XYAC_FEATURES`` columns. ``yards_after_catch`` and
        ``complete_pass`` are retained when present so ``build_xyac_training_set`` can
        apply its filter + build the 76-class label; absent at inference time, where
        only the features are needed.
    """
    df = df.with_columns(
        (pl.col("air_yards") == 0.0).cast(pl.Float64).alias("air_is_zero"),
        (pl.col("pass_location") == "middle").cast(pl.Float64).alias("pass_middle"),
        (pl.col("air_yards") - pl.col("ydstogo")).alias("distance_to_sticks"),
        (pl.col("yardline_100") - pl.col("air_yards")).alias("distance_to_goal"),
    )
    keep = [*XYAC_FEATURES, *(["era5"] if "era5" in df.columns else [])]  # era5: an era variant
    # Keep the raw filter/label sources when present (training); absent at inference.
    for extra in ("yards_after_catch", "complete_pass", "pass_location"):
        if extra in df.columns:
            keep.append(extra)
    return df.select(keep)


def label_next_score_half(df: pl.DataFrame) -> pl.DataFrame:
    """Pass through or validate a DataFrame that already has next_score_class column.

    During training, ``next_score_class`` (0–6) is computed from the nflverse PBP
    ``next_score_half`` / ``result`` columns by the ingest phase. This function is
    a thin validator that coerces the column to Int32 and confirms range.

    Args:
        df: DataFrame with a ``next_score_class`` column (0–6 integer or float).

    Returns:
        DataFrame with ``next_score_class`` as Int32, values clipped to [0, 6].
    """
    return df.with_columns(pl.col("next_score_class").cast(pl.Int32).clip(0, 6))
