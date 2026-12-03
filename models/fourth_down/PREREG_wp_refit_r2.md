# NFL decision WP refit, registration R2: pre-registration

**Status:** PRE-REGISTRATION. Committed 2026-12-03, before the 2026 season is scored by either booster. Results go
in `models/fourth_down/wp_refit_r2.gate.json`, which the gate code writes. They are never edited into this file.

## 0. Why

R1 (`PREREG_fd_wp_refit_r1.md`, record `fd_wp_refit_r1.gate.json`, addendum `PREREG_fd_wp_refit_r1.addendum.md`)
passed the fd refit and did not pass the WP refit: on 2022-2023 its Brier was worse by 0.00036, with a 97.5%
upper limit of 0.00098 against the 0.0005 margin. The owner's decision (2026-12-03): ship fd, and **register WP R2**,
which scores the same R1 WP candidate against the shipped WP once more on the 2026 regular season, the only season
neither booster has seen. This is a second look at the same candidate on new games, not a refit.

## 1. Arms (fixed; nothing is fit)

| arm | what | sha256 |
|---|---|---|
| A | the shipped decision WP (`nfl_4th_down_models/wp_model.ubj`) | `56444fc03114dccd9f01fae791408b8eac6636503614b5310359c1a3ae74da1f` |
| R1 | the R1 WP candidate as fit in the R1 look (1999-2021 + 2024-2025, 936,740 rows) | `912dacb9d8c106faac271d600c42d8dc08014561599ee3ed0fc7b66c4b9de21c` |

Neither booster saw a 2026 game: A's rows end in 2019, R1's in 2025.

## 2. Data (fixed)

- nflverse `pbp/play_by_play_2026.parquet`, downloaded 2026-12-03, sha256
  `5421e13e5396cceea5cb28b196f4e34d17bfdab53382460f627fc7fd551f6b27`. The file is rebuilt nightly upstream; the
  gate reads only this copy.
- **Games H (frozen):** `wp_refit_r2_games.json`, sha256
  `e5611cf0c73c45c6f394d56bcfb306407dbc3732c8624f744553867ae399d7db`: the 179 regular-season games of weeks 1-12 with
  a final result and an `END GAME` play, every completed game in the file at registration. Only game ids, season type
  and completion were read to build it; no booster has scored any 2026 row.
- **Rows:** R1's WP frame, unchanged (`refit_gate.wp_rows`: regular season, a down, the six `cal_data` play types,
  `Winner` from `result`, ties dropped by `prepare_wp_data`), kept to the games in H.
- **Event:** the home team wins, clustered by `game_id`.

## 3. Gate (the R1 rule, unchanged)

- Game-clustered percentile bootstrap, 2,000 draws, seed 0, one-sided 97.5th percentile.
- **R1 passes** when the upper limit of mean(Brier_R1 - Brier_A) is below **0.0005** and the upper limit of
  (cal_err_R1 - cal_err_A) is below **0.005** (0.05-wide bins, play-weighted).
- **Completeness:** every non-tie game in H must be in the frame, or nothing passes. There is no other floor. R1's
  floor (500 games) was R1's; this season has 179 games, which the owner chose knowing its size. The power below is
  the consequence, stated before the look.
- **Reported, not gating:** log loss, mean predicted probability, event rate, the lower limits, and the per-week
  play counts.
- **One look:** the gate runs once, refuses a second run and any input other than the two boosters, the 2026 file,
  the frozen game list and this file at their registered sha256, and records `status: started` before it scores.

## 4. Power (stated before the look; from R1, not from 2026)

R1's bootstrap on 541 games put the Brier difference's 97.5% upper limit 0.00063 above its estimate, and the
calibration difference's 0.0041 above. Scaling those half-widths by sqrt(541 / 179) = 1.74 gives about 0.0011 (Brier)
and 0.0072 (calibration) on H. R1 therefore passes only if its observed Brier difference is below about -0.0006
**and** its calibration difference below about -0.0022, i.e. only if it is clearly better than A on 2026.
- If the two boosters are truly equal, the Brier condition alone passes about 14% of the time and calibration about
  27%; together well under 14%.
- If R1's 2022-2023 deficit (+0.00036) is real, the Brier condition passes about 5% of the time.

So a fail here is the expected outcome even for an equivalent booster, and says little against R1; a pass would be
evidence R1 is better on new games. The margins are not changed to buy power.

## 5. Shipping

- **Pass:** the R1 WP booster ships as fit to `nfl_model_artifacts` with `nfl_model_publish bundle` (MANIFEST last,
  then checked against the tag), and sdv-py re-pins its sha256 and re-records the booster replay fixture.
- **Fail:** the shipped WP (`56444fc0…`) stays on `nfl_model_artifacts` and in sdv-py. The candidate is not shipped
  and is not looked at again on 2026; a later WP change needs a new registration (a new recipe, or the 2027 season).
