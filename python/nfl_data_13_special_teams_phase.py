"""Stage 13 -- NFL special teams by phase: punt, kickoff and both returns as shrunk EPA per opportunity, plus FG makes over expected.

Thin numbered entry over ``nfl_team_summaries.team_boards`` (table ``special_teams_phase``); args forward
verbatim to its CLI. Publishes ``nfl_special_teams_phase`` only with ``--publish``. See that module's docstring.

Usage::

    python -m nfl_data_13_special_teams_phase --seasons 2025 --pbp-dir out/model_pbp
    python -m nfl_data_13_special_teams_phase --seasons 1999:2025 --publish --dry-run
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from nfl_team_summaries.team_boards import main as _main

    argv = list(argv) if argv is not None else sys.argv[1:]
    return _main("special_teams_phase", argv)


if __name__ == "__main__":
    raise SystemExit(main())
