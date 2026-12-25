# Where `nfl_model_pbp` differs from nflverse, and why

`nfl_model_pbp` has all 372 columns of nflverse's `play_by_play`. This page lists the values that
still differ in the 95 columns added for parity (ACC-2026-0313), and the reason. Every count is
rows of our build against nflverse's release, joined on `game_id, play_id`, measured on 2026-12-22
on full local builds of 16 seasons: 1999-2005, 2011, 2012, 2015, 2016, 2020, 2021, 2023, 2025 and
2026. A column not named here had no difference in those seasons.

The published files carry these values only once a season is rebuilt with this code.

## Our own models

These come from our models, so they are close to nflverse and never equal.

| columns | reason |
| --- | --- |
| `vegas_home_wp`, `home_wp_post`, `away_wp_post` | our win probability model |
| `extra_point_prob` | our field goal model (mean difference about 0.001) |
| `two_point_conversion_prob` | a constant, where nflverse's older seasons carry other values |

## Not in the Shield feed

| columns | seasons | reason |
| --- | --- | --- |
| `end_yard_line`, `end_clock_time`, `st_play_type` | 2001-2002 | nflverse has them from an older feed; ours has none |
| `nfl_api_id` | 2001-2002 | nflverse has the older feed's id for the game |
| `start_time` | 2006-2014 | 1 to 9 games a season have no `summary.startTime`; two more carry a wrong time (`2009_03_CLE_BAL`, `2014_07_ATL_BAL`) |
| `ydsnet`, `name` / `id` / `fantasy*`, `side_of_field`, `yrdln`, `time` | 1999 | that year's older feed has other drive yards, names some targets only by number (`[82]`) and writes a yard line on quarter and game ends |

## nflverse has no value, ours does

nflverse leaves the weather, stadium, start time, feed types and most jersey numbers of 1999-2000
empty. Ours are filled from the schedule, the Shield feed and the rosters, and stay.

## The two sources disagree

| columns | rows | reason |
| --- | --- | --- |
| `play_type_nfl` | 11-48 a season from 2003 | nflverse keeps the type from before a replay review or a stat correction |
| `special_teams_play` | 26 in 2001-2002 | kicks wiped out by a penalty that nflverse still flags |
| `play` | 417 in 1999, 0-4 after | nflverse leaves a run or pass with a penalty untyped in 1999 |
| `home_timeouts_remaining`, `away_timeouts_remaining` | 11-65 a season | playoff overtime starts with three timeouts, nflverse says two |
| `posteam_type`, `*_score_post`, `score_differential_post` | under 130 a season | quarter ends, captains rows and a few onside kicks: one side has a team where the other has none |
| `total_home_score`, `total_away_score`, `*_score_post` | 2011 | `2011_13_DET_NO` repeats part of its second quarter in the feed; `native_pbp/repeats.py` drops the 47 copies (45 plays, two timeouts) from the next 2011 build on |
| `order_sequence` | 1-72 a season from 2003 | nflverse cuts the decimals of an inserted play |
| `stadium` | 2001-2002 | nflverse's hand-typed names ("Edwards Jones Dome", "Texas"); ours are the schedule's |
| `fantasy_player_name` | 206 in 2002 | nflverse writes "C. Garner", ours "C.Garner" |
| `rusher_id`, `id`, `fantasy_id` | 2 in 2012 | nflverse credits Matt Moore with two runs by Marlon Moore (#141) |
| jersey numbers | 1-16 in 2001-2002 | names with a double space, and one lateral |
| `time`, `time_of_day`, `end_clock_time`, `drive_real_start_time`, `out_of_bounds` | 1-70 in 2026 | the league revises its live feed; the two copies were read at different times |

## Outside the 95

- `ep` is a different quantity since nflfastR 7.0.0 (nflfastR #618, #644). nflverse now subtracts the value of the
  possession that follows a score; ours is the older next-score value. Our model trains on 1999-2025, where nflfastR's before 7.0 stopped at 2019,
  so it also sits about 0.05 above nflfastR's older model in recent seasons. On plays with a down, nflverse is 0.2 to 0.3
  lower in 2005 and 2012, 0.4 lower in 2018, and 0.5 lower in 2024 and 2026. `epa` averages within 0.03 of nflverse in
  all five seasons (r 0.984 to 0.991).
- `rush` differs on about 90 rows over 1999-2026: aborted snaps, runs whose rusher the text gives only as a
  number or not at all (mostly 1999), a two-point kneel, and three 1999 scrambles worded as a pass.
- Three plays of 2004-2005 are runs in ours and passes in nflverse: `2004_08_NYG_MIN` 3977, `2004_10_PHI_DAL` 3457
  and `2005_08_GB_CIN` 3633. The quarterback ran past the line, then threw, and was flagged for an illegal forward
  pass. The official box score counts no pass, so ours has no attempt or passer; on the 2005 play nflverse also
  counts the catch and 11 yards, where ours has the 4-yard run (sdv-py #1898). `pass` is 1 in both.
- `posteam_score`, `defteam_score` and `score_differential` are 0 on the opening kickoffs of 1999-2000
  games taken from nflverse, where nflverse leaves them empty (#138).
