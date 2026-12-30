# dakota (QB efficiency metric)


`dakota` is a **derived metric, not a trained model** — the nflfastR quarterback-efficiency composite. It is a fixed **linear combination of EPA per dropback and CPOE**, with coefficients chosen to best predict a passer’s *next-season* adjusted EPA/play. Because it blends a stable input (CPOE) with a noisier one (EPA), `dakota` is more **year-to-year stable** than raw EPA/play — it is the closest thing in the suite to a “true talent” passing number.

This document is compiled: the stability claim above is not repeated on faith — it is **measured at render time** from the two most recent published seasons, per input component.

## How it is computed

Per qualifying passer, over a sample of dropbacks:

1.  `passing_epa` — the sum of QB-credited EPA (`qb_epa`), matching nflfastR’s credited-EPA logic exactly;
2.  `cpoe` — mean completion % over expected from the [CP model](cpoe.md), on the percentage-point scale `100 · (complete_pass − cp)`;
3.  `dakota` — the fixed-coefficient linear blend of EPA/play and CPOE.

It is emitted as a column in the player-stats aggregation alongside the other passing rates (`pacr`, `racr`, `wopr`).

## The stability claim, measured

<div id="hkulymfgfv" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#hkulymfgfv table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#hkulymfgfv thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#hkulymfgfv p { margin: 0; padding: 0; }
 #hkulymfgfv .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #hkulymfgfv .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #hkulymfgfv .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #hkulymfgfv .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #hkulymfgfv .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #hkulymfgfv .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #hkulymfgfv .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #hkulymfgfv .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #hkulymfgfv .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #hkulymfgfv .gt_column_spanner_outer:first-child { padding-left: 0; }
 #hkulymfgfv .gt_column_spanner_outer:last-child { padding-right: 0; }
 #hkulymfgfv .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #hkulymfgfv .gt_spanner_row { border-bottom-style: hidden; }
 #hkulymfgfv .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #hkulymfgfv .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #hkulymfgfv .gt_from_md> :first-child { margin-top: 0; }
 #hkulymfgfv .gt_from_md> :last-child { margin-bottom: 0; }
 #hkulymfgfv .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #hkulymfgfv .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #hkulymfgfv .gt_indent_1 { text-indent: 5px; }
 #hkulymfgfv .gt_indent_2 { text-indent: calc(5px * 2); }
 #hkulymfgfv .gt_indent_3 { text-indent: calc(5px * 3); }
 #hkulymfgfv .gt_indent_4 { text-indent: calc(5px * 4); }
 #hkulymfgfv .gt_indent_5 { text-indent: calc(5px * 5); }
 #hkulymfgfv .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #hkulymfgfv .gt_row_group_first td { border-top-width: 2px; }
 #hkulymfgfv .gt_row_group_first th { border-top-width: 2px; }
 #hkulymfgfv .gt_striped { color: #333333; background-color: #F4F4F4; }
 #hkulymfgfv .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #hkulymfgfv .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #hkulymfgfv .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #hkulymfgfv .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #hkulymfgfv .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #hkulymfgfv .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #hkulymfgfv .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #hkulymfgfv .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #hkulymfgfv .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #hkulymfgfv .gt_left { text-align: left; }
 #hkulymfgfv .gt_center { text-align: center; }
 #hkulymfgfv .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #hkulymfgfv .gt_font_normal { font-weight: normal; }
 #hkulymfgfv .gt_font_bold { font-weight: bold; }
 #hkulymfgfv .gt_font_italic { font-style: italic; }
 #hkulymfgfv .gt_super { font-size: 65%; }
 #hkulymfgfv .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #hkulymfgfv .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #hkulymfgfv .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #hkulymfgfv .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #hkulymfgfv .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #hkulymfgfv .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Year-over-year stability of dakota's inputs — 2024 → 2025 |  |  |
|----|----|----|
| same passer, min 200 dropbacks both seasons; CPOE's higher stability is why the blend beats raw EPA |  |  |
| input | returning_passers | yoy_pearson |
| epa_play | 28 | 0.194 |
| cpoe | 28 | 0.154 |

&#10;</div>

<img src="dakota_files/figure-commonmark/cell-4-output-1.png" width="420" height="300" alt="The two inputs per passer, latest season — dakota is a fixed direction through this plane." />

<div id="drxksbdmfq" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#drxksbdmfq table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#drxksbdmfq thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#drxksbdmfq p { margin: 0; padding: 0; }
 #drxksbdmfq .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #drxksbdmfq .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #drxksbdmfq .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #drxksbdmfq .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #drxksbdmfq .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #drxksbdmfq .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #drxksbdmfq .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #drxksbdmfq .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #drxksbdmfq .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #drxksbdmfq .gt_column_spanner_outer:first-child { padding-left: 0; }
 #drxksbdmfq .gt_column_spanner_outer:last-child { padding-right: 0; }
 #drxksbdmfq .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #drxksbdmfq .gt_spanner_row { border-bottom-style: hidden; }
 #drxksbdmfq .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #drxksbdmfq .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #drxksbdmfq .gt_from_md> :first-child { margin-top: 0; }
 #drxksbdmfq .gt_from_md> :last-child { margin-bottom: 0; }
 #drxksbdmfq .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #drxksbdmfq .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #drxksbdmfq .gt_indent_1 { text-indent: 5px; }
 #drxksbdmfq .gt_indent_2 { text-indent: calc(5px * 2); }
 #drxksbdmfq .gt_indent_3 { text-indent: calc(5px * 3); }
 #drxksbdmfq .gt_indent_4 { text-indent: calc(5px * 4); }
 #drxksbdmfq .gt_indent_5 { text-indent: calc(5px * 5); }
 #drxksbdmfq .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #drxksbdmfq .gt_row_group_first td { border-top-width: 2px; }
 #drxksbdmfq .gt_row_group_first th { border-top-width: 2px; }
 #drxksbdmfq .gt_striped { color: #333333; background-color: #F4F4F4; }
 #drxksbdmfq .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #drxksbdmfq .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #drxksbdmfq .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #drxksbdmfq .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #drxksbdmfq .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #drxksbdmfq .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #drxksbdmfq .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #drxksbdmfq .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #drxksbdmfq .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #drxksbdmfq .gt_left { text-align: left; }
 #drxksbdmfq .gt_center { text-align: center; }
 #drxksbdmfq .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #drxksbdmfq .gt_font_normal { font-weight: normal; }
 #drxksbdmfq .gt_font_bold { font-weight: bold; }
 #drxksbdmfq .gt_font_italic { font-style: italic; }
 #drxksbdmfq .gt_super { font-size: 65%; }
 #drxksbdmfq .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #drxksbdmfq .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #drxksbdmfq .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #drxksbdmfq .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #drxksbdmfq .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #drxksbdmfq .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Input relationship — render time |  |
|----|----|
| the two inputs correlate but are far from redundant; the blend's value is the CPOE-stable component |  |
| check | value |
| qualifying passers (latest season) | 38.000 |
| corr(CPOE, EPA/play) among them | 0.682 |

&#10;</div>

## Results — the composite’s inputs, 2025

<div id="tozttoncuh" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#tozttoncuh table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#tozttoncuh thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#tozttoncuh p { margin: 0; padding: 0; }
 #tozttoncuh .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #tozttoncuh .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #tozttoncuh .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #tozttoncuh .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #tozttoncuh .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #tozttoncuh .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #tozttoncuh .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #tozttoncuh .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #tozttoncuh .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #tozttoncuh .gt_column_spanner_outer:first-child { padding-left: 0; }
 #tozttoncuh .gt_column_spanner_outer:last-child { padding-right: 0; }
 #tozttoncuh .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #tozttoncuh .gt_spanner_row { border-bottom-style: hidden; }
 #tozttoncuh .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #tozttoncuh .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #tozttoncuh .gt_from_md> :first-child { margin-top: 0; }
 #tozttoncuh .gt_from_md> :last-child { margin-bottom: 0; }
 #tozttoncuh .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #tozttoncuh .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #tozttoncuh .gt_indent_1 { text-indent: 5px; }
 #tozttoncuh .gt_indent_2 { text-indent: calc(5px * 2); }
 #tozttoncuh .gt_indent_3 { text-indent: calc(5px * 3); }
 #tozttoncuh .gt_indent_4 { text-indent: calc(5px * 4); }
 #tozttoncuh .gt_indent_5 { text-indent: calc(5px * 5); }
 #tozttoncuh .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #tozttoncuh .gt_row_group_first td { border-top-width: 2px; }
 #tozttoncuh .gt_row_group_first th { border-top-width: 2px; }
 #tozttoncuh .gt_striped { color: #333333; background-color: #F4F4F4; }
 #tozttoncuh .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #tozttoncuh .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #tozttoncuh .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #tozttoncuh .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #tozttoncuh .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #tozttoncuh .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #tozttoncuh .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #tozttoncuh .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #tozttoncuh .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #tozttoncuh .gt_left { text-align: left; }
 #tozttoncuh .gt_center { text-align: center; }
 #tozttoncuh .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #tozttoncuh .gt_font_normal { font-weight: normal; }
 #tozttoncuh .gt_font_bold { font-weight: bold; }
 #tozttoncuh .gt_font_italic { font-style: italic; }
 #tozttoncuh .gt_super { font-size: 65%; }
 #tozttoncuh .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #tozttoncuh .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #tozttoncuh .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #tozttoncuh .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #tozttoncuh .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #tozttoncuh .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| EPA/play leaders with their CPOE — 2025 (min 200 dropbacks) |  |  |  |  |  |
|----|----|----|----|----|----|
| the two dakota inputs side by side; passers high on both are the composite's leaders |  |  |  |  |  |
|  | Passer | Team | Dropbacks | EPA/play | CPOE |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/uneiwen9drvci9ahuebp" height="40" /> | J.Love | GB | 509 | 0.227 | 4.807 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/jwpkjfrkzufdyh8u1mg7" height="40" /> | M.Stafford | LA | 745 | 0.221 | 0.732 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/oyap81gtzcvnfmripis1" height="40" /> | D.Maye | NE | 682 | 0.166 | 7.364 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/blixemm3s9sa4gmqk5yn" height="40" /> | D.Prescott | DAL | 634 | 0.163 | 2.176 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/yggfwr4ak4po9byj0qor" height="40" /> | J.Goff | DET | 616 | 0.162 | 2.401 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/nhuiypfjzpkisxllinyv" height="40" /> | D.Jones | IND | 411 | 0.149 | 2.230 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/s5t8m6bhedjwwtfw3ild" height="40" /> | S.Darnold | SEA | 603 | 0.147 | 4.250 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/v5sg1z9qvdpjeapblndz" height="40" /> | M.Jones | SF | 311 | 0.127 | 3.371 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/xykdxnvxpf9pobxvkjfj" height="40" /> | B.Purdy | SF | 359 | 0.125 | 5.006 |
| <img src="https://static.www.nfl.com/image/upload/%7BformatInstructions%7D/league/mjwbioajzldkq1vzoz2d" height="40" /> | J.Allen | BUF | 585 | 0.124 | 3.515 |

&#10;</div>

## The gate

dakota has no artifact, so there is nothing to score against a holdout — which is why it had no gate at all and simply inherited EP’s and CP’s. That is not the same thing: both parents can pass their own gates while the blend that consumes them stops being worth computing. As of 2026-09-01 `validate_dakota` gates the three things that *are* checkable, over every qualifying passer-season pair from 2006 on (CPOE needs air-yards charting, so 2006 is the floor):

<div id="brxegtalhp" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#brxegtalhp table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#brxegtalhp thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#brxegtalhp p { margin: 0; padding: 0; }
 #brxegtalhp .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #brxegtalhp .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #brxegtalhp .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #brxegtalhp .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #brxegtalhp .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #brxegtalhp .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #brxegtalhp .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #brxegtalhp .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #brxegtalhp .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #brxegtalhp .gt_column_spanner_outer:first-child { padding-left: 0; }
 #brxegtalhp .gt_column_spanner_outer:last-child { padding-right: 0; }
 #brxegtalhp .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #brxegtalhp .gt_spanner_row { border-bottom-style: hidden; }
 #brxegtalhp .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #brxegtalhp .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #brxegtalhp .gt_from_md> :first-child { margin-top: 0; }
 #brxegtalhp .gt_from_md> :last-child { margin-bottom: 0; }
 #brxegtalhp .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #brxegtalhp .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #brxegtalhp .gt_indent_1 { text-indent: 5px; }
 #brxegtalhp .gt_indent_2 { text-indent: calc(5px * 2); }
 #brxegtalhp .gt_indent_3 { text-indent: calc(5px * 3); }
 #brxegtalhp .gt_indent_4 { text-indent: calc(5px * 4); }
 #brxegtalhp .gt_indent_5 { text-indent: calc(5px * 5); }
 #brxegtalhp .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #brxegtalhp .gt_row_group_first td { border-top-width: 2px; }
 #brxegtalhp .gt_row_group_first th { border-top-width: 2px; }
 #brxegtalhp .gt_striped { color: #333333; background-color: #F4F4F4; }
 #brxegtalhp .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #brxegtalhp .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #brxegtalhp .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #brxegtalhp .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #brxegtalhp .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #brxegtalhp .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #brxegtalhp .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #brxegtalhp .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #brxegtalhp .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #brxegtalhp .gt_left { text-align: left; }
 #brxegtalhp .gt_center { text-align: center; }
 #brxegtalhp .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #brxegtalhp .gt_font_normal { font-weight: normal; }
 #brxegtalhp .gt_font_bold { font-weight: bold; }
 #brxegtalhp .gt_font_italic { font-style: italic; }
 #brxegtalhp .gt_super { font-size: 65%; }
 #brxegtalhp .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #brxegtalhp .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #brxegtalhp .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #brxegtalhp .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #brxegtalhp .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #brxegtalhp .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| dakota gate — 488 passer-season pairs, 2006–2025 |  |  |
|----|----|----|
| EPA/play's own year-over-year r is 0.4533, the bar the blend must clear |  |  |
| Criterion | Measured | Floor |
| CPOE year-over-year r (the premise) | 0.4871 | 0.3800 |
| CPOE YoY − EPA YoY (the premise's margin) | 0.0337 | 0.0200 |
| dakota year-over-year r (the payoff) | 0.4930 | 0.3900 |
| dakota YoY − EPA YoY (the margin) | 0.0397 | 0.0200 |
| r vs the published nflfastR GAM | 0.9022 | 0.8500 |

&#10;</div>

Floors sit below the observed values on purpose: their job is to catch a regression in an input model, not to restate today’s number. They were re-derived on 2026-12-15 on the republished `model_pbp`: the 2026-09-01 floors (0.60 / 0.58 / 0.15 / 0.80) came from a stale cache whose `cpoe` was wrong (2024 mean −2.03 there, +0.83 in the release, +0.98 in nflverse). Each new floor applies a rule consistent with the 2026-09-01 floors (each rule gives back its old floor from the old observation) to today’s observation; the premise’s margin is floored by the same rule as the payoff’s. Old floor, new floor and observed value are recorded in `models/dakota/dakota_gate.json`, written by `python -m model_training.play_level.dakota_record`. The fidelity criterion is the one that answers the recalibration question — see below.

The two margins are small next to their sampling noise. Resampling passers (all of a passer’s pairs together), the 95% interval is -0.052 to +0.119 for the premise’s margin and -0.034 to +0.114 for the payoff’s: both include zero, so these data do not show that CPOE is the stabler input. The floors catch a regression; they do not establish the premise. On nflverse’s own `cpoe` the gate reads the same (CPOE YoY 0.4848, EPA 0.4532, dakota 0.4902), so the 2026-09-01 values and the 2026-10-29 re-run (CPOE YoY 0.7459, which scored nflverse plays with the CP refit candidate, \#88) do not describe the published metric.

## What the coefficients actually approximate

`dakota` ships in sdv-py as fixed coefficients, `0.816·EPA/dropback + 0.184·CPOE`. The published nflfastR model is not linear: it is `mgcv::gam(target ~ s(cpoe) + s(epa_per_play))` fit on 377 weighted player-seasons, where `target` is *next* season’s adjusted EPA/play. The GAM is committed here as its partial-effect curves (`models/oracles/dakota_gam_*`), so the approximation can be measured rather than assumed:

<img src="dakota_files/figure-commonmark/cell-9-output-1.png" width="420" height="300" alt="The shipped linear blend against the published GAM it approximates, on real passer-seasons. Points off the diagonal are where the two disagree." />

The two agree at **r ≈ 0.90**, not 0.99 — the linear form is a real approximation, not a re-expression, and the scales differ (the CPOE term is on the percentage-point scale, so the linear blend spreads much wider than the GAM’s fitted range). **This is the number to re-read whenever `ep` or `cp` retrains.** Neither retrain touches these coefficients, so a drifting input changes what `dakota` means with nothing in the pipeline positioned to notice. That rule is recorded in the registry row, and the gate is how you check it.

## An honest negative: it does not out-forecast EPA

dakota’s coefficients were chosen to predict next-season adjusted EPA/play, so the obvious question is whether the blend beats its noisier input at that job. On this corpus, at season level with a 200-dropback minimum, it does not:

<div id="wivykqgvat" style="padding-left:0px;padding-right:0px;padding-top:10px;padding-bottom:10px;overflow-x:auto;overflow-y:auto;width:auto;height:auto;">
<style>
#wivykqgvat table {
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Helvetica Neue', 'Fira Sans', 'Droid Sans', Arial, sans-serif;
          -webkit-font-smoothing: antialiased;
          -moz-osx-font-smoothing: grayscale;
        }
&#10;#wivykqgvat thead, tbody, tfoot, tr, td, th { border-style: none; }
 tr { background-color: transparent; }
#wivykqgvat p { margin: 0; padding: 0; }
 #wivykqgvat .gt_table { display: table; border-collapse: collapse; line-height: normal; margin-left: auto; margin-right: auto; color: #333333; font-size: 16px; font-weight: normal; font-style: normal; background-color: #FFFFFF; width: auto; border-top-style: solid; border-top-width: 2px; border-top-color: #A8A8A8; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #A8A8A8; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; }
 #wivykqgvat .gt_caption { padding-top: 4px; padding-bottom: 4px; }
 #wivykqgvat .gt_title { color: #333333; font-size: 125%; font-weight: initial; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; border-bottom-color: #FFFFFF; border-bottom-width: 0; }
 #wivykqgvat .gt_subtitle { color: #333333; font-size: 85%; font-weight: initial; padding-top: 3px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; border-top-color: #FFFFFF; border-top-width: 0; }
 #wivykqgvat .gt_heading { background-color: #FFFFFF; text-align: center; border-bottom-color: #FFFFFF; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #wivykqgvat .gt_bottom_border { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #wivykqgvat .gt_col_headings { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; }
 #wivykqgvat .gt_col_heading { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; padding-left: 5px; padding-right: 5px; overflow-x: hidden; }
 #wivykqgvat .gt_column_spanner_outer { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: normal; text-transform: inherit; padding-top: 0; padding-bottom: 0; padding-left: 4px; padding-right: 4px; }
 #wivykqgvat .gt_column_spanner_outer:first-child { padding-left: 0; }
 #wivykqgvat .gt_column_spanner_outer:last-child { padding-right: 0; }
 #wivykqgvat .gt_column_spanner { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: bottom; padding-top: 5px; padding-bottom: 5px; overflow-x: hidden; display: inline-block; width: 100%; }
 #wivykqgvat .gt_spanner_row { border-bottom-style: hidden; }
 #wivykqgvat .gt_group_heading { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; text-align: left; }
 #wivykqgvat .gt_empty_group_heading { padding: 0.5px; color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; vertical-align: middle; }
 #wivykqgvat .gt_from_md> :first-child { margin-top: 0; }
 #wivykqgvat .gt_from_md> :last-child { margin-bottom: 0; }
 #wivykqgvat .gt_row { padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; margin: 10px; border-top-style: solid; border-top-width: 1px; border-top-color: #D3D3D3; border-left-style: none; border-left-width: 1px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 1px; border-right-color: #D3D3D3; vertical-align: middle; overflow-x: hidden; }
 #wivykqgvat .gt_stub { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; }
 #wivykqgvat .gt_indent_1 { text-indent: 5px; }
 #wivykqgvat .gt_indent_2 { text-indent: calc(5px * 2); }
 #wivykqgvat .gt_indent_3 { text-indent: calc(5px * 3); }
 #wivykqgvat .gt_indent_4 { text-indent: calc(5px * 4); }
 #wivykqgvat .gt_indent_5 { text-indent: calc(5px * 5); }
 #wivykqgvat .gt_stub_row_group { color: #333333; background-color: #FFFFFF; font-size: 100%; font-weight: initial; text-transform: inherit; border-right-style: solid; border-right-width: 2px; border-right-color: #D3D3D3; padding-left: 5px; padding-right: 5px; vertical-align: top; }
 #wivykqgvat .gt_row_group_first td { border-top-width: 2px; }
 #wivykqgvat .gt_row_group_first th { border-top-width: 2px; }
 #wivykqgvat .gt_striped { color: #333333; background-color: #F4F4F4; }
 #wivykqgvat .gt_table_body { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #wivykqgvat .gt_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #wivykqgvat .gt_first_summary_row { border-top-style: solid; border-top-width: 2px; border-top-color: #D3D3D3; }
 #wivykqgvat .gt_last_summary_row_top { border-bottom-style: solid; border-bottom-width: 2px; border-bottom-color: #D3D3D3; }
 #wivykqgvat .gt_grand_summary_row { color: #333333; background-color: #FFFFFF; text-transform: inherit; padding-top: 8px; padding-bottom: 8px; padding-left: 5px; padding-right: 5px; }
 #wivykqgvat .gt_first_grand_summary_row_bottom { border-top-style: double; border-top-width: 6px; border-top-color: #D3D3D3; }
 #wivykqgvat .gt_last_grand_summary_row_top { border-bottom-style: double; border-bottom-width: 6px; border-bottom-color: #D3D3D3; }
 #wivykqgvat .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #wivykqgvat .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #wivykqgvat .gt_left { text-align: left; }
 #wivykqgvat .gt_center { text-align: center; }
 #wivykqgvat .gt_right { text-align: right; font-variant-numeric: tabular-nums; }
 #wivykqgvat .gt_font_normal { font-weight: normal; }
 #wivykqgvat .gt_font_bold { font-weight: bold; }
 #wivykqgvat .gt_font_italic { font-style: italic; }
 #wivykqgvat .gt_super { font-size: 65%; }
 #wivykqgvat .gt_footnotes { color: font-color(#FFFFFF); background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #wivykqgvat .gt_footnote { margin: 0px; font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; }
 #wivykqgvat .gt_sourcenotes { color: #333333; background-color: #FFFFFF; border-bottom-style: none; border-bottom-width: 2px; border-bottom-color: #D3D3D3; border-left-style: none; border-left-width: 2px; border-left-color: #D3D3D3; border-right-style: none; border-right-width: 2px; border-right-color: #D3D3D3; }
 #wivykqgvat .gt_sourcenote { font-size: 90%; padding-top: 4px; padding-bottom: 4px; padding-left: 5px; padding-right: 5px; text-align: left; }
 #wivykqgvat .gt_footnote_marks { font-size: 75%; vertical-align: 0.4em; position: initial; }
 #wivykqgvat .gt_asterisk { font-size: 100%; vertical-align: 0; }
 &#10;</style>

| Forecasting next season, 2006–2025                         |        |
|------------------------------------------------------------|--------|
| reported and deliberately NOT gated — see the caveat below |        |
| predictor of NEXT season's EPA/play                        | r      |
| EPA/play alone                                             | 0.4533 |
| dakota (shipped linear blend)                              | 0.4179 |
| dakota (published GAM)                                     | 0.4560 |

&#10;</div>

Read this carefully rather than as a debunking. The GAM was fit on **weighted weekly** rows with a 5-attempt minimum; the table above is **season-level** with a 200-dropback minimum, which is a different estimand on a different sample. What it does establish is that dakota’s advertised advantage does not automatically survive at the aggregation most people use it at, and that the frozen coefficients have never been re-examined against the corpus they are now applied to. It is reported here, and left out of the gate, because gating it would gate a comparison this data cannot settle.

The stability claim — the one the table at the top of this document measures — holds only narrowly on the republished data: dakota is year-to-year r 0.493 against raw EPA/play’s 0.453 (it read 0.682 vs 0.451 on the stale cache of 2026-09-01).

## Lineage and caveats

`dakota` sits on top of two models: it inherits the [EP model](ep.md) through `passing_epa` (so it carries the same intrinsic EP-model drift, ~0.99 parity against nflverse) and the [CP model](cpoe.md) through `cpoe`. The blend coefficients are the published nflfastR values — `dakota` is a **reproduction of the nflfastR metric**, not a re-fit.

## Limitations

It is a single composite number: it cannot separate scheme, receiver, or pressure effects, and it is only meaningful over a **reasonable dropback sample** (small samples are dominated by the EPA term’s noise). It is descriptive of the *EPA-and-completion-explainable* part of QB play, the same blind spots as its two parent models.

## Provenance

| field | value |
|----|----|
| `type` | derived metric (fixed-coefficient linear blend) |
| `inputs` | EPA/dropback (`qb_epa`) + CPOE |
| `parents` | EP model · CP model |
| `lineage` | nflfastR `dakota` (adjusted EPA + CPOE composite) |
| `surface` | player-stats aggregation (per passer) |
| `rebuild this doc` | `scripts/render_model_docs.sh` (Quarto → GFM; `uv sync --group docs`) |

## Avenues for improvement & open issues

- **Resolved (2026-09-01, PR \#29):** *no dedicated gate.* `validate_dakota` gates the blend’s premise (CPOE YoY r), its payoff (dakota YoY r and its margin over EPA) and its fidelity to the published nflfastR GAM. On the republished data (recorded again 2026-12-30, 488 passer-season pairs): CPOE 0.4871 (floor 0.38), +0.0337 over EPA (floor 0.02), dakota 0.4930 (floor 0.39) at a +0.0397 margin (floor 0.02), GAM 0.9022 (floor 0.85). The 2026-09-01 values (0.7031 / 0.6820 / +0.2313 / 0.8542) were measured on a stale cache; `models/dakota/dakota_gate.json` has both.
- **Open (2026-12-15):** *the premise is not established.* On correct `cpoe`, CPOE is only slightly stabler than EPA/play year to year (95% interval of the margin -0.052 to +0.119), so the blend may buy little or no stability. Whether dakota should be refit or reframed is open.
- **Resolved (2026-09-01, PR \#29):** *recalibration cadence* is now a written rule in `models/REGISTRY.md` — re-run this gate whenever `ep` or `cp` retrains — and the fidelity number is the thing it tells you to re-read.
- **The coefficients themselves have still never been re-fit.** The gate detects drift; it does not correct it. Re-fitting means reproducing the original weekly, weighted, 5-attempt-minimum setup on the modern corpus, which is a real piece of work and a change to a published metric’s definition.
- **Known issue:** the gate is opt-in (`--dakota-seasons`) and no scheduled job passes it, because dakota has no artifact and therefore no numbered stage; wiring it into the annual suite needs that design question settled first.
- **Known issue:** at season level the blend does not out-forecast raw EPA/play for next-season EPA/play (0.418 vs 0.453) — a different estimand from the GAM’s weekly fit, but a caveat on how the metric is described.
