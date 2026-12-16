# NFL xpass and fd refits, registration R3: pre-registration

**Status:** PRE-REGISTRATION. Committed 2026-12-15 (373e709c), before either candidate is fit and before any booster
in this registration scores a 2026 row. Amended the same day, still before any fit or score, after review: exact
selection numbers, the source of the power inputs, the oracle and seed pins, how the training rows are pinned, and the
gate code (`decision_models/refit_gate_r3.py`, which pins this file's sha256). Results go in
`models/fourth_down/xpass_fd_refit_r3.gate.json`, which the gate code writes. They are never edited into this file.

## 0. Why, and the owner's decision

Stages 06 (xpass) and 07 (fd) fail their hard gates on a real run: Pearson correlation with the nfl4th_oracle booster
on the 2022-2023 holdout is 0.9893 (xpass) and 0.9854 (fd) for the shipped boosters, against a floor of 0.99. The
owner chose "refit to clear the gates" (2026-12-15), then, after the evidence in disclosure 1, "pre-register, then
score once on 2026" (2026-12-15 19:45Z). The gates are not lowered and not reclassified.

## 1. Disclosures (read before the results)

1. **2022-2023 was used to choose these candidates.** On 2026-12-15 four training windows per model were fit on the
   GPU (each without 2022-2023) and scored on 2022-2023 for both the stage gate and outcome non-inferiority to the
   shipped booster (`xpass_fd_window_r0.json`, script `decision_models/xpass_fd_windows.py`). No window passed both:
   - xpass: correlation 0.9904-0.9934 for the windows from 1999 and 2006, but Brier worse by 0.00245-0.00296
     (upper limits 0.00264-0.00321). The shipped xpass was trained on 1999-2025, 2022-2023 included, so that
     comparison favored it.
   - fd: 2014-2025 correlation 0.9903 with Brier equal, but cal_err worse (upper 0.0082 against 0.005). 2014-2019
     reached 0.9968 and also failed calibration.
   So 2022-2023 is selection data now. It still runs the stage gate (that is the gate's definition), and the outcome
   test moves to 2026.
2. **The stage gate is in sample for both candidates.** Stages 06 and 07 train on seasons that include 2022-2023
   (xpass on 1999-2025; fd on 2014-2025 here) and score the oracle correlation there, as they do today.
3. **No booster trains on 2026.** The shipped xpass trained through 2025, the shipped fd through 2025 (without
   2022-2023), and both candidates train through 2025. The shipped xpass already fills the `xpass` column of the
   published 2026 model_pbp, so its 2026 predictions exist; nobody in this registration has compared them, or any
   booster's 2026 predictions, with 2026 outcomes. Building the frozen game list read only the columns in section 3.
4. **What ships is what is gated.** A passing candidate ships as fit here; there is no refit after the look.

## 2. Arms (fixed)

| model | arm | what |
|---|---|---|
| xpass | A | shipped `nfl_model_artifacts/xpass_model.ubj`, sha256 `3f593454c8f7a63f0b0ddb0e896b59e83528b7f4a3cc90f1c3e7d54a2b7f1047` |
| xpass | R3 | `decision_models.trainer.train_xpass`, `XPASS_HYPERPARAMS` unchanged, seasons 1999-2025 (`XPASS_SEASONS`, all of them), `prepare_xpass_data(make_model_mutations(...))` on nflverse pbp, **CPU** (`NFL_XGB_DEVICE` unset) |
| fd | A | shipped `nfl_model_artifacts/fd_model.ubj` (the R1 fit), sha256 `a14f3e1e71fbed464efa2eb49c3ba1cddaa4591266f14ba956ac903a2c9f0052` |
| fd | R3 | `decision_models.trainer.train_fd`, `FD_HYPERPARAMS` unchanged, seasons 2014-2025 (all of them), `prepare_fd_data(make_model_mutations(...))` on nflverse pbp, **CPU** |

The candidates are fit once, after this file is committed, with seed 2013 (`XPASS_HYPERPARAMS["seed"]`,
`FD_HYPERPARAMS["seed"]`). The gate refuses to run unless `NFL_XGB_DEVICE` resolves to CPU. Their sha256, row counts,
training-frame sha256, xgboost and polars versions and seed are recorded in the gate record before any 2026 row is
scored. The stage gate's oracles are the nfl4th_oracle release boosters, held to their sha256 by
`decision_models.validate.NFL4TH_ORACLE_SHA256`: `xpass_model.ubj`
`5d0dfe0a10e88c85894684b90e7a75df80d335a4f6a093163fac159449de0f72`, `fd_model.ubj`
`33f7c925a6d85fb6a24be57a834983472116128676383f21d7319222ddbc5d2b`.

## 3. Data (fixed)

- **Training:** nflverse `pbp/play_by_play_{season}.parquet` through sdv-py `load_nfl_pbp` (the pipeline's
  `ingest.load_training_pbp`), as read on the day of the fit. The gate writes each prepared training frame next to
  its candidate (`{model}_train_frame.parquet`) and records its sha256, so the rows fit are pinned exactly.
- **2026 test:** nflverse `pbp/play_by_play_2026.parquet`, downloaded 2026-12-15, sha256
  `4db752372354ecec936b32361c8850706dcaea69cfc552058ea731b6a7696798`.
- **Games H (frozen):** `xpass_fd_refit_r3_games.json`, sha256
  `bc0ec24ed58263af78a17710731d3b79fc5439296c03d75df78dc900a579c238`: the 208 regular-season games of weeks 1-14 with
  a final result and an `END GAME` play, every completed game in the file at registration. Only game ids, season
  type, week, result and the END GAME row were read to build it.
- **Rows:** xpass: `prepare_xpass_data(make_model_mutations(pbp))` (the stage 06 frame), kept to H. fd: the R1 frame
  (`refit_gate.fd_rows`), kept to H.
- **Events:** xpass: the play is a dropback (`pass == 1`). fd: the realized gain reaches `ydstogo`
  (`refit_gate.first_down_event`), with `p_fd` the probability mass on gains >= `ydstogo` (`refit_gate.p_first_down`).
  Both are clustered by `game_id`.

## 4. Gate (each model on its own)

A candidate **ships only if both hold:**
1. **Stage gate:** correlation with the nfl4th_oracle booster on 2022-2023 of at least 0.99
   (`validate.validate_xpass` / `validate.validate_fd`, exactly as stages 06/07 run it).
2. **Non-inferiority on 2026 (the R1 rule):** game-clustered percentile bootstrap (`refit_gate.paired`), 2,000 draws,
   seed 0, one-sided 97.5th percentile. Both must hold: the upper limit of mean(Brier_R3 − Brier_A) is below
   **0.0005**, and the upper limit of (cal_err_R3 − cal_err_A) is below **0.005** (0.05-wide bins, play-weighted).

- **Completeness:** every game in H must contribute rows to each frame, or nothing passes (neither model). There
  is no other floor.
- **Reported, not gating:** log loss, mean predicted probability, event rate, the lower limits, and the
  per-week row counts.
- **One look:** the gate (`python -m model_training.decision_models.refit_gate_r3`) runs once. It refuses a second
  run, and any input other than the two shipped boosters, the 2026 file, the frozen game list and this file at their
  recorded sha256 (the oracles are held to theirs by `validate`). It also refuses when origin holds the reservation
  tag or any fetched ref holds a gate record (a look from another checkout), when the checkout is uncommitted or any
  code the fits read is dirty (`python/model_training`, `pyproject.toml`, `uv.lock`), and when a training frame holds
  a season outside section 2 or a frozen 2026 game. It writes the record only to the repo's own `models/fourth_down`.
  It also refuses when origin is not `sportsdataverse/nfl-data` and when the environment differs from `uv.lock`
  (xgboost, polars, numpy, and the sportsdataverse commit). Before the fit it reserves the look: it pushes its own
  annotated tag `nfl-xpass-fd-refit-r3-look` (a fresh token in the message) and proceeds only if origin then holds
  that object, so of two racing checkouts, even at the same commit, exactly one proceeds. Then it claims the gate
  record; an interrupted run still counts as the look. The operator commits and pushes the claim
  (`status: fitting`) as soon as it appears. It records `status: started`,
  with both candidates, their training rows per season and both stage gates, before it reads a 2026 row.

## 5. Power (stated before the look; from the 2022-2023 runs in disclosure 1, not from 2026)

Half-widths (97.5% upper limit minus the estimate) on 2022-2023 (511 games for each frame: the regular-season
games of weeks 1-17, the week cap both frames apply; 66,066 xpass and 14,816 fd rows), for the xpass 1999 window
and the fd 2014-2025 window: Brier 0.00020 (xpass) and 0.00014 (fd); calibration 0.0026 and 0.0031. Scaled to
the 208 games of H by sqrt(511 / 208) = 1.57: Brier about 0.0003 and 0.0002; calibration about 0.0040 and 0.0048.
- A candidate passes calibration only if its observed cal_err difference on 2026 is below about +0.0010 (xpass) or
  +0.0002 (fd). fd's 2022-2023 calibration deficit (+0.005) would fail; so would xpass's Brier deficit (+0.0025),
  unless that came from the shipped booster's in-sample advantage on 2022-2023 (disclosure 1), which 2026 removes.
- If a candidate and A are truly equal, the fd calibration condition passes only about half the time or less. A
  fail is therefore weak evidence against fd; a pass is real evidence it is at least as good.
- The margins are not changed to buy power.

## 6. Shipping

- **Pass:** the candidate ships as fit to `nfl_model_artifacts` with `nfl_model_publish bundle`, after the owner's
  go for the publish. Its training window becomes the pipeline's (`FD_SEASONS = 2014-2025` for fd; xpass already
  trains on 1999-2025), and sdv-py re-pins its sha256.
- **Fail:** the shipped booster stays, and that stage's gate stays red. The candidate is not looked at again on 2026.
  A later change needs a new registration (a new recipe, or the 2027 season).
