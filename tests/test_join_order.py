"""The training joins keep their left frame's row order (``maintain_order="left"``).

polars guarantees no row order for a join without ``maintain_order``. Its eager engine happens to keep
the left order on frames this size, so the plain fixtures pass with or without the argument; the
streaming engine does reorder. Here every ``DataFrame.join`` runs on the streaming engine, so dropping
``maintain_order="left"`` from any of the three joins fails.
"""

from pathlib import Path

import polars as pl
import pytest
from model_training.decision_models.features import prepare_wp_data
from model_training.play_level.features import _add_receive_2h_ko
from model_training.play_level.ingest import to_nflverse_dtypes
from model_training.play_level.label import compute_winner
from polars.testing import assert_frame_equal

FIXTURE = Path(__file__).parent / "fixtures" / "model_pbp" / "model_pbp_2024.parquet"
_EAGER_JOIN = pl.DataFrame.join


def _streaming_join(self, other, *args, **kwargs):
    return self.lazy().join(other.lazy(), *args, **kwargs).collect(engine="streaming")


@pytest.fixture(scope="module")
def plays() -> pl.DataFrame:
    """The two real 2024 games, copied under 20 game ids (~6,700 rows: enough for the streaming
    engine to split the join), shuffled so the row order is not the key order."""
    raw = to_nflverse_dtypes(pl.read_parquet(FIXTURE))
    copies = [raw.with_columns(pl.col("game_id") + f"_{i:02d}") for i in range(20)]
    df = pl.concat(copies).sample(fraction=1.0, shuffle=True, seed=7)
    # prepare_wp_data reads nfl4th's cal_data `Winner` (team, or "TIE")
    winner = compute_winner(df).select("game_id", "winner").unique("game_id")
    return (
        df.join(winner, on="game_id", how="left", maintain_order="left")
        .with_columns(pl.col("winner").fill_null("TIE").alias("Winner"))
        .drop("winner")
    )


@pytest.mark.parametrize("build", [compute_winner, _add_receive_2h_ko, prepare_wp_data])
def test_join_keeps_the_input_row_order(plays, build, monkeypatch):
    expected = build(plays)  # eager engine: the input order
    assert expected.height > 1000
    monkeypatch.setattr(pl.DataFrame, "join", _streaming_join)
    assert_frame_equal(build(plays), expected)


def test_the_streaming_engine_does_reorder_an_unordered_join(plays):
    """Guards the test above: without maintain_order the streaming join must reorder this frame,
    or the parametrized test could not fail."""
    keys = plays.select("game_id").unique()
    ordered = _EAGER_JOIN(plays.with_row_index("_r"), keys, on="game_id", how="left")
    unordered = _streaming_join(plays.with_row_index("_r"), keys, on="game_id", how="left")
    assert ordered["_r"].to_list() == list(range(plays.height))
    assert unordered["_r"].to_list() != ordered["_r"].to_list()
