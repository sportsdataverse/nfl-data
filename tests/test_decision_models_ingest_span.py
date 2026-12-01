"""decision_models.ingest.load_training_pbp refuses a span with a season that returned no rows."""

import polars as pl
import pytest
from model_training.decision_models import ingest


def test_a_season_with_no_rows_fails_the_span(monkeypatch):
    import sportsdataverse.nfl as nfl

    def fake(seasons, source):  # 2000 returns nothing, as an nflverse outage would
        return pl.DataFrame({"season": [] if seasons == [2000] else seasons})

    monkeypatch.setattr(nfl, "load_nfl_pbp", fake)
    assert ingest.load_training_pbp([1999, 2001])["season"].to_list() == [1999, 2001]
    with pytest.raises(ValueError, match=r"season\(s\) \[2000\]"):
        ingest.load_training_pbp([1999, 2000, 2001])
