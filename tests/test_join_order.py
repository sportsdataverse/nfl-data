"""The training joins keep their left frame's row order (``maintain_order="left"``).

polars guarantees no row order for a join without ``maintain_order``. Its eager engine happens to keep
the left order on frames this size, so the plain fixtures pass with or without the argument; the
streaming engine, run on two or more threads, does reorder. Here every ``DataFrame.join`` runs on the
streaming engine, so dropping ``maintain_order="left"`` from any of the three joins fails. On a
single-thread polars (``POLARS_MAX_THREADS=1``) the streaming engine keeps the order too, and these
tests skip rather than pass without checking anything.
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


def _streaming_join(self, other, *args, **kwargs):
    return self.lazy().join(other.lazy(), *args, **kwargs).collect(engine="streaming")


@pytest.fixture(scope="module")
def plays() -> pl.DataFrame:
    """The two real 2024 games, copied under 20 game ids (6,720 rows: enough for the streaming engine
    to split the join), in play order, so every label stays the real one."""
    raw = to_nflverse_dtypes(pl.read_parquet(FIXTURE))
    df = pl.concat([raw.with_columns(pl.col("game_id") + f"_{i:02d}") for i in range(20)])
    # prepare_wp_data reads nfl4th's cal_data `Winner` (team, or "TIE")
    winner = compute_winner(df).select("game_id", pl.col("winner").fill_null("TIE").alias("Winner"))
    return df.join(winner.unique("game_id"), on="game_id", how="left", maintain_order="left")


@pytest.fixture(scope="module")
def streaming_reorders(plays) -> bool:
    """Whether an unordered streaming join reorders this frame on this host (it does on 2+ threads)."""
    out = _streaming_join(
        plays.with_row_index("_r"), plays.select("game_id").unique(), on="game_id", how="left"
    )
    return out["_r"].to_list() != list(range(plays.height))


@pytest.mark.parametrize("build", [compute_winner, _add_receive_2h_ko, prepare_wp_data])
def test_join_keeps_the_input_row_order(plays, streaming_reorders, build, monkeypatch):
    if not streaming_reorders:
        pytest.skip(
            "the streaming engine kept the row order on this host (one thread?): no check possible"
        )
    expected = build(plays)  # eager engine: the input order
    assert expected.height > 1000
    monkeypatch.setattr(pl.DataFrame, "join", _streaming_join)
    assert_frame_equal(build(plays), expected)
