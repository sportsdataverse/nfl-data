# jersey_numbers fixtures

Real plays and roster rows for `tests/native_pbp/test_jersey_numbers.py`, cut on 2026-12-22.

| fixture | rows | source |
| --- | --- | --- |
| `plays.parquet` | 1,930 | `2001_12_BUF_SF` (154), Atlanta's 2002 offense (`posteam == "ATL"`, all 1,528 plays), `2002_16_NYJ_NE` play 948, Chicago's offense in `2002_10_NE_CHI` (85) and `2025_01_KC_LAC` (162) from `model_pbp_{season}.parquet` on the `nfl_model_pbp` release tag of `sportsdataverse/sportsdataverse-data`, cut to what `_add_player_ids` and `_add_jersey_numbers` read |
| (oracle columns `nflverse_*`) | | `play_by_play_{season}.parquet` on the `pbp` release tag of `nflverse/nflverse-data`: the four jersey columns and `receiver_player_id`, joined on `game_id, play_id` |
| `rosters.parquet` | 393 | `_build_jersey_lookup(season)` (nflverse season and weekly rosters) for the players of those plays, 2025 cut to week 1 and the season roster |

sha256 of the source files as downloaded that day:

| season | nfl_model_pbp | nflverse pbp |
| --- | --- | --- |
| 2001 | `4fd698242a8e6a56e781257815787e64ca9212e0b308f3c63a700cb51d9c8799` | `e20b8daec5284495c3a81c933ae9efa1843ecbd6a1bea6a16239cb3814276c9b` |
| 2002 | `2b74c53dfe75ee8cb0317f3c51ba6d9807d1d675e8ea691e08eea352df225e36` | `eb60a9dc72948ecae720392455147d147d3753f51419bd2219f181b0c5e8f67c` |
| 2025 | `a0993efda726810e88f778aa13e6e4590cfa5dc6afd72ca6bad03344f18ad1ac` | `2630195f81ef6ddbcc163fd9167eff2ea7a6a0a2bfc38fefbaaa59e7f5897321` |

nflverse data (c) nflverse contributors, CC BY 4.0.
