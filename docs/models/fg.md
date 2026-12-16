# Field Goal (`fg_model`)


The field-goal model estimates the probability a placekick is **made**, given the kick distance and roof/era context. It powers the field-goal branch of the [nfl4th 4th-down decision](fourth_down.md): the EV of attempting a field goal is this make probability times three points. It is a Python **XGBoost** retrain of nfl4th’s FG model — which was originally an **mgcv GAM spline** — validated against the converted GAM grid.

This document is compiled: the make-probability curve is scored from the bundled booster at render time and overlaid on the latest published season’s **empirical** make rates, and the kicker leaderboard scores every 2025 attempt through the model to compute field goals over expected.

## Model features

**7 features** (`yardline_100`, `fg_roof`, era0..era4); one row per FG attempt (`play_type_nfl=='FIELD_GOAL'`, 1999–2025). The era one-hot replaces the old binary `fg_era` so the make-prob curve is era-aware across all kicking eras. The binary label is `sp` (field goal made).

| Feature | Type | What it encodes |
|----|----|----|
| `yardline_100` | numeric | Snap field position; kick distance is `yardline_100 + 17`. The dominant signal (**monotone ↓**). |
| `fg_roof` | binary | Outdoors (`roof=='outdoors'`) vs indoor/retractable. |
| `era0..4` | one-hot | Kicking era — the make curve has shifted outward era over era. |

## The model

**Algorithm.** XGBoost, `objective=binary:logistic`, shallow trees with a high `min_child_weight` (the make curve is smooth), **monotone constraint `−1` on `yardline_100`** (make probability must fall with distance). Replaces the original mgcv GAM spline.

**Evaluation.** Because the booster step-approximates a spline, parity is scoped to the **operating domain** (yardline×roof×era cells with ≥1 real attempt): **corr 0.9802** there (gate ≥0.98), **freq-weighted corr 0.9880**. Full-grid corr is lower by construction (0.9690) — the booster cannot reproduce the spline’s extrapolation into never-attempted cells; **max abs FG% diff 0.34**. See [Parity](parity.md).

These are **not** the same numbers as the `~0.97` in the oracle audit below, and the difference is definitional rather than a regression: this gated figure is `validate_fg` over the full history (1999–2025), the unweighted correlation over the attempted cells (the frequency-weighted one is reported beside it, not gated), against `fg_model_grid.parquet`; the audit below is also unweighted, but scoped to **2014–2025** (the only seasons this oracle covers), and joins on different attempted-cell keys against `fg_model_grid_nfl4th.csv`. Both are reported; only the first is gated.

## The make curve, against reality

<img src="fg_files/figure-commonmark/cell-4-output-1.png" width="420" height="300" alt="Model make probability vs empirical make rate by kick distance, 2025 attempts (era4, mixed roofs)." />

<div id="wcdcdechub" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#wcdcdechub table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#wcdcdechub thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#wcdcdechub p { margin: 0; padding: 0; }
 #wcdcdechub .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #wcdcdechub .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #wcdcdechub .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #wcdcdechub .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #wcdcdechub .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #wcdcdechub .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #wcdcdechub .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #wcdcdechub .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #wcdcdechub .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #wcdcdechub .gt_column_spanner_outer:first-child { padding-left: 0; }
 #wcdcdechub .gt_column_spanner_outer:last-child { padding-right: 0; }
 #wcdcdechub .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #wcdcdechub .gt_spanner_row { border-bottom-style: hidden; }
 #wcdcdechub .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #wcdcdechub .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #wcdcdechub .gt_from_md> :first-child { margin-top: 0; }
 #wcdcdechub .gt_from_md> :last-child { margin-bottom: 0; }
 #wcdcdechub .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #wcdcdechub .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #wcdcdechub .gt_indent_1 { text-indent: 5px; }
 #wcdcdechub .gt_indent_2 { text-indent: calc(5px * 2); }
 #wcdcdechub .gt_indent_3 { text-indent: calc(5px * 3); }
 #wcdcdechub .gt_indent_4 { text-indent: calc(5px * 4); }
 #wcdcdechub .gt_indent_5 { text-indent: calc(5px * 5); }
 #wcdcdechub .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #wcdcdechub .gt_row_group_first td { border-top-width: 2px; }
 #wcdcdechub .gt_row_group_first th { border-top-width: 2px; }
 #wcdcdechub .gt_striped { color: #333333; background-color: #F4F4F4; }
 #wcdcdechub .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #wcdcdechub .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #wcdcdechub .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #wcdcdechub .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #wcdcdechub .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #wcdcdechub .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #wcdcdechub .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #wcdcdechub .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #wcdcdechub .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #wcdcdechub .gt_left { text-align: left; }
 #wcdcdechub .gt_center { text-align: center; }
 #wcdcdechub .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #wcdcdechub .gt_font_normal { font-weight: normal; }
 #wcdcdechub .gt_font_bold { font-weight: bold; }
 #wcdcdechub .gt_font_italic { font-style: italic; }
 #wcdcdechub .gt_super { font-size: 65%; }
 #wcdcdechub .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #wcdcdechub .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #wcdcdechub .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #wcdcdechub .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #wcdcdechub .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #wcdcdechub .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Render-time FG evaluation — 2025 attempts scored by the bundled booster |  |
|----|----|
| scored with era4 + roof features; monotone-in-distance by constraint |  |
| metric | value |
| 2025 attempts | 1,140.0000 |
| make rate | 0.8561 |
| Brier (model) | 0.1117 |
| baseline Brier (constant) | 0.1232 |

&#10;</div>

## Results — field goals over expected, 2025

<div id="dzizmubwnx" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#dzizmubwnx table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#dzizmubwnx thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#dzizmubwnx p { margin: 0; padding: 0; }
 #dzizmubwnx .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #dzizmubwnx .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #dzizmubwnx .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #dzizmubwnx .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #dzizmubwnx .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #dzizmubwnx .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #dzizmubwnx .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #dzizmubwnx .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #dzizmubwnx .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #dzizmubwnx .gt_column_spanner_outer:first-child { padding-left: 0; }
 #dzizmubwnx .gt_column_spanner_outer:last-child { padding-right: 0; }
 #dzizmubwnx .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #dzizmubwnx .gt_spanner_row { border-bottom-style: hidden; }
 #dzizmubwnx .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #dzizmubwnx .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #dzizmubwnx .gt_from_md> :first-child { margin-top: 0; }
 #dzizmubwnx .gt_from_md> :last-child { margin-bottom: 0; }
 #dzizmubwnx .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #dzizmubwnx .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #dzizmubwnx .gt_indent_1 { text-indent: 5px; }
 #dzizmubwnx .gt_indent_2 { text-indent: calc(5px * 2); }
 #dzizmubwnx .gt_indent_3 { text-indent: calc(5px * 3); }
 #dzizmubwnx .gt_indent_4 { text-indent: calc(5px * 4); }
 #dzizmubwnx .gt_indent_5 { text-indent: calc(5px * 5); }
 #dzizmubwnx .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #dzizmubwnx .gt_row_group_first td { border-top-width: 2px; }
 #dzizmubwnx .gt_row_group_first th { border-top-width: 2px; }
 #dzizmubwnx .gt_striped { color: #333333; background-color: #F4F4F4; }
 #dzizmubwnx .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #dzizmubwnx .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #dzizmubwnx .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #dzizmubwnx .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #dzizmubwnx .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #dzizmubwnx .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #dzizmubwnx .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #dzizmubwnx .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #dzizmubwnx .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #dzizmubwnx .gt_left { text-align: left; }
 #dzizmubwnx .gt_center { text-align: center; }
 #dzizmubwnx .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #dzizmubwnx .gt_font_normal { font-weight: normal; }
 #dzizmubwnx .gt_font_bold { font-weight: bold; }
 #dzizmubwnx .gt_font_italic { font-style: italic; }
 #dzizmubwnx .gt_super { font-size: 65%; }
 #dzizmubwnx .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #dzizmubwnx .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #dzizmubwnx .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #dzizmubwnx .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #dzizmubwnx .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #dzizmubwnx .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Field goals over expected — 2025 (min 15 attempts) |  |  |  |  |  |  |
|----|----|----|----|----|----|----|
| made minus the model-expected makes on the same attempts; kicker identity is deliberately NOT a model feature, so this residual is the kicker |  |  |  |  |  |  |
|  | Kicker | Team | Att | Made | xMade | FGOE |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/l4rrfcuczjau7q02h2iz" height="40" /> | E.Pineiro | SF | 32 | 31.0 | 26.0 | 5.0 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/r1g0mqxqc23tmqmgdbwm" height="40" /> | W.Reichard | MIN | 35 | 33.0 | 28.7 | 4.3 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/qcfiv2cc7ky37yq9iklp" height="40" /> | N.Folk | NYJ | 29 | 28.0 | 23.9 | 4.1 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/nbrs7doetqydf2rzhjjl" height="40" /> | K.Fairbairn | HOU | 52 | 48.0 | 44.2 | 3.8 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/cpvujaqwscupzvbbx7oe" height="40" /> | E.McPherson | CIN | 28 | 25.0 | 21.7 | 3.3 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/ynyyootbeabm5sx4ejgt" height="40" /> | B.Aubrey | DAL | 42 | 36.0 | 33.0 | 3.0 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/gzvyb1u3dueikfy3otlq" height="40" /> | R.Patterson | MIA | 29 | 27.0 | 24.2 | 2.8 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/vd4nd1hoax82j7fi2bx0" height="40" /> | C.Dicker | LAC | 42 | 39.0 | 36.5 | 2.5 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/pfdod5cds77uznkotipk" height="40" /> | C.Little | JAX | 36 | 31.0 | 28.5 | 2.5 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/rnw5znsm0hrekqvztiog" height="40" /> | J.Myers | SEA | 56 | 49.0 | 46.7 | 2.3 |

&#10;</div>

## Where the 0.97 parity actually comes from

The FG model’s parity against the R oracle (attempted-cells corr ~0.97) is the lowest of the boosters, so this section localizes it rather than leaving it as a headline number. The oracle is the nfl4th `mgcv` GAM, scored over its own grid and committed at `models/oracles/fg_model_grid_nfl4th.csv` (provenance in that directory’s README); the booster is scored over the same grid here.

**Scope: 2014–2025.** The nfl4th GAM is fit on 2014+ and its grid carries a two-level era flag that this repo maps onto `era3`/`era4`, so a 1999–2013 attempt matches no grid cell. Comparing those seasons against this oracle would be comparing them against a model that never saw them; the booster-vs-reality section further down is the one that runs on all 27 published seasons.

<div id="qfjmblauqh" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#qfjmblauqh table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#qfjmblauqh thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#qfjmblauqh p { margin: 0; padding: 0; }
 #qfjmblauqh .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #qfjmblauqh .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #qfjmblauqh .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #qfjmblauqh .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #qfjmblauqh .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #qfjmblauqh .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #qfjmblauqh .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #qfjmblauqh .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #qfjmblauqh .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #qfjmblauqh .gt_column_spanner_outer:first-child { padding-left: 0; }
 #qfjmblauqh .gt_column_spanner_outer:last-child { padding-right: 0; }
 #qfjmblauqh .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #qfjmblauqh .gt_spanner_row { border-bottom-style: hidden; }
 #qfjmblauqh .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #qfjmblauqh .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #qfjmblauqh .gt_from_md> :first-child { margin-top: 0; }
 #qfjmblauqh .gt_from_md> :last-child { margin-bottom: 0; }
 #qfjmblauqh .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #qfjmblauqh .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #qfjmblauqh .gt_indent_1 { text-indent: 5px; }
 #qfjmblauqh .gt_indent_2 { text-indent: calc(5px * 2); }
 #qfjmblauqh .gt_indent_3 { text-indent: calc(5px * 3); }
 #qfjmblauqh .gt_indent_4 { text-indent: calc(5px * 4); }
 #qfjmblauqh .gt_indent_5 { text-indent: calc(5px * 5); }
 #qfjmblauqh .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #qfjmblauqh .gt_row_group_first td { border-top-width: 2px; }
 #qfjmblauqh .gt_row_group_first th { border-top-width: 2px; }
 #qfjmblauqh .gt_striped { color: #333333; background-color: #F4F4F4; }
 #qfjmblauqh .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #qfjmblauqh .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #qfjmblauqh .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #qfjmblauqh .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #qfjmblauqh .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #qfjmblauqh .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #qfjmblauqh .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #qfjmblauqh .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #qfjmblauqh .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #qfjmblauqh .gt_left { text-align: left; }
 #qfjmblauqh .gt_center { text-align: center; }
 #qfjmblauqh .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #qfjmblauqh .gt_font_normal { font-weight: normal; }
 #qfjmblauqh .gt_font_bold { font-weight: bold; }
 #qfjmblauqh .gt_font_italic { font-style: italic; }
 #qfjmblauqh .gt_super { font-size: 65%; }
 #qfjmblauqh .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #qfjmblauqh .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #qfjmblauqh .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #qfjmblauqh .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #qfjmblauqh .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #qfjmblauqh .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| FG parity vs the nfl4th GAM, by kick distance |  |  |  |  |  |
|----|----|----|----|----|----|
| attempted cells only; the disagreement is not spread across the range |  |  |  |  |  |
| Distance | Cells | Attempts | corr vs GAM | mean \|diff\| | max \|diff\| |
| under 30 | 48 | 3353 | 0.9610 | 0.0046 | 0.0113 |
| 30-39 | 40 | 3681 | 0.9503 | 0.0090 | 0.0282 |
| 40-49 | 40 | 3785 | 0.9541 | 0.0122 | 0.0407 |
| 50-59 | 40 | 1883 | 0.8637 | 0.0473 | 0.2947 |
| 60+ | 24 | 86 | 0.6793 | 0.1725 | 0.3466 |

&#10;</div>

**The residual is the long-distance tail, and nothing else.** Inside 50 yards — where 10,819 of the 12,788 attempted-cell attempts live — the two models agree to a mean absolute make-probability difference of 0.005–0.012. From 50 yards the agreement degrades (0.047), and past 60 it collapses (0.173 mean, 0.347 max) on **86 attempts across the 12 audited seasons**. That is the whole story of the headline number: the cells that carry the disagreement are the cells almost nobody kicks from, which is also why the frequency-weighted correlation (0.988) is so much higher than the unweighted one.

The mechanism is the one the model card already names, now measured: the GAM is a smooth spline that keeps extrapolating a graceful decline past the attempted domain, while the booster is a monotone step function with a `min_child_weight` floor, so it flattens where it has no data. Neither is “right” out there — the GAM’s long tail is an extrapolation too, not evidence.

Two candidate explanations that the data rules **out**:

<div id="zfzgubkixh" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#zfzgubkixh table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#zfzgubkixh thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#zfzgubkixh p { margin: 0; padding: 0; }
 #zfzgubkixh .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #zfzgubkixh .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #zfzgubkixh .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #zfzgubkixh .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #zfzgubkixh .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #zfzgubkixh .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #zfzgubkixh .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #zfzgubkixh .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #zfzgubkixh .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #zfzgubkixh .gt_column_spanner_outer:first-child { padding-left: 0; }
 #zfzgubkixh .gt_column_spanner_outer:last-child { padding-right: 0; }
 #zfzgubkixh .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #zfzgubkixh .gt_spanner_row { border-bottom-style: hidden; }
 #zfzgubkixh .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #zfzgubkixh .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #zfzgubkixh .gt_from_md> :first-child { margin-top: 0; }
 #zfzgubkixh .gt_from_md> :last-child { margin-bottom: 0; }
 #zfzgubkixh .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #zfzgubkixh .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #zfzgubkixh .gt_indent_1 { text-indent: 5px; }
 #zfzgubkixh .gt_indent_2 { text-indent: calc(5px * 2); }
 #zfzgubkixh .gt_indent_3 { text-indent: calc(5px * 3); }
 #zfzgubkixh .gt_indent_4 { text-indent: calc(5px * 4); }
 #zfzgubkixh .gt_indent_5 { text-indent: calc(5px * 5); }
 #zfzgubkixh .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #zfzgubkixh .gt_row_group_first td { border-top-width: 2px; }
 #zfzgubkixh .gt_row_group_first th { border-top-width: 2px; }
 #zfzgubkixh .gt_striped { color: #333333; background-color: #F4F4F4; }
 #zfzgubkixh .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #zfzgubkixh .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #zfzgubkixh .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #zfzgubkixh .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #zfzgubkixh .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #zfzgubkixh .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #zfzgubkixh .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #zfzgubkixh .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #zfzgubkixh .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #zfzgubkixh .gt_left { text-align: left; }
 #zfzgubkixh .gt_center { text-align: center; }
 #zfzgubkixh .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #zfzgubkixh .gt_font_normal { font-weight: normal; }
 #zfzgubkixh .gt_font_bold { font-weight: bold; }
 #zfzgubkixh .gt_font_italic { font-style: italic; }
 #zfzgubkixh .gt_super { font-size: 65%; }
 #zfzgubkixh .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #zfzgubkixh .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #zfzgubkixh .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #zfzgubkixh .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #zfzgubkixh .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #zfzgubkixh .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| The same parity, sliced by era mapping and by roof |  |  |  |  |
|----|----|----|----|----|
| neither slice separates -- the era-cell mapping is not the cause |  |  |  |  |
| Slice | Cells | Attempts | corr vs GAM | mean \|diff\| |
| era3 (2014-17, grid fg_era=0) | 92 | 4171 | 0.9724 | 0.0447 |
| era4 (2018+, grid fg_era=1) | 100 | 8617 | 0.9731 | 0.0299 |
| indoor / retractable | 94 | 3903 | 0.9635 | 0.0438 |
| outdoors | 98 | 8885 | 0.9840 | 0.0305 |

&#10;</div>

The era-cell mapping (the grid’s two-level `fg_era` is projected onto era3/era4) is a natural suspect and it is not the cause — both era slices land at the same correlation. Roof is a weak effect in the same direction as sample size.

**Against reality, rather than against the GAM, the booster is well calibrated** — which is the reading that matters for a model in production:

<div id="cvtdopabsy" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#cvtdopabsy table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#cvtdopabsy thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#cvtdopabsy p { margin: 0; padding: 0; }
 #cvtdopabsy .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #cvtdopabsy .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #cvtdopabsy .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #cvtdopabsy .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #cvtdopabsy .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #cvtdopabsy .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #cvtdopabsy .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #cvtdopabsy .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #cvtdopabsy .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #cvtdopabsy .gt_column_spanner_outer:first-child { padding-left: 0; }
 #cvtdopabsy .gt_column_spanner_outer:last-child { padding-right: 0; }
 #cvtdopabsy .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #cvtdopabsy .gt_spanner_row { border-bottom-style: hidden; }
 #cvtdopabsy .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #cvtdopabsy .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #cvtdopabsy .gt_from_md> :first-child { margin-top: 0; }
 #cvtdopabsy .gt_from_md> :last-child { margin-bottom: 0; }
 #cvtdopabsy .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #cvtdopabsy .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #cvtdopabsy .gt_indent_1 { text-indent: 5px; }
 #cvtdopabsy .gt_indent_2 { text-indent: calc(5px * 2); }
 #cvtdopabsy .gt_indent_3 { text-indent: calc(5px * 3); }
 #cvtdopabsy .gt_indent_4 { text-indent: calc(5px * 4); }
 #cvtdopabsy .gt_indent_5 { text-indent: calc(5px * 5); }
 #cvtdopabsy .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #cvtdopabsy .gt_row_group_first td { border-top-width: 2px; }
 #cvtdopabsy .gt_row_group_first th { border-top-width: 2px; }
 #cvtdopabsy .gt_striped { color: #333333; background-color: #F4F4F4; }
 #cvtdopabsy .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #cvtdopabsy .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #cvtdopabsy .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #cvtdopabsy .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #cvtdopabsy .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #cvtdopabsy .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #cvtdopabsy .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #cvtdopabsy .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #cvtdopabsy .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #cvtdopabsy .gt_left { text-align: left; }
 #cvtdopabsy .gt_center { text-align: center; }
 #cvtdopabsy .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #cvtdopabsy .gt_font_normal { font-weight: normal; }
 #cvtdopabsy .gt_font_bold { font-weight: bold; }
 #cvtdopabsy .gt_font_italic { font-style: italic; }
 #cvtdopabsy .gt_super { font-size: 65%; }
 #cvtdopabsy .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #cvtdopabsy .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #cvtdopabsy .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #cvtdopabsy .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #cvtdopabsy .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #cvtdopabsy .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Model vs realized make rate by playing surface, 1999–2025 |  |  |  |  |
|----|----|----|----|----|
| surface is NOT a model feature; a large bias here would be a real gap |  |  |  |  |
| Surface | Attempts | Empirical | Model | Bias |
| grass | 15653 | 0.8174 | 0.8205 | 0.0030 |
| fieldturf | 6800 | 0.8426 | 0.8410 | −0.0016 |
| astroturf | 1894 | 0.8163 | 0.8198 | 0.0035 |
| sportturf | 1325 | 0.8483 | 0.8455 | −0.0028 |
| matrixturf | 869 | 0.8826 | 0.8581 | −0.0245 |
| astroplay | 462 | 0.8182 | 0.8235 | 0.0054 |
| a_turf | 390 | 0.8436 | 0.8508 | 0.0072 |
| dessograss | 201 | 0.8159 | 0.8339 | 0.0180 |

&#10;</div>

Every surface with a usable sample sits within 0.025 of its realized make rate, and most within 0.01. Per-season bias behaves the same way (mostly under 0.02). **So the honest verdict on the 0.97: it is a disagreement between two functional forms in a region neither has data for, not a defect in the shipped model.** It should not be “fixed” by chasing the GAM into the extrapolated tail.

## Weather and altitude: measured, not modelled

The card lists weather as an absent feature. Here is what it is worth, as a residual analysis on outdoor attempts (the schedule carries `temp` and `wind`):

<div id="brysykjnuf" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#brysykjnuf table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#brysykjnuf thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#brysykjnuf p { margin: 0; padding: 0; }
 #brysykjnuf .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #brysykjnuf .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #brysykjnuf .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #brysykjnuf .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #brysykjnuf .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #brysykjnuf .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #brysykjnuf .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #brysykjnuf .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #brysykjnuf .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #brysykjnuf .gt_column_spanner_outer:first-child { padding-left: 0; }
 #brysykjnuf .gt_column_spanner_outer:last-child { padding-right: 0; }
 #brysykjnuf .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #brysykjnuf .gt_spanner_row { border-bottom-style: hidden; }
 #brysykjnuf .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #brysykjnuf .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #brysykjnuf .gt_from_md> :first-child { margin-top: 0; }
 #brysykjnuf .gt_from_md> :last-child { margin-bottom: 0; }
 #brysykjnuf .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #brysykjnuf .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #brysykjnuf .gt_indent_1 { text-indent: 5px; }
 #brysykjnuf .gt_indent_2 { text-indent: calc(5px * 2); }
 #brysykjnuf .gt_indent_3 { text-indent: calc(5px * 3); }
 #brysykjnuf .gt_indent_4 { text-indent: calc(5px * 4); }
 #brysykjnuf .gt_indent_5 { text-indent: calc(5px * 5); }
 #brysykjnuf .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #brysykjnuf .gt_row_group_first td { border-top-width: 2px; }
 #brysykjnuf .gt_row_group_first th { border-top-width: 2px; }
 #brysykjnuf .gt_striped { color: #333333; background-color: #F4F4F4; }
 #brysykjnuf .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #brysykjnuf .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #brysykjnuf .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #brysykjnuf .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #brysykjnuf .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #brysykjnuf .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #brysykjnuf .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #brysykjnuf .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #brysykjnuf .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #brysykjnuf .gt_left { text-align: left; }
 #brysykjnuf .gt_center { text-align: center; }
 #brysykjnuf .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #brysykjnuf .gt_font_normal { font-weight: normal; }
 #brysykjnuf .gt_font_bold { font-weight: bold; }
 #brysykjnuf .gt_font_italic { font-style: italic; }
 #brysykjnuf .gt_super { font-size: 65%; }
 #brysykjnuf .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #brysykjnuf .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #brysykjnuf .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #brysykjnuf .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #brysykjnuf .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #brysykjnuf .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| FG residual by wind and temperature — 19,673 outdoor attempts |  |  |  |  |  |
|----|----|----|----|----|----|
| residual = made - model; a monotone gradient is unmodelled signal |  |  |  |  |  |
| Variable | Bucket | Attempts | Empirical | Model | Mean residual |
| wind (mph) | \[-inf, 5) | 3985 | 0.8442 | 0.8226 | 0.0216 |
| wind (mph) | \[5, 10) | 8641 | 0.8191 | 0.8182 | 0.0009 |
| wind (mph) | \[10, 15) | 4550 | 0.8101 | 0.8205 | −0.0104 |
| wind (mph) | \[15, 20) | 1809 | 0.8021 | 0.8237 | −0.0216 |
| wind (mph) | \[20, inf) | 688 | 0.8038 | 0.8299 | −0.0261 |
| temp (F) | \[-inf, 32) | 1201 | 0.8018 | 0.8407 | −0.0389 |
| temp (F) | \[32, 50) | 4691 | 0.8145 | 0.8313 | −0.0168 |
| temp (F) | \[50, 70) | 8276 | 0.8221 | 0.8177 | 0.0044 |
| temp (F) | \[70, inf) | 5505 | 0.8254 | 0.8112 | 0.0142 |

&#10;</div>

Both gradients are material: kicks in under 5 mph beat the model by **+2.2 points of make probability** and kicks in 20+ mph by **-2.6**, a 4.8-point spread the model currently attributes to nothing. Temperature runs the same way (**-3.9** below freezing to **+1.4** above 70°F), though wind and cold co-occur, so these are not independent effects — a joint fit would split less signal between them than the two tables suggest separately.

<div id="gghzlxqbvf" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#gghzlxqbvf table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#gghzlxqbvf thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#gghzlxqbvf p { margin: 0; padding: 0; }
 #gghzlxqbvf .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #gghzlxqbvf .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #gghzlxqbvf .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #gghzlxqbvf .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #gghzlxqbvf .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #gghzlxqbvf .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #gghzlxqbvf .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #gghzlxqbvf .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #gghzlxqbvf .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #gghzlxqbvf .gt_column_spanner_outer:first-child { padding-left: 0; }
 #gghzlxqbvf .gt_column_spanner_outer:last-child { padding-right: 0; }
 #gghzlxqbvf .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #gghzlxqbvf .gt_spanner_row { border-bottom-style: hidden; }
 #gghzlxqbvf .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #gghzlxqbvf .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #gghzlxqbvf .gt_from_md> :first-child { margin-top: 0; }
 #gghzlxqbvf .gt_from_md> :last-child { margin-bottom: 0; }
 #gghzlxqbvf .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #gghzlxqbvf .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #gghzlxqbvf .gt_indent_1 { text-indent: 5px; }
 #gghzlxqbvf .gt_indent_2 { text-indent: calc(5px * 2); }
 #gghzlxqbvf .gt_indent_3 { text-indent: calc(5px * 3); }
 #gghzlxqbvf .gt_indent_4 { text-indent: calc(5px * 4); }
 #gghzlxqbvf .gt_indent_5 { text-indent: calc(5px * 5); }
 #gghzlxqbvf .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #gghzlxqbvf .gt_row_group_first td { border-top-width: 2px; }
 #gghzlxqbvf .gt_row_group_first th { border-top-width: 2px; }
 #gghzlxqbvf .gt_striped { color: #333333; background-color: #F4F4F4; }
 #gghzlxqbvf .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #gghzlxqbvf .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #gghzlxqbvf .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #gghzlxqbvf .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #gghzlxqbvf .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #gghzlxqbvf .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #gghzlxqbvf .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #gghzlxqbvf .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #gghzlxqbvf .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #gghzlxqbvf .gt_left { text-align: left; }
 #gghzlxqbvf .gt_center { text-align: center; }
 #gghzlxqbvf .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #gghzlxqbvf .gt_font_normal { font-weight: normal; }
 #gghzlxqbvf .gt_font_bold { font-weight: bold; }
 #gghzlxqbvf .gt_font_italic { font-style: italic; }
 #gghzlxqbvf .gt_super { font-size: 65%; }
 #gghzlxqbvf .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #gghzlxqbvf .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #gghzlxqbvf .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #gghzlxqbvf .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #gghzlxqbvf .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #gghzlxqbvf .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Altitude, by the crudest possible proxy: is the game in Denver? |  |  |  |
|----|----|----|----|
| Denver kicks beat the model despite being LONGER on average |  |  |  |
| Denver | Attempts | Mean residual | Mean distance (yd) |
| False | 19338 | −0.0015 | 36.1455 |
| True | 851 | 0.0358 | 37.4947 |

&#10;</div>

Denver attempts beat the model by **+3.6 points** while being **1.3 yards longer** on average — the sign and magnitude thin air predicts. This is a proxy, not an altitude feature: a real one needs a stadium-elevation table, which does not exist in the nflverse schedule. **The source to use is the USGS Elevation Point Query Service** (`https://epqs.nationalmap.gov/v1/json?x=<lon>&y=<lat>`; free, no key, US-only, which covers every NFL venue except the international games) keyed by stadium coordinates, committed as a ~40-row `stadium_id -> elevation_m` lookup. That table is the missing input; nothing else blocks the feature.

None of this is a retrain — it is a measurement of what a retrain would have to gain. Adding `wind`, `temp` and elevation to a model whose only real feature is distance is a materially different model, and it inherits a new dependency (schedule weather is missing or wrong for some older games), so it belongs in a gated retrain rather than in this document.

## Limitations

Distance is everything plus a coarse roof/era shift — **no kicker identity, wind, or weather**, and the section above quantifies what the last two cost. The step-function booster does not extrapolate the smooth GAM tail past the attempted domain, so very long / never-attempted cells should be read with caution (this is the freq-weighted vs full-grid corr gap). The render-time scoring above pins era4 for the 2025 attempts it scores, which is exact for 2018+.

## Provenance

| field | value |
|----|----|
| `model_type` | fg |
| `objective` | binary:logistic (monotone yardline ↓) |
| `features` | yardline_100, fg_roof, era0..4 |
| `label` | sp (FG made) |
| `training_seasons` | 1999–2025 (23,919 attempts) |
| `lineage` | nfl4th field-goal model (was mgcv GAM) |
| `parity` | gated: operating-domain corr **0.9802** (≥0.98), freq-wt 0.9880 — `validate_fg`, full history 1999–2025, grid `fg_model_grid.parquet`. Informational: attempted-cells corr 0.971 · freq-wt 0.986 — unweighted **2014–2025** audit against `fg_model_grid_nfl4th.csv` (different scope, keys and grid; not a gate) |
| `distribution` | bundled in sportsdataverse |
| `rebuild this doc` | `scripts/render_model_docs.sh` (Quarto → GFM; `uv sync --group docs`) |

## Avenues for improvement & open issues

- **Resolved (2026-09-01, PR \#29):** *the 0.97 parity audit.* The residual is the long-distance tail and nothing else: corr vs the GAM is 0.961 under 30 yards, 0.950 at 30-39, 0.954 at 40-49, 0.864 at 50-59 and 0.679 at 60+ (86 attempts in the 12 audited seasons). Era mapping and roof do not separate. Against reality the booster is well calibrated (per-surface bias \<= 0.025), so the number is a functional-form disagreement in a region neither model has data for – an honest residual, not a defect to chase.
- **Resolved (2026-09-01, PR \#29):** *weather measured.* Wind and temperature carry unmodelled residual gradients (on 2026-09-01: +2.5 to -3.1 points of make probability across wind buckets; -4.2 to +1.2 across temperature; Denver kicks beat the model by 3.1 points while being 1.2 yards longer). The current values are in the weather section above.
- **Altitude still needs a source**, named in the card: a stadium-elevation lookup from the USGS Elevation Point Query Service keyed by venue coordinates. Until that ~40-row table is committed, “altitude” is a Denver dummy.
- **Kicker aging** remains unexamined; kicker identity is deliberately the FGOE residual, which is the leaderboard’s point.
- **Known issue:** wind and cold co-occur, so the two weather tables above double-count shared signal – a joint fit would attribute less to each.
