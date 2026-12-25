# Runs a penalty wiped out, 2024

`wiped_runs_2024.parquet` is every play of one 2024 game from the published `nfl_model_pbp`
(`model_pbp_2024.parquet`, downloaded 2026-12-22, before the fix) with nflverse's `rush` for the
same play as `nflverse_rush` (`play_by_play_2024.parquet`, joined on `game_id, play_id`). It is the
2024 game with the most wiped-out runs on which ours and nflverse agree everywhere else.
