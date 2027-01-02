"""Stage 16 -- NFL officials: the officials of each game.

Thin numbered entry over ``nfl_model_publish.league_reports`` (table ``officials``); args forward verbatim to
its CLI. Publishes ``nfl_officials`` only with ``--publish``. See that module's docstring.

Usage::

    python -m nfl_data_16_officials --seasons 2026
    python -m nfl_data_16_officials --seasons 1999:2026 --publish --dry-run
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from nfl_model_publish.league_reports import main as _main

    argv = list(argv) if argv is not None else sys.argv[1:]
    return _main("officials", argv)


if __name__ == "__main__":
    raise SystemExit(main())
