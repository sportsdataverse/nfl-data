# nfl4th Decision WP (`wp_model`)


The nfl4th decision WP is a **home-perspective** win-probability model
used to value 4th-down options: each candidate outcome
([go](fourth_down.md) / [FG](fg.md) / [punt](punt.md) /
[2-pt](two_pt.md)) is mapped to a resulting game state and scored by
this model, and the highest-WP action is recommended. It is a Python
refit of the WP model nfl4th applies for 4th-down decisions, validated
against nfl4th’s own booster.

> [!IMPORTANT]
>
> ### This is **not** the core WP suite
>
> The [core WP models](wp_spread.md) are **possession-team** WP (the
> nflfastR `wp` / `vegas_wp` surface). This is nfl4th’s **home-team**
> 11-feature WP, whose contract comes from nfl4th’s decision-WP model.
> The home-perspective transforms are ported verbatim. The two serve
> different layers — don’t cross-wire them.

This document is compiled: the importance table reads the released
booster and the decision-impact section reads the published season’s
decision columns — the surfaces this model’s scores produce — at render
time.

## Model features

**11 features**, home perspective. The label is whether the home team
won.

| Feature | What it encodes |
|----|----|
| `home_receive_2h_ko` | Home team receives the second-half kickoff. |
| `spread_time` | `home_spread · exp(−4 · elapsed_share)` — time-decayed line. |
| `home_posteam` | Home team is on offense. |
| `half_seconds_remaining` / `game_seconds_remaining` | Clock. |
| `Diff_Time_Ratio` | Score differential scaled by time. |
| `home_score_differential` | Home score margin. |
| `home_ep` | Home-perspective expected points (links to the EP model). |
| `ydstogo` | Yards to go. |
| `home_yardline_100` | Home-perspective field position. |
| `home_timeouts_remaining` | Home timeouts left. |

## The model

**Algorithm.** XGBoost, `objective=binary:logistic`, `eta=0.025`,
`max_depth=5`, `gamma=1`, `subsample/colsample=0.8`, **500 rounds** (a
500–2000 sweep all clears 0.99; corr-vs-oracle peaks at 500), on **CPU
only**.

**Data.** nflverse play-by-play cut to the shape of nfl4th’s calibration
frame (regular season, a down, its six play types, the winner from
`result`; `refit_gate.wp_rows`), every season from 1999 to 2025 except
the 2022–2023 holdout: 936,740 plays. nfl-data#110 fit this booster
(sha256 912dacb9d8c1) and gated it against the previous fit on the 2026
games (`wp_refit_r2.gate.json`). Stage 10 (`nfl_model_10_wp`) now fits
the same recipe; on the recorded run its booster was this booster, byte
for byte (`models/fourth_down/wp_stage10_rebuild.json`).

**Evaluation.** P(win) corr against nfl4th’s own booster on the
2022–2023 holdout: **0.9955** pooled, 0.9952 in 2022 and 0.9959 in 2023.
The floor, 0.99, is the worst season rounded down to 0.01, and each
season must clear it. Correlation ignores scale, so each season’s mean
\|gap\| and mean gap to that booster are gated too, at 0.03 and 0.02
(the worst season, rounded up to 0.01). See [Parity](parity.md).

**Why CPU only.** Fit on one season (2024) on CPU and on a GPU (NVIDIA
GeForce RTX 3090) (`hist` on both), the two boosters’ P(win) differ by
up to 0.144 (mean 0.0112): a GPU fit is a different booster. A full fit
takes seconds on CPU, so the trainer refuses any other device.

## Feature importance

<div id="woqqtkllmm" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#woqqtkllmm table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#woqqtkllmm thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#woqqtkllmm p { margin: 0; padding: 0; }
 #woqqtkllmm .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #woqqtkllmm .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #woqqtkllmm .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #woqqtkllmm .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #woqqtkllmm .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #woqqtkllmm .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #woqqtkllmm .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #woqqtkllmm .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #woqqtkllmm .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #woqqtkllmm .gt_column_spanner_outer:first-child { padding-left: 0; }
 #woqqtkllmm .gt_column_spanner_outer:last-child { padding-right: 0; }
 #woqqtkllmm .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #woqqtkllmm .gt_spanner_row { border-bottom-style: hidden; }
 #woqqtkllmm .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #woqqtkllmm .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #woqqtkllmm .gt_from_md> :first-child { margin-top: 0; }
 #woqqtkllmm .gt_from_md> :last-child { margin-bottom: 0; }
 #woqqtkllmm .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #woqqtkllmm .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #woqqtkllmm .gt_indent_1 { text-indent: 5px; }
 #woqqtkllmm .gt_indent_2 { text-indent: calc(5px * 2); }
 #woqqtkllmm .gt_indent_3 { text-indent: calc(5px * 3); }
 #woqqtkllmm .gt_indent_4 { text-indent: calc(5px * 4); }
 #woqqtkllmm .gt_indent_5 { text-indent: calc(5px * 5); }
 #woqqtkllmm .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #woqqtkllmm .gt_row_group_first td { border-top-width: 2px; }
 #woqqtkllmm .gt_row_group_first th { border-top-width: 2px; }
 #woqqtkllmm .gt_striped { color: #333333; background-color: #F4F4F4; }
 #woqqtkllmm .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #woqqtkllmm .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #woqqtkllmm .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #woqqtkllmm .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #woqqtkllmm .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #woqqtkllmm .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #woqqtkllmm .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #woqqtkllmm .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #woqqtkllmm .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #woqqtkllmm .gt_left { text-align: left; }
 #woqqtkllmm .gt_center { text-align: center; }
 #woqqtkllmm .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #woqqtkllmm .gt_font_normal { font-weight: normal; }
 #woqqtkllmm .gt_font_bold { font-weight: bold; }
 #woqqtkllmm .gt_font_italic { font-style: italic; }
 #woqqtkllmm .gt_super { font-size: 65%; }
 #woqqtkllmm .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #woqqtkllmm .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #woqqtkllmm .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #woqqtkllmm .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #woqqtkllmm .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #woqqtkllmm .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Features by gain — released decision-WP booster (nfl_model_artifacts) |  |
|----|----|
| feature | gain |
| home_score_differential | 1,390.2 |
| Diff_Time_Ratio | 1,107.2 |
| spread_time | 459.9 |
| home_posteam | 206.1 |
| home_ep | 152.4 |
| game_seconds_remaining | 80.3 |
| home_receive_2h_ko | 56.9 |
| home_yardline_100 | 46.5 |
| half_seconds_remaining | 27.8 |
| home_timeouts_remaining | 26.1 |
| ydstogo | 7.6 |

&#10;</div>

## What its scores decide — 2025 season

The published pbp carries the decision layer’s outputs — per-option WP
deltas scored by this model. Their distribution is the model’s footprint
on the season:

<img src="nfl4th_wp_files/figure-commonmark/cell-4-output-1.png"
width="420" height="300"
alt="Distribution of the go-vs-best-alternative WP delta on 2025 4th downs — mass near zero means most 4th downs are genuinely close calls." />

<div id="skabqmuase" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#skabqmuase table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#skabqmuase thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#skabqmuase p { margin: 0; padding: 0; }
 #skabqmuase .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #skabqmuase .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #skabqmuase .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #skabqmuase .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #skabqmuase .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #skabqmuase .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #skabqmuase .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #skabqmuase .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #skabqmuase .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #skabqmuase .gt_column_spanner_outer:first-child { padding-left: 0; }
 #skabqmuase .gt_column_spanner_outer:last-child { padding-right: 0; }
 #skabqmuase .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #skabqmuase .gt_spanner_row { border-bottom-style: hidden; }
 #skabqmuase .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #skabqmuase .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #skabqmuase .gt_from_md> :first-child { margin-top: 0; }
 #skabqmuase .gt_from_md> :last-child { margin-bottom: 0; }
 #skabqmuase .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #skabqmuase .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #skabqmuase .gt_indent_1 { text-indent: 5px; }
 #skabqmuase .gt_indent_2 { text-indent: calc(5px * 2); }
 #skabqmuase .gt_indent_3 { text-indent: calc(5px * 3); }
 #skabqmuase .gt_indent_4 { text-indent: calc(5px * 4); }
 #skabqmuase .gt_indent_5 { text-indent: calc(5px * 5); }
 #skabqmuase .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #skabqmuase .gt_row_group_first td { border-top-width: 2px; }
 #skabqmuase .gt_row_group_first th { border-top-width: 2px; }
 #skabqmuase .gt_striped { color: #333333; background-color: #F4F4F4; }
 #skabqmuase .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #skabqmuase .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #skabqmuase .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #skabqmuase .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #skabqmuase .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #skabqmuase .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #skabqmuase .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #skabqmuase .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #skabqmuase .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #skabqmuase .gt_left { text-align: left; }
 #skabqmuase .gt_center { text-align: center; }
 #skabqmuase .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #skabqmuase .gt_font_normal { font-weight: normal; }
 #skabqmuase .gt_font_bold { font-weight: bold; }
 #skabqmuase .gt_font_italic { font-style: italic; }
 #skabqmuase .gt_super { font-size: 65%; }
 #skabqmuase .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #skabqmuase .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #skabqmuase .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #skabqmuase .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #skabqmuase .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #skabqmuase .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| High-leverage GO situations — 2025 |  |
|----|----|
| the classic nfl4th finding: coaches still leave WP on the table in clear-go spots |  |
| check | value |
| 4th downs where GO is worth \> 3 pts of WP | 0.000 |
| of those, teams actually went | 0.000 |
| conversion rate when they went | <na> |

&#10;</div>

## Limitations

It is the **decision-layer** WP, tuned to reproduce nfl4th’s
recommendations, not a general-purpose live WP feed — for that use the
[core WP](wp_spread.md). It inherits the home-perspective framing and
the EP model’s drift through `home_ep`.

## Provenance

| field | value |
|----|----|
| `model_type` | wp (nfl4th home-perspective) |
| `objective` | binary:logistic |
| `features` | 11 (home perspective) |
| `label` | home team won |
| `hyperparameters` | eta=0.025, max_depth=5, nrounds=500 |
| `training data` | nflverse pbp 1999–2025 without 2022–2023, `refit_gate.wp_rows` |
| `trained by` | stage 10 (`nfl_model_10_wp` → `decision_models.pipeline.fit_wp`), CPU only |
| `lineage` | nfl4th decision-WP model; nfl-data#110 (R1 fit, R2 gate) |
| `parity` | P(win) corr vs nfl4th’s booster, each holdout season ≥ `validate.WP_PARITY_FLOOR` |
| `distribution` | `nfl_model_artifacts` release (`wp_model.ubj`); the earlier `cal_data` fit stays frozen on `nfl_4th_down_models` |
| `rebuild this doc` | `scripts/render_model_docs.sh` (Quarto → GFM; `uv sync --group docs`) |

## Avenues for improvement & open issues

- **Unify with the main WP family** — the nfl4th contract keeps a
  separate home-perspective model; folding it into the spread family
  would remove a dual-maintenance surface.
- **Resolved (2026-12-15) — the training frame:** stage 10 and
  `train-all` no longer read the frozen `cal_data.rds` (its rows span
  1999–2019). Both fit nfl-data#110’s nflverse frame through 2025, and
  the P(win) floor was re-derived from the observed per-season values
  (it stays 0.99).
- **`home_ep` comes from nflverse’s `ep`.** The frame reads the `ep`
  nflverse publishes, so an upstream EP change (nflfastR \#618) reaches
  this model’s training rows; check `rebuild.matches_shipped` in the
  record after a rebuild.
