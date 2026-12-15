# Fourth-Down Yards (`fd_model`)


The fourth-down yards model predicts the **distribution of yards gained** on a go-for-it (or third-down) attempt — the core of the **nfl4th** decision surface. From the 76-class gain distribution we derive P(first down) for any distance-to-go, then combine it with the EP/WP surfaces to compute the **go / punt / field-goal / two-point** expected-value comparison. It is a faithful Python retrain of nfl4th’s go-for-it model, validated against the converted nflverse artifact.

This document is compiled: the conversion-probability curve is derived from the released booster at render time (summing class probabilities over the distance-to-go), and compared with the latest published season’s **empirical** 4th-down conversion rates.

## Model features

**14 features**; one row per 3rd/4th-down scrimmage play (1999–2025 without 2022, 2023, the R1 refit’s holdout; `qb_kneel==0`, `week<=17`). The label is `yards_gained` clamped to **\[−10, 65\]** and shifted into **76 ordinal classes** (`label = yards_gained + 10`).

| Feature | Type | What it encodes |
|----|----|----|
| `down` | numeric | Current down (3 or 4). |
| `ydstogo` | numeric | Yards to go — the conversion threshold. |
| `yardline_100` | numeric | Field position (compresses the gain distribution near the goal line). |
| `era0`..`era4` | one-hot | Rule-era one-hot (cuts 2001/2005/2013/2017) — era-aware across 1999–2025. |
| `outdoors` / `retractable` / `dome` | binary | Stadium-type one-hots. |
| `posteam_spread` | numeric | Possession-team spread (game-script context). |
| `total_line` | numeric | Game total (pace / offensive-environment proxy). |
| `posteam_total` | numeric | Possession-team implied total. |

## The model

**Algorithm.** XGBoost, `objective=multi:softprob` over **76 classes**, **1,124 rounds**, `eta=0.01`, `max_depth=2`, `gamma=2`, `subsample=0.8`, `colsample_bytree=0.8`, `min_child_weight=0.8` — verbatim from the nfl4th R recipe. P(first down) for any distance-to-go is recovered by summing class probabilities for gains ≥ the distance.

**Evaluation.** The shipped booster is the R1 refit (`models/fourth_down/PREREG_fd_wp_refit_r1.md`): on the 2022–2023 holdout (14,816 plays, 511 games) its Brier is within the pre-registered non-inferiority margin of the previous fit (R1 − A +0.000142, 97.5% upper +0.000187; `fd_wp_refit_r1.gate.json`). The previous fit’s parity against the converted nflverse artifact was a **mean-gain correlation of 0.9856** (informational — era-aware full-history retrain vs the nfl4th 2014–19 oracle) — see [Parity](parity.md).

**Which booster scores the release.** `nfl_model_pbp` from `SCHEMA_REV` 16 on (sdv-py \#1469, rebuilt 2026-12-13) is scored with this booster and the decision WP on `nfl_model_artifacts`. The previous pair stays frozen on `nfl_4th_down_models` for older sdv-py installs; files built before rev 16 (for example the 2026-12-03 upload) used it. Rescoring a release with the other pair moves the decision columns by about 0.5 WP points a play (`go_wp` 0.56, `fg_wp` 0.69, `go_boost` 0.41 mean absolute, 2017–2025) and flips about 7% of recommendations, almost all from the decision-WP swap (measured 2026-12-15 by rescoring both release vintages with each pair: `ClaudeCowork/notes/2026-12-15-acc-0112-nfl-4th-rescore-gap.md`). Score a file with the pair its rev names.

## P(convert) vs reality, render time

<img src="fourth_down_files/figure-commonmark/cell-4-output-1.png" width="420" height="300" alt="Model P(convert) at midfield (neutral spread, era4) vs realized 2025 4th-down conversion rates — selection effects push the empirical curve above the unconditional model." />

Teams *choose* which 4th downs to attempt, so the realized curve reflects selection while the model curve is the unconditional estimate at a fixed neutral state — the gap between them is selection, not error. That distinction is the whole reason the decision layer values options with a model rather than empirical rates.

**What the selection actually is** was measured separately over 42,454 fourth downs, 2014–2025 REG (7,501 go attempts), and it is not the intuitive story. Coaches are *not* mainly going when they like the matchup: goers and non-goers differ by −0.60 SD on score differential and −0.57 SD on time remaining, but only −0.13 SD on market-implied team quality. **Selection is on game state, not on who is playing.** The pooled conversion gap is +11.6 pp, but it is compositional — within matched distance and field-position cells the gap *flips negative* (to −0.14 in the 3–5 and 6–10 yard cells). So the empirical curve sitting above the model is a mix effect, not evidence that attempted 4th downs are easier than the model thinks; conditioning on distance removes it and then some. Full method and numbers: `ClaudeCowork/notes/2026-09-02-odds-dispersion-and-postgame-we/`.

## The decision surface in use — 2025

The published pbp carries the nfl4th-style decision columns (`go_wp_diff`, `fg_wp_diff`, `punt_wp_diff`) plus `fourth_down_recommendation`.

**Read the `*_wp_diff` columns carefully**: each is that option’s WP *minus the best option’s*, so every one of them is `<= 0` and the recommended option is the one sitting at exactly `0`. A `go_wp_diff > 0` test is therefore always false — it is never satisfied on any play in any season — and a table built on it silently reports “the model never says go” plus an agreement rate that is really just the share of 4th downs teams did not go for. This document made that mistake until 2026-09-01. The unambiguous column is `fourth_down_recommendation`, which matches `go_wp_diff == 0` (go recommendations with a zero `go_wp_diff`, of all go recommendations, and all rows with a zero `go_wp_diff`: 2025 2,122 of 2,122; 2,122, 2024 2,007 of 2,007; 2,007), so it is what the tables below use.

<div id="gcydroykxd" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#gcydroykxd table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#gcydroykxd thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#gcydroykxd p { margin: 0; padding: 0; }
 #gcydroykxd .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #gcydroykxd .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #gcydroykxd .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #gcydroykxd .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #gcydroykxd .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #gcydroykxd .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #gcydroykxd .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #gcydroykxd .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #gcydroykxd .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #gcydroykxd .gt_column_spanner_outer:first-child { padding-left: 0; }
 #gcydroykxd .gt_column_spanner_outer:last-child { padding-right: 0; }
 #gcydroykxd .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #gcydroykxd .gt_spanner_row { border-bottom-style: hidden; }
 #gcydroykxd .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #gcydroykxd .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #gcydroykxd .gt_from_md> :first-child { margin-top: 0; }
 #gcydroykxd .gt_from_md> :last-child { margin-bottom: 0; }
 #gcydroykxd .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #gcydroykxd .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #gcydroykxd .gt_indent_1 { text-indent: 5px; }
 #gcydroykxd .gt_indent_2 { text-indent: calc(5px * 2); }
 #gcydroykxd .gt_indent_3 { text-indent: calc(5px * 3); }
 #gcydroykxd .gt_indent_4 { text-indent: calc(5px * 4); }
 #gcydroykxd .gt_indent_5 { text-indent: calc(5px * 5); }
 #gcydroykxd .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #gcydroykxd .gt_row_group_first td { border-top-width: 2px; }
 #gcydroykxd .gt_row_group_first th { border-top-width: 2px; }
 #gcydroykxd .gt_striped { color: #333333; background-color: #F4F4F4; }
 #gcydroykxd .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #gcydroykxd .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #gcydroykxd .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #gcydroykxd .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #gcydroykxd .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #gcydroykxd .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #gcydroykxd .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #gcydroykxd .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #gcydroykxd .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #gcydroykxd .gt_left { text-align: left; }
 #gcydroykxd .gt_center { text-align: center; }
 #gcydroykxd .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #gcydroykxd .gt_font_normal { font-weight: normal; }
 #gcydroykxd .gt_font_bold { font-weight: bold; }
 #gcydroykxd .gt_font_italic { font-style: italic; }
 #gcydroykxd .gt_super { font-size: 65%; }
 #gcydroykxd .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #gcydroykxd .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #gcydroykxd .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #gcydroykxd .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #gcydroykxd .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #gcydroykxd .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Decision layer vs coaches — 2025 season                         |           |
|-----------------------------------------------------------------|-----------|
| the model recommends going on 49% of 4th downs; teams go on 22% |           |
| check                                                           | value     |
| 4th downs with a recommendation                                 | 4,290.000 |
| model says GO                                                   | 2,122.000 |
| teams actually went                                             | 931.000   |
| went WHEN the model says go                                     | 0.383     |
| went when the model says kick                                   | 0.054     |
| coach–model agreement rate                                      | 0.667     |

&#10;</div>

## Coach-indexed decision calibration, 2021–2025

League-wide agreement hides the thing the decision surface is actually used to argue about, which is that coaches differ. Indexing by the coach on the sideline (from the schedule’s `home_coach` / `away_coach`, assigned to whichever side had the ball) turns one number into a distribution:

<div id="ojzpzcdsyu" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#ojzpzcdsyu table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#ojzpzcdsyu thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#ojzpzcdsyu p { margin: 0; padding: 0; }
 #ojzpzcdsyu .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #ojzpzcdsyu .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #ojzpzcdsyu .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #ojzpzcdsyu .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #ojzpzcdsyu .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #ojzpzcdsyu .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #ojzpzcdsyu .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #ojzpzcdsyu .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #ojzpzcdsyu .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #ojzpzcdsyu .gt_column_spanner_outer:first-child { padding-left: 0; }
 #ojzpzcdsyu .gt_column_spanner_outer:last-child { padding-right: 0; }
 #ojzpzcdsyu .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #ojzpzcdsyu .gt_spanner_row { border-bottom-style: hidden; }
 #ojzpzcdsyu .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #ojzpzcdsyu .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #ojzpzcdsyu .gt_from_md> :first-child { margin-top: 0; }
 #ojzpzcdsyu .gt_from_md> :last-child { margin-bottom: 0; }
 #ojzpzcdsyu .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #ojzpzcdsyu .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #ojzpzcdsyu .gt_indent_1 { text-indent: 5px; }
 #ojzpzcdsyu .gt_indent_2 { text-indent: calc(5px * 2); }
 #ojzpzcdsyu .gt_indent_3 { text-indent: calc(5px * 3); }
 #ojzpzcdsyu .gt_indent_4 { text-indent: calc(5px * 4); }
 #ojzpzcdsyu .gt_indent_5 { text-indent: calc(5px * 5); }
 #ojzpzcdsyu .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #ojzpzcdsyu .gt_row_group_first td { border-top-width: 2px; }
 #ojzpzcdsyu .gt_row_group_first th { border-top-width: 2px; }
 #ojzpzcdsyu .gt_striped { color: #333333; background-color: #F4F4F4; }
 #ojzpzcdsyu .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #ojzpzcdsyu .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #ojzpzcdsyu .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #ojzpzcdsyu .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #ojzpzcdsyu .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #ojzpzcdsyu .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #ojzpzcdsyu .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #ojzpzcdsyu .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #ojzpzcdsyu .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #ojzpzcdsyu .gt_left { text-align: left; }
 #ojzpzcdsyu .gt_center { text-align: center; }
 #ojzpzcdsyu .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #ojzpzcdsyu .gt_font_normal { font-weight: normal; }
 #ojzpzcdsyu .gt_font_bold { font-weight: bold; }
 #ojzpzcdsyu .gt_font_italic { font-style: italic; }
 #ojzpzcdsyu .gt_super { font-size: 65%; }
 #ojzpzcdsyu .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #ojzpzcdsyu .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #ojzpzcdsyu .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #ojzpzcdsyu .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #ojzpzcdsyu .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #ojzpzcdsyu .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Aggressiveness on 4th down by head coach — 2021–2025 |  |  |  |  |  |  |  |
|----|----|----|----|----|----|----|----|
| top 8 and bottom 8 of 42 coaches with \>=150 decisions; league go-rate when the model says go is 34.8% |  |  |  |  |  |  |  |
|  | Coach | Dec | Model go% | Actual go% | Go when told | Go when told to kick | WP pts left / dec |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/chi.png" height="26" /> | Ben Johnson | 154 | 54.5% | 26.6% | 46.4% | 2.9% | 0.597 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/det.png" height="26" /> | Dan Campbell | 659 | 53.6% | 28.5% | 46.2% | 8.2% | 0.471 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/ari.png" height="26" /> | Kliff Kingsbury | 270 | 50.7% | 26.7% | 44.5% | 8.3% | 0.395 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/cle.png" height="26" /> | Kevin Stefanski | 765 | 43.4% | 23.5% | 42.8% | 8.8% | 0.335 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500-dark/car.png" height="26" /> | Dave Canales | 279 | 52.0% | 25.8% | 42.8% | 7.5% | 0.398 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/atl.png" height="26" /> | Raheem Morris | 261 | 47.9% | 22.6% | 40.8% | 5.9% | 0.518 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/buf.png" height="26" /> | Sean McDermott | 591 | 48.7% | 21.7% | 40.6% | 3.6% | 0.451 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/wsh.png" height="26" /> | Dan Quinn | 255 | 55.3% | 25.1% | 40.4% | 6.1% | 0.433 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/sf.png" height="26" /> | Kyle Shanahan | 603 | 47.3% | 15.8% | 28.4% | 4.4% | 0.540 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/cin.png" height="26" /> | Zac Taylor | 649 | 48.4% | 14.6% | 27.7% | 2.4% | 0.620 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/den.png" height="26" /> | Sean Payton | 580 | 46.2% | 15.0% | 27.6% | 4.2% | 0.478 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/sea.png" height="26" /> | Mike Macdonald | 270 | 41.5% | 11.5% | 26.8% | 0.6% | 0.427 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/no.png" height="26" /> | Dennis Allen | 405 | 44.0% | 14.1% | 26.4% | 4.4% | 0.490 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/hou.png" height="26" /> | DeMeco Ryans | 477 | 39.8% | 13.2% | 25.8% | 4.9% | 0.454 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/lac.png" height="26" /> | Jim Harbaugh | 283 | 43.5% | 14.1% | 25.2% | 5.6% | 0.580 |
| <img src="https://a.espncdn.com/i/teamlogos/nfl/500/ne.png" height="26" /> | Bill Belichick | 411 | 45.0% | 14.1% | 24.9% | 5.3% | 0.537 |

&#10;</div>

Three things this makes visible that the league-wide number cannot:

- **The spread is large, and it survives sampling variation.** Go-rate-when-the- model-says-go runs from 25% to 46% across coaches — the most aggressive coach in the sample goes 1.9 times as often as the most conservative *in the same recommended situations*. A range of point estimates alone would not establish that, so the extremes carry Wilson 95% intervals: Ben Johnson 46.4% \[36.2%, 57.0%\] on n=84 versus Bill Belichick 24.9% \[19.2%, 31.6%\] on n=185 — disjoint, so the gap is not sampling noise. Separability is not the same question as magnitude, though, and the raw range overstates the magnitude. The `>=150` cut is on `decisions`, while the ranked rate is denominated in recommended-go plays — a median of 206 against 445 — so the cut never bounded the ranking’s noise. Splitting the between-coach variance into true and sampling parts puts reliability at 0.66, i.e. 34% of the visible spread is sampling error. Shrinking each coach toward the league rate by his own precision narrows the range from 21.6 pp to 15.5 pp and the “twice as often” ratio to 1.5×. **Both readings are true: the spread is real (Wilson) and smaller than it looks (shrinkage) — quote the shrunk range.** The *ordering* is durable: 0 coaches move five or more places under shrinkage.
- **Every coach is conservative relative to the model**, and this survives shrinkage — the most aggressive coach’s shrunk rate is 43.7%. Even the top of the table converts only half of the model’s go recommendations. The gap is systematic, not a handful of outliers, which is the honest reading: either coaches price in things the model cannot see (personnel, weather, injury, job security) or the model’s go branch is optimistic. This document cannot separate those two.
- **`model_go_rate` differs by coach too**, which is a *situation* effect, not a tendency one — a coach whose team trails often faces more go-recommended 4th downs. Read `go_when_should` (a rate *within* recommended situations), not `actual_go_rate`, when comparing coaches.

The WP column is deliberately the *per-decision* average rather than a season total, so a coach with 659 decisions is not penalised against one with 154 for merely having coached more games.

## Decision surface

`fd_model` is one input to nfl4th’s 4th-down EV comparison; the others are [`fg_model`](fg.md), [`two_pt_model`](two_pt.md), the [punt distribution](punt.md), and the [nfl4th home-WP](nfl4th_wp.md). Each option’s EV is computed by mapping its outcome distribution through the WP surface and picking the highest-WP action.

## Limitations

The label is recorded `yards_gained`, which can disagree with the official result on penalty/lateral plays — label noise at the tails. The gain window is clipped to \[−10, 65\]. It predicts a *yardage distribution*, not the binary decision; the decision EV is computed downstream.

**The recommendation is a point estimate with no interval, and the interval is wide.** Split-conformal prediction sets at 90% over the same 2014–2025 sample achieve 0.892 empirical coverage (CI \[0.876, 0.907\], clustered by game — the calibration is honest), but at that confidence **64.3% of go attempts are uncallable**: the prediction set contains both outcomes, so the model cannot distinguish convert from fail for roughly two thirds of the attempts it scores. Treat `fourth_down_recommendation` as a decision rule under uncertainty, not as a claim about what will happen on the play. This does not impugn the EV comparison — an EV rule is still correct on average when each individual call is uncertain — but it does bound how much weight a single flagged decision can carry.

## Provenance

| field | value |
|----|----|
| `model_type` | fd (fourth-down yards) |
| `objective` | multi:softprob (num_class=76) |
| `features` | 14 (era0..4 + see above) |
| `label` | yards_gained + 10 (clamped −10..65) |
| `training_seasons` | 1999–2025 without 2022, 2023 (167,257 plays) |
| `hyperparameters` | eta=0.01, max_depth=2, nrounds=1124 |
| `lineage` | nfl4th go-for-it model; R1 refit (`models/fourth_down/PREREG_fd_wp_refit_r1.md`) |
| `parity` | mean-gain corr 0.986 for the previous fit (informational; full-history vs nfl4th 2014–19) |
| `distribution` | `nfl_model_artifacts` release (`fd_model.ubj`, uploaded 2026-12-03T07:36:20Z, sha256 a14f3e1e71fb; download-on-demand); the previous fit stays frozen on `nfl_4th_down_models` |
| `rebuild this doc` | `scripts/render_model_docs.sh` (Quarto → GFM; `uv sync --group docs`) |

## Avenues for improvement & open issues

- **Resolved (2026-09-01, PR \#29):** *Coach-level tendencies* — decision calibration is now indexed by head coach (2021–2025, 42 coaches with \>=150 decisions). Go-rate within model-recommended situations spans 25%–50% against a 36% league rate, and every coach in the sample sits below the model.
- **Resolved (2026-09-01, PR \#29):** the decision table’s `go_wp_diff > 0` test was never satisfiable — the `*_wp_diff` columns are differences against the best option, so they are always `<= 0`. It now reads `fourth_down_recommendation`.
- **Whether the residual gap is coaches or the model** got narrower on one side (2026-09-02): “coaches price in unobservables” needs those unobservables to correlate with the go decision, and measured selection is on game state (−0.60 SD score differential) and barely on team quality (−0.13 SD) — a *situational* rule rather than a matchup read. That weakens, without eliminating, the unobservables story. It is still not settled here. Every coach being conservative relative to the surface is equally consistent with coaches pricing in unobservables and with the go branch being optimistic; separating them needs a holdout on realized outcomes, not more slicing.
- **Known issue:** the 76-class yards head shares the xYAC machinery — the multiclass pred_contribs 3-D gotcha applies to any explainability pass.
