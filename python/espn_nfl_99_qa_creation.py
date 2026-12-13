"""Builder: ESPN NFL per-game validation QA (a pre-publish gate from 2020).

One row per game -- ``sportsdataverse.validation.validate_game`` over the
processor's plays -- plus a season ``_summary.json`` sidecar carrying the
error-free share, the per-rule counts and the pre-publish drift gate against
the previously published ``espn_nfl_pbp`` asset.

Numbered 99, and twin of ``cfbfastR-cfb-data``'s
``python/espn_cfb_99_qa_creation.py``, because it is the LAST stage of a
season: the drift gate reads the season pbp parquet the earlier stages wrote.
From ``nfl_espn_build.qa.BLOCKING_FROM`` on, a season whose error share is over
``MAX_ERROR_SHARE`` is built but not published, and the run exits 1.

Example:
    One season::

        uv run python python/espn_nfl_99_qa_creation.py -s 2025 -e 2025
"""

from __future__ import annotations

from _shim import run_dataset

DATASET = "qa"

if __name__ == "__main__":
    raise SystemExit(run_dataset(DATASET))
