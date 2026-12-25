"""Record five real drives for ``test_a_drive_pays_each_offense_for_its_own_plays``.

Run from the repo root: ``python tests/fixtures/drive_points/record.py``. Every row and column of those drives in the
committed ``nfl/model_pbp`` season files (read 2026-12-16); CI checks out only the 2024 file.
Drive 13 of ``2011_13_DET_NO`` holds plays the feed lists twice; a 2011 file built with ``native_pbp/repeats.py`` drops
them and may number its drives differently, so keep the recorded one.
"""

from pathlib import Path

import polars as pl

DRIVES = {
    "2011_13_DET_NO": 13,
    "2023_13_ARI_PIT": 14,
    "2025_01_CAR_JAX": 5,
    "2025_01_MIN_CHI": 14,
    "2025_02_SEA_PIT": 18,
}

if __name__ == "__main__":
    frames = [
        pl.read_parquet(f"nfl/model_pbp/model_pbp_{game[:4]}.parquet").filter(
            (pl.col("game_id") == game) & (pl.col("fixed_drive") == drive)
        )
        for game, drive in DRIVES.items()
    ]
    out = pl.concat(frames, how="diagonal_relaxed")
    out.write_parquet(Path(__file__).with_name("drives.parquet"))
    print(out.shape)
