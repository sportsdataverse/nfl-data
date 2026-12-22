"""Real opening sequences from the incomplete 2000 Shield season."""

from pathlib import Path

import polars as pl
from native_pbp.cli import _restore_2000_opening_scores


def test_only_credited_first_row_kicks_get_tied_start():
    before = pl.read_parquet(
        Path(__file__).parents[1] / "fixtures/shield_thin/opening_2000.parquet"
    )
    after = _restore_2000_opening_scores(before)
    scores = ["posteam_score", "defteam_score", "score_differential"]
    assert before.schema == after.schema
    assert before.drop(scores).equals(after.drop(scores))
    first = before["game_id"].is_first_distinct()
    kicks = first & (before["kickoff_attempt"] == 1).fill_null(False)
    assert first.sum() == 257 and kicks.sum() == 241
    assert before.filter(~kicks).equals(after.filter(~kicks))
    for c in scores:
        assert before[c].filter(kicks).null_count() == 241
        assert after[c].filter(kicks).to_list() == [0] * 241
    returns = after.filter(kicks & (after["touchdown"] == 1))
    assert returns.select("game_id", "score_differential_post").sort("game_id").rows() == [
        ("2000_07_ATL_STL", 6),
        ("2000_19_PHI_NYG", 6),
    ]
    assert _restore_2000_opening_scores(after).equals(after)
