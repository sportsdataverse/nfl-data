"""Stage 10 — NFL adjusted-EPA ledger (+ opt-in --publish / --check).

Thin numbered entry over ``nfl_team_summaries.ledger``; args forward verbatim to
its CLI. Lays stage 06's ``net_adj_epa`` (Adj EPA/Play) out game by game with
sdv-py ``cfb_adjusted_epa_ledger`` on stage 06's own play frame, gates that the
games add up to the published season value, and publishes
``nfl_team_adjustment_ledger``. Lifecycle: ingest -> model_pbp -> pbp_publish ->
rosters_players -> ratings_weekly -> team_summaries -> ... -> team_adjustment_ledger.

Usage::

    python -m nfl_data_10_team_adjustment_ledger --seasons 2025 --pbp-dir out/model_pbp \\
        --summaries-dir out/nfl_team_summaries/nfl_team_summaries --publish
    python -m nfl_data_10_team_adjustment_ledger --seasons 1999:2026 --check
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from nfl_team_summaries.ledger import main as _main

    argv = list(argv) if argv is not None else sys.argv[1:]
    return _main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
