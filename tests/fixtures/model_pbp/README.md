# model_pbp fixture

`model_pbp_2024.parquet`: two whole games (`2024_01_BAL_KC`, `2024_18_CIN_PIT`, 336 plays x 430
columns) cut from the committed `nfl/model_pbp/model_pbp_2024.parquet` on 2026-12-01, with its file
metadata (`processing_version` `0.2.0b1+604fcff0.14`, `season`, `generated_at_utc`) kept. Real
published data, not synthetic. Read by `tests/test_pbp_train_frame.py` and
`tests/nfl_model_publish/test_seasons.py` and `tests/test_team_boards.py`.
