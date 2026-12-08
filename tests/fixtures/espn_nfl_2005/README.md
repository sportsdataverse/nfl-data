# espn_nfl_2005 fixture

One real 2005 game whose ESPN plays carry no text: ESPN event 250911002 (2005 week 1, HOU @ BUF), its
summary (`raw/`), core play items (`plays/`) and crosswalk row from `sportsdataverse/nfl-raw` `nfl/espn/`,
laid out like the raw library, plus the game's rows of this repo's published `nfl_model_pbp` 2005
(`model_pbp_2005_HOU_BUF.parquet`: `game_id`, `play_id`, `qtr`, `time`, `play_type`, `desc`, `down`, `ydstogo`, `yardline_100`, and the
`yards_gained` / `rush_attempt` / `rusher_player_name` oracle). Used by the `nfl_feed` tests.

Refresh:

    cp ../nfl-raw/nfl/espn/raw/2005/250911002.json.gz tests/fixtures/espn_nfl_2005/raw/2005/
    cp ../nfl-raw/nfl/espn/plays/2005/250911002.json.gz tests/fixtures/espn_nfl_2005/plays/2005/
    gh release download nfl_model_pbp -R sportsdataverse/sportsdataverse-data -p model_pbp_2005.parquet
    # then keep game_id == "2005_01_HOU_BUF" and the columns above
