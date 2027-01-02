# **nfl-data** <a href='https://py.sportsdataverse.org'><img alt="sportsdataverse-py logo" src='https://raw.githubusercontent.com/sportsdataverse/sportsdataverse-py/main/docs/static/img/sdv-py-logo.png' align="right" width="20%" min-width="100px"/></a>

**NFL play-by-play since 1999 with expected points and win probability, the models behind it, and the season tables built from it.**

<!-- badges: start -->

[![daily play-by-play](https://img.shields.io/github/actions/workflow/status/sportsdataverse/nfl-data/nfl_pbp_cron.yml?branch=main&label=daily%20play-by-play&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_pbp_cron.yml?query=branch%3Amain)
[![daily ESPN build](https://img.shields.io/github/actions/workflow/status/sportsdataverse/nfl-data/espn_nfl_cron.yml?branch=main&label=daily%20ESPN%20build&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/nfl-data/actions/workflows/espn_nfl_cron.yml?query=branch%3Amain)
[![tests](https://img.shields.io/github/actions/workflow/status/sportsdataverse/nfl-data/tests.yml?branch=main&label=tests&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/nfl-data/actions/workflows/tests.yml?query=branch%3Amain)
[![orphan scripts](https://img.shields.io/github/actions/workflow/status/sportsdataverse/nfl-data/orphan_scripts.yml?branch=main&label=orphan%20scripts&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/nfl-data/actions/workflows/orphan_scripts.yml?query=branch%3Amain)
[![License: CC BY 4.0](https://img.shields.io/badge/License-CC%20BY%204.0-blue.svg?style=for-the-badge)](https://github.com/sportsdataverse/nfl-data/blob/main/LICENSE)
[![Contributors](https://img.shields.io/github/contributors/sportsdataverse/nfl-data?style=for-the-badge)](https://github.com/sportsdataverse/nfl-data/graphs/contributors)
[![GitHub stars](https://img.shields.io/github/stars/sportsdataverse/nfl-data?logo=github&style=for-the-badge)](https://github.com/sportsdataverse/nfl-data)
[![X Follow](https://img.shields.io/twitter/follow/SportsDataverse?color=blue&label=%40SportsDataverse&logo=x&style=for-the-badge)](https://x.com/SportsDataverse)

<!-- badges: end -->

This repository turns the JSON saved in [`nfl-raw`](https://github.com/sportsdataverse/nfl-raw) into play-by-play,
trains the models that score each play (on nflverse's play-by-play), and publishes both as
[release files](https://github.com/sportsdataverse/sportsdataverse-data/releases). The play-by-play follows
nflfastR's definitions, and the models are checked against its published results.

## **Pipeline diagram**

```mermaid
flowchart LR
  A[nfl-raw<br/>NFL and ESPN JSON] -->|stages 01-03| B[model_pbp<br/>play-by-play]
  N[nflverse play-by-play] -->|model stages 01-11| C[EP, WP, CP and<br/>decision models]
  C -->|score every play| B
  B -->|stages 05-08, 10-14| D[ratings, leaderboards<br/>and team tables]
  A -->|espn_nfl_data.sh| E[espn_nfl_* tables]
  B --> F[sportsdataverse-data<br/>releases]
  C --> F
  D --> F
  E --> F
  F --> G[sportsdataverse-py]
```

The build reads single files from `nfl-raw` over HTTP and never clones it.

## **What it produces**

### **Play-by-play, team and player tables**

| Release tag | What it holds | Seasons |
|---|---|---|
| [`nfl_model_pbp`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_model_pbp) | Play-by-play with expected points, win probability and completion probability (`model_pbp`), and the frame the models train on (`nfl_pbp_train`) | 1999 to current |
| [`nfl_team_summaries`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_team_summaries) | Team season grid: EPA, success and more on both sides of the ball. [Which plays count](docs/datasets.md#team-summaries-which-plays-count) | 1999 to current |
| [`nfl_passing`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_passing) | Passing leaderboard, one row per player. [Dispersion columns](docs/datasets.md#player-dispersion-and-rushing-tiers) | 1999 to current |
| [`nfl_rushing`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_rushing) | Rushing leaderboard, with yardage tiers | 1999 to current |
| [`nfl_receiving`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_receiving) | Receiving leaderboard | 1999 to current |
| [`nfl_percentiles`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_percentiles) | Team thresholds for each percentile | 1999 to current |
| [`nfl_player_percentiles`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_player_percentiles) | Player thresholds for each percentile. [How they are ranked](docs/datasets.md#player-percentiles) | 1999 to current |
| [`nfl_league_averages`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_league_averages) | League baselines. [Notes](docs/datasets.md#league-averages) | 1999 to current |
| [`nfl_team_opponent_splits`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_team_opponent_splits) | One row per team and regular-season game. [Notes](docs/datasets.md#team-opponent-splits) | 1999 to current |
| [`nfl_team_adjustment_ledger`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_team_adjustment_ledger) | Adjusted EPA per play, game by game. [Notes](docs/datasets.md#adjusted-epa-ledger) | 1999 to current |
| [`nfl_defense_vs_position`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_defense_vs_position) | What each defense allowed to QBs, RBs, WRs and TEs. [Notes](docs/datasets.md#defense-vs-position) | 1999 to current |
| [`nfl_metric_curves`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_metric_curves) | League, team and player rates along a scale, such as field goal percentage by distance | 1999 to current |
| [`nfl_adjusted_breakdowns`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_adjusted_breakdowns) | Team EPA and success by down, play type, half and quarter, regular season | 1999 to current |
| [`nfl_special_teams_phase`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_special_teams_phase) | Punts, kickoffs, returns and field goals by team, regular season | 1999 to current |
| [`nfl_team_week_profile`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_team_week_profile) | One row per game, team and side: season to date going into the game | 1999 to current |
| [`nfl_player_war`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_player_war) | Offensive wins above replacement, regular season | 2006 to current |
| [`nfl_ratings_weekly`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_ratings_weekly) | Team ratings as they stood going into each week | 1999 to current |

### **Rosters and stats**

| Release tag | What it holds | Seasons |
|---|---|---|
| [`nfl_rosters`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_rosters) | Season rosters | 2002 to current |
| [`nfl_players`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_players) | One row per player with ids across sources | all players |
| [`nfl_player_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_player_stats) | Player stats by week, one file | 1999 to current |
| [`nfl_team_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_team_stats) | Team stats by week, one file | 1999 to current |
| [`nfl_espn_qbr`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_espn_qbr) | ESPN Total QBR, one season file and one week file | 2006 to current |
| [`nfl_injuries`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_injuries) | The weekly injury report: game status and each practice day | 2009 to current |
| [`nfl_officials`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_officials) | The officials of each game and the position they worked | 1999 to current, whole crews from 2002 |

### **ESPN tables**

| Release tag | What it holds | Seasons |
|---|---|---|
| [`espn_nfl_pbp`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_pbp) | ESPN play-by-play after processing | 2002 to current |
| [`espn_nfl_drives`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_drives) | Drives | 2002 to current |
| [`espn_nfl_team_box`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_team_box) | Team box scores | 2002 to current |
| [`espn_nfl_player_box`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_player_box) | Player box scores | 2002 to current |
| [`espn_nfl_play_participants`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_play_participants) | Players involved in each play | 2014 to current |
| [`espn_nfl_qa`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_qa) | Checks run on each processed game | 2002 to current |
| [`espn_nfl_team_tendencies`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_team_tendencies) | Team play-calling tendencies | 2002 to current |
| [`espn_nfl_coach_tendencies`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_coach_tendencies) | The same by head coach | 2002 to current |
| [`espn_nfl_coach_careers`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_coach_careers) | Coach career totals, one file | all seasons |
| [`nfl_rolling_windows`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_rolling_windows) | Rolling EPA and success rate by player and team | 2002 to current |
| [`nfl_paper_index_games`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_paper_index_games) | Deserved-win share for each team and game. [Notes](docs/datasets.md#paper-index-deserved-wins-and-luck) | 2002 to current |

The same build also cuts two larger families from ESPN's data, one release per section:

- `espn_nfl_adv_*`, 21 releases of advanced box score rows for each game: passing, rushing, receiving, defense,
  turnovers, drives, situations, specialists, tackles, player and team usage, and special teams.
- `espn_nfl_usage_*`, 11 releases of [season usage leaderboards](docs/datasets.md#espn-usage-leaderboards).

Both start in 2002, except the tackle and position-group tables (2014) and blocked kicks (2005).

### **Models**

| Release tag | What it holds |
|---|---|
| [`nfl_model_artifacts`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_model_artifacts) | The play-by-play models and the punt table in one bundle, listed in `MANIFEST.json`, with a card for each model. QBR is not in it |
| [`nfl_4th_down_models`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_4th_down_models) | An older copy of the fourth-down pair, frozen for older installs |

Things to know before you use the files:

- Seasons are the starting year: 2025 is the 2025-26 season.
- Season files are named `{name}_{season}.parquet`. The play-by-play, ledger, breakdown, special teams, weekly
  profile and wins above replacement releases also carry `.rds` and `.csv.gz`; the rest are parquet only.
- Column definitions and counting rules are in [docs/datasets.md](docs/datasets.md). Differences from nflverse's columns are in
  [docs/nflverse-column-differences.md](docs/nflverse-column-differences.md), and what ESPN covers is in
  [docs/nfl-espn-coverage.md](docs/nfl-espn-coverage.md).

## **Usage**

### **Load the data in Python**

```python
from sportsdataverse.nfl import load_nfl_model_pbp, load_nfl_ratings_weekly, load_nfl_receiving

pbp = load_nfl_model_pbp([2025])
receiving = load_nfl_receiving([2025])
ratings = load_nfl_ratings_weekly([2025])
```

Loaders return polars data frames, or pandas ones with `return_as_pandas=True`. `load_nfl_rosters()`,
`load_nfl_players()`, `load_nfl_player_stats()`, `load_nfl_team_stats()` and `load_nfl_espn_qbr()` read nflverse's
files by default; pass `source="sportsdataverse"` for the ones built here.

### **Read a file directly**

```r
url <- paste0(
  "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/",
  "nfl_model_pbp/model_pbp_2025.rds"
)
pbp <- readRDS(url(url))
```

### **Rebuild it**

```sh
uv sync --dev

# play-by-play for one season: fetch the games, then build. Nothing is published
NFL_DATA_ARGS="--seasons 2025" bash scripts/nfl_data.sh 01
NFL_DATA_ARGS="build --enrich --seasons 2025 --out out/model_pbp" bash scripts/nfl_data.sh 02

# one set of tables from the published play-by-play, nothing published
NFL_DATA_ARGS="--seasons 2025" bash scripts/nfl_data.sh 06

# ESPN tables for one season; PUBLISH=1 uploads them. Needs the gh command line tool, signed in
bash scripts/espn_nfl_data.sh -s 2025 -e 2025
```

- Name the stages you want, by number or name. Each takes its own arguments through `NFL_DATA_ARGS`, so a run of all
  of them at once does not work.
- Stages 05 to 08 and 10 to 14 build only, unless you add `--publish`.
- Stages 03 and 04 are the opposite: they **upload unless you add `--dry-run`**.
- `scripts/nfl_models.sh` trains the models the same way, with `NFL_MODELS_ARGS`. An unchanged model is skipped;
  `--force` as the first argument retrains it.

| Setting | Default | What it does |
|---|---|---|
| `NFL_DATA_PYTHON` | the repository's `.venv` | Python the scripts run |
| `NFL_RAW_DIR` | `nfl-raw` beside this repository, else over HTTP | Raw files for the ESPN build |
| `ESPN_NFL_WORKERS` | `2` | Games processed at once in the ESPN build |
| `NFL_XGB_DEVICE` | `cpu` | `cuda` or `cuda:<n>` trains model stages 01 to 09 on a GPU and says so on the card. Published models are CPU fits, and stages 10 and 12 always use the CPU |
| `NFL4TH_ORACLE_DIR` | unset | A local copy of the reference results that model stages 06 to 11 are checked against. Unset, they are downloaded; a missing folder stops the check |

## **Repository layout**

<!-- BEGIN GENERATED: layout -->

```
nfl-data/
├── R/   # R pipeline stages and publish toolchain
│   ├── _data_utils.R
│   └── nfl_publish_model_pbp.R
├── docs/   # explainers, model reports and dataset docs
│   ├── models/
│   └── superpowers/
├── features/   # feature-set definitions
├── models/   # model artifacts, cards and the registry
│   ├── dakota/
│   ├── ep/
│   ├── fourth_down/
│   ├── oracles/
│   ├── qbr/
│   └── retrain/
├── nfl/
│   ├── espn/
│   ├── league_averages/
│   ├── model_pbp/
│   ├── passing/
│   ├── pbp_train/
│   ├── percentiles/
│   ├── player_percentiles/
│   ├── ratings_weekly/
│   └── … 5 more
├── python/   # Python pipeline stages, numbered in build order
│   ├── model_training/
│   ├── native_pbp/
│   ├── nfl_data_ingest/
│   ├── nfl_espn_build/
│   ├── nfl_model_publish/
│   ├── nfl_ratings_weekly/
│   ├── nfl_team_summaries/
│   ├── _shim.py
│   ├── conftest.py
│   ├── espn_nfl_01_pbp_creation.py
│   ├── espn_nfl_02_team_box_creation.py
│   ├── espn_nfl_03_player_box_creation.py
│   ├── espn_nfl_04_adv_box_creation.py
│   ├── espn_nfl_05_play_participants_creation.py
│   ├── espn_nfl_06_drives_creation.py
│   ├── espn_nfl_20_adv_team_creation.py
│   └── … 62 more
├── scripts/   # bash drivers (the daily/weekly entry points)
│   ├── capture_1999_identities.py
│   ├── espn_nfl_data.sh
│   ├── nfl_data.sh
│   ├── nfl_models.sh
│   ├── render_model_docs.sh
│   ├── reprocess_espn_nfl.sh
│   └── reprocess_nfl_model_pbp.sh
├── tests/   # test suite
│   ├── fixtures/
│   ├── native_pbp/
│   ├── nfl_data_ingest/
│   ├── nfl_model_publish/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_constants.py
│   ├── test_cp_training_floor.py
│   ├── test_dakota_gate.py
│   ├── test_decision_models_ingest_span.py
│   ├── test_decision_models_parity.py
│   ├── test_decision_models_trainer_smoke.py
│   ├── test_defense_vs_position.py
│   ├── test_docs_release.py
│   ├── test_ep_oracle_pin.py
│   ├── test_espn_nfl_build.py
│   └── … 51 more
└── tools/   # repo-local helper scripts
    ├── hooks/
    └── nfl4th_models/
```

<!-- END GENERATED: layout -->

## **Reports & explainers**

Each model has a write-up in [docs/models](docs/models/README.md).

[models/REGISTRY.md](models/REGISTRY.md) lists every model with its training data and release, and
[docs/raw-to-data-migration-playbook.md](docs/raw-to-data-migration-playbook.md) is the plan training followed when it moved here from `nfl-raw`.

<!-- BEGIN GENERATED: reports -->

| Report | What it is | Last updated |
|---|---|---|
| _none yet_ | — | — |

<!-- END GENERATED: reports -->

## **Automation & status**

Times are UTC. The in-season jobs run from September to February.

| Workflow | When | What it does |
|---|---|---|
| `nfl_pbp_cron.yml` | daily, 20:00 | Play-by-play, then the tables built from it |
| `espn_nfl_cron.yml` | daily, 20:00 | ESPN tables and the Paper Index |
| `nfl_rosters_players_cron.yml` | daily, 20:30 | Rosters and stats; players and QBR are added on Mondays at 09:00 |
| `nfl_ratings_weekly.yml` | Tuesdays, 14:00 | Weekly ratings |
| `nfl_model_pipeline.yml` | March 1, and by hand | Trains and checks the models |

<!-- BEGIN GENERATED: status -->

| workflow | schedule | last run |
|---|---|---|
| [![espn_nfl_cron.yml](https://github.com/sportsdataverse/nfl-data/actions/workflows/espn_nfl_cron.yml/badge.svg)](https://github.com/sportsdataverse/nfl-data/actions/workflows/espn_nfl_cron.yml) | daily 20:00 UTC in Jan, Feb, Sep, Oct, Nov, Dec | 2026-12-25 |
| [![nfl_model_pipeline.yml](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_model_pipeline.yml/badge.svg)](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_model_pipeline.yml) | day 1 06:00 UTC in Mar | 2026-12-15 |
| [![nfl_pbp_cron.yml](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_pbp_cron.yml/badge.svg)](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_pbp_cron.yml) | daily 20:00 UTC in Jan, Feb, Sep, Oct, Nov, Dec | 2026-12-24 |
| [![nfl_ratings_weekly.yml](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_ratings_weekly.yml/badge.svg)](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_ratings_weekly.yml) | Tuesdays 14:00 UTC in Jan, Feb, Sep, Oct, Nov, Dec | 2026-12-22 |
| [![nfl_rosters_players_cron.yml](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_rosters_players_cron.yml/badge.svg)](https://github.com/sportsdataverse/nfl-data/actions/workflows/nfl_rosters_players_cron.yml) | Mondays 09:00 UTC in Jan, Feb, Sep, Oct, Nov, Dec; daily 20:30 UTC in Jan, Feb, Sep, Oct, Nov, Dec | 2026-12-25 |
| [![orphan_scripts.yml](https://github.com/sportsdataverse/nfl-data/actions/workflows/orphan_scripts.yml/badge.svg)](https://github.com/sportsdataverse/nfl-data/actions/workflows/orphan_scripts.yml) | on push / PR / dispatch | 2026-12-25 |
| [![tests.yml](https://github.com/sportsdataverse/nfl-data/actions/workflows/tests.yml/badge.svg)](https://github.com/sportsdataverse/nfl-data/actions/workflows/tests.yml) | on push / PR / dispatch | 2026-12-25 |

| release tag | assets | size | last publish |
|---|---:|---:|---|
| [`espn_nfl_pbp`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nfl_pbp) | 26 | 417.0 MB | 2026-12-24 |
| [`nfl_model_pbp`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_model_pbp) | 173 | 2,619.5 MB | 2026-12-24 |
| [`nfl_team_summaries`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_team_summaries) | 30 | 11.6 MB | 2026-12-24 |
| [`nfl_passing`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_passing) | 30 | 1.7 MB | 2026-12-24 |
| [`nfl_rushing`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_rushing) | 30 | 1.9 MB | 2026-12-24 |
| [`nfl_receiving`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_receiving) | 30 | 2.6 MB | 2026-12-24 |
| [`nfl_ratings_weekly`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_ratings_weekly) | 32 | 1.3 MB | 2026-12-22 |
| [`nfl_rosters`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_rosters) | 29 | 5.4 MB | 2026-12-25 |
| [`nfl_players`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_players) | 5 | 0.5 MB | 2026-12-21 |
| [`nfl_player_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_player_stats) | 5 | 5.1 MB | 2026-12-25 |
| [`nfl_team_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_team_stats) | 5 | 1.1 MB | 2026-12-25 |
| [`nfl_espn_qbr`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_espn_qbr) | 6 | 0.4 MB | 2026-12-21 |
| [`nfl_model_artifacts`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nfl_model_artifacts) | 31 | 120.2 MB | 2026-12-03 |

<!-- END GENERATED: status -->

## **Consumers**

`sportsdataverse-py` loads most of these releases with `load_nfl_*()` and applies the models to new games. Game on
Paper reads the season tables for its NFL pages.

Related repositories:

- [nfl-raw (saves the raw JSON)](https://github.com/sportsdataverse/nfl-raw)
- [nfl-ngs-data (Next Gen Stats tables)](https://github.com/sportsdataverse/nfl-ngs-data)
- [sportsdataverse-data (holds the release files)](https://github.com/sportsdataverse/sportsdataverse-data)
- [sportsdataverse-py (Python package that loads them)](https://github.com/sportsdataverse/sportsdataverse-py)

## **Stage inventory**

Every numbered stage in `python/`, in order:

- `python/nfl_data_01_ingest.py`: downloads the raw game files into a cache
- `python/nfl_data_02_model_pbp.py`: builds the play-by-play and scores it
- `python/nfl_data_03_pbp_publish.py`: uploads the play-by-play
- `python/nfl_data_04_rosters_players.py`: rosters, players, player stats, team stats and QBR
- `python/nfl_data_05_ratings_weekly.py`: weekly ratings
- `python/nfl_data_06_team_summaries.py`: team grid, leaderboards, percentiles, league averages and opponent splits
- `python/nfl_data_07_metric_curves.py`: metric curves
- `python/nfl_data_08_defense_vs_position.py`: defense against each position
- `python/nfl_data_09_paper_index_games.py`: Paper Index; `espn_nfl_data.sh` runs it after the ESPN tables
- `python/nfl_data_10_team_adjustment_ledger.py`: adjusted EPA by game, which must sum to stage 06's season number
- `python/nfl_data_11_player_war.py`: wins above replacement with an interval, about 20 minutes a season
- `python/nfl_data_12_adjusted_breakdowns.py`: EPA and success by down, play type, half and quarter
- `python/nfl_data_13_special_teams_phase.py`: special teams by phase
- `python/nfl_data_14_team_week_profile.py`: the matchup table
- `python/nfl_data_15_injuries.py`: the weekly injury report
- `python/nfl_data_16_officials.py`: the officials of each game
- `python/nfl_model_01_ep.py`: expected points
- `python/nfl_model_02_wp_spread.py`: win probability with the point spread
- `python/nfl_model_03_wp_naive.py`: win probability without it
- `python/nfl_model_04_cp.py`: completion probability
- `python/nfl_model_05_xyac.py`: expected yards after the catch
- `python/nfl_model_06_xpass.py`: expected pass rate
- `python/nfl_model_07_fd.py`: fourth-down conversion
- `python/nfl_model_08_two_pt.py`: two-point conversion
- `python/nfl_model_09_fg.py`: field goals
- `python/nfl_model_10_wp.py`: win probability used for fourth-down decisions
- `python/nfl_model_11_punt.py`: punts
- `python/nfl_model_12_qbr.py`: a rebuild of the QBR model kept for checking; it publishes nothing

## **Maintainer setup**

```sh
uv sync --dev
uv run pytest -q                 # offline; integration tests are left out by default
uv run ruff check python tests
```

- Publishing needs `GH_TOKEN` locally, or the `SDV_GH_TOKEN` secret in GitHub Actions.
- `models/manifest.yaml` is the one list of stages and models. A test keeps the numbered files and drivers in step
  with it.
- Never rename a release tag: the Python loaders look for these names.
- The 1999 season uses a reviewed extract for six games. Before a 1999 rebuild, run
  `scripts/capture_1999_identities.py` from the repository root with `PYTHONPATH=python`, a local `nfl-raw` checkout's
  `nfl/` folder and a temporary output path, and compare the result with `python/native_pbp/shield_1999.csv`. Check
  any difference against the [captured plays and box scores](tests/fixtures/shield_1999.md) before changing the extract.

## **The SportsDataverse**

`nfl-data` is part of the [SportsDataverse](https://sportsdataverse.org/), a set of
open-source packages for sports data. It builds the NFL play-by-play, models and season tables that the Python package loads.

| Package | Sport / Scope |
|---|---|
| [**cfbfastR**](https://cfbfastR.sportsdataverse.org/) | College football |
| [**hoopR**](https://hoopR.sportsdataverse.org/) | Men's basketball (NBA and NCAA) |
| [**wehoop**](https://wehoop.sportsdataverse.org/) | Women's basketball (WNBA and NCAA) |
| [**fastRhockey**](https://fastRhockey.sportsdataverse.org/) | Hockey (NHL and PWHL) |
| [**baseballr**](https://billpetti.github.io/baseballr/) | Baseball (MLB, MiLB, NCAA) |
| [**softballR**](https://github.com/sportsdataverse/softballR) | College softball |
| [**oddsapiR**](https://oddsapiR.sportsdataverse.org/) | Sports betting odds |
| [**recruitR**](https://recruitR.sportsdataverse.org/) | College football recruiting |
| [**usfootballR**](https://usfootballR.sportsdataverse.org/) | US soccer |
| [**cfbseedR**](https://cfbseedR.sportsdataverse.org/) · [**cfb4th**](https://cfb4th.sportsdataverse.org/) | CFB playoff simulation · fourth-down decisions |
| [**cfbplotR**](https://cfbplotR.sportsdataverse.org/) · [**sdvplotR**](https://sdvplotR.sportsdataverse.org/) · [**sportyR**](https://sportyR.sportsdataverse.org/) | Logos, colors, tables · playing surfaces |
| [**sportsdataverse-R**](https://r.sportsdataverse.org/) | Umbrella R metapackage |
| [**sportsdataverse-py**](https://py.sportsdataverse.org/) · [**sportsdataverse.js**](https://js.sportsdataverse.org/) | Python and Node.js |

See the full ecosystem at [sportsdataverse.org](https://sportsdataverse.org/).

## **Follow the [SportsDataverse](https://x.com/SportsDataverse) on X and star this repo**

[![X Follow](https://img.shields.io/twitter/follow/SportsDataverse?color=blue&label=%40SportsDataverse&logo=x&style=for-the-badge)](https://x.com/SportsDataverse)

[![GitHub stars](https://img.shields.io/github/stars/sportsdataverse/nfl-data.svg?color=eee&logo=github&style=for-the-badge&label=Star%20nfl--data&maxAge=2592000)](https://github.com/sportsdataverse/nfl-data)

## **Our Authors**

- [Saiem Gilani](https://x.com/saiemgilani)
  <a href="https://x.com/saiemgilani" target="blank"><img src="https://img.shields.io/twitter/follow/saiemgilani?color=blue&label=%40saiemgilani&logo=x&style=for-the-badge" alt="@saiemgilani" /></a>
  <a href="https://github.com/saiemgilani" target="blank"><img src="https://img.shields.io/github/followers/saiemgilani?color=eee&logo=Github&style=for-the-badge" alt="@saiemgilani" /></a>

## **Citations**

To cite this data in publications, please use:

```bibtex
@misc{nfl_data,
  author = {Gilani, Saiem},
  title = {nfl-data: NFL play-by-play, models and season tables for the SportsDataverse},
  url = {https://github.com/sportsdataverse/nfl-data},
  year = {2026}
}
```

## **License**

The data in this repository and its releases is licensed under the [Creative Commons Attribution 4.0 International license (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/); see [LICENSE](LICENSE). You may share and adapt SportsDataverse's part of it for any purpose, including commercially, as long as you give credit. Suggested credit: "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0."

The license covers SportsDataverse's rights in the data: how it was collected, cleaned, joined and modeled. It doesn't grant rights a source holds itself, such as league or team names and logos or a provider's own terms, and it doesn't cover betting lines or odds that appear in the data.

How this applies to private research, commercial use and upstream providers' terms: see [DATA-USE.md](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md).

### Offline runtime check for frozen NFL jobs

After all install steps, from the checkout root, use the same interpreter and
import environment as the proposed job, including its PYTHONPATH. Use module
execution to retain the job’s checkout-root search order. Supply the **two reviewed full Git
commit IDs** for nfl-data and sportsdataverse-py from the release plan.

~~~sh
python -B -m nfl_runtime_check --producer "$PRODUCER_SHA" --library "$SDV_SHA"
~~~

A zero exit prints both revisions and SHA-256 digests for the imported NFL play
and player WAR modules. Stop if HEAD, tracked or untracked code, the lock,
the installed Git revision or an import check disagrees. The command does not
sync, fetch, process games or publish. Use this for the frozen Git installation
only. It does not check models, data, operational readiness or release approval.
Run it again after any change to the checkout or interpreter.
