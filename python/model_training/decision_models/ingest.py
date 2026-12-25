"""Ingest nflverse play-by-play for the NFL model suite (decision_models).

The decision_models trainers need columns play_level's ``REQUIRED_COLUMNS`` superset does
not all carry (``two_point_conv_result``, ``sp`` / ``field_goal_result``,
``kick_distance``, ``return_yards``, ``first_down_penalty``, ``penalty_yards``,
``play_type_nfl``, ``desc``, …). The simplest faithful source is sdv-py's
``load_nfl_pbp(source="nflverse")``, which ships the full nflverse PBP schema
(spread_line / total_line / roof / wp / vegas_wp / kick_distance included).
"""

from __future__ import annotations

from typing import List

import polars as pl

__all__ = ["load_training_pbp"]


def load_training_pbp(seasons: List[int], *, source: str = "nflverse") -> pl.DataFrame:
    """Load training PBP for the decision_models models.

    Args:
        seasons: Seasons to load (e.g. ``list(range(2006, 2020))``).
        source: ``"nflverse"`` (default) → sdv-py ``load_nfl_pbp`` full schema; ``"sdv"`` → our
            ``nfl_model_pbp`` (:func:`model_training.play_level.ingest.load_sdv_pbp`).

    Returns:
        Concatenated polars DataFrame carrying the full nflverse PBP columns.

    Raises:
        ValueError: If ``source`` is unknown, or any requested season returns no rows.

    Example:
        Load the xpass training span::

            from model_training.decision_models.ingest import load_training_pbp
            df = load_training_pbp(list(range(2006, 2020)))
    """
    if source == "sdv":
        from model_training.play_level.ingest import load_sdv_pbp

        return load_sdv_pbp(seasons, validate=False)
    if source != "nflverse":
        raise ValueError(f"Unknown source {source!r}; decision_models supports 'nflverse' and 'sdv'.")
    from sportsdataverse.nfl import load_nfl_pbp

    # Load per-season and concat with diagonal_relaxed: across a wide span (e.g.
    # 1999-2025) some nflverse columns drift dtype between seasons (``goal_to_go``
    # is Int32 in some years, Float64 in others), which a strict multi-season
    # vstack rejects. diagonal_relaxed unions columns and upcasts conflicting
    # dtypes to a common supertype, so the full-history span loads cleanly.
    frames: List[pl.DataFrame] = []
    empty: List[int] = []
    for s in seasons:
        d = load_nfl_pbp(seasons=[s], source="nflverse")
        if not isinstance(d, pl.DataFrame):
            d = pl.from_pandas(d)
        if d.height:
            frames.append(d)
        else:
            empty.append(s)
    if not frames:
        raise ValueError(f"No PBP returned for seasons {seasons}.")
    # a fit on fewer seasons than asked is a silent defect -- and its model card would list them
    if empty:
        raise ValueError(f"No PBP returned for season(s) {empty} of the requested span {seasons}.")
    return pl.concat(frames, how="diagonal_relaxed")
