# NFL model artifacts — provenance (xpass + nfl4th fourth-down)

Provenance + reproduction for the NFL model artifacts that power
sportsdataverse-py's `xpass` enrichment and its nfl4th fourth-down decision
surface (`sportsdataverse/nfl/nfl_fourth_down.py`). The table below is the
**original conversion** of the published nflverse models, kept as the parity
oracles. The live artifacts are retrained here (see "Live artifacts").

## Artifacts (the original conversion, now the parity oracles)

| Artifact | Source object | Algorithm | sdv-py tier | Published to |
|---|---|---|---|---|
| `xpass_model.ubj` | `fastrmodels::xpass_model` (`.rda`, raw xgb booster) | xgboost `binary:logistic`, 17 feat | download-on-demand | `sportsdataverse-data@nfl_model_artifacts` |
| `fd_model.ubj` | nfl4th `model_archive` release | xgboost `multi:softprob`, 76-class, 11 feat | download-on-demand (73 MB) | `sportsdataverse-data@nfl_4th_down_models` |
| `wp_model.ubj` | nfl4th `model_archive` release | xgboost win-prob, 11 feat | download-on-demand (7.6 MB) | `sportsdataverse-data@nfl_4th_down_models` |
| `two_pt_model.ubj` | nfl4th `model_archive` release | xgboost `binary:logistic`, 9 feat | **bundled** (`nfl/models/`) | (in wheel) |
| `fg_model_grid.parquet` | nfl4th `fg_model` (`mgcv::bam` GAM) | GAM → exact prediction grid | **bundled** | (in wheel) |
| `punt_data.parquet` | nfl4th `punt_data.rds` | punt landing-yardline distribution | **bundled** | (in wheel) |

The big xgboost boosters (`fd_model`, `two_pt_model`, `wp_model`) are taken
**directly** from nfl4th's official `model_archive` release `.ubj` assets — a
local re-conversion of the source objects produced byte-identical files, so the
official artifacts are used as-is (cleanest provenance). The GAM (`fg_model`)
cannot be serialized as xgboost, so it is exported as the exact prediction grid
(`yardline_100` 1..99 × `fg_model_roof` ∈ {00,01,10,11} → make prob); Python
does a lookup, reproducing the GAM exactly. `xpass_model` and `punt_data` were
converted from their R objects with a one-off `convert.R` (since removed — see
below).

## Reproduce

The `convert.R` converter was a one-off and has been removed (commit
`c6f16e6f5`; recover it with `git show c6f16e6f5^:tools/nfl4th_models/convert.R`
if a re-conversion is ever needed — it requires R with xgboost/mgcv/arrow plus
the `nfl4th` + `fastrmodels` checkouts). The durable path is the **already
converted artifacts**: published to the `nfl_model_artifacts` /
`nfl_4th_down_models` releases on `sportsdataverse-data` and committed to the
sdv-py bundle (`sportsdataverse/nfl/models/`). The official boosters remain
fetchable directly:

```sh
# official boosters (no conversion — fetch the published .ubj)
gh release download model_archive --repo nflverse/nfl4th \
  --pattern 'fd_model.ubj' --pattern 'two_pt_model.ubj' --pattern 'wp_model.ubj'
```

## Live artifacts

The converted artifacts above are the parity oracles, not what sdv-py scores with:

- **xpass, two_pt, fg, punt:** the era-aware `model_training/decision_models` retrain (#14, 2026-06-24).
- **fd_model.ubj:** retrained, not a port. The #14 fit (1999-2025, sha256 `74020522…`) was refit under
  registration R1 (`models/fourth_down/PREREG_fd_wp_refit_r1.md`, 2026-12-03) on 1999-2021 + 2024-2025 and
  gated non-inferior to it on 2022-2023 (`fd_wp_refit_r1.gate.json`). The refit (`a14f3e1e…`) is on
  `nfl_model_artifacts`.
- **wp_model.ubj:** the `cal_data.rds` fit (rows 1999-2019, `56444fc0…`) was replaced by the R1 refit on
  nflverse pbp (`912dacb9…`). It did not pass R1 on 2022-2023; on the owner's decision it was scored once more
  under R2 (`PREREG_wp_refit_r2.md`) on the 179 completed 2026 regular-season games and passed
  (`wp_refit_r2.gate.json`).
- `nfl_4th_down_models` keeps the previous fd and WP, unchanged. sdv-py reads that pair until its repoint to
  `nfl_model_artifacts` lands, and older sdv-py versions always will.

## Publish

Every model publishes to the one `nfl_model_artifacts` bundle (MANIFEST.json + `<model>.ubj` +
`<model>.card.json`); `nfl_4th_down_models` is frozen. From `python/`:

```sh
python -m nfl_model_publish bundle --models models --decision-out out --dry-run   # then --publish
# two_pt_model.ubj / fg_model.ubj / punt_data.parquet are also committed to sdv-py under
# sportsdataverse/nfl/models/ (shipped in the wheel): decision_models-artifacts --bundle-dir copies them.
```

## Parity (validated in sdv-py)

- **xpass** vs nflverse 2023, fed nflverse's own `wp`/`vegas_wp`: corr **1.000000**,
  MAD 0 (byte-faithful).
- **fourth-down** vs nfl4th's own published per-play output
  (`pre_computed_go_boost`, 2022, 4,239 plays): `go_wp` **0.9998**, `fg_wp`
  **0.9996**, `punt_wp` **0.9997** (`go_boost` 0.984 — a first-difference SNR
  ceiling, not a port error).
