# Miami rushers in 2012

The capture reproduces the Miami name collision in nflfastR and the Shield build.
The four Matt Moore kneels in Week 8 win the team and season vote for M.Moore.
The source lists number 14 on both end runs. Marlon Moore wore 14 and Matt wore 8.

- `miami_2012.parquet` contains all six 2012 Miami plays that clean to the rusher
  name M.Moore. Preserve the order and columns read by `_add_player_ids` plus
  the jersey description, week, kneel, play type, attempt, rushing yards and penalty
  fields. Capture immediately before name resolution in `native_pbp.cli.build_season`
  at nfl-data 8de80394 with nfl-raw tree 31d52711421a (nfl/raw/2012) and
  sportsdataverse-py d9395a22. Select the six rows by their post-clean names.
- `miami_2012_roster.csv` projects the nflverse 2012 weekly roster onto GSIS IDs
  00-0025708 and 00-0027356 for weeks 6, 8 and 12. Sort by week and ID.

On 2012_06_STL_MIA play 1428, defensive offside nullified the run. The only
recorded stat is penalty 93. On 2012_12_SEA_MIA play 2798, rush stat 10 credits
Marlon's ID with nine yards. The [team's season statistics](https://www.miamidolphins.com/team/stats/2012/)
and [Seattle box score](https://www.pro-football-reference.com/boxscores/201211250mia.htm)
agree. The correction is limited to the cleaned identity. The underlying stats
and nflfastR-compatible cleaner stay unchanged.
