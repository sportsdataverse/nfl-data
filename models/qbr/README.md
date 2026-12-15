# QBR training frame and gate inputs

`xqbr_cfb_2014_2021.parquet` is the frame sdv-py's NFL QBR booster was fit on, and the frame
`python/model_training/qbr/` refits it from. `espn_qbr_nfl_2023_slice.parquet` is the NFL slice stage 12
(`python/nfl_model_12_qbr.py`) gates the rebuild on. `qbr_rebuild.json` is stage 12's gate record
(`models/REGISTRY.md`, QBR row).

## Source

- **Repository**: [akeaswaran/cfb_qbr](https://github.com/akeaswaran/cfb_qbr)
  (Akshay Easwaran), file `xqbr_xgb.csv` at commit
  `9ef6010ece2c8e288a670b9afaf91a52ecdead02`. `qbr_xgb.R` writes it after its fit:
  the training rows (`model_data`, no filter at that commit, no NAs) plus the
  model's `exp_qbr`. sha256 of that csv:
  `e0ff904697e80ddf45f4159addca0825829db1da5521d00d32ba62836da55dc0`.
- **License**: the repository is public but carries no license file. The trainer depends on this frame entirely.
- **What it holds**: one row per FBS quarterback-game, 2014–2021 (`seasons <- 2014:2021`
  at that commit), with the six features (`qbr_epa`, `pass_epa`, `rush_epa`,
  `sack_epa`, `pen_epa`, `spread`) and the label `adj_qbr` (the script's rename of
  ESPN's `TQBR`, its opponent-adjusted college Total QBR).

## This file

- All 10,172 rows of that csv; columns `season`, `week`, the six features and
  `adj_qbr`, nothing recomputed. No nulls.
- Rows per season: 2014 1,472; 2015 1,475; 2016 1,448; 2017 1,524; 2018 1,511;
  2019 1,527; 2020 988; 2021 227.
- sha256 `2054b9c4bb3721f03dfd6a4b52877b82a6ce742ab320d1082a44990354a63173`
  (`qbr.TRAINING_FRAME_SHA256`; the trainer refuses any other file).

## The NFL gate slice

- `espn_qbr_nfl_2023_slice.parquet`: 573 NFL 2023 quarterback-games with the six features and ESPN's NFL
  `qbr_total`, copied byte for byte from sdv-py `tests/nfl/fixtures/` (sdv-py 64a85dcde35, 2026-10-11; provenance
  in that folder's README). sha256 `9567ee80525f9eb9c0ded7401eba33acc655c01f83c140cd35329a1cbbc559a3`
  (`lineage.NFL_SLICE_SHA256`). It was `tests/fixtures/espn_qbr_2023_slice.parquet` until stage 12 began reading it.

## Lineage of the shipped booster

- **Where it was made.** The booster's bytes before the UBJ conversion are git blob `eac4ba3b` (53,590 bytes). Its
  first commit is akeaswaran/game-on-paper-app ef4fadba6, "updating model and stuff", 2021-09-19 15:48:57 -04:00.
  On the same day:
  - 14:24:43: game-on-paper-app a9b5a5c8 takes cfb_qbr's 25-round six-feature model (blob `39ba8b28`).
  - 14:25:16: cfb_qbr 9ef6010 commits that model, this frame and `qbr_xgb.R` at `nrounds <- 25`.
  - 15:48:57: game-on-paper-app ef4fadba6 replaces the model with the 45-tree booster.

  No cfb_qbr commit touched `qbr_xgb.R`, `xqbr_xgb.csv` or `qbr_model.model` between 14:27 and 2021-10-05 (the
  bot only refreshed `composite_qbr.csv`), and its `nrounds <- 45` (a050718, 2021-10-05) came with a 2004–2020
  refactor whose saved fit adds opponent and era one-hots. So the booster is 9ef6010's script with
  `nrounds` raised to 45 before it was committed. The same blob then went to saiemgilani/cfbfastR-py (a3b9afde,
  2021-09-30), then sdv-py `cfb/models/qbr_model.model` (2021-10-12) and `nfl/models/qbr_model.model` (2021-10-13).
  It was removed 2023-02-26 and restored 2023-04-19 unchanged, converted to `qbr_model.ubj` 2026-05-07
  (b2652fb0a20), and re-saved with feature names in #795 (2e52d0625af, 2026-10-11, same trees). It has never been
  refit on NFL data. sha256 today: `25bfb25d58d0f2e6437fda667f91c1b17fb9f2ed37b9a5a0ce1dba80ea37d9f1`.
- **What its trees say** (`python/model_training/qbr/lineage.py`, gated by stage 12). They confirm the recipe; they
  do not determine all of it. Frame and subsample are identified only together: a booster fit on a random 9,000 of
  these rows at subsample 0.904 passes every check. colsample_bytree is pinned only to [2/3, 5/6). The script
  supplies subsample and colsample_bytree 0.8; given those, the frame is all 10,172 rows.
  - **Frame.** Exact greedy splits fall at float32 midpoints of two values of the split column. All 620 of the
    booster's split points are midpoints of two values in this frame, so no season-level subset was the frame.
    Without the 227 rows of 2021 the booster hits 597; on 2014–2019 alone, 545; without any one season, 500–597.
    As a null, the same thresholds moved by a relative 1e-4 hit 187 (a one-off measurement, 2026-12-15).
  - **Rows.** With squared error each sampled row adds 1 to a root's cover. The mean root cover over the 45 trees is
    8,133.2, against 0.8 × 10,172 = 8,137.6 (standard error 6.0). A frame with one more week of 2021 (about 110
    rows) would sit 15 standard errors away.
  - **eta 0.2**: every leaf is 0.2 times its base weight (665 leaves, 0.19999998–0.20000002).
  - **colsample_bytree in [2/3, 5/6)**: no tree splits on more than 4 of the 6 features, and 33 trees use all 4.
  - **Leaf cover** is 0.795 of the frame rows that reach the leaf (tree 0), as subsample 0.8 on this frame gives.
  - **Read directly**: 45 trees, all depth 4, base_score 0.5. lambda, gamma and min_child_weight are not identified
    (lambda 2, gamma 1 and min_child_weight 5 each pass the full gate). 9ef6010's script sets none of them, and the
    uncommitted 45-round edit is assumed to have left them unchanged, which the trees cannot check. So they are
    taken as xgboost's defaults, and the tests pin the parameter set to the script's.
  - **Positive control** (a one-off measurement, 2026-12-15, on xgboost 2.1.4, the last line that reads the 2021
    binary format; no converted booster is committed). cfb_qbr 9ef6010's own 25-round booster (blob `39ba8b28`)
    predicts the csv's `exp_qbr` to 6e-14, so its frame is certain. It passes every check at 25 rounds: 364
    of 364 midpoints, mean root cover 8,140.9. Its trees differ from the 45-round booster's from tree 0 on (another
    random stream). The 2021 blob converted the same way predicts identically to today's `qbr_model.ubj`.
- **What cannot be recovered: the random stream.** `qbr_xgb.R` calls no `set.seed`, and R xgboost draws subsample
  and colsample from R's session RNG. So no rebuild reproduces the trees, and the shipped file is in any case a 2026
  re-save. The gate holds a CPU rebuild to the recipe exactly (the same checks, all of which pass on the shipped
  booster) and to the shipped predictions within seed noise, on the NFL slice: r ≥ 0.99, MAE ≤ 2.0, p95 |diff| ≤ 5.0
  QBR points, and Spearman vs ESPN within 0.01. Ten exact-method seeds scored r 0.9928–0.9945, MAE 1.44–1.68 and p95
  3.74–4.64. The committed record holds its own sweep. The seed-0 CPU rebuild is byte-stable on a platform (1, 4
  and all threads agree), but Windows and Linux draw different sampling streams from one seed:
  `lineage.REBUILD_SHA256` pins each (xgboost 3.2.0: Windows `8c3f0261…`, Linux `d8d057d6…`).
- **Device.** The 2021 fit ran on the CPU (exact greedy has no GPU implementation), so stage 12 trains on the CPU.
  `train_qbr(device="cuda")` exists for exploratory fits; it swaps in `hist`, so its boosters fail the frame check
  and are never a rebuild.
