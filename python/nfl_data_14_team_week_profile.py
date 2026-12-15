"""Stage 14 -- NFL team-week profile: offense-vs-defense efficiency and neutral-script tendencies per game, with leak-free season to date and weekly ranks.

Thin numbered entry over ``nfl_team_summaries.team_boards`` (table ``team_week_profile``); args forward
verbatim to its CLI. Publishes ``nfl_team_week_profile`` only with ``--publish``. See that module's docstring.

Usage::

    python -m nfl_data_14_team_week_profile --seasons 2025 --pbp-dir out/model_pbp
    python -m nfl_data_14_team_week_profile --seasons 1999:2025 --publish --dry-run
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from nfl_team_summaries.team_boards import main as _main

    argv = list(argv) if argv is not None else sys.argv[1:]
    return _main("team_week_profile", argv)


if __name__ == "__main__":
    raise SystemExit(main())
