"""Stage 12 -- NFL adjusted breakdowns: EPA and success by down, play type, half and quarter per team (raw, shrunk; the college board refit on NFL seasons).

Thin numbered entry over ``nfl_team_summaries.team_boards`` (table ``adjusted_breakdowns``); args forward
verbatim to its CLI. Publishes ``nfl_adjusted_breakdowns`` only with ``--publish``. See that module's docstring.

Usage::

    python -m nfl_data_12_adjusted_breakdowns --seasons 2025 --pbp-dir out/model_pbp
    python -m nfl_data_12_adjusted_breakdowns --seasons 1999:2025 --publish --dry-run
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from nfl_team_summaries.team_boards import main as _main

    argv = list(argv) if argv is not None else sys.argv[1:]
    return _main("adjusted_breakdowns", argv)


if __name__ == "__main__":
    raise SystemExit(main())
