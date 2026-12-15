# `nfl4th_oracle`: the parity oracles for NFL decision stages 06-11

Release `nfl4th_oracle` of `sportsdataverse/nfl-data` holds the converted upstream R objects that
`model_training.decision_models.validate` scores the decision stages against: stage 06 (xpass),
07 (fourth-down yards), 08 (two-point), 09 (field goal) and 11 (punt). Stage 10's oracle, nfl4th's
WP booster, is fetched from nfl4th's own release (`validate.load_wp_oracle`) and is not here.

They are **oracles, not artifacts**: nothing trains on them and nothing ships them. Until
2026-12-15 they lived only on one workstation (`sdv-py-stats/dev/nfl4th_artifacts`), so a CI runner
or a droplet could not gate these stages. `validate.oracle_path` now fetches each file from this
release once into `python/.cache/nfl4th_oracle/`, and refuses any file whose sha256 is not the one
pinned in `validate.NFL4TH_ORACLE_SHA256` (the table below).

## Files

| file | bytes | sha256 | source |
|---|---:|---|---|
| `xpass_model.ubj` | 8,378,705 | `5d0dfe0a10e88c85894684b90e7a75df80d335a4f6a093163fac159449de0f72` | nflverse/fastrmodels release `model_archive`, asset `xpass_model.ubj` (id 253928512, uploaded 2025-05-12T12:21:28Z), byte for byte |
| `fd_model.ubj` | 72,991,279 | `33f7c925a6d85fb6a24be57a834983472116128676383f21d7319222ddbc5d2b` | nflverse/nfl4th release `model_archive`, `fd_model.rds` (id 350659455, uploaded 2026-02-04T16:16:30Z): the R raw vector's bytes, identical to that release's `fd_model.ubj` (id 350658893) |
| `two_pt_model.ubj` | 25,193 | `66c274d69ee264f0e0b1de1f2bfd14004ce6c924e5a7d3377d9adbb18fa32253` | nflverse/nfl4th release `model_archive`, `two_pt_model.rds` (id 350659453, uploaded 2026-02-04T16:16:21Z): the raw vector's bytes, identical to that release's `two_pt_model.ubj` (id 350658891) |
| `fg_model_grid.parquet` | 4,522 | `e54cd2ff98df12705fcfedc2e92810a78911b7fec29350a2d8f94228ea108707` | `models/oracles/fg_model_grid_nfl4th.csv` in this repo (nfl4th `data-raw/fg_model.Rdata` at `aca8c66f`, its GAM scored over the full 99 x 4 grid; see `models/oracles/README.md`), written as parquet with `fg_model_roof` kept a string |
| `punt_data.parquet` | 45,735 | `4c642045e7f409bc24f36774acd047a76e2b0efcc5c07566d7c0d7fbb4289d5d` | nflverse/nfl4th `data-raw/punt_data.rds` at `9d541f5390fd0bc59d39a386c2aa997248bb133d` (2021-03-04), the version nfl4th shipped until `303ce9d` (2026-10-21) regenerated it: 5,483 rows, `yardline_100`, `yardline_after`, `pct`, `muff`, all Float64 |
| `LICENSE-nfl4th`, `LICENSE-nfl4th.md` | | | nflverse/nfl4th at `205f0d62`: MIT, Copyright (c) 2021 Ben Baldwin |
| `LICENSE-fastrmodels`, `LICENSE-fastrmodels.md` | | | nflverse/fastrmodels at `75c7b68b`: MIT, Copyright (c) 2021 Sebastian Carl, Ben Baldwin |

The four model and data files are derived from MIT-licensed work of the nflverse authors; the
license files above carry their notices.

## Why these versions

The workstation copies are gone, so these were rebuilt from upstream and checked against the
parity numbers `docs/models/parity.md` recorded with the workstation copies. Scored as stages 06-11
score them, with the boosters sdv-py ships (locked sdv-py) and the fourth-down booster frozen on
`nfl_4th_down_models` (`74020522…`), on the June 2026 nflverse download (2026-12-15):

| stage | oracle | parity.md | rebuilt |
|---|---|---:|---:|
| 06 xpass | P(pass) corr, 2022-2023 | 0.9895 | 0.98946 |
| 07 fd | mean-gain corr, 2022-2023 | 0.9856 | 0.98559 |
| 08 two_pt | P(success) corr, 2010-2025 | 0.806 | 0.80635 |
| 09 fg | attempted-cells corr (freq-wt) | 0.971 (0.986) | 0.97059 (0.98618) |
| 11 punt | freq-weighted TV | 0.105 | 0.10543 |

nfl4th's current `punt_data.rds` (`d02271b`, 2026-11-11, "smooth punt model") gives TV 0.1541
instead, so the punt oracle is the earlier file the gate was measured on.

`python -m model_training.decision_models.oracle_check --pbp-dir <nflverse pbp_{season}.parquet dir>
--fd-model <booster>` reproduces this table through `validate.oracle_path`, so through the release assets.

## Rebuild

```sh
# fastrmodels / nfl4th release assets (public)
gh release download model_archive --repo nflverse/fastrmodels --pattern xpass_model.ubj
gh release download model_archive --repo nflverse/nfl4th --pattern fd_model.rds --pattern two_pt_model.rds
# punt_data.rds at 9d541f5, from a nflverse/nfl4th checkout
git -C nfl4th show 9d541f5:data-raw/punt_data.rds > punt_data.rds
Rscript -e 'd <- as.data.frame(readRDS("punt_data.rds")); for (n in names(d)) d[[n]] <- sprintf("%.17g", d[[n]]); write.csv(d, "punt_data.csv", row.names = FALSE)'
```

```python
import polars as pl
from model_training.decision_models.validate import rds_raw_vector
for m in ("fd_model", "two_pt_model"):
    open(f"{m}.ubj", "wb").write(rds_raw_vector(open(f"{m}.rds", "rb").read()))
pl.read_csv("punt_data.csv", schema={c: pl.Float64 for c in ("yardline_100", "yardline_after", "pct", "muff")}) \
  .write_parquet("punt_data.parquet", compression="zstd", statistics=False)
pl.read_csv("models/oracles/fg_model_grid_nfl4th.csv", schema_overrides={"fg_model_roof": pl.String}) \
  .write_parquet("fg_model_grid.parquet", compression="zstd", statistics=False)
```

The `.ubj` files are byte for byte the upstream bytes; the two parquet files depend on the polars
writer (polars 2.0.0 here), so a rebuild can differ in bytes but not in values. Replace an asset
only with a new pin in `validate.NFL4TH_ORACLE_SHA256` and a new parity check.
