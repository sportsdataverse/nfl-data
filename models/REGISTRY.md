# Model registry

One row per published or bundled model artifact this repo owns. The registry
lives here — not in CLAUDE.md (a table a test parses is repository data, not
agent instructions) and not in `docs/models/` (report generators regenerate
that directory). `tests/test_model_registry.py` fails the build when an
artifact in the publish maps has no row here.

Gates cite `docs/models/parity.md` (the nflfastR-parity oracle) and
`python/model_training/decision_models/validate.py` (the correlation
thresholds). Gates are never lowered; a scheduled run re-measures them
unchanged. "Retrain" = the annual `nfl_model_pipeline.yml` suite (cron
`0 6 1 3 *`, March 1 + dispatch) unless a row says otherwise.

## Play-level models → `nfl_model_artifacts`

Every model below publishes to ONE tag, the `nfl_model_artifacts` bundle (`python -m nfl_model_publish
bundle`, the format of `cfb_model_artifacts`): `MANIFEST.json` + `<model>.ubj` + `<model>.card.json` (punt: `punt_data.parquet`, no card).
`nfl_4th_down_models` (fd, wp) is frozen as it is. The R1/R2 refits of fd and wp are on `nfl_model_artifacts`;
sdv-py reads the bundle's pair since sportsdataverse-py#1469 (this repo's `SCHEMA_REV` 16); older sdv-py versions keep the frozen pair. fg, two_pt and punt also stay in sdv-py's
own package bundle.

Trained by `python -m model_training.play_level train` on the nflverse-parity
`model_pbp` corpus (1999–2025, era-aware). Artifacts last refreshed 2026-06
(the era-retrain ship, nfl-data#14). EP is the exception: stage 01 (`python -m nfl_model_01_ep`) or
`model_training.play_level.ep_refit` trains it on 1999–2019, runs its gate and stamps the verdict into its card;
`train` leaves the card unstamped, and the bundle refuses an unstamped EP booster.

| model | artifact(s) | release tag | training data | fitting script | gates at publish | last retrain | cadence |
|---|---|---|---|---|---|---|---|
| Expected Points | `ep_model.ubj` + `.json` | `nfl_model_artifacts` | **Shipping with the December 2026 rebuild** (owner choice 2026-12-23): our own `model_pbp`, REG 1999–2019, the `cal_data` window of nflfastR's model before 7.0 (`constants.EP_TRAINING_SEASONS`), so `era4` (2018+) is fit on 2018–2019 as in the oracle | `model_training/play_level` | The gate's oracle is nflfastR's pre-#618 EP model, the booster fastrmodels published as release `model_archive/ep_model.ubj` on 2025-05-12 (sha256 `6ad9af10…`, `validate.EP_ORACLE_URL`), run on the gate's plays; the pinned pre-#618 `ep` (`nflverse_ep_pre618`, sha256 `ad6ba793…`) has no verifiable publish time, so it checks that oracle per partition instead of gating (provenance in `models/oracles/README.md`); the live post-#618 column is reported, never gated. The gate scores the held-out `constants.EP_GATE_SEASONS` (2022–2025, named in `manifest.yaml`), each season alone (≥ 35,000 plays) and pooled (≥ 50,000), at r ≥ 0.98, MAE ≤ **0.05**, \|bias\| ≤ **0.02**; since every held-out season is `era4`, it also scores `constants.EP_ERA_SEASONS` (1999, 2005, 2012, 2016, 2019, one per era, in-sample) each alone at MAE ≤ **0.06**, \|bias\| ≤ **0.03** (re-derived against the oracle, 2026-12-15, `models/ep/ep_oracle_r2.gate.json`; they were 0.06 / 0.08 against the pin). It refuses a gate season inside the card's `training_seasons`, a card whose `booster_sha256` is not the booster's, or one without `roof_mapping: nflfastr`; stage 01 runs this gate when it trains the full window and stamps the verdict into the card, and the bundle ships an EP booster only with a `PASS` stamp. 2020–2021 are neither trained on nor gated (the pin, exported once, has no rows for them; extending it is a separate decision). **1999–2019 on our own plays, shipping (2026-12-23, `models/ep/ep_refit_r3.gate.json`, sha256 `94ff43d0…`):** r **0.9994**, MAE **0.0446–0.0455**, bias **−0.0151 to −0.0165** in each of 2022–2025 (pool 165,790 plays: MAE 0.0450, bias −0.0157); era seasons MAE **0.0413–0.0444**. On the 2026 plays its log loss is 0.4% worse than the 1999–2025 booster's, its squared error in points is not measurably different, and mean EP is 0.06 lower (`models/retrain/2026-12-23.json`). It replaces sdv-py's bundled 1999–2025 booster (sha256 `5fa5abcb…`; the release copy is an earlier 1999–2024 fit, `c26a0677…`), which misses the bias limit: about +0.05 in every season 2022–2025. **The same recipe on nflverse plays (2026-12-15, `models/ep/ep_refit_r1.gate.json`, not shipped):** r **0.9986–0.9987**, MAE **0.049–0.052**, bias **−0.013 to −0.014** in each of 2022–2025 (pool 165,790 plays: r 0.9987, MAE 0.0506, bias −0.0134); era seasons MAE **0.047–0.071**, bias **−0.007 to −0.020**; against the pin. **Against the oracle (r2, `models/ep/ep_oracle_r2.gate.json`):** r **0.9994** in each of 2022–2025, MAE **0.0435–0.0450**, bias **−0.0135 to −0.0146** (pool MAE 0.0442, bias −0.0140); era seasons MAE **0.0406–0.0501**, bias **−0.0098 to −0.0206**; the ceilings are its worst season rounded up to the next 0.01 (worst held-out MAE 0.0450, 0.005 under its ceiling). **Why:** the 2026-10-27 refit bundled in sdv-py #1027 (1999–2025, `cal_data` rows and `model_roof` mapping) sat a flat +0.044 to +0.049 above the pre-#618 `ep` in every season 2018–2025 (+0.048 to +0.051 on the gate's held-out frame); adding 2020–2021 to `era4` reproduces that shift (why is not established); it passed only the pooled, in-sample set (r 0.997, MAE 0.090, bias +0.029 on 324,927 plays) under the old ceilings (MAE 0.10, \|bias\| 0.03), and the per-season gate refuses it. A 1999–2021 refit scored a worse 2022–2025 holdout log loss than 1999–2019 (1.2917 vs 1.2909, not significance-tested). LOSO 1999–2025 per-class calibration error of the 2026-10-27 recipe **0.0059** on 1,021,516 `cal_data` rows (not re-run for the 1999–2019 window) | 2026-12-23 (published copy 2026-06) | annual (Mar 1) |
| Win Probability (naive) | `wp_naive.ubj` + `.json` | `nfl_model_artifacts` | model_pbp 1999–2025, era-aware | `model_training/play_level` | nflfastR parity r **0.997**; WP Brier cap per parity.md; **not applied in overtime** — nflfastR scores `qtr > 4` with a closed form off the EP class probabilities and sets `vegas_wp = wp` (`add_wp_variables` L820-899), ported as `_apply_ot_wp_overlay` (sdv-py PR #435). Overtime `wp` MAE vs nflverse **0.014-0.052** over 10 seasons / 3,171 overtime plays (was 0.097-0.173 unported); gated in sdv-py on its committed five-era overtime fixture (`tests/fixtures/nfl_ep_wp/`, five whole overtime games) at MAE <= **0.035** / \|bias\| <= **0.030** / r >= **0.98**, set from the observed 0.0209 / -0.0149 / 0.9945 | 2026-06 | annual (Mar 1) |
| Win Probability (spread) | `wp_spread.ubj` + `.json` | `nfl_model_artifacts` | model_pbp 1999–2025, era-aware | `model_training/play_level` | nflfastR parity r **0.998** (`vegas_wp`); fitted `spread_time` decay exponent −4.0 recorded in the card (`derived_feature_constants`) + `features/wp_spread_v1.yaml`, gated trainer == registry == applier (`tests/test_feature_sets.py`); **not applied in overtime** — nflfastR scores `qtr > 4` with a closed form off the EP class probabilities and sets `vegas_wp = wp` (`add_wp_variables` L820-899), ported as `_apply_ot_wp_overlay` (sdv-py PR #435). Overtime `wp` MAE vs nflverse **0.014-0.052** over 10 seasons / 3,171 overtime plays (was 0.097-0.173 unported); gated in sdv-py on its committed five-era overtime fixture (`tests/fixtures/nfl_ep_wp/`, five whole overtime games) at MAE <= **0.035** / \|bias\| <= **0.030** / r >= **0.98**, set from the observed 0.0209 / -0.0149 / 0.9945 | 2026-06 | annual (Mar 1) |
| Completion Probability | `cp_model.ubj` + `.json` | `nfl_model_artifacts` | nflverse pbp 2006–2025, era-aware (a retrain on that range reproduces the published artifact byte for byte) | `model_training/play_level` | CPOE scale-correct vs nflfastR (percentage-point scale). **Candidate, not yet published (#88):** a refit from 2009 (nflverse names no receiver on 2006–08 incompletions, so those seasons trained as completions only and biased 2006–13 cp +0.085); 2006–13 cp error vs nflfastR **0.085 → 0.008**, dakota gate re-run passes (CPOE YoY r 0.703 → 0.746; both on CP-model cpoe, not the published one: see the dakota row). It ships with the sdv-py companion PR and a `nfl_model_pbp` republish | 2026-06 (candidate 2026-10) | annual (Mar 1) |
| Expected YAC | `xyac_model.ubj` + `.json` | `nfl_model_artifacts` | model_pbp 1999–2025, era-aware | `model_training/play_level` | 76-class faithful add_xyac reproduction (sdv-py #114) | 2026-06 | annual (Mar 1) |

## Known limitations

- **The roof mapping differs by model.** EP trains on nflfastR's `model_roof` (`open`, `closed` and missing are
  retractable; `make_model_mutations(nflfastr_roof=True)` in `build_ep_training_set`). CP, xYAC and the decision
  models (xpass, FD, two-point) keep the default legacy mapping (`closed` is a dome). sdv-py applies CP, xYAC and
  xpass with it (`ep_wp._roof_one_hots`), but its fourth-down applier gives FD and two-point nflfastR's
  `model_roof` (`nfl_fourth_down`), which they were not trained on: a mismatch older than #84, still open.
  Moving any model is a change on both sides, its training call here and its sdv-py call site, in one release.
- **Win probability in overtime is not a model output.** Following nflfastR,
  `qtr > 4` uses a closed form off the EP class probabilities —
  `Sudden_Death_WP = fg_prob + td_prob + safety_prob` — with
  `vegas_wp` set equal to `wp` — the spread model is not consulted. It is
  therefore **spread-blind in overtime by construction**, and any downstream
  consumer reading `vegas_wp` in overtime is reading the naive number.
  Fitting an overtime-specific WP model is **not supportable**: a WP model
  needs one label per game, and the whole both-possess era has 66 overtime
  games (2025 alone: 16) across 1,304 plays — too thin to gate. Measured
  1999-2025: 444 overtime games / 8,715 plays over five incompatible rules
  eras (pre-2012 sudden death, 2012 modified, 2017 10-minute, 2022 playoff
  both-possess, 2025 regular-season both-possess).
- **Overtime WP ignores the post-2012 first-possession rule.** Since 2012 a
  field goal on the opening overtime drive no longer ends the game, so an
  unconditional sudden-death form overstates the kicking team's chances there.
  nflfastR carries a `One_FG_WP = td_prob + fg_prob * Win_Back` branch for it,
  and we deliberately do **not** implement it — measured, not assumed.
  Upstream's `First_Drive` is a minimum over every overtime row in the frame
  `add_wp_variables` was handed, and it is called once on the whole rbound
  multi-game batch, so the branch is close to dead in the published data (261
  of 324 published 2025 overtime rows equal the sudden-death form to 1e-9; only
  4 sit within 0.02 of the One-FG form). Every deterministic reconstruction
  scores worse — overtime `wp` MAE vs nflverse, 2016 / 2022 / 2025: per
  overtime game **0.1609 / 0.1102 / 0.1431**, frame-global **0.0394 / 0.0503 /
  0.0594** (but frame-dependent, and `build_nfl_season` enriches per game, under
  which it collapses to the first row), sudden death only **0.0513 / 0.0534 /
  0.0599**. nflverse's published values carry the same overstatement; matching
  them is this path's contract.
- **Two nflfastR WP overlays remain unported** on the nflverse path: the PAT /
  two-point fix (`add_wp_variables` L932-1041) and the regulation kickoff
  touchback re-score (L1043-1069). The residual overtime error localises to the
  rows the first covers — 2025 overtime `wp` MAE 0.024 on `down`-non-null rows
  against 0.083 on `down`-null rows.

## Decision models → `nfl_model_artifacts`

Trained by `python -m model_training.decision_models train-all`; correlation
gates in `decision_models/validate.py`, measured values in parity.md.

| model | artifact(s) | release tag | training data | fitting script | gates at publish | last retrain | cadence |
|---|---|---|---|---|---|---|---|
| Expected Pass | `xpass_model.ubj` | `nfl_model_artifacts` | model_pbp 1999–2025, era-aware | `model_training/decision_models` | P(pass) corr **0.9895** (validate threshold 0.99, informational — era-aware divergence) | 2026-06 | annual (Mar 1) |
| Fourth-Down Yards | `fd_model.ubj` (sha256 `a14f3e1e…`) | `nfl_model_artifacts` (the previous fit, `74020522…`, stays frozen on `nfl_4th_down_models`) | nflverse pbp 1999–2021 + 2024–2025 (2022–2023 held out), 167,257 rows, era-aware | `decision_models/refit_gate.py run` (registration R1, `models/fourth_down/PREREG_fd_wp_refit_r1.md`) | **non-inferiority vs the previous booster** on 2022–2023 (511 games): Brier diff +0.000142, 97.5% upper **0.000187** < 0.0005; cal_err diff upper **0.00272** < 0.005 (`fd_wp_refit_r1.gate.json`; the previous booster was trained on those seasons). Mean-gain corr vs the nfl4th oracle stays informational | 2026-12-03 (R1) | annual (Mar 1) + dispatch; a refit ships only through a new registration |
| nfl4th Decision WP | `wp_model.ubj` (sha256 `912dacb9…`) | `nfl_model_artifacts` (the previous `cal_data` fit, `56444fc0…`, stays frozen on `nfl_4th_down_models`) | nflverse pbp 1999–2025 without the 2022–2023 holdout, in `cal_data`'s shape (regular season, a down, its six play types; `refit_gate.wp_rows`), 936,740 rows. The `cal_data.rds` frame is no longer read | stage 10 (`nfl_model_10_wp` → `decision_models.pipeline.fit_wp`; `train-all` calls the same function), CPU only. nfl-data#110 fit this booster (`refit_gate.py run`, R1); stage 10 rebuilds it byte for byte (`decision_models.wp_rebuild` writes `wp_stage10_rebuild.json`) | Against nfl4th's own booster (release `model_archive/wp_model.rds`, sha256-pinned) in each 2022–2023 season and pooled: P(win) corr 0.9952 / 0.9959 (pooled 0.9955), floor **0.99**; mean \|gap\| ≤ **0.03** and \|mean gap\| ≤ **0.02** (worst 0.0223 / 0.0104). Floor and ceilings re-derived from those values (`wp_stage10_rebuild.json`). A refit ships only through a registration: the bundle ships no `wp_model.ubj` but `registered_sha256` in `models/manifest.yaml`. Shipped after R1 on 2022–2023 **did not pass** (Brier upper 0.000985 > 0.0005) and R2 on the 179 frozen 2026 games **passed** (Brier diff −0.00107, upper −0.00014; cal_err upper 0.0037; `wp_refit_r2.gate.json`). A GPU fit is another booster (max \|Δp\| 0.144 on 2024), so the trainer refuses any device but CPU | 2026-12-03 (R1 fit, R2 gate); stage 10 rebuild 2026-12-15 | annual + dispatch (stage 10) |

## Also bundled in sdv-py

Published to the `nfl_model_artifacts` bundle like every model above. sdv-py reads its own
copies in its `sportsdataverse/nfl/models/` package data, which
`nfl_model_publish decision_models-artifacts --bundle-dir` copies out -- it uploads nothing (see
`DECISION_MODELS_BUNDLE_ARTIFACTS`).

| model | artifact(s) | release tag | training data | fitting script | gates at publish | last retrain | cadence |
|---|---|---|---|---|---|---|---|
| Field Goal | `fg_model.ubj` | `nfl_model_artifacts` (also in the sdv-py bundle) | model_pbp 1999–2025, era-aware | `model_training/decision_models` | attempted-cells corr **0.971** (freq-wt 0.986) vs GAM grid | 2026-06 | annual (Mar 1) |
| Two-Point | `two_pt_model.ubj` | `nfl_model_artifacts` (also in the sdv-py bundle) | model_pbp 2010–2025 | `model_training/decision_models` | **SOFT gate** — P(success) corr **0.806** vs the 0.99 floor (not lowered), recorded `SOFT FAIL` and tolerated by design (vintage drift documented in two_pt.md); labelled `SOFT PASS` / `SOFT FAIL` in CI, the ledger and report.md — never a hard-gate `PASS` | 2026-06 | annual (Mar 1) |
| Punt Outcome Distribution | `punt_data.parquet` | `nfl_model_artifacts` (also in the sdv-py bundle) | model_pbp punt outcomes | `model_training/decision_models` | **two** gates: oracle freq-wt TV **0.0652** (≤0.10) + reality freq-wt KS vs the last 3 seasons **0.1466** (≤0.22) and mean-landing gap **+2.48 yd** (≤3.5) — `validate_punt_holdout`. The 2010–2025 rebuild of 2026-12-23 passes both and lands closer on the 2026 punts (`models/retrain/2026-12-23.json`), but moves further from nfl4th: with the new expected points model, the mean `punt_wp` gap is 0.01093 on sdv-py's 606-play sample (current table 0.01083, limit 0.0109) and 0.01053 on all 4,239 plays (current table 0.01042, limit 0.0104), so the current table stays until the owner decides | 2026-06 | annual (Mar 1) |

## Decision surfaces published as data

| model | artifact(s) | release tag | training data | fitting script | gates at publish | last retrain | cadence |
|---|---|---|---|---|---|---|---|
| NFL ratings (weekly vintages) | `nfl_ratings_weekly_{season}.parquet`, 1999–2025 | `nfl_ratings_weekly` | model_pbp season-to-date, `as_of_week` EXCLUSIVE (leak-safe, nfl-data#24) | `python/nfl_ratings_weekly` | vintage discipline: as-of split enforced in the builder | 2026-08-07 (backfill publish) | weekly in-season (Tue 14:00 UTC, Sep–Feb) |

## Bundled in sdv-py only, frozen

Never published to `nfl_model_artifacts`, never refit by the annual pipeline. The trainer below exists for lineage.

| model | artifact(s) | release tag | training data | fitting script | gates at publish | last retrain | cadence |
|---|---|---|---|---|---|---|---|
| QBR | `qbr_model.ubj` (sha256 `25bfb25d…`) | none: sdv-py package data (frozen; `models/manifest.yaml` `frozen_models`) | Akshay Easwaran's 2021 college xQBR, label ESPN college TQBR: the 10,172 FBS QB-games of akeaswaran/cfb_qbr 9ef6010's `xqbr_xgb.csv`, 2014–2021, committed as `models/qbr/xqbr_cfb_2014_2021.parquet` (the shipped trees confirm the frame with the script's subsample 0.8, and eta, rounds, depth and base_score; `models/qbr/README.md`). The frame derives from cfb_qbr, which has no license | `python/model_training/qbr/` (recovered recipe: cfb_qbr 9ef6010 `qbr_xgb.R` at `nrounds` 45, exact greedy, CPU), stage 12 `python/nfl_model_12_qbr.py` | nothing publishes. Stage 12 rebuilds on the CPU and gates: the shipped booster and the rebuild both pass the recipe checks (`model_training.qbr.lineage`), and on 573 NFL 2023 QB-games the rebuild holds r ≥ 0.99, MAE ≤ 2.0, p95 ≤ 5.0 QBR points and Spearman vs ESPN within 0.01 of the shipped booster. Record: `models/qbr/qbr_rebuild.json`. Not byte-identical: the 2021 R session set no seed | 2021-09-19 (R xgboost, CPU; first committed in akeaswaran/game-on-paper-app ef4fadba6, 15:48 ET); sdv-py CFB 2021-10-12, NFL 2021-10-13; UBJ 2026-05-07; re-saved with feature names 2026-10-11 (sdv-py #795, same trees); never refit on NFL | frozen |

## Documented but not trained here

| model | status |
|---|---|
| dakota | derived metric (EPA + CPOE composite) — no artifact to register; see `docs/models/dakota.md`. **Gated** by `play_level.validate.validate_dakota` (opt-in: `python -m model_training.play_level validate … --dakota-seasons 2006 2025`). Floors re-derived on the republished model_pbp 2006–2025 (2026-12-15, owner's instruction) by rules consistent with the 2026-09-01 floors: `python -m model_training.play_level.dakota_record` writes `models/dakota/dakota_gate.json` (old floor → new floor → observed, passer-bootstrap intervals of both margins, the same gate on nflverse's own cpoe) and `tests/test_dakota_gate.py` pins the constants to it; `docs/models/dakota.md` renders it. **Both margins' intervals include zero** (2026-12-15): the floors catch a regression but these data do not show CPOE is the stabler input. The 2026-09-01 floors read a stale cache whose cpoe came from an earlier CP model; the 2026-10-29 re-run scored nflverse plays with the CP refit candidate (#88), not the published cpoe. **Recalibration cadence: re-run this gate whenever `ep` or `cp` retrains** — dakota consumes both and its coefficients are frozen constants in sdv-py that no retrain touches, so a drifting input silently changes the metric. Reported, not gated: the linear blend does **not** out-forecast raw EPA/play for next-season EPA/play (`reported_not_gated` in the record). |

## Operability (Track C steps 2–6)

- `models/manifest.yaml` — single home for the model/stage list (guarded by `tests/test_model_manifest.py`).
- One model = one numbered pipeline: `python/nfl_model_NN_<model>.py` (thin entries over `model_training`); run subsets with `scripts/nfl_models.sh`; CI = one job per stage (`nfl_model_pipeline.yml` matrix, `stages` dispatch input).
- `features/<model>_v1.yaml` — feature-set registry, ordered-equality-gated to the code constants (`tests/test_feature_sets.py`). Inverting the dependency (code reads the YAML) is a recorded follow-up.
- Fingerprints: each stage skips when `hash(code subtree, config)` is unchanged (`--force` to retrain); every trained model appends a `models/ledger.jsonl` line (`in_published_data` flips only when a reprocess ships the scores).
- Promoted artifacts are NOT committed here — release tags + the sdv-py bundle are the durable stores (gitignored deliberately).
