# nflfastR Parity


The headline validation for the NFL model suite is **parity with
nflfastR**: the models exist to *reproduce nflverse*, so the primary
gate is column-level agreement against nflfastR’s own published outputs,
not merely internal calibration.

## How parity is measured

Each model is validated against the **converted nflverse artifact as a
parity oracle**: the same plays are scored by this model and by
nflverse’s shipped model, and the public columns are correlated on the
**model domain** — kickoffs and PATs are **feature-substituted** exactly
as nflfastR does (touchback yardline 80 pre-2016 / 75 from 2016,
`down→1`, `ydstogo→10`), so the comparison is like-for-like. The parity
gate floors EP at Pearson-r 0.98 and caps WP Brier at 0.20.

## Play-level parity (lead-diff method, model domain)

These values were recorded on the model domain with the era-aware
1999–2025 retrain (PR \#14, 2026-06-24) and are not recomputed at render
time. The `all plays` row of the rare-branch table below recomputes
`ep`, `epa`, `wp`, `vegas_wp` and `wpa` on 2025 at render time, on every
joined play rather than the model domain, against the pre-#618 `ep` pin
and live nflverse `epa`, `wp`, `vegas_wp` and `wpa`.

| Column | Parity vs nflverse | Reading |
|----|----|----|
| `ep` | **r 0.996** | start-of-play expected points reproduces nflfastR |
| `epa` | **r 0.994** | first-difference of EP across the play |
| `wp` | **r 0.997** | spread-free in-game win probability |
| `vegas_wp` | **r 0.998** | spread-aware win probability — the tightest of the set |
| `cp` / `cpoe` | scale-correct | CPOE on the percentage-point scale `100·(complete_pass − cp)` |
| `wpa` | **r ≈ 0.89** | first-difference of WP — see ceiling note below |

## The 1999–2019 EP refit

The EP gate scores each held-out season, not only the pool, against
nflfastR’s pre-#618 EP model itself: the booster fastrmodels published
on 2025-05-12 (`validate.EP_ORACLE_URL`), run on the same plays. The
pinned pre-#618 nflverse `ep` has no verifiable publish time, so it no
longer gates; it checks the oracle play by play
(`models/oracles/README.md`). The 1999–2025 booster (sdv-py \#1027) sat
about +0.05 above the pinned `ep` in every season from 2018 on: nflfastR
trained on 1999–2019, and adding 2020–2021 shifts the whole `era4`
bucket. The refit trains on 1999–2019 of our own `model_pbp`. The refit
columns below come from the gate stage 01 stamped into its card,
`models/ep/ep_refit_r3.gate.json`; the 1999–2025 column is its bias
against the pin, from `models/ep/ep_refit_r1.gate.json`. Every held-out
season is `era4`, so the gate also scores one season per earlier era
inside the training window, to its own ceilings. 2020 and 2021 are
neither trained on nor gated: the pin, exported once, has no rows for
them. The worst held-out MAE (0.0455) sits 0.0045 under its ceiling, so
a retrain on another xgboost version can land close to it. The refit
passes its gate and ships with the December 2026 rebuild. Until that
rebuild is published, the tables on the rest of this page describe the
1999–2025 booster.

<div id="trgrnsavsb" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#trgrnsavsb table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#trgrnsavsb thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#trgrnsavsb p { margin: 0; padding: 0; }
 #trgrnsavsb .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #trgrnsavsb .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #trgrnsavsb .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #trgrnsavsb .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #trgrnsavsb .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #trgrnsavsb .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #trgrnsavsb .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #trgrnsavsb .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #trgrnsavsb .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #trgrnsavsb .gt_column_spanner_outer:first-child { padding-left: 0; }
 #trgrnsavsb .gt_column_spanner_outer:last-child { padding-right: 0; }
 #trgrnsavsb .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #trgrnsavsb .gt_spanner_row { border-bottom-style: hidden; }
 #trgrnsavsb .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #trgrnsavsb .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #trgrnsavsb .gt_from_md> :first-child { margin-top: 0; }
 #trgrnsavsb .gt_from_md> :last-child { margin-bottom: 0; }
 #trgrnsavsb .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #trgrnsavsb .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #trgrnsavsb .gt_indent_1 { text-indent: 5px; }
 #trgrnsavsb .gt_indent_2 { text-indent: calc(5px * 2); }
 #trgrnsavsb .gt_indent_3 { text-indent: calc(5px * 3); }
 #trgrnsavsb .gt_indent_4 { text-indent: calc(5px * 4); }
 #trgrnsavsb .gt_indent_5 { text-indent: calc(5px * 5); }
 #trgrnsavsb .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #trgrnsavsb .gt_row_group_first td { border-top-width: 2px; }
 #trgrnsavsb .gt_row_group_first th { border-top-width: 2px; }
 #trgrnsavsb .gt_striped { color: #333333; background-color: #F4F4F4; }
 #trgrnsavsb .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #trgrnsavsb .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #trgrnsavsb .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #trgrnsavsb .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #trgrnsavsb .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #trgrnsavsb .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #trgrnsavsb .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #trgrnsavsb .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #trgrnsavsb .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #trgrnsavsb .gt_left { text-align: left; }
 #trgrnsavsb .gt_center { text-align: center; }
 #trgrnsavsb .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #trgrnsavsb .gt_font_normal { font-weight: normal; }
 #trgrnsavsb .gt_font_bold { font-weight: bold; }
 #trgrnsavsb .gt_font_italic { font-style: italic; }
 #trgrnsavsb .gt_super { font-size: 65%; }
 #trgrnsavsb .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #trgrnsavsb .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #trgrnsavsb .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #trgrnsavsb .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #trgrnsavsb .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #trgrnsavsb .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| EP vs the published pre-#618 nflfastR EP model |  |  |  |  |  |  |
|----|----|----|----|----|----|----|
| held out: r ≥ 0.98, MAE ≤ 0.05, \|bias\| ≤ 0.02 in each season and pooled; era seasons (in-sample): MAE ≤ 0.06, \|bias\| ≤ 0.03; refit trained on \[1999, 2019\] |  |  |  |  |  |  |
| Season | Plays | 1999–2025 booster bias vs pin | refit r | refit MAE | refit bias | Gate |
| 2022 | 41,604 | 0.0500 | 0.9994 | 0.0447 | −0.0151 | pass |
| 2023 | 41,925 | 0.0480 | 0.9994 | 0.0446 | −0.0157 | pass |
| 2024 | 41,483 | 0.0512 | 0.9994 | 0.0455 | −0.0165 | pass |
| 2025 | 40,778 | 0.0512 | 0.9994 | 0.0454 | −0.0152 | pass |
| pooled | 165,790 | 0.0501 | 0.9994 | 0.0450 | −0.0157 | pass |
| 1999 (era) | 39,099 | <na> | 0.9994 | 0.0435 | −0.0126 | pass |
| 2005 (era) | 39,780 | <na> | 0.9994 | 0.0421 | −0.0107 | pass |
| 2012 (era) | 40,426 | <na> | 0.9995 | 0.0413 | −0.0140 | pass |
| 2016 (era) | 40,241 | <na> | 0.9994 | 0.0426 | −0.0106 | pass |
| 2019 (era) | 39,832 | <na> | 0.9994 | 0.0444 | −0.0156 | pass |

&#10;</div>

## Retrained models on the 2026 plays

Every model was retrained in December 2026 on the rebuilt `model_pbp`
and scored against the one in use on the season’s played games, which
neither copy trained on. A negative difference favors the retrained
model, and the interval resamples whole games. **Expected points
ships**, the owner’s choice on 2026-12-23: it follows the training
seasons of nflfastR’s model before 7.0 and passes the gate the current
model misses. Its scoring probabilities are about 0.4% worse on these
plays, its error in points is not measurably different, and average
expected points drop about 0.06 a play from 2018 on. The four stage-gate
failures keep their current models, and the rest show no gain that holds
on both versions of the plays. The punt table lands closer, but moves
`punt_wp` further from nfl4th and past sdv-py’s limits
(`models/REGISTRY.md`), so it waits for the owner.

<div id="dyamycxich" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#dyamycxich table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#dyamycxich thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#dyamycxich p { margin: 0; padding: 0; }
 #dyamycxich .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #dyamycxich .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #dyamycxich .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #dyamycxich .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #dyamycxich .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #dyamycxich .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #dyamycxich .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #dyamycxich .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #dyamycxich .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #dyamycxich .gt_column_spanner_outer:first-child { padding-left: 0; }
 #dyamycxich .gt_column_spanner_outer:last-child { padding-right: 0; }
 #dyamycxich .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #dyamycxich .gt_spanner_row { border-bottom-style: hidden; }
 #dyamycxich .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #dyamycxich .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #dyamycxich .gt_from_md> :first-child { margin-top: 0; }
 #dyamycxich .gt_from_md> :last-child { margin-bottom: 0; }
 #dyamycxich .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #dyamycxich .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #dyamycxich .gt_indent_1 { text-indent: 5px; }
 #dyamycxich .gt_indent_2 { text-indent: calc(5px * 2); }
 #dyamycxich .gt_indent_3 { text-indent: calc(5px * 3); }
 #dyamycxich .gt_indent_4 { text-indent: calc(5px * 4); }
 #dyamycxich .gt_indent_5 { text-indent: calc(5px * 5); }
 #dyamycxich .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #dyamycxich .gt_row_group_first td { border-top-width: 2px; }
 #dyamycxich .gt_row_group_first th { border-top-width: 2px; }
 #dyamycxich .gt_striped { color: #333333; background-color: #F4F4F4; }
 #dyamycxich .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #dyamycxich .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #dyamycxich .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #dyamycxich .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #dyamycxich .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #dyamycxich .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #dyamycxich .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #dyamycxich .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #dyamycxich .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #dyamycxich .gt_left { text-align: left; }
 #dyamycxich .gt_center { text-align: center; }
 #dyamycxich .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #dyamycxich .gt_font_normal { font-weight: normal; }
 #dyamycxich .gt_font_bold { font-weight: bold; }
 #dyamycxich .gt_font_italic { font-style: italic; }
 #dyamycxich .gt_super { font-size: 65%; }
 #dyamycxich .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #dyamycxich .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #dyamycxich .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #dyamycxich .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #dyamycxich .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #dyamycxich .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Current vs retrained models, 2026 plays |  |  |  |  |  |  |  |  |  |
|----|----|----|----|----|----|----|----|----|----|
| models/retrain/2026-12-23.json (python -m model_training.retrain_compare) |  |  |  |  |  |  |  |  |  |
| Model | Measure | Plays | Current | Retrained | Difference | 95% low | 95% high | Difference on nflverse plays | Stage gate |
| ep | log loss | 32,335 | 1.27063 | 1.27588 | 0.00525 | 0.00306 | 0.00762 | 0.00525 | pass |
| wp_spread | brier | 36,356 | 0.15877 | 0.15856 | −0.00021 | −0.00047 | 0.00004 | −0.00018 | no gate |
| wp_naive | brier | 36,356 | 0.17392 | 0.17400 | 0.00008 | −0.00028 | 0.00041 | 0.00006 | no gate |
| cp | brier | 13,926 | 0.19183 | 0.19177 | −0.00006 | −0.00013 | 0.00002 | −0.00005 | no gate |
| xyac | log loss | 8,945 | 2.63967 | 2.63973 | 0.00006 | −0.00038 | 0.00051 | 0.00004 | no gate |
| xpass | brier | 28,591 | 0.17645 | 0.17574 | −0.00071 | −0.00105 | −0.00038 | −0.00018 | fail |
| fd | brier | 6,429 | 0.21959 | 0.21966 | 0.00007 | −0.00001 | 0.00014 | 0.00007 | fail |
| two_pt | brier | 85 | 0.25235 | 0.25059 | −0.00177 | −0.00535 | 0.00182 | −0.00177 | soft fail |
| fg | brier | 931 | 0.11223 | 0.11232 | 0.00009 | −0.00019 | 0.00037 | 0.00009 | fail |
| wp_decision | brier | 31,792 | 0.16016 | 0.15991 | −0.00025 | −0.00050 | −0.00000 | −0.00001 | pass |
| punt | mean landing miss yd | 1,686 | 3.05161 | 1.89014 |  |  |  |  | pass |

&#10;</div>

<div id="smozcrgahu" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#smozcrgahu table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#smozcrgahu thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#smozcrgahu p { margin: 0; padding: 0; }
 #smozcrgahu .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #smozcrgahu .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #smozcrgahu .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #smozcrgahu .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #smozcrgahu .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #smozcrgahu .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #smozcrgahu .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #smozcrgahu .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #smozcrgahu .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #smozcrgahu .gt_column_spanner_outer:first-child { padding-left: 0; }
 #smozcrgahu .gt_column_spanner_outer:last-child { padding-right: 0; }
 #smozcrgahu .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #smozcrgahu .gt_spanner_row { border-bottom-style: hidden; }
 #smozcrgahu .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #smozcrgahu .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #smozcrgahu .gt_from_md> :first-child { margin-top: 0; }
 #smozcrgahu .gt_from_md> :last-child { margin-bottom: 0; }
 #smozcrgahu .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #smozcrgahu .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #smozcrgahu .gt_indent_1 { text-indent: 5px; }
 #smozcrgahu .gt_indent_2 { text-indent: calc(5px * 2); }
 #smozcrgahu .gt_indent_3 { text-indent: calc(5px * 3); }
 #smozcrgahu .gt_indent_4 { text-indent: calc(5px * 4); }
 #smozcrgahu .gt_indent_5 { text-indent: calc(5px * 5); }
 #smozcrgahu .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #smozcrgahu .gt_row_group_first td { border-top-width: 2px; }
 #smozcrgahu .gt_row_group_first th { border-top-width: 2px; }
 #smozcrgahu .gt_striped { color: #333333; background-color: #F4F4F4; }
 #smozcrgahu .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #smozcrgahu .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #smozcrgahu .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #smozcrgahu .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #smozcrgahu .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #smozcrgahu .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #smozcrgahu .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #smozcrgahu .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #smozcrgahu .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #smozcrgahu .gt_left { text-align: left; }
 #smozcrgahu .gt_center { text-align: center; }
 #smozcrgahu .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #smozcrgahu .gt_font_normal { font-weight: normal; }
 #smozcrgahu .gt_font_bold { font-weight: bold; }
 #smozcrgahu .gt_font_italic { font-style: italic; }
 #smozcrgahu .gt_super { font-size: 65%; }
 #smozcrgahu .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #smozcrgahu .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #smozcrgahu .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #smozcrgahu .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #smozcrgahu .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #smozcrgahu .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Expected points against the next score, 2026 |  |  |  |  |  |  |
|----|----|----|----|----|----|----|
| bias in points; log loss and squared error are differences from the model in use |  |  |  |  |  |  |
| Model | Bias | Log loss | Squared error | 95% low | 95% high | Mean EP vs in use |
| In use (1999–2025) | 0.0182 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| Refit on our data (1999–2019) | −0.0448 | 0.0052 | 0.0138 | −0.0183 | 0.0453 | −0.0630 |
| Refit on nflverse data (1999–2019) | −0.0429 | 0.0053 | 0.0158 | −0.0154 | 0.0466 | −0.0611 |

&#10;</div>

## The committed LOSO metrics behind the cards

<div id="jxitefvfen" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#jxitefvfen table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#jxitefvfen thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#jxitefvfen p { margin: 0; padding: 0; }
 #jxitefvfen .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #jxitefvfen .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #jxitefvfen .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #jxitefvfen .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #jxitefvfen .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #jxitefvfen .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #jxitefvfen .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #jxitefvfen .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #jxitefvfen .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #jxitefvfen .gt_column_spanner_outer:first-child { padding-left: 0; }
 #jxitefvfen .gt_column_spanner_outer:last-child { padding-right: 0; }
 #jxitefvfen .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #jxitefvfen .gt_spanner_row { border-bottom-style: hidden; }
 #jxitefvfen .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #jxitefvfen .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #jxitefvfen .gt_from_md> :first-child { margin-top: 0; }
 #jxitefvfen .gt_from_md> :last-child { margin-bottom: 0; }
 #jxitefvfen .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #jxitefvfen .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #jxitefvfen .gt_indent_1 { text-indent: 5px; }
 #jxitefvfen .gt_indent_2 { text-indent: calc(5px * 2); }
 #jxitefvfen .gt_indent_3 { text-indent: calc(5px * 3); }
 #jxitefvfen .gt_indent_4 { text-indent: calc(5px * 4); }
 #jxitefvfen .gt_indent_5 { text-indent: calc(5px * 5); }
 #jxitefvfen .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #jxitefvfen .gt_row_group_first td { border-top-width: 2px; }
 #jxitefvfen .gt_row_group_first th { border-top-width: 2px; }
 #jxitefvfen .gt_striped { color: #333333; background-color: #F4F4F4; }
 #jxitefvfen .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #jxitefvfen .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #jxitefvfen .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #jxitefvfen .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #jxitefvfen .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #jxitefvfen .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #jxitefvfen .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #jxitefvfen .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #jxitefvfen .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #jxitefvfen .gt_left { text-align: left; }
 #jxitefvfen .gt_center { text-align: center; }
 #jxitefvfen .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #jxitefvfen .gt_font_normal { font-weight: normal; }
 #jxitefvfen .gt_font_bold { font-weight: bold; }
 #jxitefvfen .gt_font_italic { font-style: italic; }
 #jxitefvfen .gt_super { font-size: 65%; }
 #jxitefvfen .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #jxitefvfen .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #jxitefvfen .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #jxitefvfen .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #jxitefvfen .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #jxitefvfen .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| LOSO calibration metrics — read live from the committed training report |  |  |  |
|----|----|----|----|
| figures/metrics.json, seasons 1999–2025, generated 2026-06-24 |  |  |  |
| model | cal_error | brier | n |
| EP (per-class weighted) | 0.0058 | <na> | 1,195,636 |
| WP (spread) | 0.0026 | 0.1536 | 1,268,220 |
| CP | 0.0136 | 0.1919 | 339,706 |

&#10;</div>

## Fourth-down & tendency parity

The fourth-down / tendency models are **full-history (1999–2025)
era-aware retrains** (era0..era4 one-hot), so they no longer reproduce
nfl4th’s narrow-window oracles — parity here is **informational** (how
far the modern model sits from the frozen oracle), not a reproduction
gate. The decision WP is the exception: its gate is P(win) corr against
nfl4th’s own booster in each 2022–2023 holdout season
(`models/fourth_down/wp_stage10_rebuild.json`). The two-point check is a
soft gate, and both punt rows are stage 11 gates.

| Model | Metric | Parity | Basis |
|----|----|----|----|
| [Expected Pass](xpass.md) | P(pass) corr | **0.9895** | informational — era-aware, 1999–2025 |
| [Fourth-Down Yards](fourth_down.md) | mean-gain corr | **0.9856** | informational — the previous fit (frozen `74020522…`), era-aware, 1999–2025; not rerun for the shipped R1 refit |
| [Decision WP](nfl4th_wp.md) | P(win) corr | **0.9955** | gate ≥ 0.99 each season — 1999–2025 without the 2022–2023 holdout |
| [Field Goal](fg.md) | attempted-cells corr | **0.971** (freq-wt 0.986) | informational — era-aware, 1999–2025 |
| [Two-Point](two_pt.md) | P(success) corr | **0.806** | soft gate — 2010–2025, vintage-drift |
| [Punt distribution](punt.md) | freq-weighted TV dist | **0.105** for a 1999–2025 rebuild; **0.076** for the 2010–2025 window stage 11 now builds (the shipped 1999–2025 surface’s own reading is on [Punt distribution](punt.md)) | gate ≤0.10 (stage 11); the release ships the 1999–2025 build until `nfl_model_artifacts` is republished |
| [Punt distribution](punt.md) | freq-weighted KS **vs reality**, selection holdout | 0.158 for the 1999 window and 0.119 for the 2010 window, each trained through 2022 and scored on the 2023–2025 punts | diagnostic, used to choose the window; not the stage gate (stage 11 scores its full training surface on recent seasons, KS ≤0.22) |

The xPass, fourth-down yards, field goal and two-point values are the
`nfl4th_oracle` release check on nflverse pbp (2026-12-15,
`models/oracles/nfl4th_oracle/README.md`), not recomputed here; the punt
rows read `models/fourth_down/punt_window.json`.

## Two honest ceilings (not bugs)

**`wpa` ≈ 0.89.** `wpa` is the per-play first difference of `wp`. The
derivation is **exact** — fed nflverse’s own `wp`, the reconstruction
correlates **1.0**. The ≈0.89 against nflverse’s `wpa` is a
**signal-to-noise ceiling**: tiny per-play WP disagreements (the
residual after r-0.997 `wp` agreement) are amplified by
first-differencing.

**Two-point ≈ 0.81.** The two-point oracle was trained on a frozen
2020-era snapshot (726 rows) that current nflverse PBP has since
revised. The recipe is a verified faithful match; the residual is
irreducible without the frozen training data — the same kind of ceiling
as `wpa`.

## Parity on the rare branches

The headline table above is the aggregate. The branches that actually
break models are rare by construction, so they contribute almost nothing
to a whole-season correlation and can be badly wrong while it stays at
0.99. This section scores the same 2025 columns **within** those
branches, against the nflverse published values, and reports the sample
size beside every number because most of these are small enough that the
sample size is the finding.

<div id="tcqufqitdm" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#tcqufqitdm table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#tcqufqitdm thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#tcqufqitdm p { margin: 0; padding: 0; }
 #tcqufqitdm .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #tcqufqitdm .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #tcqufqitdm .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #tcqufqitdm .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #tcqufqitdm .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #tcqufqitdm .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #tcqufqitdm .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #tcqufqitdm .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #tcqufqitdm .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #tcqufqitdm .gt_column_spanner_outer:first-child { padding-left: 0; }
 #tcqufqitdm .gt_column_spanner_outer:last-child { padding-right: 0; }
 #tcqufqitdm .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #tcqufqitdm .gt_spanner_row { border-bottom-style: hidden; }
 #tcqufqitdm .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #tcqufqitdm .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #tcqufqitdm .gt_from_md> :first-child { margin-top: 0; }
 #tcqufqitdm .gt_from_md> :last-child { margin-bottom: 0; }
 #tcqufqitdm .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #tcqufqitdm .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #tcqufqitdm .gt_indent_1 { text-indent: 5px; }
 #tcqufqitdm .gt_indent_2 { text-indent: calc(5px * 2); }
 #tcqufqitdm .gt_indent_3 { text-indent: calc(5px * 3); }
 #tcqufqitdm .gt_indent_4 { text-indent: calc(5px * 4); }
 #tcqufqitdm .gt_indent_5 { text-indent: calc(5px * 5); }
 #tcqufqitdm .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #tcqufqitdm .gt_row_group_first td { border-top-width: 2px; }
 #tcqufqitdm .gt_row_group_first th { border-top-width: 2px; }
 #tcqufqitdm .gt_striped { color: #333333; background-color: #F4F4F4; }
 #tcqufqitdm .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #tcqufqitdm .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #tcqufqitdm .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #tcqufqitdm .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #tcqufqitdm .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #tcqufqitdm .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #tcqufqitdm .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #tcqufqitdm .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #tcqufqitdm .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #tcqufqitdm .gt_left { text-align: left; }
 #tcqufqitdm .gt_center { text-align: center; }
 #tcqufqitdm .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #tcqufqitdm .gt_font_normal { font-weight: normal; }
 #tcqufqitdm .gt_font_bold { font-weight: bold; }
 #tcqufqitdm .gt_font_italic { font-style: italic; }
 #tcqufqitdm .gt_super { font-size: 65%; }
 #tcqufqitdm .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #tcqufqitdm .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #tcqufqitdm .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #tcqufqitdm .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #tcqufqitdm .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #tcqufqitdm .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Parity vs nflverse within rare branches — 2025 |  |  |  |  |  |  |  |  |  |  |
|----|----|----|----|----|----|----|----|----|----|----|
| Pearson r on the plays in each branch; read n first, then the r |  |  |  |  |  |  |  |  |  |  |
| Branch | Plays | ep | epa | wp | vegas_wp | wpa | wp bias | wp MAE | ep bias | ep MAE |
| all plays | 46,631 | 0.993 | 0.985 | 0.997 | 0.996 | 0.892 | −0.0007 | 0.0142 | 0.0871 | 0.1347 |
| onside kicks | 53 | 0.911 | 0.654 | 0.220 | 0.082 | −0.692 | −0.0830 | 0.0840 | 0.5591 | 0.5591 |
| all kickoffs | 2,918 | 0.923 | 0.893 | 0.988 | 0.987 | 0.733 | −0.0122 | 0.0172 | 0.5716 | 0.5717 |
| last 2 min of a half | 6,566 | 0.989 | 0.972 | 0.993 | 0.990 | 0.874 | −0.0000 | 0.0188 | 0.1212 | 0.1702 |
| last 30 s of a half | 2,277 | 0.989 | 0.959 | 0.993 | 0.984 | 0.907 | −0.0026 | 0.0222 | 0.0858 | 0.1606 |
| last 2 min, one score | 1,732 | 0.987 | 0.952 | 0.978 | 0.968 | 0.880 | −0.0034 | 0.0316 | 0.1355 | 0.1844 |
| overtime | 309 | 0.983 | 0.971 | 0.899 | 0.896 | 0.876 | −0.0689 | 0.1046 | 0.1019 | 0.1889 |
| PATs | 1,324 | 0.975 | 0.994 | 0.991 | 0.994 | 0.187 | 0.0246 | 0.0282 | 0.0225 | 0.0225 |
| two-point tries | 130 | <na> | 1.000 | 0.988 | 0.987 | 0.875 | 0.0404 | 0.0417 | 0.0330 | 0.0330 |
| safeties | 12 | 0.943 | 0.429 | 0.999 | 0.999 | 0.923 | 0.0027 | 0.0088 | −0.0791 | 0.1411 |
| 4th downs w/ a recommendation | 4,290 | 0.994 | 0.986 | 0.996 | 0.995 | 0.884 | −0.0020 | 0.0165 | 0.0359 | 0.1379 |
| field-goal attempts | 1,140 | 0.916 | 0.974 | 0.992 | 0.983 | 0.907 | −0.0069 | 0.0211 | 0.0545 | 0.2101 |
| penalties | 3,559 | 0.994 | 0.988 | 0.997 | 0.997 | 0.924 | −0.0007 | 0.0143 | 0.0950 | 0.1394 |

&#10;</div>

How to read this, because several of these numbers look alarming and are
not:

- *Scored on `model_pbp_2025.parquet` as uploaded 2026-12-13T15:01:20Z.*

- **Onside kicks (n = 53) show a low `wp` correlation (0.22) for a
  reason that is not disagreement.** The branch has almost no *variance*
  in the quantity being correlated — an onside kick happens when the
  game is nearly decided, so every play in the branch sits at a similar
  extreme WP. Pearson r divides by that variance, so a branch where both
  models agree “this is ~0.97 for the leading team” scores near zero.
  The correlation is the wrong statistic on a degenerate slice, and
  quoting the correlation as a parity failure would be a mistake. But
  the right check on such a slice is **agreement in level**, which
  correlation cannot see — and measuring it does not exonerate these
  branches:

  | branch       | `wp` bias | `wp` MAE |
  |--------------|-----------|----------|
  | all plays    | -0.0007   | 0.0142   |
  | onside kicks | -0.0830   | 0.0840   |
  | overtime     | -0.0689   | 0.1046   |

  Onside kicks carry a systematic ~8-point WP bias, and **overtime is
  materially divergent**: its MAE is roughly 7× the all-plays figure.
  Correlation hid that, and so would the aggregate — a branch-sized
  error is invisible in a 46,631-play average.

  **The overtime gap no longer measures the bug traced in the next
  section.** Since nflfastR \#644, live nflverse no longer publishes the
  sudden-death form in overtime, and sdv-py now follows it (the note
  under “Why overtime diverged”). The gap here is the published file,
  built before that change; it closes when `nfl_model_pbp` is
  republished.

- **PATs and two-point tries are the same artifact, deliberately.** Both
  models feature-substitute these rows (down→1, ydstogo→10, fixed
  yardline), so predicted `ep` is near-constant across the branch by
  construction — on two-point tries it is constant enough that `r` is
  **undefined** (a zero-variance side makes it 0/0), which is why that
  cell is blank rather than small. The level agreement is what remains
  meaningful, and it is tight: `ep` MAE of 0.0330 on two-point tries and
  0.0225 on PATs. `epa` on two-point tries still correlates at 1.000
  because the *outcome* varies even when the pre-play state does not.

- **The branches with real spread agree** (`ep` / `wp` r). Penalties (n
  = 3,559) sit at 0.994 / 0.997, 4th downs carrying a recommendation (n
  = 4,290) at 0.994 / 0.996, and the last two minutes of a half (n =
  6,566) at 0.989 / 0.993. These are the slices where a genuine
  construction bug would show, and they do not.

- **Safeties (n = 12) are reported and should not be gated on.** 12
  plays is an anecdote; it is in the table so the count is visible
  rather than implied.

`wpa` runs from -0.692 (onside kicks) to 0.924 (penalties) across these
branches and sits below `wp` in 13 of 13, for the reason the aggregate
does — it is a first difference, so it inherits amplified noise. See the
ceiling note above.

## Distributional heads: is the *shape* right, not just the mean?

`xyac_model` and `fd_model` are 76-class multinomials, but every check
in this suite scores a scalar summary of them (`xyac_mean_yardage`, mean
predicted gain). A model can nail the mean of a distribution while
getting its shape badly wrong, and nothing above would notice. This
section scores the xYAC head’s full predictive distribution.

Two proper tools, neither needing a new dependency:

- **PIT (probability integral transform)** — where the realized YAC
  falls in the predicted CDF. If the distribution is honest, PIT values
  are uniform on \[0, 1\]; a hump in the middle means over-dispersion, a
  U-shape means over-confidence. YAC is discrete, so this uses the
  *randomized* PIT (`F(y−1) + U·p(y)`), which is uniform for a correctly
  specified discrete forecast.
- **CRPS** — the proper scoring rule for a whole predictive
  distribution, reported against a climatology baseline (the empirical
  marginal YAC distribution) so the number means something.

<div id="xyezekbizt" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#xyezekbizt table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#xyezekbizt thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#xyezekbizt p { margin: 0; padding: 0; }
 #xyezekbizt .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #xyezekbizt .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #xyezekbizt .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #xyezekbizt .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #xyezekbizt .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #xyezekbizt .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xyezekbizt .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #xyezekbizt .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #xyezekbizt .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #xyezekbizt .gt_column_spanner_outer:first-child { padding-left: 0; }
 #xyezekbizt .gt_column_spanner_outer:last-child { padding-right: 0; }
 #xyezekbizt .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #xyezekbizt .gt_spanner_row { border-bottom-style: hidden; }
 #xyezekbizt .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #xyezekbizt .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #xyezekbizt .gt_from_md> :first-child { margin-top: 0; }
 #xyezekbizt .gt_from_md> :last-child { margin-bottom: 0; }
 #xyezekbizt .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #xyezekbizt .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #xyezekbizt .gt_indent_1 { text-indent: 5px; }
 #xyezekbizt .gt_indent_2 { text-indent: calc(5px * 2); }
 #xyezekbizt .gt_indent_3 { text-indent: calc(5px * 3); }
 #xyezekbizt .gt_indent_4 { text-indent: calc(5px * 4); }
 #xyezekbizt .gt_indent_5 { text-indent: calc(5px * 5); }
 #xyezekbizt .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #xyezekbizt .gt_row_group_first td { border-top-width: 2px; }
 #xyezekbizt .gt_row_group_first th { border-top-width: 2px; }
 #xyezekbizt .gt_striped { color: #333333; background-color: #F4F4F4; }
 #xyezekbizt .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xyezekbizt .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #xyezekbizt .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #xyezekbizt .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xyezekbizt .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #xyezekbizt .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #xyezekbizt .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #xyezekbizt .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xyezekbizt .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #xyezekbizt .gt_left { text-align: left; }
 #xyezekbizt .gt_center { text-align: center; }
 #xyezekbizt .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #xyezekbizt .gt_font_normal { font-weight: normal; }
 #xyezekbizt .gt_font_bold { font-weight: bold; }
 #xyezekbizt .gt_font_italic { font-style: italic; }
 #xyezekbizt .gt_super { font-size: 65%; }
 #xyezekbizt .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xyezekbizt .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #xyezekbizt .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xyezekbizt .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #xyezekbizt .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #xyezekbizt .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| xYAC distributional calibration — the 76-class head, not its mean |  |  |  |  |  |  |  |
|----|----|----|----|----|----|----|----|
| PIT uniformity and CRPS against a climatology baseline |  |  |  |  |  |  |  |
| Season | Completions | CRPS | CRPS (climatology) | Skill | PIT max decile dev | 50% cov | 90% cov |
| 2023 | 11,997 | 2.8270 | 3.1861 | 0.1127 | 0.0057 | 0.5050 | 0.9036 |
| 2024 | 11,644 | 2.8320 | 3.2379 | 0.1254 | 0.0070 | 0.5030 | 0.9060 |
| 2025 | 11,278 | 2.7628 | 3.1296 | 0.1172 | 0.0069 | 0.4966 | 0.9035 |

&#10;</div>

<img src="parity_files/figure-commonmark/cell-11-output-1.png"
width="420" height="300"
alt="PIT histograms by season. A correctly specified distributional forecast is uniform; the dashed line is the uniform target." />

**The 76-class head is well calibrated as a distribution, not just in
the mean.** No decile of the PIT deviates from its 10% target by more
than 0.7 points in any season; central coverage lands at 49.7%–50.5% and
90.4%–90.6% against nominal 50% and 90%; and CRPS beats the climatology
baseline by 11%–13%. That last number is the honest ceiling statement —
YAC is mostly irreducible, so an improvement of that size over “predict
the league-wide YAC distribution every time” is what the geometry in the
features is worth, and it is why per-completion correlation on the mean
looks unimpressive while the model is nonetheless doing real work.

Calibration is not uniform across throw depth, so the slice the eye
should go to is computed rather than asserted:

<div id="cpztghwhrb" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#cpztghwhrb table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#cpztghwhrb thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#cpztghwhrb p { margin: 0; padding: 0; }
 #cpztghwhrb .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #cpztghwhrb .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #cpztghwhrb .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #cpztghwhrb .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #cpztghwhrb .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #cpztghwhrb .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #cpztghwhrb .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #cpztghwhrb .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #cpztghwhrb .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #cpztghwhrb .gt_column_spanner_outer:first-child { padding-left: 0; }
 #cpztghwhrb .gt_column_spanner_outer:last-child { padding-right: 0; }
 #cpztghwhrb .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #cpztghwhrb .gt_spanner_row { border-bottom-style: hidden; }
 #cpztghwhrb .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #cpztghwhrb .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #cpztghwhrb .gt_from_md> :first-child { margin-top: 0; }
 #cpztghwhrb .gt_from_md> :last-child { margin-bottom: 0; }
 #cpztghwhrb .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #cpztghwhrb .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #cpztghwhrb .gt_indent_1 { text-indent: 5px; }
 #cpztghwhrb .gt_indent_2 { text-indent: calc(5px * 2); }
 #cpztghwhrb .gt_indent_3 { text-indent: calc(5px * 3); }
 #cpztghwhrb .gt_indent_4 { text-indent: calc(5px * 4); }
 #cpztghwhrb .gt_indent_5 { text-indent: calc(5px * 5); }
 #cpztghwhrb .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #cpztghwhrb .gt_row_group_first td { border-top-width: 2px; }
 #cpztghwhrb .gt_row_group_first th { border-top-width: 2px; }
 #cpztghwhrb .gt_striped { color: #333333; background-color: #F4F4F4; }
 #cpztghwhrb .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #cpztghwhrb .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #cpztghwhrb .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #cpztghwhrb .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #cpztghwhrb .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #cpztghwhrb .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #cpztghwhrb .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #cpztghwhrb .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #cpztghwhrb .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #cpztghwhrb .gt_left { text-align: left; }
 #cpztghwhrb .gt_center { text-align: center; }
 #cpztghwhrb .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #cpztghwhrb .gt_font_normal { font-weight: normal; }
 #cpztghwhrb .gt_font_bold { font-weight: bold; }
 #cpztghwhrb .gt_font_italic { font-style: italic; }
 #cpztghwhrb .gt_super { font-size: 65%; }
 #cpztghwhrb .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #cpztghwhrb .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #cpztghwhrb .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #cpztghwhrb .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #cpztghwhrb .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #cpztghwhrb .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| xYAC distributional calibration by throw depth |  |  |  |  |
|----|----|----|----|----|
| deep throws are the thinnest-sampled slice |  |  |  |  |
| Season | Air yards | Completions | CRPS | PIT max decile dev |
| 2023 | 0-4 | 3,529 | 2.6248 | 0.0122 |
| 2023 | 10-19 | 2,015 | 2.8418 | 0.0151 |
| 2023 | 5-9 | 2,911 | 2.1737 | 0.0131 |
| 2023 | deep (20+) | 739 | 3.9736 | 0.0229 |
| 2023 | screen (\< 0) | 2,803 | 3.4472 | 0.0147 |
| 2024 | 0-4 | 3,448 | 2.7094 | 0.0180 |
| 2024 | 10-19 | 1,989 | 2.6848 | 0.0116 |
| 2024 | 5-9 | 2,867 | 2.1393 | 0.0128 |
| 2024 | deep (20+) | 673 | 3.8434 | 0.0153 |
| 2024 | screen (\< 0) | 2,667 | 3.5896 | 0.0213 |
| 2025 | 0-4 | 3,437 | 2.5856 | 0.0094 |
| 2025 | 10-19 | 1,961 | 2.6237 | 0.0178 |
| 2025 | 5-9 | 2,706 | 2.3105 | 0.0131 |
| 2025 | deep (20+) | 702 | 3.2526 | 0.0254 |
| 2025 | screen (\< 0) | 2,472 | 3.4756 | 0.0134 |

&#10;</div>

Deep throws (air yards ≥ 20) have only 673–739 completions a season.
Their PIT max decile deviation is 0.0153–0.0254 against at most 0.0213
on the other slices (the largest in 2 of 3 seasons), and their CRPS is
3.25–3.97 (the largest in 2 of 3 seasons). Still small in absolute terms
— but it is the slice to watch, not the headline.

**A monotone continuous head was not fitted** for the comparison the
xYAC card raises. The reason is that it is not cheap in the sense that
matters: a continuous head needs a distributional loss to be comparable
at all (scoring a point prediction against CRPS is not the same
question), and a fair comparison means a retrain plus a gate, not a
render-time fit. The result above also lowers the prior on it helping —
the classification head’s shape is already close to calibrated, so a
continuous reparameterization would be buying smoothness in the tail,
not accuracy.

**On explainability for these heads**: `pred_contribs=True` returns
`(n, 76, p+1)` for a multiclass booster — a per-class attribution
*tensor*, not the 2-D matrix the binary models return, so
`contribs[:, :-1]` and `contribs.sum(axis=1)` are both wrong for xYAC
and `fd_model`. Aggregate deliberately (mean \|SHAP\| over classes) or
pick a class. This is a recorded gotcha and it is why neither card ships
a per-play SHAP pass.

## Why parity *and* LOSO

Parity proves the models reproduce the reference implementation; **LOSO
calibration** (each model card) proves they are honestly calibrated
out-of-sample on held-out seasons. A model can be well-calibrated yet
diverge from nflverse, or match nflverse yet be miscalibrated — so both
lenses are reported. The two share one derivation engine, byte-identical
between the live construction path and the parity path.

## Lineage

- **EP / WP / CP** — nflfastR EP/WP/CP models · nflverse `fastrmodels`
  (Ben Baldwin).
- **Fourth-down / FG / two-point / punt** — the nfl4th decision models.
- **xPass** — the nflverse dropback model.
- **Artifacts** — every model published as the `nfl_model_artifacts`
  bundle (`nfl_4th_down_models` frozen), and bundled in
  `sportsdataverse`.

## Why overtime diverged

The overtime gap was not a calibration problem, an era problem, or a
low-variance artifact. **nflfastR does not run the win-probability
boosters on overtime at all.** `helper_add_ep_wp.R::add_wp_variables`
(L820-899) splits the frame before prediction: the models score
`qtr <= 4`, and `qtr > 4` gets a closed form built from the
expected-points class probabilities —

    Sudden_Death_WP = fg_prob + td_prob + safety_prob

with `vegas_wp` assigned the *same* value (the spread model is never
consulted in overtime). sdv-py scored overtime with the boosters,
i.e. asked them about a state upstream never asks them about.

Both signatures are checkable directly against nflverse’s own published
columns, with no model involved:

> **Upstream changed since this section was written.** On the 324
> overtime plays nflverse publishes for 2025 today, `wp` matches the
> sudden-death closed form on 0.0% of rows (80.6% when this was written)
> and `vegas_wp` equals `wp` on 3.4% (96.6%). The rest of this section,
> including the decision to port only the sudden-death form, describes
> nflverse’s overtime values before its republish after nflfastR
> \#618/#644 and has not been redone against the new ones. The published
> `model_pbp` sits at overtime `wp` MAE 0.1046 against live nflverse
> (rare-branch table above).

When this section was written (2026-09-02, PR \#32, before nflverse’s
republish after nflfastR \#618/#644), nflverse’s 2025 overtime `wp`
equaled the sudden-death closed form **exactly** (to 1e-9) on 80.6% of
rows — the remainder were the One-FG branch, which uses
`td_prob + fg_prob * Win_Back` on the first overtime drive — and
`vegas_wp` equaled `wp` bit-for-bit on 96.6%. On the 324 overtime plays
nflverse publishes for 2025 today, those shares are 0.0% and 3.4%. The
regulation control: across 48,162 plays, `vegas_wp` equals `wp` on
0.000%.

**We port the sudden-death form only, and that is a measured decision.**
The One-FG branch is selected upstream by `Drive_Diff`, computed off a
`First_Drive` that is a minimum over every overtime row in the frame
`add_wp_variables` was handed — and nflfastR calls it once on the whole
rbound multi-game batch, so it was close to dead in the published data.
The measurement behind this decision is the 2026-09-02 one (PR \#32),
against nflverse’s values before its republish, and has not been redone:
then, 19.4% of 2025’s overtime rows were not the sudden-death form and
only 4 sat within 0.02 of the One-FG form, and every deterministic
reconstruction of it scored *worse* — overtime `wp` MAE vs nflverse for
2016 / 2022 / 2025: per overtime game 0.1609 / 0.1102 / 0.1431,
frame-global 0.0394 / 0.0503 / 0.0594 (best, but frame-dependent, and
`build_nfl_season` enriches per game, under which it collapses to the
first row), sudden death only 0.0513 / 0.0534 / 0.0599. The gap this
leaves is real and named rather than papered over: since 2012 a field
goal on the opening overtime drive no longer ends the game, so the
sudden-death form overstates the kicking team’s chances there — and
nflverse’s published values then carried the same overstatement.

The overlay is ported as
`sportsdataverse.nfl.ep_wp._apply_ot_wp_overlay`, applied as step 3b of
`enrich_nfl_pbp` (sdv-py PR \#435). Rather than quote that PR’s numbers,
this card re-scores 2025’s overtime games through **whatever
`sportsdataverse` this repo currently pins** and reports the result, so
the paragraph below moves on its own when the dependency picks the
overlay up and cannot go stale the way a typed-in number would.

The `sportsdataverse` this repo resolves today already carries the
overlay, so these are the fixed-state numbers. Re-scoring 2025’s 16
overtime games gives overtime `wp` MAE 0.0000, bias -0.0000, r 1.000 on
324 overtime plays, with `vegas_wp == wp` on 3.4% of them against
nflverse’s 3.4%.

Split by `down` — real overtime plays 0.0000 (n = 262) against 0.0000 (n
= 62) on `down`-null rows (PATs, two-point tries, markers) — so the
error is not larger on the down-null rows, the rows the still-unported
PAT overlay described below covers.

What PR \#435 measured and gated, against nflverse’s values before its
republish: over ten seasons and 3,171 overtime plays, overtime `wp` MAE
falls from a 0.097-0.173 band to 0.014-0.052 and r rises from
0.379-0.885 to \>= 0.871, while the **all-plays** MAE *improves* (2025:
0.0145 -\> 0.0135) and regulation rows stay byte-identical. The residual
there concentrated on `down`-null rows because nflfastR’s PAT fix
carries no `qtr` guard and overwrites the overtime value on exactly
those rows with a spread-model number — that overlay is **not** ported,
and it is the open issue recorded below. The re-score above compares
against today’s nflverse values, so it is not the comparison PR \#435
gated.

## Avenues for improvement & open issues

- **WPA parity ceiling (~0.89 on 2025)** is an SNR limit of
  first-differencing WP — documented as exact-derivation-verified; do
  not chase it as a bug.
- **Resolved (2026-09-01, PR \#29):** parity now covers the rare
  branches (onside, kickoffs, end-of-half, overtime, PATs, two-point
  tries, safeties, field goals) with sample sizes reported beside every
  number. The honest finding is that **several of those branches cannot
  be judged by correlation alone** — onside kicks (n = 53) have almost
  no WP variance within the branch, so Pearson r collapses there (`wp` r
  0.22) and level (bias / MAE) is the check; overtime (n = 309) is read
  on level too (`wp` MAE 0.1046); and PATs/two-point tries are
  feature-substituted to a near-constant `ep` by construction. The
  branches with real spread (penalties, 4th downs, the last 2 min and
  last 30 s of a half) agree at r 0.959–0.997 across `ep`, `epa`, `wp`
  and `vegas_wp`.
- **Resolved (2026-09-01, PR \#29):** the distributional heads are now
  scored as distributions, not just means — xYAC PIT uniformity and CRPS
  vs climatology.
- **Resolved (2026-09-02, PR \#32):** the overtime divergence recorded
  here on 2026-09-02 is explained and fixed. It was a **missing port**,
  not a modeling gap: nflfastR never scores overtime with the WP
  boosters, and sdv-py did. See “Why overtime diverged” above for the
  two signatures that identify it from nflverse’s own columns. Fixed in
  sdv-py PR \#435 (`_apply_ot_wp_overlay`), gated on a committed
  five-era overtime fixture (MAE ceiling 0.035 / \|bias\| 0.030 / r
  floor 0.98, each set from the observed 0.0209 / -0.0149 / 0.9945 and
  each failing when the overlay is stubbed out). The branch table above
  no longer isolates this bug: live nflverse changed its overtime `wp`
  in nflfastR \#644 (see the note under “Why overtime diverged”).
- **Open issue (found 2026-09-02, PR \#32): the PAT / kickoff WP
  overlays are still unported.** `add_wp_variables` applies two more
  post-prediction fixes sdv-py’s nflverse path does not: a PAT /
  two-point fix (L932-1041, no `qtr` guard) and a regulation-only
  kickoff-touchback re-score (L1043-1069). Against nflverse’s values
  before its republish, the overtime residual localized to exactly the
  rows the first one covers (2026-09-02). Re-scored against today’s
  values, 2025 overtime `wp` MAE is 0.0000 on `down`-non-null rows vs
  0.0000 on `down`-null rows, so the error on the rows that overlay
  covers is not larger than elsewhere. Quantifying and porting them
  touches every PAT and kickoff in the dataset, so it is its own change
  with its own before/after — deliberately not folded into the overtime
  fix.
- **Avenue:** the same PIT/CRPS treatment for `fd_model`’s 76-class
  head. It is the same machinery, but the label is a
  *decision-conditioned* gain (teams choose which 4th downs to attempt),
  so the realized sample is selected and a naive PIT would read as
  miscalibration that is really selection.
- **Known issue:** these branch correlations are single-season (2025).
  Pooling seasons would tighten onside/safety counts, but the branch
  definitions drift with rule changes (the 2024 kickoff overhaul in
  particular), so pooling would trade sampling noise for era
  heterogeneity rather than removing uncertainty.
