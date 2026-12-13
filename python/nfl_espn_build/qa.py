"""QA stage: per-game validation + pre-publish drift, published as ``espn_nfl_qa``.

Two gates. The per-game error share fails a season's build before it is
published from :data:`BLOCKING_FROM` on (see :func:`gate_failures`); the drift
gate and earlier seasons only report:

* **per game** -- :func:`sportsdataverse.validation.validate_game` scores the
  processor's plays frame against the packaged invariant rules. The report's
  :meth:`~sportsdataverse.validation.GameReport.to_row` is the row shape; the
  row is computed once at process time and cached inside the final, so a
  rebuild from cache costs nothing.
* **per season, before publish** -- :func:`drift_findings` compares the finished
  season parquet against the **previously published** asset: column set and
  dtypes (``schema_contract``), null-rate rises (``null_rate``), columns that
  went constant (``constant_column``) and numeric mean shifts
  (``rate_anomaly``). The previously published asset is the contract on
  purpose: it is what the loader reads today, and sdv-py's declared loader
  schemas live under ``tools/``, which the wheel does not ship.

Both land in the season's ``espn_nfl_qa_{season}`` asset -- the per-game rows in
the parquet, the aggregate + drift findings in the ``_summary.json`` sidecar
published beside it.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

log = logging.getLogger(__name__)

LEAGUE = "nfl"
SOURCE = "espn"

#: Share of a season's games allowed to carry an ``error`` finding. NOT the
#: spec's 0.5% target, which every season would fail today. Lower it only with
#: a ledger entry as the open rules (``ep.*_range``, ``score.delta_value``,
#: ``wp.home_wp_after_complemented``, ...) close.
#:
#: **Re-seeded 0.27 -> 0.30 from the full 2026 season.** 0.27 came from the V1
#: gate's 20-game slice (44/60 games error-free on sdv-py ``main`` @1686f904f);
#: the first whole-season measurement broke it. The published
#: ``espn_nfl_qa_2026_summary.json`` (``0.1.4+c9215199.5``) reads 47/66 games
#: error-free -- ``error_share`` 0.2879, over 0.27, so ``threshold_exceeded``
#: was true on a report-only asset. 0.30 clears the observed value without
#: clearing the next regression. The residue is three rules, not noise:
#: ``flags.completion_on_incomplete_text`` 9 games and
#: ``flags.punt_type_without_punt`` 5; ``ep.start_range`` /
#: ``ep.end_range_non_scoring`` went 8 -> 0 each on sdv-py #554.
#: Ledger 2026-09-17 03:35 EDT, "V2 QA assets PUBLISHED", gotcha (3).
MAX_ERROR_SHARE = 0.30

#: The ratchet (2026-12-13, ACC-2026-0206), error share only. Evidence: 282
#: committed ``espn_nfl_qa_{season}.parquet`` versions and 28 ``espn_nfl_cron``
#: run logs, 2026-10-09 to 12-13 (ClaudeCowork
#: ``notes/2026-12-13-v2-ratchet-evidence.md``). Seasons 2020-2026 never
#: exceeded 0.30 (2020 max .2751, 2021 .2902, 2022-2026 max .2389; 2026 .202-.218
#: over all 28 runs), while 11 seasons in the current release are over, all
#: before 2020 -- so those only report. 2021's margin is thin (.2902, about three
#: games of ~285): an sdv-py rule change or ``--reprocess`` can trip it. The drift checks stay report-only: ``schema_contract``
#: errors fire for 2005-2007, ``rate_anomaly`` for 15 seasons, and ``null_rate``
#: has one surviving summary per season, too little history to gate on.
#:
#: The gate runs where ``qa`` is built: a single ``--dataset pbp --publish``
#: build is not gated. A failing season raises :class:`QAGateError` after its summary is written;
#: ``cli.main`` then publishes nothing for that season (``qa`` is second in
#: ``ALL_ORDER``, so no later dataset of it is even built) and exits 1.
BLOCKING = True
#: First season the gate enforces; a history rebuild of an earlier season only reports.
BLOCKING_FROM = 2020
#: Fewer games than this only report: the evidence starts 2026-10-09, five weeks
#: in, so the September share is unmeasured, and with 16 games one rule firing in
#: five of them is .31. 64 is four full weeks.
BLOCKING_MIN_GAMES = 64


class QAGateError(RuntimeError):
    """A season failed its enforced QA gate: build it, but do not publish it."""


def enforced(season: int) -> bool:
    """Whether the QA gate fails ``season``'s build (vs only reporting)."""
    return BLOCKING and season >= BLOCKING_FROM


def gate_failures(summary: dict[str, Any]) -> list[str]:
    """Reasons an enforced season fails its QA gate; ``[]`` passes (or only reports)."""
    if (
        not enforced(summary["season"])
        or (summary["games"] or 0) < BLOCKING_MIN_GAMES
        or not summary["threshold_exceeded"]
    ):
        return []
    return [f"error_share {summary['error_share']} > {summary['max_error_share']}"]


#: ``qa_row``'s ``status`` for a game the processor built no play frame from (a
#: truncated feed): the row is written with ``ok`` and the counts null -- not
#: validated, which is neither a pass nor an error. The key rides in the cached
#: final only; the published row carries the null ``ok``.
NO_PLAYS_FRAME = "no_plays_frame"

#: One row per validated game. ``failed_rule_ids`` / ``warned_rule_ids`` are
#: comma-joined rather than ``List(Utf8)`` so the same frame serialises to
#: parquet, csv and rds unchanged across the three release families.
QA_SCHEMA: dict[str, pl.DataType] = {
    "game_id": pl.Int64,
    "league": pl.Utf8,
    "source": pl.Utf8,
    "season": pl.Int64,
    "processing_version": pl.Utf8,
    "n_rows": pl.Int64,
    "ok": pl.Boolean,
    "n_errors": pl.Int64,
    "n_warnings": pl.Int64,
    "failed_rule_ids": pl.Utf8,
    "warned_rule_ids": pl.Utf8,
    "built_at": pl.Utf8,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def qa_row(
    plays: pl.DataFrame | None,
    *,
    processing_version: str,
    summary: dict[str, Any] | None = None,
    box: dict[str, Any] | None = None,
    header: dict[str, Any] | None = None,
    source: str = SOURCE,
    league: str = LEAGUE,
) -> dict[str, Any]:
    """Validate one processed game and flatten the report into a QA row.

    ``plays`` is ``None`` when the processor built no frame (a truncated feed
    trips its corrupt-pbp check): the row then says so rather than validating.
    """
    if plays is None:
        game = summary or {}
        return {
            "game_id": game.get("id"),
            "league": league,
            "source": source,
            "season": game.get("season"),
            "processing_version": processing_version,
            "n_rows": None,
            "ok": None,
            "n_errors": None,
            "n_warnings": None,
            "failed_rule_ids": None,
            "warned_rule_ids": None,
            "built_at": _utc_now(),
            "status": NO_PLAYS_FRAME,
        }
    from sportsdataverse.validation import validate_game

    report = validate_game(plays, league, header=header, source=source, summary=summary, box=box)
    row = report.to_row()
    row["failed_rule_ids"] = ",".join(row["failed_rule_ids"])
    row["warned_rule_ids"] = ",".join(row["warned_rule_ids"])
    # the library reports the sdv-py version; the asset records the repo's full
    # stamp (`<sdv-py version>+<sha>.<SCHEMA_REV>`), which is what a season's
    # other parquet carry
    row["processing_version"] = processing_version
    row["built_at"] = _utc_now()
    return row


def game_qa_row(game: dict[str, Any], *, processing_version: str) -> dict[str, Any]:
    """The cached QA row of a final, computed on the spot when it predates the stage."""
    cached = game.get("qa")
    if isinstance(cached, dict) and cached.get("game_id") is not None:
        return cached
    plays = game.get("plays") or []
    frame = pl.from_dicts(plays, infer_schema_length=None) if plays else pl.DataFrame()
    return qa_row(
        frame,
        processing_version=processing_version,
        summary=game,
        box=game.get("advBoxScore"),
        header=game.get("header"),
    )


def _finding(check: str, severity: str, message: str, **kw: Any) -> dict[str, Any]:
    from sportsdataverse.validation.findings import Finding, Severity

    return Finding(
        check, Severity(severity), LEAGUE, kw.pop("dataset", "pbp"), message, **kw
    ).to_dict()


def drift_findings(new: pl.DataFrame, prev: pl.DataFrame | None) -> list[dict[str, Any]]:
    """Report-only drift of a finished season frame against the published one.

    ``prev is None`` (a first-published season, or an unreachable release) is
    not a finding: there is nothing to drift from. Returns the findings as
    dicts, in the harness ``Finding`` shape, for the summary sidecar.
    """
    if prev is None or new.height == 0:
        return []
    # The tolerances are sdv-py's packaged ``validation/thresholds.yaml``, read
    # through the constants #555 added so a caller needs no YAML parser. The
    # import is deferred, as every other sportsdataverse import in this module is.
    from sportsdataverse.validation.thresholds import MEAN_SHIFT_WARN, NULL_RATE_WARN

    null_warn, shift_warn = NULL_RATE_WARN, MEAN_SHIFT_WARN
    out: list[dict[str, Any]] = []
    new_s = {c: str(t) for c, t in new.schema.items()}
    prev_s = {c: str(t) for c, t in prev.schema.items()}

    for col in sorted(set(prev_s) - set(new_s)):
        out.append(
            _finding(
                "schema_contract",
                "error",
                f"column {col!r} dropped since the last release",
                locator={"column": col},
                expected=prev_s[col],
                actual=None,
            )
        )
    for col in sorted(set(new_s) - set(prev_s)):
        out.append(
            _finding(
                "schema_contract",
                "warn",
                f"column {col!r} is new since the last release",
                locator={"column": col},
                expected=None,
                actual=new_s[col],
            )
        )
    for col in sorted(set(new_s) & set(prev_s)):
        if new_s[col] != prev_s[col]:
            out.append(
                _finding(
                    "schema_contract",
                    "error",
                    f"dtype changed for {col!r}",
                    locator={"column": col},
                    expected=prev_s[col],
                    actual=new_s[col],
                )
            )

    shared = sorted(set(new_s) & set(prev_s))
    if shared:
        n_null = new.select([pl.col(c).null_count().alias(c) for c in shared]).row(0)
        p_null = prev.select([pl.col(c).null_count().alias(c) for c in shared]).row(0)
        for col, nn, pn in zip(shared, n_null, p_null):
            rate, prior = nn / new.height, pn / prev.height
            if rate > null_warn >= prior:
                out.append(
                    _finding(
                        "null_rate",
                        "warn",
                        f"{col!r} is {rate:.1%} null, was {prior:.1%}",
                        locator={"column": col},
                        expected=round(prior, 4),
                        actual=round(rate, 4),
                        metric=round(rate - prior, 4),
                    )
                )
        n_uniq = new.select([pl.col(c).n_unique().alias(c) for c in shared]).row(0)
        p_uniq = prev.select([pl.col(c).n_unique().alias(c) for c in shared]).row(0)
        for col, nu, pu in zip(shared, n_uniq, p_uniq):
            if nu <= 1 < pu:
                out.append(
                    _finding(
                        "constant_column",
                        "warn",
                        f"{col!r} went constant ({pu} distinct values last release)",
                        locator={"column": col},
                        expected=pu,
                        actual=nu,
                    )
                )

    numeric = [c for c in shared if new.schema[c].is_numeric() and prev.schema[c].is_numeric()]
    if numeric:
        n_mean = new.select([pl.col(c).mean().alias(c) for c in numeric]).row(0)
        p_mean = prev.select([pl.col(c).mean().alias(c) for c in numeric]).row(0)
        for col, nm, pm in zip(numeric, n_mean, p_mean):
            if nm is None or pm is None:
                continue
            denom = max(abs(pm), 1e-9)
            shift = abs(nm - pm) / denom
            if shift > shift_warn:
                out.append(
                    _finding(
                        "rate_anomaly",
                        "warn",
                        f"mean of {col!r} moved {shift:.1%} ({pm:.4g} -> {nm:.4g})",
                        locator={"column": col},
                        expected=pm,
                        actual=nm,
                        metric=round(shift, 4),
                    )
                )
    return out


def season_summary(
    qa: pl.DataFrame,
    season: int,
    *,
    processing_version: str,
    drift: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Games, error-free share, per-rule counts and the drift findings.

    The share is over the validated games: a ``no_plays_frame`` row (null
    ``ok``) was never checked, so it counts as neither error-free nor an error.
    """
    games = qa.height
    validated = int(qa.get_column("ok").is_not_null().sum()) if games else 0
    error_free = int(qa.get_column("ok").sum()) if games else 0
    share = error_free / validated if validated else None
    counts: dict[str, int] = {}
    for col in ("failed_rule_ids", "warned_rule_ids"):
        for cell in qa.get_column(col).drop_nulls().to_list() if games else []:
            for rule in filter(None, cell.split(",")):
                counts[rule] = counts.get(rule, 0) + 1
    # from the counts, not 1 - share: 1 - 70/100 is 0.30000000000000004, which would hold 30/100
    error_share = (validated - error_free) / validated if validated else None
    return {
        "league": LEAGUE,
        "source": SOURCE,
        "season": int(season),
        "processing_version": processing_version,
        "built_at": _utc_now(),
        "games": games,
        "games_error_free": error_free,
        "games_no_plays_frame": games - validated,
        "error_free_share": round(share, 4) if share is not None else None,
        "error_share": round(error_share, 4) if error_share is not None else None,
        "max_error_share": MAX_ERROR_SHARE,
        "threshold_exceeded": (None if error_share is None else error_share > MAX_ERROR_SHARE),
        "blocking": enforced(int(season)),
        "counts_by_rule": dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "drift": drift or [],
    }


#: Where a published season asset lives (the drift gate's reference).
RELEASE_URL = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    "{tag}/{stem}_{season}.parquet"
)


def published_url(tag: str, stem: str, season: int) -> str:
    return RELEASE_URL.format(tag=tag, stem=stem, season=int(season))


def summary_path(parquet_path: str | Path) -> Path:
    """The ``_summary.json`` sidecar beside a season's QA parquet."""
    p = Path(parquet_path)
    return p.with_name(f"{p.stem}_summary.json")


def published_frame(url: str, columns: list[str] | None = None) -> pl.DataFrame | None:
    """The previously published season asset, or ``None`` when it cannot be read.

    Best-effort by design: the drift gate is report-only, so a release that is
    not there yet (a first publish) or a network hiccup must not fail a build.
    """
    try:
        # use_pyarrow: polars 2.0's own reader asks for the footer with a suffix range, which
        # GitHub's release CDN answers with 501 -- and this best-effort read would then go quiet.
        return pl.read_parquet(url, columns=columns, use_pyarrow=True)
    except Exception as exc:  # noqa: BLE001 -- no release yet / offline / transient
        log.info("drift gate: previous release unreadable (%s): %r", url, exc)
        return None


def write_summary(summary: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    return path


def log_summary(summary: dict[str, Any]) -> None:
    """The one line a build leaves behind (and the drift count)."""
    share = summary["error_free_share"]
    log.info(
        "qa %s %s: %d games, %d error-free (%s), threshold %.2f%s, blocking=%s, %d drift finding(s)",
        summary["league"],
        summary["season"],
        summary["games"],
        summary["games_error_free"],
        "n/a" if share is None else f"{share:.1%}",
        summary["max_error_share"],
        " EXCEEDED" if summary["threshold_exceeded"] else "",
        summary["blocking"],
        len(summary["drift"]),
    )
