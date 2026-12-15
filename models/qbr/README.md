# QBR training frame

`xqbr_cfb_2014_2021.parquet` is the frame `python/model_training/qbr.py` fits xQBR on.
It exists so the QBR booster sdv-py ships has a trainer in this repo
(`models/REGISTRY.md`, QBR row).

## Source

- **Repository**: [akeaswaran/cfb_qbr](https://github.com/akeaswaran/cfb_qbr)
  (Akshay Easwaran), file `xqbr_xgb.csv` at commit
  `9ef6010ece2c8e288a670b9afaf91a52ecdead02`. `qbr_xgb.R` writes it after its fit:
  the training rows (`model_data`, no filter at that commit, no NAs) plus the
  model's `exp_qbr`. sha256 of that csv:
  `e0ff904697e80ddf45f4159addca0825829db1da5521d00d32ba62836da55dc0`.
- **License**: the repository is public but carries no license file.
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

## Lineage of the shipped booster

- sdv-py history of the NFL file: `nfl/models/qbr_model.model` added 2021-10-13
  (ba2056618d4), the same blob as the CFB QBR model added the day before; removed
  2023-02-26 and restored 2023-04-19 unchanged; converted to `qbr_model.ubj` 2026-05-07
  (b2652fb0a20); re-saved with feature names in #795 (2e52d0625af, 2026-10-11, same
  trees). It has never been refit on NFL data. Its sha256 today is
  `25bfb25d58d0f2e6437fda667f91c1b17fb9f2ed37b9a5a0ce1dba80ea37d9f1`, pinned in the test.
- It has 45 trees, all depth 4, on six features, with base_score 0.5.
- **Its exact training state is unknown.** `qbr_xgb.R`'s parameters are the same at
  every commit from 1501e38 to HEAD. Its rounds went to 45 in a050718 ("adjust rounds",
  2021-10-05), a week before sdv-py took the booster, but from 7f2fceb on the script
  trains on CFB 2004–2020 and its saved final fit adds opponent and era one-hots, which
  the six-feature booster does not have. Every XGBoost model committed to cfb_qbr has 25 trees.
  So no committed state produces it; `qbr.py` ports the parameters at 45 rounds (and
  the 2021 default base_score 0.5) onto this 2014–2021 frame.
- `tests/test_qbr_trainer.py` holds the port to the shipped booster on 573 NFL 2023
  quarterback-games. Ten seeds of the port scored r 0.9932–0.9946, MAE 1.41–1.66 and
  p95 |diff| 3.76–4.42 QBR points against it; two seeds differ from each other by r
  0.9954 and MAE 1.41. The bounds (r ≥ 0.99, MAE ≤ 2.0, p95 ≤ 5.0, Spearman vs ESPN
  within 0.01) catch a wrong feature mapping and gross errors (depth 6, eta 0.3) but
  not a wrong round count, depth 3, eta 0.1, subsample or min_child_weight, so the test
  also checks the port against the shipped booster's structure, as literals: 45 trees,
  all depth 4, base_score 0.5, first-tree leaf scale (which tracks eta). A port on
  2014–2019 only, or with label noise, also passes: the test shows the port is
  consistent with the shipped booster, not that the shipped booster was trained on this
  frame.
