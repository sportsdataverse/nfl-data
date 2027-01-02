# CLAUDE.md — nfl-data

NFL **data/publish** sibling of `sportsdataverse/nfl-raw` (the scraper). Consumes raw Shield JSON
committed in `nfl-raw`, reshapes it to nflfastR parity, trains EP/WP/CP/decision_models models, and publishes
datasets + model artifacts to GitHub Releases on `sportsdataverse/sportsdataverse-data`. Mirrors the
`cfbfastR-cfb-data` role for NFL. The uv project lives at the repo root (`pyproject.toml` + `uv.lock`);
the build code lives under `python/`.

## Commands

All commands run from the repo root (that is where `pyproject.toml` + `uv.lock` live); scripts are under `python/`.

```sh
cd python
uv sync --frozen                      # install from lockfile (CI uses --frozen)
uv run pytest                         # tests; integration marker is deselected by default
uv run pytest -m integration          # whole-corpus / network tests (need fetched JSON)

# 1. ingest raw JSON from nfl-raw into a local cache
uv run python -m nfl_data_ingest --seasons 2020:2024 --cache-dir .cache/nfl_raw

# 2. build the canonical model_pbp dataset (--enrich = EP/WP/CP/xYAC via sdv-py)
uv run python -m native_pbp build --enrich --seasons 2024 \
    --raw-dir .cache/nfl_raw --out out/model_pbp

# 3. publish (each subcommand builds + uploads; --dry-run plans without uploading)
uv run python -m nfl_model_publish pbp          --parquet-dir out/model_pbp --tag nfl_model_pbp
uv run python -m nfl_model_publish seasons      --parquet-dir out/model_pbp --work out/seasons --dry-run  # + nfl_pbp_train, 3 formats
uv run python -m nfl_model_publish rosters      --seasons 2024      --out out/rosters
uv run python -m nfl_model_publish players      --out out/players
uv run python -m nfl_model_publish player-stats --seasons 1999:2024 --out out/player_stats
uv run python -m nfl_model_publish team-stats   --seasons 1999:2024 --out out/team_stats
uv run python -m nfl_model_publish qbr          --seasons 2006:2024 --out out/qbr
uv run python -m nfl_model_publish bundle       --models models --decision-out out --dry-run  # nfl_model_artifacts

# 4. espn_nfl_* processed-game family (ESPN library in nfl-raw -> NFLPlayProcess -> 15 datasets)
uv run python -m nfl_espn_build --dataset all -s 2025 --workers 2            # cache finals + cut every dataset
uv run python python/espn_nfl_01_pbp_creation.py -s 2025 --publish           # one dataset, upload to its tag
bash scripts/espn_nfl_data.sh -s 2002 -e 2026                                # backfill; tail -f logs/espn_nfl_data_*.log
```

`--repo` defaults to `sportsdataverse/sportsdataverse-data` on every publish subcommand. The
`native_pbp` builder reads files at `{raw_dir}/{season}/*.json`.

## Conventions

- **Python `>=3.11`**, uv-packaged (PEP 621 `[project]` + PEP 735 `[dependency-groups]`); CI runs
  Python 3.12. polars `>=2.0,<3` (owner rule: polars 2.x everywhere;
  the trainers' `join(maintain_order=)` needs >=1.17), xgboost `>=2.0`. No `setup.py`.
- **sdv-py pin:** `sportsdataverse @ git+...sportsdataverse-py@main` in `pyproject.toml`, pinned
  to a sha in `uv.lock` (bump: `uv lock --upgrade-package sportsdataverse`, own `build(deps)` commit).
  Workflows that only `uv sync` (e.g. `nfl_ratings_weekly.yml`) run the locked sha;
  `nfl_pbp_cron.yml` and `nfl_model_pipeline.yml` then `uv pip install --reinstall` sdv-py `main`,
  so they run whatever main is at launch.
- Commits: Conventional Commits. **Never add AI co-author trailers to commits or PRs.**

## Inputs / Outputs

Input: per-game Shield JSON from `sportsdataverse/nfl-raw` (`nfl/raw/{season}/{game_id}.json`).
Output: parquet uploaded to releases on `sportsdataverse/sportsdataverse-data` (one tag per dataset):

| Producer (`python -m ...`) | Release tag | Range | Source |
|---|---|---|---|
| `native_pbp build --enrich` → `nfl_model_publish seasons` | `nfl_model_pbp` | 1999– | nfl-raw JSON + sdv-py `enrich_nfl_pbp(method="lead_diff")`; 1999–2002 thin Shield games from nflverse pbp (see Gotchas). Per season `model_pbp_{Y}` and the play-level training frame `nfl_pbp_train_{Y}` (`model_training.play_level.label.build_training_frame`: the season in nflverse dtypes + both labels + `make_model_mutations`; every EP/WP/CP/xYAC builder starts from it; it keeps the pbp's model outputs and outcomes, which are NOT features and are in-sample for the shipped models' seasons; its parquet carries `training_frame_rev` = `label.TRAINING_FRAME_REV`, bump it with any label / mutation change and reprocess with `FORCE=1`), each parquet + rds (`sportsdataverse._rds.write_rds`) + csv.gz, nested cells as JSON strings, only files whose sha256 moved, parquet last. The repo commits the parquets only, `nfl/model_pbp/` + `nfl/pbp_train/`, one season per commit (`scripts/reprocess_nfl_model_pbp.sh`) |
| `nfl_model_publish rosters` | `nfl_rosters` | per-season | NFL Shield rosters API |
| `nfl_model_publish players` | `nfl_players` | season-less | ESPN core-v2 athletes (~7,500 `$ref`s, dedup on espn_id; runs several minutes) |
| `nfl_model_publish player-stats` | `nfl_player_stats` | 1999– | aggregates SDV-native PBP release (week-level, REG+POST, offense) |
| `nfl_model_publish team-stats` | `nfl_team_stats` | 1999– | aggregates SDV-native PBP (offense+defense+kicking+returns) |
| `nfl_model_publish qbr` | `nfl_espn_qbr` | 2006– | ESPN `fitt/v3` QBR endpoint, nflverse-shape |
| `nfl_ratings_weekly` | `nfl_ratings_weekly` | 1999– | sdv-py `nfl_ratings(as_of_date=)` per week; `as_of_week` is STRICTLY EXCLUSIVE (fit on games before week W's first kickoff). Weekly in-season cron + dispatch (`nfl_ratings_weekly.yml`) |
| `nfl_team_summaries` (stage 06) | `nfl_team_summaries`, `nfl_passing`, `nfl_rushing`, `nfl_receiving`, `nfl_percentiles`, `nfl_player_percentiles`, `nfl_league_averages`, `nfl_team_opponent_splits` | 1999– | season grid off `nfl_model_pbp` (REG only): the college `team_summaries` column contract (`{metric}_{off\|def\|margin}[_pass\|_rush][_rank]`, drive efficiency, opponent-adjusted EPA via sdv-py `cfb_adjusted_epa`, its current method: plays not garbage time by the score margin from `period` = `qtr` and `pos_score_diff_start` (above 43 / 37 / 27 / 21 in Q1-Q4, Q4's 21 in overtime; `adj_*` use only those plays, `EPAplay_*` every play), needing sdv-py at or after #1300; it replaced `method="pre598"` after a 2014-2023 walk-forward, 0.088 points lower next-week margin MAE) + rbsdm.com extras (pass rate over expected, neutral pass rate, fourth-down decisions vs the model, luck) + QB CPOE/composite + the Five Factors columns (IF-2, same names/directions as the college twin): `explosive_margin`; `havoc_margin` (havoc rate created minus allowed, `havoc_def - havoc_off`, positive good); `pts_per_opp_{off,def,margin}` = drive points (7/3/0 from the offense's own plays, the `pts_per_drive` rule below) over drives with a scrimmage snap at `yardline_100 <= 40`, trip count in `pts_per_opp_{off,def}_n`, null AND unranked for a team with no trip; `pts_per_drive_{off,def,margin}` + `_rank` (NM-0301, the college drive board's columns) = the same OFFENSIVE drive points (7/3/0 from the offense's own plays in the drive: a touchdown its `td_team` scored, else a made field goal; a defensive or return score, a kickoff its coverage team recovers for a score, a safety or a two-point try adds nothing, while a punt the punting team recovers for a score is its own touchdown, so `_margin` is not the scoreboard margin) over EVERY drive with a scrimmage snap (`pts_per_drive_{off,def}_n`), REG only like the rest of the table, null and unranked when the asset has no `td_team` / `field_goal_result` column; `off_strength_faced_rank` (high first) / `def_strength_faced_rank` (low first), 1 = the toughest slate, on `cfb_adjusted_epa`'s strengths (`_strength_faced_ranks`, as in the college twin); `turnovers_off` / `turnovers_def` / `turnover_margin` = giveaways / takeaways / takeaways-minus-giveaways per game over EVERY play of the raw frame, not just the scrimmage grid (the official count, as in the college twin: interceptions charged to `posteam`, lost fumbles to `fumbled_1_team` -- on a punt muff that is the receiving team -- kick/punt muffs included; games counted on either side of the ball). 2024 matches ESPN's differential for 30/32 teams. **Known limitation:** `fumble_lost` is one flag per play and `fumbled_1_team` the first fumbler, so a play with TWO lost fumbles keeps only the first -- `2024_15_CIN_TEN` play 3191 (TEN fumbles, CIN recovers, CIN fumbles out of the end zone for a touchback) drops CIN's giveaway and TEN's takeaway, which is exactly the two misses (CIN +4 vs +3, TEN -17 vs -16); `2024_13_PIT_CIN` play 1857 (PIT recovers its own second fumble) is counted right. The exact fix needs sdv-py to record the team per lost fumble (stat 106). Team-factor columns (2026-09-29, same as the college twin): `start_position_{off,def,margin}` is averaged per DRIVE in `_drives` (`_n` counts drives; it was a per-play mean, so long drives counted once per snap); `drive_start_ep_{off,def,margin}` prices the same drive starts with sdv-py's yardline-only `nfl_field_position_ep.parquet` (never the pbp's EP, whose inputs include score and clock); `havoc_EPAgame_{off,def,margin}` is EPA per game on havoc snaps; `expected_turnovers_{off,def}` (expected giveaways / takeaways per game: scrimmage fumbles 50/50, INTs at the season's measured share of passes defensed) and `expected_turnover_margin` = def - off; `turnover_luck_off` = 5.0 x (expected - actual giveaways), `turnover_luck_def` = 5.0 x (actual - expected takeaways), and `turnover_luck` = 5.0 x (`turnover_margin` - expected margin) = off + def, points per game (`_add_turnover_luck`). The whole-team margins (`explosive_margin`, `havoc_margin`) hang off an explicit `whole_team` flag in `_mutate_summary_margins`. An asset without the scoring columns (`touchdown`, `td_team`, `field_goal_result`) still builds, with `pts_per_opp_*` and `pts_per_drive_*` null and unranked (the trip and drive counts stand); every published asset, 1999-2001 included, carries them, so every season publishes both. **Known limitation (split drives):** `fixed_drive` does not increment across a lightning suspension or a muffed punt, so a few `drive_id`s span two offenses (`2023_13_ARI_PIT` drive 14, `2025_01_CAR_JAX` 5, `2025_01_DAL_PHI` 9, `1999_07_NO_NYG` 20, `2000_04_SF_DAL` 17): each side counts it once and is paid for its own plays (points read one `fixed_drive_result` for both until 2026-12), but both share the first team's start and the pooled yards, which moves `start_position`, `drive_start_ep` and `available_yards_pct` for those team-seasons. `2011_13_DET_NO` repeats part of its second quarter inside drive 13, so that drive's start and yards are wrong too (its points are right). The fix is upstream in `fixed_drive` plus a `model_pbp` reprocess. Each ranked metric also carries a `{metric}_pct` (Weibull percentile among the PFR-minimum qualifiers — 14 dropbacks / 6.25 carries / 1.875 targets per team-game — within (season, table); null metric -> null percentile), and `nfl_player_percentiles` publishes the matching thresholds (`position_group` x `pctile` x metric, low-is-good metrics read from the opposite tail). `play_stuffed` and `opportunity_rate` are shares of CARRIES (null off rushes, so their `_pass` splits are null); a null metric or a constant column (e.g. `passrate_off_pass`) gets a null `_rank`/`_pct`/`_conf_pct`. The `percentiles` ladder (and `league_averages`' `team_game` rows) is cut from `input.box_classification`: a QB scramble counts as a RUSH there, as in sdv-py's box score the game page ranks against it; the season tables keep nflfastR's convention (a scramble is a dropback). `nfl_league_averages` publishes the mean/median/sd/n league baseline behind those `_rank`/`_pct` columns and the `percentiles` ladder, one row per (season, level=nfl, entity, category, metric). See README "Player percentiles" and "League averages". `team_id` is the **ESPN** id (vendored crosswalk `nfl_team_summaries/data/espn_team_ids.csv`); `pos_team` the nflverse abbr. `nfl_team_opponent_splits` (F7) is one row per team-game, REG only: `epa_per_play`/`success_rate`/`plays` over the same scrimmage frame as `EPAplay_off` (plays-weighted they reproduce it), final `home_score`/`away_score` as `points_for`/`points_against`; `game_id` is the ESPN event id from nfl-raw's `crosswalk/games.json` (null only where the crosswalk has no event: 14 week-1 games of 1999, 28 rows; ESPN's play library starts in 2002, its event ids do not), `nflverse_game_id` alongside; a side with no scrimmage snap is dropped (the 2022 BUF-CIN no-contest). GOP S6 game-set columns (appended): `is_conference_game` = same conference from the vendored crosswalk (SEA is AFC through 2001; ESPN's `conferenceCompetition` is false on every NFL game, so it is unusable), `neutral_site` / `game_date` (US/Eastern day of `kickoff_utc`) from nfl-raw's crosswalk via `load_espn_game_ids` (null where it has no event), `win` (null on a tie). It is built AFTER the seven and isolated from them: a missing/stale crosswalk (or, from 2002, any played game without an ESPN id) skips only this tag and exits 1. **Paper Index luck columns (CFBE-5d T2b)** on `team_summaries`: `deserved_wins`, `luck_wins` (wins − deserved), `luck_z`, `luck_wins_rank`, `luck_z_rank`, `paper_index_games_n`, `paper_index_span`, `paper_index_wins` (sdv-py's `wins` over the same games = `luck_wins + deserved_wins`, 0 with no scored game, unranked; appended last, NM-0301) -- sdv-py `deserved_wins()` over the season's `espn_nfl_pbp` shares (`nfl_team_summaries.paper_index`; `--espn-pbp-dir`, else the release asset), cut by the game ids of the plays the table aggregates (the pbp's `nflverse_game_id`), so REG only under the default `--season-types REG` (a run asked for `POST` would sum the playoff shares too): a playoff share is in `nfl_paper_index_games` and, by default, in no stage-06 column. A 404 on that asset is waited out for up to 3m45s (`release_asset.REPLACING_WAITS`: `espn_nfl_cron.yml` starts 45 minutes later and either job can start late, and `--clobber` deletes before it uploads); a 403 or 429 is retried, after its `Retry-After` up to 5 minutes. If the ESPN pbp still cannot be read, the seven tables are written with the luck columns `team_summaries` already has on the release (`keep_published_luck`, the same wait on a 404; null only when it has none, as in week 1) and the run exits 1; if that file cannot be read either or is missing some luck values, or the run asked for other season types than the published ones, it stops before any upload. A tie has no share (not a game, win or loss). Before 2002 (no ESPN library): `paper_index_games_n` 0, luck null. An empty / wrong-season / (after week 1) preseason-only ESPN pbp, a scored game without one nflverse id, or ids that stopped agreeing RAISE (the stage fails, like a roster download); so does one that lacks a game over two days old (`KNOWN_ABSENT` aside); a pbp that trails `nfl_model_pbp` by less is summed as far as it goes and logged (`paper_index_games_n` is the count). **Outcome-derived: never a model feature or a play metric** -- attached in the CLI AFTER `build_team_summaries` (so no `_conf_pct`, no `league_averages` row) and excluded by name in `league_averages._NOT_METRICS`; `tests/test_paper_index.py` fails if either is undone. There is NO weekly summaries table in this repo. Runs after the model_pbp publish (`nfl_model_publish seasons`) in `nfl_pbp_cron.yml`. |
| `nfl_team_summaries.curves` (stage 07, `nfl_data_07_metric_curves.py`) | `nfl_metric_curves` | 1999– | sdv-py `metric_curves(nflfastr_attempts(pbp), "nfl")` over the season's `nfl_model_pbp` (REG + POST): league / team / player buckets of FG% by kick distance, completion% and EPA by air yards, 4th-down conversion by yards to go and success by down × distance (`attempts`, `successes`, `rate`, `epa_per_att`). Team `entity_id` / player `team_id` = ESPN team id via the stage-06 crosswalk; player `entity_id` = ESPN athlete id re-keyed from the gsis id through `nfl_players_crosswalk()`, `gsis_id` kept as a column, an unmatched player keeps `entity_id = gsis_id` with `id_source = "gsis"` (never dropped, never a float cast; an EMPTY players master raises rather than publishing an all-gsis season). `--publish` uploads only the files the run wrote (stage 06 globs the whole `--out` dir and re-uploads every season on a per-season loop). Runs after stage 06 in `nfl_pbp_cron.yml`. |
| `nfl_team_summaries.paper_index` (stage 09, `nfl_data_09_paper_index_games.py`) | `nfl_paper_index_games` | 2002– | sdv-py `paper_index_games(pbp, "nfl")` over the season's **`espn_nfl_pbp`** (NOT `nfl_model_pbp`: the Paper Index needs ESPN-shape columns), rows passed through unchanged plus `paper_index_span` (`train` = that season's games were part of the fit, `holdout`, `out_of_span`; from sdv-py's `TRAIN_SEASONS` / `HOLDOUT_SEASONS`, never copied). One row per team per scored game (completed, a winner, 20+ snaps a side, no Pro Bowl; a tie has no row), preseason + REG + POST with `season_type` 1/2/3; ids are ESPN's, Int64. sdv-py's keep-floor warning (inputs computable for < 98% of decided games) is an ERROR here. `sportsdataverse.analytics.paper_index` is imported at call time, so stages 06-08 still import on a venv older than the port. Run by `scripts/espn_nfl_data.sh` right after the ESPN family build, on the pbp it just wrote (`espn_nfl_cron.yml`); `--publish` uploads only the files the run wrote. |
| `nfl_team_summaries.ledger` (stage 10, `nfl_data_10_team_adjustment_ledger.py`) | `nfl_team_adjustment_ledger` | 1999– | sdv-py `cfb_adjusted_epa_ledger` on stage 06's own `prepare_plays` frame (REG): `nfl_team_summaries`' `net_adj_epa` laid out per team-game (raw net EPA/play, schedule term, weights, contribution, leave-one-game-out `game_influence`). **Gate:** each team's `contribution` sums to its `nfl_team_summaries.net_adj_epa` within 1e-9 over the same teams, else the season is not written (exit 1); it reconciles against the published `nfl_team_summaries` asset (`--summaries-dir` points it at a local stage-06 output instead). A week-1 season (no team with two games, so neither table rates anyone) writes nothing and is not a failure. It reads the nflverse schedule itself and fails the season if that read fails (stage 06 silently drops neutral sites then). `team_id` / `opponent_id` ESPN ids, `game_id` ESPN event id (null where nfl-raw's crosswalk has none: some 1999 games; from 2002 a missing id fails the season) + `nflverse_game_id`, `season_type` 2. parquet + rds + csv.gz via `nfl_model_publish.seasons` (parquet last, `timestamp.json`; the parquet carries `generated_at_utc`, so a rerun re-uploads it), then the `nfl_team_adjustment_ledger_in_data_repo.csv` manifest row. `--check` re-reads the published assets and re-runs the gate; a season with no ledger asset passes only when its published summaries are absent or rate no team (spring, week 1). Runs after stage 06 in `nfl_pbp_cron.yml`. `scripts/reprocess_nfl_model_pbp.sh` reruns it for each season after stages 06-08 (not when 06 fails; the daily job, which is not strict, still runs it after an 06 that uploaded and then exited 1) and ends with `--check` over 1999..current; a summaries republish by any other route needs stage 10 rerun over the range, or `--check` fails wherever `net_adj_epa` moved. sdv-db loads it as `nfl.team_adjustment_ledger` (catalog sdv-db#295, served by #308; 1999-2026 loaded 2026-12-05) and GOP's NFL Schedule Effect panel reads it (game-on-paper-app#663, preview flag `nfl-schedule-effect`). Published 1999-2026 on 2026-12-05 (max reconcile diff 1.11e-16). |
| `nfl_data_11_player_war` (stage 11) | `nfl_player_war` | 2006– | sdv-py `nfl_player_war` (the nflWAR method: four varying-intercept WPA models per season, REML, position replacement pools) over the season's `nfl_model_pbp`: one row per QB/RB/WR/TE player-season, REG only, `NFL_PLAYER_WAR_SCHEMA` (`player_id` is the gsis id), with nflWAR's drive-level percentile interval at `--n-boot` resamples (200 published). Pre-2006 seasons are skipped (no air / YAC WPA). **Gate:** the schema, one season, one row per `player_id`, a rated player, no NaN / infinite `war`, more than half the resamples fit (sdv-py drops a thin one and records the count in `n_boot`) and a `war_sd` on every rated row, else the season is not written (exit 1). A null `war` (a position with no replacement-level player) is allowed only in the season in progress; in a completed season it fails the gate. A season with no regular-season play yet writes nothing and exits 0; any other empty result fails it. Seasons fit in parallel (`--workers`, spawn processes, one BLAS thread each). parquet + rds + csv.gz via `nfl_model_publish.seasons` plus the `nfl_player_war_in_data_repo.csv` manifest row. `nfl_pbp_cron.yml` rebuilds the current season on Tuesdays (scheduled runs) after the model_pbp publish; sdv-db loads it as `nfl.player_war` (sdv-db#415). A `model_pbp` reprocess does not rerun it (about 20 min a season): rerun stage 11 over the reprocessed range afterwards. |
| `nfl_team_summaries.team_boards` (stages 12-14, `nfl_data_12_adjusted_breakdowns.py`, `nfl_data_13_special_teams_phase.py`, `nfl_data_14_team_week_profile.py`) | `nfl_adjusted_breakdowns`, `nfl_special_teams_phase`, `nfl_team_week_profile` | 1999– | sdv-py `nfl_adjusted_breakdowns` / `nfl_special_teams_phase` (REG; the college boards with constants refit on NFL seasons by sdv-py `tools/fit_nfl_*.py`) and `nfl_team_week_profile` (REG + POST; per game and side, season to date from strictly earlier weeks, neutral script = 20-80% WP outside two minutes) over the season's `nfl_model_pbp`. ESPN `team_id` (Int64) through the crosswalk with `pos_team`, `team_name`, `conference`, `division`; 14 adds `opponent_id`, `game_id` (ESPN event id, from nfl-raw's crosswalk; a played game with none raises from 2002) beside `nflverse_game_id`, and `season_type` as the ESPN code 2/3, as stages 06 and 10. OAK/SD/STL are folded onto LV/LAC/LA before sdv-py runs. 1999-2001 rows carry a null `division` and Seattle in the AFC (pre-realignment). **Gate:** the season's `nfl_model_pbp` holds every game the nflverse schedule scores as played (a game it does not score, such as 2022's suspended BUF-CIN, is logged), one row per key, a team id on every row, and one row per team it rates (12: two or more regular-season games, as the opponent fit rates; 13: a scrimmage play; 14: four rows per game, no team its own opponent, each offense row the mirror of the opponent's defense row), else the season is not written (exit 1); a season with no regular-season play, or (12) no team with two games yet, writes nothing and exits 0. parquet + rds + csv.gz + `{tag}_in_data_repo.csv` manifest via `nfl_model_publish.seasons`, `--publish` opt-in. First published 2026-12-15 over 1999-2026. `nfl_pbp_cron.yml` rebuilds the current season daily after the model_pbp publish, and `scripts/reprocess_nfl_model_pbp.sh` reruns all three per reprocessed season. |
| `nfl_model_publish.league_reports` (stages 15-16, `nfl_data_15_injuries.py`, `nfl_data_16_officials.py`) | `nfl_injuries`, `nfl_officials` | 2009– / 1999– | 15 reads NFL.com's injury feed through sdv-py `nfl_injuries` with `limit=20000` (a season is two requests; the feed ignores `week` and keeps every past week, so nothing is captured to nfl-raw): nflverse's column names, team codes and week numbers, plus `practice_1..4_{date,status}`. 16 takes the crews from nfl-raw's ESPN summaries and swaps in nflverse's (`load_nfl_officials`) for a game where ESPN's is short, repeats a name or position, or has no single referee; `source` is per game, `official_id` is nflverse's. Before 2002 most games list only the referee. **Gate:** a cut-off feed answer or a repeated key stops the season (exit 1). Daily in season in `nfl_rosters_players_cron.yml`. |
| `nfl_espn_build` (`espn_nfl_01..64_*_creation.py`) | `espn_nfl_pbp`, `espn_nfl_team_box`, `espn_nfl_player_box`, `espn_nfl_drives`, `espn_nfl_play_participants`, `espn_nfl_adv_{team,passing,rushing,receiving,defensive,turnover,drives,situational,defensive_players,specialists}`, the usage box per game `espn_nfl_adv_{player_usage,position_group_usage,tackles,position_group_tackles,team_usage,drive_scripting}` and special teams `espn_nfl_adv_st_{kickers,punters,returners,blocks,team}` (shims 30-40; computed at BUILD time from each final's plays + participants by `sportsdataverse.football.usage_box`, so the installed sdv-py defines them) and their season leaderboards `espn_nfl_usage_{players,position_groups,tackles,position_group_tackles,teams,drive_scripting,st_kickers,st_punters,st_returners,st_blocks,st_team}` (shims 50-60; `aggregate_usage_box`, rates recomputed from summed counts; regular season + postseason only, `build.is_counted`: nfl-raw's library holds the preseason from 2026 on, and neither it nor the Pro Bowl enters a season number), and the tendencies family `espn_nfl_team_tendencies` (season x team), `espn_nfl_coach_tendencies` (season x team x head coach; the coach of each game from the nflverse schedule's `home_coach`/`away_coach`, regular + postseason only; ties are counted beside wins as `ties_{context}`; in `coach_careers` they are null for a coach with any season cut before that) and `espn_nfl_coach_careers` (one season-less file summing every coach season from 2002 to the later of the run's last season and the latest season on the `espn_nfl_coach_tendencies` tag, rates recomputed; only the coach seasons this run wrote are read from `out/`, every other one is the tag's copy downloaded with `gh` (a local file the run did not write may be stale), and a season still missing raises, so neither a CI run that writes only the current season nor a past-range run (`-s 2005 -e 2008`) publishes short careers) -- shims 61-63, `sportsdataverse.football.tendencies` over the season's plays at build time; and `nfl_rolling_windows` (shim 64, last in `ALL_ORDER`; tag has no `espn_` prefix): `sportsdataverse.analytics.rolling_windows` over the WRITTEN `espn_nfl_pbp` seasons 2002..S (history absent from `out/` is downloaded from the `espn_nfl_pbp` tag with `gh`, so a CI run needs `GH_TOKEN`), one row per entity x unit x metric x window size; game dates are nfl-raw's `crosswalk/games.json` `kickoff_utc` taken as the America/New_York day (never the nflverse schedule's `espn` ids, which miss and repeat ESPN events) | 2002– | nfl-raw's **ESPN** library (`nfl/espn/raw\|plays`, read locally or over raw.githubusercontent.com) processed here with sdv-py `NFLPlayProcess` (offline: `espn_nfl_pbp(summary=)` + `play_participants_from_items`), one cached final per game (`.cache/nfl_espn_final`, stamped `processing_version` = `<sdv-py version>+[<sdv-py git sha>.]<SCHEMA_REV>`; a stale stamp is reprocessed and never enters a cut), then the same flatten/reshape rules as `cfbfastR-cfb-data`'s `espn_cfb_*`. The same stamp rides in each written parquet's file-level metadata and in each dataset's manifest `espn_nfl_{dataset}_in_data_repo.csv` (one row per season: `row_count`, `processing_version`, `generated_at_utc`), published to the tag next to the season parquet, so a tag always says which library state cut each season. At upload the season row is merged into the tag's published manifest (`publish.merge_published_manifest`; a failed read raises): the cron builds in a fresh checkout, and its one-season file used to replace every other season's row. **Bump `SCHEMA_REV` (`nfl_espn_build/config.py`) whenever a sdv-py change moves processed output**, then rerun the seasons -- the stamp check reprocesses them. `game_id` is the ESPN event id; `nflverse_game_id` / `season_type` ride along from the crosswalk. Daily 20:45 UTC in season (`espn_nfl_cron.yml`), 45 minutes after `nfl_pbp_cron.yml`, whose `nfl_model_pbp` it reads. |
| `nfl_espn_build qa` (`espn_nfl_99_qa_creation.py`) | `espn_nfl_qa` | 2002– | **Report-only data-integrity gate.** One row per game from sdv-py's `sportsdataverse.validation.validate_game` (invariant rule table, era/league/source scoped): `ok`, `n_errors`, `n_warnings`, comma-joined `failed_rule_ids` / `warned_rule_ids`, `n_rows`, `processing_version`, `built_at`. The row is computed at PROCESS time and cached in the final (`SCHEMA_REV` 5), so a `--no-process` rebuild costs nothing. Each season also ships an `espn_nfl_qa_{season}_summary.json` sidecar: the season aggregate (`error_free_share`, `max_error_share`, `threshold_exceeded`, `blocking`, `counts_by_rule`) plus the pre-publish **drift** findings (`schema_contract` / `null_rate` / `constant_column` / `rate_anomaly` vs the previously published `espn_nfl_pbp` season asset). **Nothing fails the build on QA** — `nfl_espn_build.qa.BLOCKING` is `False`; `MAX_ERROR_SHARE` (0.30, re-seeded from the full 2026 season: 47/66 games error-free, `error_share` 0.2879) is a ratchet target lowered only with a ledger entry. |
| `nfl_model_publish bundle` | `nfl_model_artifacts` | n/a | every NFL model (`models/manifest.yaml`) as one bundle: `MANIFEST.json` + `<model>.ubj` + `<model>.card.json` (punt: `punt_data.parquet`, no card) (the `cfb_model_artifacts` format), only changed files, MANIFEST last; `nfl_4th_down_models` is frozen (fd/wp); sdv-py reads fd/wp from the bundle since sportsdataverse-py#1469, and only older installs read the frozen pair |

Consumed downstream by sdv-py `load_nfl_pbp(source="sdv")`, `load_nfl_espn_qbr(source="sdv")`, etc.

## Model registry

A row here is mandatory for every new published model/artifact family; "frozen" is a valid
cadence but must be stated explicitly. Trained artifacts publish via
`nfl_model_publish bundle`: ALL of them (play_level + decision_models) to the one `nfl_model_artifacts`
bundle tag. `nfl_4th_down_models` (fd/wp) is frozen; the R1/R2 refits (`models/fourth_down/`) are on the bundle,
and sdv-py reads the bundle's pair since sportsdataverse-py#1469 (`SCHEMA_REV` 16; older installs keep the frozen pair); two_pt/fg/punt_data also stay in sdv-py's package bundle `sportsdataverse/nfl/models/`. Methodology cards: `docs/models/`; parity
framework: `docs/models/parity.md`. Retrains run from `.github/workflows/nfl_model_pipeline.yml` (annual 1 March cron + dispatch; publishing is an explicit opt-in input, off by default). "#14" = the era-aware 1999–2025 retrain
(`721fa97`, merged 2026-06-24).

The publish job passes its `stages` selection to `bundle --stages` (empty = all): a selected stage
with no artifact fails the publish, and a file of a stage that is not selected is never shipped. Every trainer's card records `booster_sha256`, and the bundle
refuses a card without it or whose hash (or feature list) is not the booster's. **Recovering a bundle
publish that died part way:** changed models upload before MANIFEST.json, so a run that stopped after
some uploads leaves the tag with the new models and the old MANIFEST entries, and every later publish
that does not stage them is refused by the drift check ("MANIFEST entries kept from the last publish
no longer match"). Re-run the failed publish job (its `nfl-model-*` artifacts are kept 30 days): it
re-stages the same files, skips the ones already up and lands MANIFEST.json last. Locally, stage the
same set (every artifact that run had). Do not delete an uploaded model from the tag; a kept entry
whose asset is gone is refused too. If the run died replacing MANIFEST.json itself (`--clobber`
deletes it first), the tag has no MANIFEST and all 11 artifacts must be staged: download them from the
tag, each `<model>.card.json` renamed `<model>.json` (minus derived cards, which carry no
`booster_sha256`), and publish (see the `bundle.py` docstring). The tag's `ep_model.ubj` is not the
registered booster, so today that stops with `FileNotFoundError` rather than publish a bundle without
EP: put back the last published MANIFEST.json (save a copy before every publish), then re-run the failed
publish job. **Publish with a `stages` list that leaves out 01.** Stage 01
refits EP, the registration refuses the refit, and that stops the whole publish, `stages` empty included.

| model | artifact(s) | release tag | training data (seasons/source) | fitting script | gates at publish | last retrain | cadence |
|---|---|---|---|---|---|---|---|
| EP (18-feat, 7-class softprob) | `ep_model.ubj` + card `.json` | `nfl_model_artifacts` (also bundled in sdv-py) | sdv-py's copy, the one in use (`5fa5abcb`): 1999–2025 `nfl_model_pbp`, era0..4 one-hot. The release copy (`c26a0677`) is the June 2026 1999–2025 fit (#14), from before that refit; sdv-py does not read it, and the tag's `ep_model.json` is older still | `python/model_training/play_level/` | parity r≥0.98 vs nflfastR `ep` (r 0.996) + LOSO calibration; the 1999–2019 refit (2026-12-15) is not shipped, owner decision 2026-12-23 (`models/REGISTRY.md`), and `registered_sha256` keeps the bundle from publishing it | in use: 2026-10; release copy: 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| WP spread (12-feat) | `wp_spread.ubj` + card | `nfl_model_artifacts` (also bundled) | 1999–2025, 1,268,220 plays | play_level | Brier ≤0.20; `vegas_wp` r 0.998 | 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| WP naive (11-feat) | `wp_naive.ubj` + card | `nfl_model_artifacts` (also bundled) | 1999–2025 (spread set minus spread) | play_level | Brier ≤0.20; `wp` r 0.997 | 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| CP (18-feat) | `cp_model.ubj` + card | `nfl_model_artifacts` (also bundled) | 339,706 charted passes, air-yards era 2006+ | play_level | `cpoe` scale-correct (percentage points) | 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| xYAC (76-class) | `xyac_model.ubj` + card | `nfl_model_artifacts` (download-on-demand, not bundled) | 222,020 completions 2006–2025 | play_level | faithful `add_xyac` port (sdv-py parity) | 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| xpass (19-feat) | `xpass_model.ubj` | `nfl_model_artifacts` (also bundled) | 1999–2025, 892,122 scrimmage plays | `python/model_training/decision_models/` | oracle corr 0.9895 (informational since era retrain) | 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| fd 4th-down gain (14-feat, 76-class) | `fd_model.ubj` | `nfl_model_artifacts` (the #14 fit stays frozen on `nfl_4th_down_models`) | 1999–2021 + 2024–2025, 167,257 3rd/4th-down plays (2022–2023 held out) | decision_models `refit_gate.py run` (R1) | non-inferior to the #14 fit on 2022–2023: Brier upper 0.000187 < 0.0005, cal_err upper 0.0027 < 0.005 (`models/fourth_down/fd_wp_refit_r1.gate.json`) | 2026-12-03 (R1) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml`; shipping a refit needs a registration |
| nfl4th decision WP (11-feat, home-persp.) | `wp_model.ubj` | `nfl_model_artifacts` (the `cal_data` fit stays frozen on `nfl_4th_down_models`) | nflverse pbp 1999–2025 without 2022–2023 in `cal_data`'s shape (`refit_gate.wp_rows`), 936,740 plays | stage 10 → `decision_models.pipeline.fit_wp` (CPU only); rebuilds #110's booster byte for byte | vs nfl4th's booster in each 2022–2023 season: P(win) corr ≥ 0.99, mean \|gap\| ≤ 0.03, \|mean gap\| ≤ 0.02 (`models/fourth_down/wp_stage10_rebuild.json`); #110's R2 gate on the 2026 games passed (`wp_refit_r2.gate.json`); a refit ships only through a registration (`registered_sha256`, checked by the bundle) | 2026-12-03 (R1 fit, R2 gate) | annual + dispatch (stage 10) |
| FG (7-feat XGBoost, was GAM) | `fg_model.ubj` | `nfl_model_artifacts` (also in the sdv-py bundle) | 1999–2025, 23,919 FG attempts | decision_models | attempted-cells corr 0.971 vs GAM grid (informational) | 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| two-point (9-feat) | `two_pt_model.ubj` | `nfl_model_artifacts` (also in the sdv-py bundle) | 2010–2025, 1,363 attempts | decision_models | corr 0.806 (vintage-drift ceiling, informational) | 2026-06-24 (#14) | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| punt distribution (empirical, not a model) | `punt_data.parquet` | `nfl_model_artifacts` (also in the sdv-py bundle) | 2010–2025 (`PUNT_SEASONS`), 37,857 punts of our own `model_pbp`, the window in the parquet's metadata (the published copy is the 1999–2025 table until `nfl_model_artifacts` is republished). 2-D KDE landing distribution | decision_models | freq-weighted TV ≤0.10 vs converted nfl4th dist, and `validate_punt_holdout` | 2026-12-23 | annual (Mar 1 cron) + dispatch — `nfl_model_pipeline.yml` |
| QBR reconstruction (6-feat regression) | `qbr_model.ubj` | — (sdv-py package data; frozen, never published from here) | akeaswaran/cfb_qbr 9ef6010's 10,172 FBS QB-games 2014–2021, label ESPN college TQBR (`models/qbr/xqbr_cfb_2014_2021.parquet`; cfb_qbr has no license) | `python/model_training/qbr/` (recovered recipe), stage 12 `nfl_model_12_qbr` (CPU) | recipe checks on the shipped booster and the rebuild + NFL 2023 r ≥ 0.99 / MAE ≤ 2.0 / p95 ≤ 5.0 / Spearman gap ≤ 0.01 (`models/qbr/qbr_rebuild.json`); not byte-identical (2021 R session unseeded) | 2021-09-19 (never refit on NFL) | frozen; stage 12 runs in the annual cron |

## Gotchas

- **Values that differ from nflverse.** [docs/nflverse-column-differences.md](docs/nflverse-column-differences.md)
  lists the `nfl_model_pbp` values that cannot match nflverse, and why. Update it when a fix closes one.
- **Historical ESPN coverage.** The 2014 PHI at WAS summary (400554366) lacks drives.
  Use nfl-raw's original summary, slim plays and pinned recovery inputs together.
  See [the coverage notes](docs/nfl-espn-coverage.md) before rebuilding.
  The 2005 NYG at NO game (250919018) remains box-only. It has no play rows to fill.
- **ESPN stub plays (2005, the 2004 Pro Bowl, the 2008 AFC Championship).** Those games' plays
  carry no `text`, in the summary and in the core items alike; in 2006-2007 ESPN writes only a
  label ("Rush", "Pass Completion", "Face Mask (15 Yards)") or a scoring summary on essentially
  every play, in 2008 on ~38%. **2005-2008 get their text from the NFL feed**
  (`nfl_espn_build/nfl_feed.py`): ESPN's `sequenceNumber` is the GSIS `play_id` in those seasons
  (98.8-99.9% of plays land on a GSIS row at the same clock), so each play without a GSIS-style
  description (no `J.Smith` name token) takes the `desc` of its `nfl_model_pbp` row (clock-checked,
  with a window fallback), is processed like any ESPN game, and carries `text_source = "nfl_gsis"`
  in `pbp` (every other row, and every other season, `"espn"`). ESPN's own GSIS-style text (most
  of 2008) is kept. Not filled:
  timeouts (`nfl_model_pbp` has no timeout rows, so a feed-season timeout charges no team) and the
  few plays GSIS lacks, and two 2008 games whose ESPN ids are ESPN's own small sequence numbers (PHI-DAL
  `280915006` keeps ESPN's labels; the AFC Championship `290118023` stays a stub). A feed-season
  final from an older fill (`FEED_REV`) is never current. The other stub games tally as `stub` (a warning) rather
  than `failed`, so the season's other games still build and publish: a box-only final (box score,
  drives, header; no plays; QA `no_plays_frame`), in `team_box`, `player_box`, `drives` and `qa`
  but never in `pbp` or the play-derived datasets.
  **Truncated feeds** (15 games: 2002 ×2, 2003 ×12 mostly week 1, 2007 ×1; e.g.
  `230907009` = 17 plays over 4 drives) are different: sdv-py's corrupt-pbp check (<50 plays)
  returns the raw plays but no `plays_frame`, while the box score is complete. Their final IS
  written; `qa.qa_row(None)` gives a `no_plays_frame` verdict (`ok` and counts null, outside
  the error-free share) and the tally labels them `partial`, never `failed`. The six of
  October 10, 2004 were such games: `core_plays.py` rebuilds their drives from ESPN's core play
  lists, kept in `python/nfl_espn_build/data/core_plays_2004.json.gz`; a final of theirs without the
  current `CORE_REV` is never current.
- **Shield thin games (1999–2002).** api.nfl.com serves `driveChart.plays` as GAME_START/END_GAME
  plus a stray play for every 2000–2001 game, 2002 weeks 1–15 and six late-1999 games; a re-scrape
  returns the same. `native_pbp.cli._backfill_thin_games` swaps each ≤2002 game under 100 rows for
  its nflverse pbp rows (CC-BY-4.0) in the build schema, minus the timeout / two-minute-warning
  markers the build drops. `2000_03_SD_KC` and `2000_06_BUF_MIA` have no play data anywhere and
  are absent. Backfilled games carry nflverse `play_id`s; Shield-only columns stay null.
  **Not yet applied** by `model_training/play_level/ingest.py:191` (`load_native_pbp`, the
  `--source native` path), which calls `native_pbp.repeats.build_season` directly: a native-source
  run over 1999–2002 still sees the stub games.
- **The raw cache trusts only finals; publish is gated on the schedule.** nfl-raw commits a file
  for every scheduled game; an unplayed one is a shell (`summary` null; top-level `status` is
  `"SCHEDULED"` on finals too, so useless). `nfl_data_ingest.fetch` treats a cached file as a hit
  only when `summary.phase` starts with `FINAL`, never writes a shell, and lists seasons through
  the contents API with `GITHUB_TOKEN`/`GH_TOKEN` when set. `nfl_model_publish freshness
  --parquet-dir` exits 1 when a built season's newest week trails the nflverse schedule's newest
  completed week, or a completed game is missing (`freshness.KNOWN_ABSENT`: the two 2000 games
  with no data) or has under 100 rows more than a day after it was played (`CAPTURE_LAG`: a game that ends
  after the day's nfl-raw capture is one pre-game row until the next one); the cron and `reprocess_nfl_model_pbp.sh` run it before publishing. On
  2026-11-19 207 shells cached 2026-10-09 published 2026 with weeks 1-4 only.
- **No NGS scraper here.** NextGen Stats lives in sdv-py (`load_nfl_nextgen_stats`); references to
  "ngs" in this repo are PBP feature columns, not a producer.
- **Public-tier endpoints only.** Auth-walled Shield endpoints are excluded; rosters/players use the
  public rosters API + ESPN athletes.
- **QBR publishes only the *qualified* leaderboard** (`isqualified=true`) — byte-matches nflverse's
  qualified rows; nflverse's capture-time unqualified tail is intentionally not reproduced (no stable
  rule). `rank` is recomputed as R-style average-tie `rank(desc(qbr_total))`, not ESPN's integer rank.
- **`--clobber`/idempotent uploads:** republishing the same bytes is safe. Off-season cron runs
  (Mar–Aug) are effectively no-ops for `model_pbp` when nfl-raw is unchanged.
- **`SDV_GH_TOKEN` is required** for cross-repo publish (a PAT with `Contents: write` on
  sportsdataverse-data); `GITHUB_TOKEN` cannot do a cross-repo upload at all — it answers
  `403 Resource not accessible by integration`. This file used to name the secret
  `SDV_DATA_TOKEN`, which is provisioned nowhere in the org, and the rosters cron was written
  from that line: its first-ever run (2026-09-07) fell through a `|| secrets.GITHUB_TOKEN`
  fallback and 403'd after the whole build, while the pbp cron published fine the same morning
  on the standard name. Neither workflow carries a fallback now — an absent secret must fail
  as an absent secret, before the build rather than after it.
- **`--enrich` downloads ~104 MB of model artifacts** (xYAC and the fourth-down pair) on first use, cached under
  `~/.cache/sportsdataverse`, and never checks them against the release again. The cron names its cache after the
  release manifest's sha256s and runs `python -m nfl_model_publish scoring-models` before the build, which replaces a
  copy that differs or stops the run. Run the same command by hand after a retrain on any machine that builds.
- `R/` is a small dataset-parity publish toolchain (`write_dataset`/`publish_dataset` via piggyback);
  the Python path is the primary pipeline.

## Reference

- `espn_nfl_*` family: `python/nfl_espn_build/` (`config.REGISTRY` is the dataset list; `process`
  runs the processor + cache, `build` cuts datasets, `publish` uploads per file). The numbered
  `python/espn_nfl_NN_*_creation.py` shims mirror `cfbfastR-cfb-data` (01 pbp, 02 team_box,
  03 player_box, 04 = all ten adv_* (20-29), 05 play_participants, 06 drives, 30-63 usage /
  leaderboards / tendencies, 64 rolling_windows, 99 qa). Driver
  `scripts/espn_nfl_data.sh` (env: `NFL_RAW_DIR`, `ESPN_NFL_WORKERS`, `PUBLISH=1`); workflow
  `espn_nfl_cron.yml`. Processing is ~8 s a game: only a completed game (`state == "post"`) is
  cached, and a cached final is rebuilt when its stamp differs from the installed sdv-py. A season
  is refused when a finished game has no current final, or one is still unfinished in the crosswalk
  two days after kickoff (postponed, canceled, suspended and forfeited games aside), or, from 2009,
  its final then has no plays frame or under 100 plays (`MIN_PLAYS`). The daily nfl-raw capture
  never re-reads a final, so re-capture a cut-off one by hand: `nfl_espn_01_summary_scrape.py
  --no-skip-existing` for that season, then reprocess it here.
  Fixture: `tests/fixtures/espn_nfl` (one real game, laid out like the raw library).
- **Air yards of the ESPN family** come from `nfl_model_pbp` too (2006 on), filled at build time by
  `nfl_espn_build/native_air_yards.py`: `air_yards` / `yards_after_catch` in `pbp`, the five air-yards columns of `adv_passing`
  and `adv_receiving`, and the usage tables' `adot`. `pbp`'s `air_yards_source` says `nfl`, or `espn` for the completions of a
  game left on ESPN's numbers (the preseason, the Pro Bowl, `2007_15_IND_OAK`, `2008_02_PHI_DAL`): its boxes have
  no `AirYds` / `aDOT` and its players no season `adot`. So **publish `nfl_model_pbp` before the ESPN family**
  (the order for a full rebuild is under *Native family after the same bump*). In a filled game a throw the NFL did
  not chart has no air yards, and `CompAirYds` counts the NFL's completions, as CPOE does (`Comp` / `CompPct` stay on ESPN's flag);
  `AirYdsPct`, those over ESPN's receiving yards, is empty on a row where the two disagree on a completion. When the native season
  cannot be read, has under 97% of its attempts filled, or lacks more than 16 games older than four days, a reprocess fails that season
  (`SDV_PY_MODELS_STRICT`) and the daily job holds every dataset with air yards (`native_air_yards.DATASETS`), builds the rest and ends with exit 3.
  `pbp` is one of them, so the daily job skips stage 09 for that season, which reads the `pbp` this run wrote.
  With 16 such games or fewer, or when only one or two uncharted games put the season under 97%, the reprocess still fails, and the daily job logs an error and publishes. Both scripts set `SDV_PY_NFL_CACHE=memory`:
  the loaders' disk cache keeps a season for a day, so it could answer with the `nfl_model_pbp` from before a rebuild.
- `espn_nfl_adv_passing`'s `xComp` / `xCompPct` / `CPOE` / `CPOE_att` come from `nfl_espn_build/native_cpoe.py`: at
  build time each ESPN attempt takes its `cp` from the `nfl_model_pbp` row of the same play (2006 on). CPOE averages
  over the `CPOE_att` scored attempts, so it is not `CompPct - xCompPct`, and is null under 70% coverage. Where the feeds
  disagree on a completion, the native one counts (`Comp` / `CompPct` stay on ESPN's flag). A game may wait four days for its native plays; after that a missing
  or damaged game, or a season under a floor, holds back `adv_passing` alone: the other datasets and stage 09 still run (a season that cannot be read
  holds the other air-yards datasets too, `pbp` among them, and then stage 09 is skipped),
  the published file stays, and the run ends with exit 3 (`cli.HELD_EXIT`).
- `espn_nfl_pbp` starts a scoring play of 2014 on at the NFL's snap clock: ESPN stamps it with the clock at the end of the
  play. `nfl_feed.snap_clocks` reads `qtr` / `time` from `nfl_model_pbp` once per season and `process.py` passes them to
  `NFLPlayProcess(snap_clocks=)`, which an older sdv-py ignores. A game with no usable native rows keeps ESPN's clock in a daily run.
  A strict run holds the season if a finished, mapped regular-season or playoff game lacks clocks.
  A game without scoring flags requires a confirmed 0-0 header and no conflicting score evidence.
  Scoring games also require a matching score clock. The alternate-ID 2014 OAK-SEA scores are allowed
  only with the known IDs and independent non-scoring matches in every quarter. Partial matches are logged.
  Duplicate play IDs and invalid clocks are ignored without losing valid clocks in that game. A cached
  final built with other clocks than there are now is rebuilt, unless a daily run had more. Strict cuts verify the count and digest against the current feed. When the native season cannot be read, a
  daily run builds on ESPN's clock and ends with exit 3; the next good run repairs it. A strict one fails the season. No `SCHEMA_REV` bump: `nfl_model_pbp` does not move.
- **Reprocess after an sdv-py lock bump:** `bash scripts/reprocess_espn_nfl.sh -s 2002 -e 2026`
  (detached on the droplet; `tail -f logs/reprocess_espn_nfl_*.log`). Per season, in order: build every
  dataset (stale finals reprocess), gate with G-NFL-1 (`python -m nfl_espn_build.gate`; a failing
  season stops the chain and publishes nothing), publish the same build with `--gate-season` + `paper_index_games`,
  then commit + push that season's `nfl/espn` parquets under the git_pull lock. `SEASONS="2011 2010"`
  reruns a list. Bump `SCHEMA_REV` first when the change moves `nfl_model_pbp`; for an ESPN-only change the new sdv-py commit
  in the version is enough, and a bump would fail `pbp-manifest --check` for every play-by-play season.
  Both reprocess scripts run from `main` only and set `SDV_PY_MODELS_STRICT=1`: a schedule, roster or Paper
  Index read that fails stops the season instead of publishing it with nulls. The daily play-by-play build
  (`nfl_pbp_cron.yml`, that step only) is strict too; the daily ESPN job still degrades.
  Start with a clean index. The manual script records the season in
  `git rev-parse --git-path espn-nfl-reprocess.pending` until the Git handoff succeeds.
  After interruption, check the log and the recorded season before retrying, including from another
  checkout. Compare each uploaded Parquet with its manifest row and the copy on origin/main.
  Check the passing asset, row count and processing version even if the next run would hold passing.
  A hold preserves each destination independently. It cannot repair a partial upload or missed push.
  Reconcile any split from the verified build or restore the prior snapshot. Remove only the marker
  once the run is stopped and both destinations agree, or the log confirms no upload began.
- **Native family after the same bump:** `bash scripts/reprocess_nfl_model_pbp.sh -s 1999 -e 2026`, run
  before the espn chain, which reads the published `nfl_model_pbp` (air yards, CPOE, the 2005-2008 play text, the snap clocks from 2014). Stage 06's
  luck columns are the one thing here that reads `espn_nfl_pbp`: when the ESPN chain's EPA moved, publish stage 06 again
  afterward for 2002 on (`nfl_data_06_team_summaries --seasons YYYY --pbp-dir <the season's model_pbp dir> --publish`),
  commit `nfl/team_summaries/`, and rerun the ledger `--check`. Per season: ingest, build + publish
  `nfl_model_pbp`, stages 06-08 into a per-season dir (stage 06 uploads its whole `--out`), then stage 10 (it reconciles against the summaries 06 just
  uploaded; a season whose 06 or ledger fails stops the chain, and no ledger follows a failed 06), copy the tracked
  `nfl/<table>/` files, commit + push; then player-stats / team-stats over the range and a ledger `--check` over 1999..current.
  **When native air yards moved or are new, run the ESPN chain again for those seasons after this one** (`bash
  scripts/reprocess_espn_nfl.sh -s YYYY -e YYYY`): `pbp`, `adv_passing`, `adv_receiving` and the usage tables all read them. The
  cached finals are current unless a game's snap clocks changed (2014 on), so it mostly just cuts, gates, publishes and commits.
  The ESPN chain's EPA does not read air yards, so stage 06's luck columns stand and the native chain is not needed a second
  time, unless the log says games were processed: their EPA can move, so publish stage 06 again for those seasons.
  When only the native probabilities moved, recut the affected ESPN passing seasons from the same cached
  finals with `SDV_PY_NFL_CACHE=memory python -m nfl_espn_build --dataset adv_passing --no-process --cache-dir .cache/nfl_espn_final --out nfl/espn -s YYYY -e YYYY --publish`
  under the same `PYTHONPATH=python` and venv. Verify the passing tag and tracked file agree, then commit
  and push those passing files under the sweep lock. Exit 3 means the affected season remains held.
  **Stamp + manifest:** each `model_pbp_<season>.parquet` carries the same `processing_version`
  (`nfl_espn_build/config.py`, so ONE `SCHEMA_REV` covers both families) in its file-level metadata, and the
  tag carries `nfl_model_pbp_in_data_repo.csv` (season, row_count, processing_version, generated_at_utc),
  upserted from the release by `nfl_model_publish pbp` (the cron) or `pbp-manifest --parquet-dir` (never
  rewritten from a local dir, which would hold one season). The script skips a season whose published stamp
  equals the installed one (`FORCE=1` rebuilds it), writes the row only after the season's stages 06-08 and 10 and
  commit land, and before player-stats / team-stats runs the gate `pbp-manifest --check 1999:<current>`: published
  season (one with a `model_pbp_<season>.parquet` asset; spring's not-yet-played season is skipped) missing
  from the manifest or on another `SCHEMA_REV` fails the chain, so a half-done republish is
  visible, not a `diagonal_relaxed` mix of shapes in `load_nfl_pbp`. The gate compares `SCHEMA_REV`, not the
  sha (the cron installs sdv-py git main), so **bump `SCHEMA_REV` for any sdv-py change that moves the
  model_pbp shape**. Manifest writes are unlocked: keep a reprocess clear of the 20:00 UTC cron.
- Workflows: `.github/workflows/nfl_pbp_cron.yml` (model_pbp), `nfl_rosters_players_cron.yml`
  (rosters/players/player-stats/team-stats/qbr). Both: `workflow_dispatch` + cron
  pbp `0 20 * 9-12,1,2 *` (daily 20:00 UTC, Sep–Feb); rosters `0 9 * 9-12,1,2 1` (Mondays, full
  run) plus `30 20 * 9-12,1,2 *` (daily: `nfl_rosters`, `nfl_player_stats`, `nfl_team_stats`); checkout nfl-data + nfl-raw, install uv,
  install sdv-py from git@main, publish with `SDV_GH_TOKEN`.
- `python/native_pbp/__init__.py` documents the build-module order (stat_ids → parse → players →
  description → features → labels → parity).
- `model_training/play_level/` (EP/WP/CP) + `decision_models/` (xpass + nfl4th 4th-down)
  are the model trainers; each track validates against the converted R artifact (parity oracle).
- `README.md`, `docs/raw-to-data-migration-playbook.md`, and the design spec under
  `docs/superpowers/specs/` cover the raw→data migration.
