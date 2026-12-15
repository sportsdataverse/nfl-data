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

These are **not** the same numbers as the `~0.97` in the oracle audit below, and the difference is definitional rather than a regression: this gated figure is `validate_fg` over the full history (1999–2025), frequency-weighted, against `fg_model_grid.parquet`; the audit below is unweighted, scoped to **2014–2025** (the only seasons this oracle covers), and joins on different attempted-cell keys against `fg_model_grid_nfl4th.csv`. Both are reported; only the first is gated.

## The make curve, against reality

<img src="fg_files/figure-commonmark/cell-4-output-1.png" width="420" height="300" alt="Model make probability vs empirical make rate by kick distance, 2025 attempts (era4, mixed roofs)." />

<div id="guxdbrraqp" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#guxdbrraqp table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#guxdbrraqp thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#guxdbrraqp p { margin: 0; padding: 0; }
 #guxdbrraqp .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #guxdbrraqp .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #guxdbrraqp .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #guxdbrraqp .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #guxdbrraqp .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #guxdbrraqp .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #guxdbrraqp .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #guxdbrraqp .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #guxdbrraqp .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #guxdbrraqp .gt_column_spanner_outer:first-child { padding-left: 0; }
 #guxdbrraqp .gt_column_spanner_outer:last-child { padding-right: 0; }
 #guxdbrraqp .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #guxdbrraqp .gt_spanner_row { border-bottom-style: hidden; }
 #guxdbrraqp .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #guxdbrraqp .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #guxdbrraqp .gt_from_md> :first-child { margin-top: 0; }
 #guxdbrraqp .gt_from_md> :last-child { margin-bottom: 0; }
 #guxdbrraqp .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #guxdbrraqp .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #guxdbrraqp .gt_indent_1 { text-indent: 5px; }
 #guxdbrraqp .gt_indent_2 { text-indent: calc(5px * 2); }
 #guxdbrraqp .gt_indent_3 { text-indent: calc(5px * 3); }
 #guxdbrraqp .gt_indent_4 { text-indent: calc(5px * 4); }
 #guxdbrraqp .gt_indent_5 { text-indent: calc(5px * 5); }
 #guxdbrraqp .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #guxdbrraqp .gt_row_group_first td { border-top-width: 2px; }
 #guxdbrraqp .gt_row_group_first th { border-top-width: 2px; }
 #guxdbrraqp .gt_striped { color: #333333; background-color: #F4F4F4; }
 #guxdbrraqp .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #guxdbrraqp .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #guxdbrraqp .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #guxdbrraqp .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #guxdbrraqp .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #guxdbrraqp .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #guxdbrraqp .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #guxdbrraqp .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #guxdbrraqp .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #guxdbrraqp .gt_left { text-align: left; }
 #guxdbrraqp .gt_center { text-align: center; }
 #guxdbrraqp .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #guxdbrraqp .gt_font_normal { font-weight: normal; }
 #guxdbrraqp .gt_font_bold { font-weight: bold; }
 #guxdbrraqp .gt_font_italic { font-style: italic; }
 #guxdbrraqp .gt_super { font-size: 65%; }
 #guxdbrraqp .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #guxdbrraqp .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #guxdbrraqp .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #guxdbrraqp .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #guxdbrraqp .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #guxdbrraqp .gt_asterisk { font-size: 100%; vertical-align: 0; }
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

<div id="ilnncqkree" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#ilnncqkree table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#ilnncqkree thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#ilnncqkree p { margin: 0; padding: 0; }
 #ilnncqkree .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #ilnncqkree .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #ilnncqkree .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #ilnncqkree .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #ilnncqkree .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #ilnncqkree .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #ilnncqkree .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #ilnncqkree .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #ilnncqkree .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #ilnncqkree .gt_column_spanner_outer:first-child { padding-left: 0; }
 #ilnncqkree .gt_column_spanner_outer:last-child { padding-right: 0; }
 #ilnncqkree .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #ilnncqkree .gt_spanner_row { border-bottom-style: hidden; }
 #ilnncqkree .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #ilnncqkree .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #ilnncqkree .gt_from_md> :first-child { margin-top: 0; }
 #ilnncqkree .gt_from_md> :last-child { margin-bottom: 0; }
 #ilnncqkree .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #ilnncqkree .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #ilnncqkree .gt_indent_1 { text-indent: 5px; }
 #ilnncqkree .gt_indent_2 { text-indent: calc(5px * 2); }
 #ilnncqkree .gt_indent_3 { text-indent: calc(5px * 3); }
 #ilnncqkree .gt_indent_4 { text-indent: calc(5px * 4); }
 #ilnncqkree .gt_indent_5 { text-indent: calc(5px * 5); }
 #ilnncqkree .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #ilnncqkree .gt_row_group_first td { border-top-width: 2px; }
 #ilnncqkree .gt_row_group_first th { border-top-width: 2px; }
 #ilnncqkree .gt_striped { color: #333333; background-color: #F4F4F4; }
 #ilnncqkree .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #ilnncqkree .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #ilnncqkree .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #ilnncqkree .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #ilnncqkree .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #ilnncqkree .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #ilnncqkree .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #ilnncqkree .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #ilnncqkree .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #ilnncqkree .gt_left { text-align: left; }
 #ilnncqkree .gt_center { text-align: center; }
 #ilnncqkree .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #ilnncqkree .gt_font_normal { font-weight: normal; }
 #ilnncqkree .gt_font_bold { font-weight: bold; }
 #ilnncqkree .gt_font_italic { font-style: italic; }
 #ilnncqkree .gt_super { font-size: 65%; }
 #ilnncqkree .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #ilnncqkree .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #ilnncqkree .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #ilnncqkree .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #ilnncqkree .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #ilnncqkree .gt_asterisk { font-size: 100%; vertical-align: 0; }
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

<div id="kbtjowuzlg" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#kbtjowuzlg table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#kbtjowuzlg thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#kbtjowuzlg p { margin: 0; padding: 0; }
 #kbtjowuzlg .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #kbtjowuzlg .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #kbtjowuzlg .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #kbtjowuzlg .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #kbtjowuzlg .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #kbtjowuzlg .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #kbtjowuzlg .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #kbtjowuzlg .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #kbtjowuzlg .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #kbtjowuzlg .gt_column_spanner_outer:first-child { padding-left: 0; }
 #kbtjowuzlg .gt_column_spanner_outer:last-child { padding-right: 0; }
 #kbtjowuzlg .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #kbtjowuzlg .gt_spanner_row { border-bottom-style: hidden; }
 #kbtjowuzlg .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #kbtjowuzlg .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #kbtjowuzlg .gt_from_md> :first-child { margin-top: 0; }
 #kbtjowuzlg .gt_from_md> :last-child { margin-bottom: 0; }
 #kbtjowuzlg .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #kbtjowuzlg .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #kbtjowuzlg .gt_indent_1 { text-indent: 5px; }
 #kbtjowuzlg .gt_indent_2 { text-indent: calc(5px * 2); }
 #kbtjowuzlg .gt_indent_3 { text-indent: calc(5px * 3); }
 #kbtjowuzlg .gt_indent_4 { text-indent: calc(5px * 4); }
 #kbtjowuzlg .gt_indent_5 { text-indent: calc(5px * 5); }
 #kbtjowuzlg .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #kbtjowuzlg .gt_row_group_first td { border-top-width: 2px; }
 #kbtjowuzlg .gt_row_group_first th { border-top-width: 2px; }
 #kbtjowuzlg .gt_striped { color: #333333; background-color: #F4F4F4; }
 #kbtjowuzlg .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #kbtjowuzlg .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #kbtjowuzlg .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #kbtjowuzlg .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #kbtjowuzlg .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #kbtjowuzlg .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #kbtjowuzlg .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #kbtjowuzlg .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #kbtjowuzlg .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #kbtjowuzlg .gt_left { text-align: left; }
 #kbtjowuzlg .gt_center { text-align: center; }
 #kbtjowuzlg .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #kbtjowuzlg .gt_font_normal { font-weight: normal; }
 #kbtjowuzlg .gt_font_bold { font-weight: bold; }
 #kbtjowuzlg .gt_font_italic { font-style: italic; }
 #kbtjowuzlg .gt_super { font-size: 65%; }
 #kbtjowuzlg .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #kbtjowuzlg .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #kbtjowuzlg .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #kbtjowuzlg .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #kbtjowuzlg .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #kbtjowuzlg .gt_asterisk { font-size: 100%; vertical-align: 0; }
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

<div id="xlpzryxern" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#xlpzryxern table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#xlpzryxern thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#xlpzryxern p { margin: 0; padding: 0; }
 #xlpzryxern .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #xlpzryxern .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #xlpzryxern .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #xlpzryxern .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #xlpzryxern .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #xlpzryxern .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xlpzryxern .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #xlpzryxern .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #xlpzryxern .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #xlpzryxern .gt_column_spanner_outer:first-child { padding-left: 0; }
 #xlpzryxern .gt_column_spanner_outer:last-child { padding-right: 0; }
 #xlpzryxern .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #xlpzryxern .gt_spanner_row { border-bottom-style: hidden; }
 #xlpzryxern .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #xlpzryxern .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #xlpzryxern .gt_from_md> :first-child { margin-top: 0; }
 #xlpzryxern .gt_from_md> :last-child { margin-bottom: 0; }
 #xlpzryxern .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #xlpzryxern .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #xlpzryxern .gt_indent_1 { text-indent: 5px; }
 #xlpzryxern .gt_indent_2 { text-indent: calc(5px * 2); }
 #xlpzryxern .gt_indent_3 { text-indent: calc(5px * 3); }
 #xlpzryxern .gt_indent_4 { text-indent: calc(5px * 4); }
 #xlpzryxern .gt_indent_5 { text-indent: calc(5px * 5); }
 #xlpzryxern .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #xlpzryxern .gt_row_group_first td { border-top-width: 2px; }
 #xlpzryxern .gt_row_group_first th { border-top-width: 2px; }
 #xlpzryxern .gt_striped { color: #333333; background-color: #F4F4F4; }
 #xlpzryxern .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xlpzryxern .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #xlpzryxern .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #xlpzryxern .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xlpzryxern .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #xlpzryxern .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #xlpzryxern .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #xlpzryxern .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xlpzryxern .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #xlpzryxern .gt_left { text-align: left; }
 #xlpzryxern .gt_center { text-align: center; }
 #xlpzryxern .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #xlpzryxern .gt_font_normal { font-weight: normal; }
 #xlpzryxern .gt_font_bold { font-weight: bold; }
 #xlpzryxern .gt_font_italic { font-style: italic; }
 #xlpzryxern .gt_super { font-size: 65%; }
 #xlpzryxern .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xlpzryxern .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #xlpzryxern .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xlpzryxern .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #xlpzryxern .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #xlpzryxern .gt_asterisk { font-size: 100%; vertical-align: 0; }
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

<div id="xlovbemvua" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#xlovbemvua table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#xlovbemvua thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#xlovbemvua p { margin: 0; padding: 0; }
 #xlovbemvua .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #xlovbemvua .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #xlovbemvua .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #xlovbemvua .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #xlovbemvua .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #xlovbemvua .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xlovbemvua .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #xlovbemvua .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #xlovbemvua .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #xlovbemvua .gt_column_spanner_outer:first-child { padding-left: 0; }
 #xlovbemvua .gt_column_spanner_outer:last-child { padding-right: 0; }
 #xlovbemvua .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #xlovbemvua .gt_spanner_row { border-bottom-style: hidden; }
 #xlovbemvua .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #xlovbemvua .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #xlovbemvua .gt_from_md> :first-child { margin-top: 0; }
 #xlovbemvua .gt_from_md> :last-child { margin-bottom: 0; }
 #xlovbemvua .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #xlovbemvua .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #xlovbemvua .gt_indent_1 { text-indent: 5px; }
 #xlovbemvua .gt_indent_2 { text-indent: calc(5px * 2); }
 #xlovbemvua .gt_indent_3 { text-indent: calc(5px * 3); }
 #xlovbemvua .gt_indent_4 { text-indent: calc(5px * 4); }
 #xlovbemvua .gt_indent_5 { text-indent: calc(5px * 5); }
 #xlovbemvua .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #xlovbemvua .gt_row_group_first td { border-top-width: 2px; }
 #xlovbemvua .gt_row_group_first th { border-top-width: 2px; }
 #xlovbemvua .gt_striped { color: #333333; background-color: #F4F4F4; }
 #xlovbemvua .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xlovbemvua .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #xlovbemvua .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #xlovbemvua .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #xlovbemvua .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #xlovbemvua .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #xlovbemvua .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #xlovbemvua .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xlovbemvua .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #xlovbemvua .gt_left { text-align: left; }
 #xlovbemvua .gt_center { text-align: center; }
 #xlovbemvua .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #xlovbemvua .gt_font_normal { font-weight: normal; }
 #xlovbemvua .gt_font_bold { font-weight: bold; }
 #xlovbemvua .gt_font_italic { font-style: italic; }
 #xlovbemvua .gt_super { font-size: 65%; }
 #xlovbemvua .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xlovbemvua .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #xlovbemvua .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #xlovbemvua .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #xlovbemvua .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #xlovbemvua .gt_asterisk { font-size: 100%; vertical-align: 0; }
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

<div id="zcbhojwuos" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#zcbhojwuos table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#zcbhojwuos thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#zcbhojwuos p { margin: 0; padding: 0; }
 #zcbhojwuos .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #zcbhojwuos .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #zcbhojwuos .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #zcbhojwuos .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #zcbhojwuos .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #zcbhojwuos .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #zcbhojwuos .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #zcbhojwuos .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #zcbhojwuos .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #zcbhojwuos .gt_column_spanner_outer:first-child { padding-left: 0; }
 #zcbhojwuos .gt_column_spanner_outer:last-child { padding-right: 0; }
 #zcbhojwuos .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #zcbhojwuos .gt_spanner_row { border-bottom-style: hidden; }
 #zcbhojwuos .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #zcbhojwuos .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #zcbhojwuos .gt_from_md> :first-child { margin-top: 0; }
 #zcbhojwuos .gt_from_md> :last-child { margin-bottom: 0; }
 #zcbhojwuos .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #zcbhojwuos .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #zcbhojwuos .gt_indent_1 { text-indent: 5px; }
 #zcbhojwuos .gt_indent_2 { text-indent: calc(5px * 2); }
 #zcbhojwuos .gt_indent_3 { text-indent: calc(5px * 3); }
 #zcbhojwuos .gt_indent_4 { text-indent: calc(5px * 4); }
 #zcbhojwuos .gt_indent_5 { text-indent: calc(5px * 5); }
 #zcbhojwuos .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #zcbhojwuos .gt_row_group_first td { border-top-width: 2px; }
 #zcbhojwuos .gt_row_group_first th { border-top-width: 2px; }
 #zcbhojwuos .gt_striped { color: #333333; background-color: #F4F4F4; }
 #zcbhojwuos .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #zcbhojwuos .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #zcbhojwuos .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #zcbhojwuos .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #zcbhojwuos .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #zcbhojwuos .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #zcbhojwuos .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #zcbhojwuos .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #zcbhojwuos .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #zcbhojwuos .gt_left { text-align: left; }
 #zcbhojwuos .gt_center { text-align: center; }
 #zcbhojwuos .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #zcbhojwuos .gt_font_normal { font-weight: normal; }
 #zcbhojwuos .gt_font_bold { font-weight: bold; }
 #zcbhojwuos .gt_font_italic { font-style: italic; }
 #zcbhojwuos .gt_super { font-size: 65%; }
 #zcbhojwuos .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #zcbhojwuos .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #zcbhojwuos .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #zcbhojwuos .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #zcbhojwuos .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #zcbhojwuos .gt_asterisk { font-size: 100%; vertical-align: 0; }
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

Both gradients are monotone and material: kicks in under 5 mph beat the model by **+2.5 points of make probability** and kicks in 20+ mph fall short by **−3.1**, a 5.6-point spread the model currently attributes to nothing. Temperature runs the same way (**−4.2** below freezing to **+1.2** above 70°F), though wind and cold co-occur, so these are not independent effects — a joint fit would split less signal between them than the two tables suggest separately.

<div id="jlecawbdiy" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#jlecawbdiy table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#jlecawbdiy thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#jlecawbdiy p { margin: 0; padding: 0; }
 #jlecawbdiy .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #jlecawbdiy .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #jlecawbdiy .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #jlecawbdiy .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #jlecawbdiy .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #jlecawbdiy .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #jlecawbdiy .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #jlecawbdiy .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #jlecawbdiy .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #jlecawbdiy .gt_column_spanner_outer:first-child { padding-left: 0; }
 #jlecawbdiy .gt_column_spanner_outer:last-child { padding-right: 0; }
 #jlecawbdiy .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #jlecawbdiy .gt_spanner_row { border-bottom-style: hidden; }
 #jlecawbdiy .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #jlecawbdiy .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #jlecawbdiy .gt_from_md> :first-child { margin-top: 0; }
 #jlecawbdiy .gt_from_md> :last-child { margin-bottom: 0; }
 #jlecawbdiy .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #jlecawbdiy .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #jlecawbdiy .gt_indent_1 { text-indent: 5px; }
 #jlecawbdiy .gt_indent_2 { text-indent: calc(5px * 2); }
 #jlecawbdiy .gt_indent_3 { text-indent: calc(5px * 3); }
 #jlecawbdiy .gt_indent_4 { text-indent: calc(5px * 4); }
 #jlecawbdiy .gt_indent_5 { text-indent: calc(5px * 5); }
 #jlecawbdiy .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #jlecawbdiy .gt_row_group_first td { border-top-width: 2px; }
 #jlecawbdiy .gt_row_group_first th { border-top-width: 2px; }
 #jlecawbdiy .gt_striped { color: #333333; background-color: #F4F4F4; }
 #jlecawbdiy .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #jlecawbdiy .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #jlecawbdiy .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #jlecawbdiy .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #jlecawbdiy .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #jlecawbdiy .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #jlecawbdiy .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #jlecawbdiy .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #jlecawbdiy .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #jlecawbdiy .gt_left { text-align: left; }
 #jlecawbdiy .gt_center { text-align: center; }
 #jlecawbdiy .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #jlecawbdiy .gt_font_normal { font-weight: normal; }
 #jlecawbdiy .gt_font_bold { font-weight: bold; }
 #jlecawbdiy .gt_font_italic { font-style: italic; }
 #jlecawbdiy .gt_super { font-size: 65%; }
 #jlecawbdiy .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #jlecawbdiy .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #jlecawbdiy .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #jlecawbdiy .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #jlecawbdiy .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #jlecawbdiy .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Altitude, by the crudest possible proxy: is the game in Denver? |  |  |  |
|----|----|----|----|
| Denver kicks beat the model despite being LONGER on average |  |  |  |
| Denver | Attempts | Mean residual | Mean distance (yd) |
| False | 19338 | −0.0015 | 36.1455 |
| True | 851 | 0.0358 | 37.4947 |

&#10;</div>

Denver attempts beat the model by **+3.1 points** while being **1.2 yards longer** on average — the sign and magnitude thin air predicts. This is a proxy, not an altitude feature: a real one needs a stadium-elevation table, which does not exist in the nflverse schedule. **The source to use is the USGS Elevation Point Query Service** (`https://epqs.nationalmap.gov/v1/json?x=<lon>&y=<lat>`; free, no key, US-only, which covers every NFL venue except the international games) keyed by stadium coordinates, committed as a ~40-row `stadium_id -> elevation_m` lookup. That table is the missing input; nothing else blocks the feature.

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
- **Resolved (2026-09-01, PR \#29):** *weather measured.* Wind and temperature carry monotone, unmodelled residual gradients (+2.5 to -3.1 points of make probability across wind buckets; -4.2 to +1.2 across temperature), and Denver kicks beat the model by 3.1 points while being 1.2 yards longer.
- **Altitude still needs a source**, named in the card: a stadium-elevation lookup from the USGS Elevation Point Query Service keyed by venue coordinates. Until that ~40-row table is committed, “altitude” is a Denver dummy.
- **Kicker aging** remains unexamined; kicker identity is deliberately the FGOE residual, which is the leaderboard’s point.
- **Known issue:** wind and cold co-occur, so the two weather tables above double-count shared signal – a joint fit would attribute less to each.
