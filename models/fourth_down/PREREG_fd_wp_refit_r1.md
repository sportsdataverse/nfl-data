# NFL fourth-down models refit (registration R1): pre-registration

**Status:** PRE-REGISTRATION. Committed 2026-12-03, before either refit is fit or scored. Results go in
`models/fourth_down/fd_wp_refit_r1.gate.json`, which the gate code writes. They are never edited into this file.

## 0. Why, and the owner's decision

Owner directive (2026-12-02): retrain and republish every NFL fourth-down model and every model file our
packages distribute. sdv-py scores NFL fourth downs with two boosters read from the frozen
`nfl_4th_down_models` release:

| model | sha256 | what it was fit on |
|---|---|---|
| `fd_model.ubj` (fourth-down yards gained, 76 classes, 14 features) | `74020522809537e67a01e058215631c00fd4379d0c4e7db51386ccc5eec05f9d` | `decision_models train-all`, nflverse pbp 1999-2025 (nfl-data #14, 2026-06-24) |
| `wp_model.ubj` (nfl4th home-perspective decision WP, 11 features) | `56444fc03114dccd9f01fae791408b8eac6636503614b5310359c1a3ae74da1f` | `train_wp` on nfl4th `cal_data.rds`, whose rows end in 2019; `_train_wp_block` holds out 2018-2020 (2026-06-23) |

The owner approved the CFB pattern for this refit (cfbfastR-cfb-data `models/fourth_down/PREREG_fd_refit_r3.md`):
refit, score on the pipeline's existing holdout seasons (`decision_models/pipeline.py` `HOLDOUT_SEASONS = [2022, 2023]`),
and gate on **non-inferiority** to the shipped booster. The purpose is a refresh with logged provenance on the
current corpus (and, for the WP, moving off the 2019-bounded `cal_data` frame), not an improvement claim.

## 1. Disclosures (read before the results)

1. **2022-2023 is in the shipped fd's training data.** `FD_SEASONS` is 1999-2025, so the pipeline's
   "holdout" is in-sample for arm A of the fd comparison. The CFB pattern this mirrors asserts that no
   training row is a holdout game, so the refit arms here are fit on the pipeline's seasons **minus
   2022-2023**. The fd comparison is therefore tilted toward the shipped booster: it is scored on its own
   training rows, the refit is not. A pass is non-inferiority despite that tilt. A fail does not separate a
   worse refit from the shipped booster's in-sample advantage, and goes to the owner.
2. **2022-2023 is out of sample for the shipped WP.** `cal_data.rds` (sha256 `ace933aa…38ebe19`) spans
   1999-2019 regular-season weeks 1-17 (789,994 rows, 5,349 games), not 2001-2020 as `REGISTRY.md` says.
   The shipped WP never saw 2022-2023, and neither does the refit, so the WP comparison is fair.
3. **Prior use of 2022-2023.** Every `train-all` run scores the 2022-2023 slice against the converted nfl4th
   oracle's predictions (`validate_fd`, mean-gain correlation, informational). That compares two models'
   outputs, not a model with outcomes, and no fd or WP setting was chosen on it. No outcome-based look at
   2022-2023 has been taken for either model. The WP `nrounds` sweep used the 2018-2020 `cal_data` rows.
4. **The 2026 season is not touched.** It is the only season both shipped boosters have never seen. It is
   kept clean for a later registration should this one fail.
5. **What ships is what is gated.** A passing refit is shipped as fit here (without 2022-2023 rows); there is
   no post-gate refit on all seasons.

## 2. Data (fixed)

nflverse `pbp/play_by_play_{season}.parquet`, downloaded 2026-12-03 from
`github.com/nflverse/nflverse-data/releases/download/pbp/` (the files sdv-py `load_nfl_pbp(source="nflverse")`
reads, which is what `decision_models` trains on). The gate reads only these files and refuses any whose
sha256 differs:

| season | sha256 | season | sha256 |
|---|---|---|---|
| 1999 | `dcf640fd18e4cdea03dba14c733bbcbd89796f100c509249b6ba5e3cff9e904c` | 2013 | `6f3a05653e679c57aa08b24389ea1d8bb6a435d8de0651d3d39d9e86125eac49` |
| 2000 | `595c3b0eefeb91afd6f08c629669823b31e63c34304c98faed09adf4fbd54706` | 2014 | `c328019809a5b28c473c1c2cd7b5822a9cf0eb7d0548f2adfa8c6c5c2abc259f` |
| 2001 | `59744592891e1725c7a273614be24fbd4366d6a56862bfbf52024b35a9510879` | 2015 | `88e7e4aa8284ce74bcd7dac513ea1f6cfcd37c5dbe70597328ebc5006f7c86b7` |
| 2002 | `7cfad162c45427842240620921ea426da4bd5a32d18a7f3406b7f739a7242914` | 2016 | `38d95978904775106a5687e35595049da688df73b820c7f654631aacc28edf2a` |
| 2003 | `91359ac9f33fa64e35a2ab6bf78647c4c1114f1cf1d88db1b6cecf54afdd3343` | 2017 | `0d7f3508ce655da12672c92341159e058640f80b3d8f0c8b1b649b77e4b520e2` |
| 2004 | `ed20c84ae8eb7910a6a25fa3f355672f1b599f12376d980b134a521c570604ce` | 2018 | `f7094b6b7e823a7fbd77702200a96596ca8ae838764eb43237df2b4f2f3006dc` |
| 2005 | `dd7ebebadfc5ef6e82f716bb9166af15c1afb3d63de50b23d1467ba1ace61961` | 2019 | `c336c366cdbc64eed18ada671a8dbe916051ea975f87ca2c454827633ed5353d` |
| 2006 | `362337403148a1c572bf514e6d40e493a74b31141e94982b7f1a95e1b073022f` | 2020 | `05542194fdf3eed4b99d52847bba784bea3bea77448efa3b3acd6b640b5ab554` |
| 2007 | `3d9c577060c5cb444c7325e0002417f9a3906043afc9be7f73e47fc6b5dec93d` | 2021 | `525f86e44e53ca39d51931816b464e76a3522491e295af957dc397ad458aa4e4` |
| 2008 | `52533ee2d92f3cc3cb89b5ef9b091d584f338c16a0527681df5787d296fc917a` | 2022 | `4c5cb1a1659ee858fcef2fbe33f5cbf5de6c9a3e4d2cd9ed89209092ff0b4d63` |
| 2009 | `85545c8bb5f636f362a15ec0569dcec6194b4ef3527949772140ae3ae4869758` | 2023 | `110cff7521eb00d6c93b9b9fce34676687158b069e917b93943518fd8b0db053` |
| 2010 | `3a1da7777f977004aed57e5411923a8acc4faca2a8ca128e62ccf62d0532362a` | 2024 | `01c6467c21672ef192dcd1cff42604be378dcda4fa7476f3d0f7c0e509775a3f` |
| 2011 | `16d5d0e11149d584ddb06c335f9fba33c1d64d7e677176ae910c5ae32d6ed962` | 2025 | `4137176d4fd558c95a9d857509452ac22c1b3d043a963471aff5fb66c666c7ce` |
| 2012 | `e6f2018c4bd53e0dae2a685c13ed858a3aa730b190cf0668fed1f04db4a1b33c` | | |

- **Train seasons T:** 1999-2021, 2024, 2025 (the pipeline's `FD_SEASONS` minus `HOLDOUT_SEASONS`), for both
  models. The gate asserts that no training row's `game_id` is a holdout game.
- **Holdout H:** 2022 and 2023.
- **fd rows:** `prepare_fd_data(make_model_mutations(season))`, exactly the pipeline's frame (3rd and 4th downs,
  rush or pass, week <= 17, the first-down-penalty recode, label = clamped gain + 10). Built per season, then
  stacked; both functions are row-local, so this equals the pipeline's stack-then-build.
- **WP rows:** the `cal_data` shape rebuilt from the same files, then `prepare_wp_data` unchanged:
  `season_type == "REG"`, `down` not null, `play_type` in {pass, run, punt, no_play, field_goal, qb_spike}
  (the six types `cal_data` holds), and `Winner` = `home_team` when `result > 0`, `away_team` when
  `result < 0`, `"TIE"` when `result == 0` (ties are then dropped by `prepare_wp_data`). Weeks are not capped
  at 17: from 2021 the regular season has 18.
- **Events (clustered by `game_id`):**
  - fd: `gain >= ydstogo`, with gain = label - 10; `p_fd` = the probability mass on gains `>= ydstogo`.
  - WP: the home team wins; `p` = the booster's prediction.

## 3. Arms (fixed; no tuning)

| model | arm | what |
|---|---|---|
| fd | A | the shipped booster, sha256 `74020522…eec05f9d` |
| fd | R1 | `train_fd` (`FD_HYPERPARAMS`: eta 0.01, max_depth 2, 1,124 rounds, seed 2013) on the fd rows of T |
| WP | A | the shipped booster, sha256 `56444fc0…ae74da1f` |
| WP | R1 | `train_wp` (`WP_HYPERPARAMS`: eta 0.025, max_depth 5, 500 rounds, seed 2013) on the WP rows of T |

## 4. Gate (the decision rule, fixed now)

The same rule as CFB R3, applied to each model separately.
- Game-clustered percentile bootstrap, 2,000 draws, seed 0. One candidate against one baseline per model, so the
  one-sided limit is the 97.5th percentile. The two models are separate artifacts with separate decisions;
  no correction across them.
- **A model's R1 passes** when both hold:
  1. the upper limit of mean(Brier_R1 - Brier_A) is below **0.0005**;
  2. the upper limit of (cal_err_R1 - cal_err_A) is below **0.005**, where cal_err is the play-weighted mean
     |bin - event rate| over 0.05-wide bins of the predicted probability.
- **Floors:** fd below 10,000 holdout rows or 480 games, WP below 50,000 rows or 500 games: that model does
  not pass.
- **Reported, not gating:** log loss (fd: the 76-class log loss; WP: binary), mean predicted probability, the
  event rate, the lower limits of both differences, and each arm's training row count.
- **One look:** the gate runs once. It refuses a second run, and any input other than the pinned files above,
  the two shipped boosters and this file at its committed sha256. It records `status: started` before it reads
  the holdout, so an interrupted run still counts as the look.

## 5. Shipping

- **Both pass:**
  - nfl-data publishes both refits to `nfl_model_artifacts` with `nfl_model_publish bundle` (MANIFEST last),
    with cards that record the training seasons and row counts, then checks the tag's files against MANIFEST.
  - `nfl_4th_down_models` stays as it is, for installed versions that read it.
  - sdv-py reads both from `nfl_model_artifacts` (a tag-keyed cache path), re-pins the sha256s, re-records the
    booster replay fixture, and keeps the fourth-down oracle floors.
  - A later NFL raw and data pass recomputes the pbp `go_boost` columns.
- **Either fails:** nothing is published. The failing model stays as shipped, and the result goes to the
  owner with the measured numbers. A passing model is not shipped on its own without the owner's decision.
