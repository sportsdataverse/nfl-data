"""Stage 15 -- NFL injuries: the NFL's weekly injury report with each practice day's status.

Thin numbered entry over ``nfl_model_publish.league_reports`` (table ``injuries``); args forward verbatim to
its CLI. Publishes ``nfl_injuries`` only with ``--publish``. See that module's docstring.

Usage::

    python -m nfl_data_15_injuries --seasons 2026
    python -m nfl_data_15_injuries --seasons 2009:2026 --publish --dry-run
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from nfl_model_publish.league_reports import main as _main

    argv = list(argv) if argv is not None else sys.argv[1:]
    return _main("injuries", argv)


if __name__ == "__main__":
    raise SystemExit(main())
