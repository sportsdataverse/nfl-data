# QBR training frame

`xqbr_cfb_2014_2021.parquet` is the frame `python/model_training/qbr.py` fits xQBR on.
It exists so the QBR booster sdv-py ships has a trainer in this repo
(`models/REGISTRY.md`, QBR row).

## Source

- **Repository**: [akeaswaran/cfb_qbr](https://github.com/akeaswaran/cfb_qbr)
  (Akshay Easwaran), file `xqbr_xgb.csv` at commit
  `9ef6010ece2c8e288a670b9afaf91a52ecdead02`, the input `qbr_xgb.R` trains on.
  sha256 of that csv: `e0ff904697e80ddf45f4159addca0825829db1da5521d00d32ba62836da55dc0`.
- **License**: the repository is public but carries no license file.
- **What it holds**: one row per FBS quarterback-game, 2014–2021, with the six
  features (`qbr_epa`, `pass_epa`, `rush_epa`, `sack_epa`, `pen_epa`, `spread`) and
  the label `adj_qbr`, ESPN's opponent-adjusted college Total QBR.

## This file

- All 10,172 rows of that csv; columns `season`, `week`, the six features and
  `adj_qbr`, nothing recomputed. No nulls.
- Rows per season: 2014 1,472; 2015 1,475; 2016 1,448; 2017 1,524; 2018 1,511;
  2019 1,527; 2020 988; 2021 227.
- sha256 `2054b9c4bb3721f03dfd6a4b52877b82a6ce742ab320d1082a44990354a63173`
  (`qbr.TRAINING_FRAME_SHA256`; the trainer refuses any other file).

## Lineage of the shipped booster

- sdv-py added `sportsdataverse/nfl/models/qbr_model.ubj` on 2021-10-12, the same
  blob as its CFB QBR model, and re-saved it with feature names in sdv-py #795
  (2026-10-11, same trees). It has 45 boosted rounds and was never refit on NFL data.
- Every model committed to cfb_qbr has 25 rounds, and from commit 7f2fceb on its
  final fit adds opponent and era one-hots, so no committed state there reproduces
  the shipped booster exactly. `qbr.py` therefore ports `qbr_xgb.R`'s parameters at
  45 rounds onto this frame.
- `tests/test_qbr_trainer.py` holds the port to the shipped booster on 573 NFL 2023
  quarterback-games: r ≥ 0.99, MAE ≤ 2.0 and p95 |diff| ≤ 5.0 QBR points, Spearman
  vs ESPN within 0.01 of the shipped booster's. Five seeds of the port scored r
  0.9929–0.9937 and MAE 1.56–1.68; two seeds differ from each other by r 0.9942 and
  MAE 1.58, so the port matches the shipped booster as closely as it matches itself.
  The R `exp_qbr` column in the same csv (the 25-round fit) sits at r 0.9939 and MAE
  1.72 from the shipped booster on the training rows.
