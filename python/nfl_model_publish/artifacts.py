"""Upload NFL model artifacts (.ubj + model-card .json) to a GitHub release.

Card sidecar naming (from model_training.play_level.model_card):
    ``write_model_card`` writes ``Path(model_path).with_suffix(".json")``,
    so a model file ``ep.ubj`` has its card at ``ep.json`` (same stem).
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

from sportsdataverse.release import upload_release_sidecars

GH_TIMEOUT_SECONDS = 300
#: a GitHub 5xx mid-reprocess failed a whole season after its rebuild (3 times on 2026-12-05)
GH_ATTEMPTS, GH_BACKOFF_S = 4, 15.0
#: retry only what a repeat can fix: a 5xx, a dropped connection or one never made (DNS, dial), never a 4xx
_TRANSIENT = re.compile(
    r"HTTP 5\d\d|connection (reset|refused)|timed? ?out|unexpected EOF|TLS handshake"
    r"|error connecting to|dial tcp|no such host|the release exists",
    re.IGNORECASE,
)
#: the token's hourly API budget is spent (a 403 a repeat CAN fix, after the reset GitHub names)
_RATE_LIMITED = re.compile(r"API rate limit exceeded|secondary rate limit", re.IGNORECASE)
#: core API calls an upload leaves for the other publishers sharing the token; below it, wait
GH_RESERVE = 500
#: rate-limit pauses one call may take; they do not count against GH_ATTEMPTS
GH_RATE_PAUSES = 2

# Release-notes body used when auto-creating a missing release.
#: Release sidecar metadata: the loader a consumer reads each tag through.
#: R's sportsdataverse_save() writes this as package_function.txt/.json beside
#: every published asset; the Python publisher dropped it along with the
#: timestamp pair, so the nfl_* tags have never carried either. The model-artifact
#: tags have no reader -- they are consumed by sdv-py at model-load time, not by a
#: loader -- so they name their producer, the convention the ncaa_*_rapm tags
#: already carry on their published sidecars. A tag that is not listed still gets
#: its timestamp re-stamped; it just ships no package_function.
PKG_FUNCTION: dict[str, str] = {
    "nfl_4th_down_models": "python/nfl_model_publish/decision_models_artifacts.py",
    "nfl_adjusted_breakdowns": "python/nfl_data_12_adjusted_breakdowns.py",
    "nfl_defense_vs_position": "python/nfl_data_08_defense_vs_position.py",
    "nfl_espn_qbr": "sportsdataverse.nfl.load_nfl_espn_qbr()",
    "nfl_injuries": "sportsdataverse.nfl.load_nfl_injury_report()",
    "nfl_metric_curves": "python/nfl_data_07_metric_curves.py",
    "nfl_model_artifacts": "python/nfl_model_publish/artifacts.py",
    "nfl_model_pbp": 'sportsdataverse.nfl.load_nfl_pbp(source="sdv")',
    "nfl_officials": "sportsdataverse.nfl.load_nfl_game_officials()",
    "nfl_paper_index_games": "python/nfl_data_09_paper_index_games.py",
    "nfl_player_stats": 'sportsdataverse.nfl.load_nfl_player_stats(source="sdv")',
    "nfl_player_war": "python/nfl_data_11_player_war.py",
    "nfl_players": 'sportsdataverse.nfl.load_nfl_players(source="sdv")',
    "nfl_ratings_weekly": "sportsdataverse.nfl.load_nfl_ratings_weekly()",
    "nfl_rosters": 'sportsdataverse.nfl.load_nfl_rosters(source="sdv")',
    "nfl_special_teams_phase": "python/nfl_data_13_special_teams_phase.py",
    "nfl_team_adjustment_ledger": "python/nfl_data_10_team_adjustment_ledger.py",
    "nfl_team_stats": 'sportsdataverse.nfl.load_nfl_team_stats(source="sdv")',
    "nfl_team_week_profile": "python/nfl_data_14_team_week_profile.py",
}


_RELEASE_BODY = {
    "nfl_injuries": (
        "The NFL's weekly injury report from NFL.com's feed, one file per season from 2009, regular "
        "season + postseason, as parquet + rds + csv.gz. One row per player and week: game status, "
        "practice status, the injuries named for each, and the status of each practice day. Column "
        "names and week numbers are nflverse's; player ids are gsis ids."
    ),
    "nfl_officials": (
        "The officials of each NFL game, one file per season from 1999, regular season + postseason, "
        "as parquet + rds + csv.gz. One row per official and game with the position worked. Crews "
        "come from ESPN's game summaries, or from nflverse where ESPN's crew is missing or wrong "
        "(the source column says which). Every game from 2002 has a crew; before 2002 most games "
        "list only the referee. game_id is the ESPN event id beside nflverse_game_id."
    ),
    "nfl_adjusted_breakdowns": (
        "NFL team breakdowns (EPA and success by down, play type, half and quarter, offense and "
        "defense): sdv-py nfl_adjusted_breakdowns over the season's nfl_model_pbp, one file per "
        "season from 1999, regular season only, as parquet + rds + csv.gz. One row per team "
        "(ESPN team_id); each breakdown's raw value, display-shrunk value, plays and rank. No NFL "
        "breakdown passes the opponent-adjustment rule, so the _adj columns are null."
    ),
    "nfl_special_teams_phase": (
        "NFL special teams by phase: sdv-py nfl_special_teams_phase over the season's "
        "nfl_model_pbp, one file per season from 1999, regular season only, as parquet + rds + "
        "csv.gz. One row per team (ESPN team_id): punt, kickoff, punt-return and kick-return EPA "
        "per opportunity (raw and shrunk), field goals made over expected, and the per-game total."
    ),
    "nfl_team_week_profile": (
        "NFL team-week matchup profile: sdv-py nfl_team_week_profile over the season's "
        "nfl_model_pbp, one file per season from 1999, regular season + postseason, as parquet + "
        "rds + csv.gz. One row per (game, team, side): efficiency and neutral-script tendencies "
        "for the game, each one's season to date from strictly earlier weeks, and that week's "
        "rank. game_id is the ESPN event id beside nflverse_game_id."
    ),
    "nfl_model_artifacts": (
        "NFL model bundle read by sportsdataverse-py: every NFL model as <model>.ubj + "
        "<model>.card.json (punt: punt_data.parquet, no card), and MANIFEST.json (the "
        "cfb_model_artifacts format)."
    ),
    "nfl_model_pbp": (
        "NFL compiled play-by-play (EP/WP/QBR enriched; Python-built), one season per "
        "model_pbp_{season}, and the play-level training frame nfl_pbp_train_{season}, each as "
        "parquet + rds + csv.gz. nfl_pbp_train keeps every play-by-play column beside its labels: "
        "the model outputs (ep, wp, cp, epa, ...) and outcomes (result, final scores) are NOT "
        "features, and ep / wp / cp are in-sample for the seasons the shipped models were fit on."
    ),
    "nfl_rosters": (
        "SDV-native NFL season rosters (ESPN-sourced; Python-built)."
    ),
    "nfl_players": (
        "SDV-native NFL player index (ESPN athlete crosswalk; Python-built)."
    ),
    "nfl_player_stats": (
        "SDV-native NFL player stats (week-level, REG+POST; aggregated from "
        "SDV-native play-by-play; Python-built)."
    ),
    "nfl_espn_qbr": (
        "SDV-native ESPN Total QBR -- qualified-passer leaderboard (season + week; "
        "ESPN fitt/v3 isqualified=true; values byte-match nflverse espn_data's "
        "qualified rows). Python-built."
    ),
    "nfl_metric_curves": (
        "NFL rate curves along a continuous axis, one file per season: FG% by kick "
        "distance, completion% and EPA by air-yards bucket, 4th-down conversion by "
        "yards to go and success by down x distance, each bucket with attempts, "
        "successes, rate and EPA per attempt, for the league, every team and every "
        "credited kicker / passer (regular season + postseason). Built by stage 07 from "
        "nfl_model_pbp, so it spans the same seasons; a season whose pbp carries no "
        "air yards has no air-yards rows. Ids: team entity_id / team_id are the ESPN "
        "team id; player entity_id is the ESPN athlete id re-keyed from nflfastR via the "
        "players master, with gsis_id kept alongside -- a player with no ESPN match "
        "keeps entity_id = gsis_id and id_source = gsis."
    ),
    "nfl_defense_vs_position": (
        "What each NFL defense allowed to quarterbacks, running backs, wide receivers "
        "and tight ends, one file per season from 1999 (the first nfl_model_pbp season): "
        "one row per (season, team_id, position_group), regular season + postseason. "
        "EPA per play, success rate and explosive rate allowed, plus sack rate (QB), "
        "rushing yards per carry (RB) and receiving yards per target (WR, TE), each "
        "with a 0-100 percentile among the defenses with 3+ games in that position "
        "group, where higher is always the better defense. team_id is the ESPN team "
        "id; position groups come from the nflverse season roster on the gsis id. WR "
        "and TE rates are on targets naming a receiver: unattributed_target_share is "
        "the share of passes thrown against the defense that name none (about 4% in "
        "2024, throwaways; about 40% in 2003-2008, when the play-by-play names no "
        "receiver on any incompletion or interception, so those six seasons' WR and "
        "TE rows are completions only). Built by stage 08 with sdv-py "
        "defense_vs_position."
    ),
    # No fit years here on purpose: they live in sportsdataverse.analytics.paper_index, and
    # importing it in this module would stop every publish stage on an sdv-py older
    # than the port (cfbfastR-cfb-data hit exactly that, e3e4a4e8).
    "nfl_paper_index_games": (
        "Game on Paper's Paper Index for the NFL, one file per season from 2002 (the "
        "first espn_nfl_pbp season): one row per team per scored game with paper_share, "
        "the team's deserved-win probability from eight performance margins (success, "
        "explosive plays, explosiveness, scoring-opportunity conversion, points per "
        "opportunity, field position, havoc, turnovers), the opponent's share, the "
        "eight margins and whether the team won. A game is scored when it is completed, "
        "has a winner (a tie has no row) and both sides ran 20+ scrimmage snaps; the Pro "
        "Bowl is out. Preseason (season_type 1, from 2026), regular season (2) and "
        "postseason (3) are all in: filter season_type before summing. game_id and "
        "team_id are the ESPN ids. paper_index_span says where the season sits against "
        "the fit: train = that season's games were part of the fit, so its shares are "
        "in-sample; holdout = scored out of sample at fit time; out_of_span = never seen "
        "by the fit and never evaluated (the spans are sportsdataverse.analytics.paper_index's "
        "TRAIN_SEASONS and HOLDOUT_SEASONS). The regular-season sums are the "
        "deserved_wins / luck_wins / luck_z columns of nfl_team_summaries. Built by "
        "stage 09 with sdv-py paper_index_games from espn_nfl_pbp."
    ),
    "nfl_player_war": (
        "Offensive player wins above replacement by the nflWAR method (Yurko, Ventura and Horowitz "
        "2019): sdv-py nfl_player_war over the season's nfl_model_pbp, one file per season from 2006 "
        "(air and yards-after-catch WPA start there), regular season only, as parquet + rds + csv.gz. "
        "One row per QB / RB / FB / WR / TE player-season, keyed by the GSIS player_id: plays, the "
        "replacement-level flags, WPA per play above replacement (air_ipa, yac_ipa, rush_ipa), the "
        "WAR components and war, and nflWAR's drive-level resampling interval (war_sd, war_lower, "
        "war_upper over n_boot resamples, 200 published). war is null only where a position has no "
        "replacement-level player, which a part season can produce. Built by stage 11; the current "
        "season is rebuilt on Tuesdays."
    ),
    "nfl_team_adjustment_ledger": (
        "nfl_team_summaries' opponent-adjusted net EPA per play (net_adj_epa) laid out game by "
        "game, one file per season from 1999, regular season only, as parquet + rds + csv.gz: one "
        "row per team per game with the team's raw net EPA/play on the fit's plays, the schedule "
        "term (the opponent's fitted offense minus its fitted defense), the game's weight and its "
        "contribution, and how far leaving the game out moves the team (game_influence). A team's "
        "contributions sum to its net_adj_epa in nfl_team_summaries (checked to 1e-9 before "
        "upload). team_id / opponent_id are the ESPN team ids; game_id is the ESPN event id (null "
        "where nfl-raw's crosswalk has none, some 1999 games) with nflverse_game_id alongside. Built by stage 10 with sdv-py "
        "cfb_adjusted_epa_ledger on stage 06's own plays."
    ),
}


def plan_uploads(models_dir) -> list[Path]:
    """Discover model files + their card sidecars in *models_dir*.

    For each ``*.ubj`` found, pairs it with its sidecar card: a ``.json`` file
    sharing the same stem (e.g. ``ep.ubj`` + ``ep.json``).  The card is
    included only when it exists.

    Args:
        models_dir: Directory containing ``*.ubj`` model files (and optionally
            their ``.json`` card sidecars).

    Returns:
        De-duplicated list of :class:`pathlib.Path` objects in stable order
        (model first, then its card).
    """
    models_dir = Path(models_dir)
    seen: set[Path] = set()
    out: list[Path] = []

    for model_path in sorted(models_dir.glob("*.ubj")):
        if model_path not in seen:
            seen.add(model_path)
            out.append(model_path)
        # Card sidecar: same stem, .json extension
        card_path = model_path.with_suffix(".json")
        if card_path.exists() and card_path not in seen:
            seen.add(card_path)
            out.append(card_path)

    return out


def _core_budget() -> tuple[int, int] | None:
    """``(remaining, reset epoch)`` of the token's core API budget, or ``None`` if unreadable.

    ``GET /rate_limit`` does not count against the budget.
    """
    jq = '.resources.core | "\\(.remaining) \\(.reset)"'
    try:
        p = subprocess.run(
            ["gh", "api", "rate_limit", "--jq", jq], capture_output=True, text=True, timeout=60
        )
        remaining, reset = p.stdout.split()
        return int(remaining), int(reset)
    except (subprocess.SubprocessError, OSError, ValueError):
        return None


def _wait_for_reset(below: int, *, fallback: float = 0.0) -> None:
    """Sleep until GitHub's named reset when fewer than ``below`` core calls are left.

    ``fallback`` seconds when the budget is fine or unreadable (a secondary limit names no reset).
    """
    budget = _core_budget()
    if budget is not None and budget[0] < below:
        wait = min(max(budget[1] - time.time(), 0.0) + 5.0, 3700.0)
        print(
            f"gh: {budget[0]} core API calls left; pausing {wait:.0f}s for the reset",
            file=sys.stderr,
        )
    else:
        wait = fallback
    if wait:
        time.sleep(wait)


def _why_not_found(args: list[str]) -> str:
    """The real reason behind a ``gh release`` command's "release not found".

    gh looks a tag up twice at once, REST for a published release and GraphQL for a draft, and says
    "release not found" when either one does. A spent REST budget (GraphQL has its own) or a 5xx is
    hidden that way for a release that is published, so ask REST alone: only its 404 means missing.
    """
    flag = next((f for f in ("--repo", "-R") if f in args), None)
    repo = args[args.index(flag) + 1] if flag else "{owner}/{repo}"  # gh fills in the checkout's repo
    try:
        p = subprocess.run(
            ["gh", "api", f"repos/{repo}/releases/tags/{args[2]}", "--silent"],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        return "release lookup timed out"
    if p.returncode == 0:
        return "gh missed the tag, but the release exists"
    why = (p.stderr or "").strip()
    return "release not found" if "HTTP 404" in why else why


def gh_retry(args: list[str], *, timeout: float = 1800) -> str:
    """Run ``gh``; retry a transient failure with backoff, raise anything else at once.

    Every upload is ``--clobber``, so a repeat is safe. Each failed try is printed with its
    stderr, and the last one raises ``CalledProcessError`` (or ``TimeoutExpired``). The token's
    API budget is shared with the other publishers: an upload first waits for the reset when
    fewer than :data:`GH_RESERVE` calls are left, and a rate-limit 403 waits for it (up to
    :data:`GH_RATE_PAUSES` times, not counted as tries) instead of failing. "release not found"
    is checked first (:func:`_why_not_found`), so it is never raised for a published release.
    """
    if args[:2] == ["release", "upload"]:
        _wait_for_reset(GH_RESERVE)
    attempt = pauses = 0
    while attempt < GH_ATTEMPTS:
        attempt += 1
        try:
            p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:  # a hung upload is worth another try
            if attempt == GH_ATTEMPTS:
                raise
            why = f"timed out after {timeout}s"
        else:
            if p.returncode == 0:
                return p.stdout
            why = (p.stderr or "").strip()
            if args[0] == "release" and "release not found" in why.lower():
                why = _why_not_found(args)
            if _RATE_LIMITED.search(why) and pauses < GH_RATE_PAUSES:
                pauses += 1
                attempt -= 1  # a pause is not a try
                print(f"gh {args[:2]} rate-limited: {why}", file=sys.stderr)
                _wait_for_reset(50, fallback=60.0)
                continue
            if attempt == GH_ATTEMPTS or not _TRANSIENT.search(why):
                print(f"gh {args[:2]} failed (try {attempt}/{GH_ATTEMPTS}): {why}", file=sys.stderr)
                raise subprocess.CalledProcessError(p.returncode, ["gh", *args], p.stdout, why)
        wait = GH_BACKOFF_S * attempt
        print(
            f"gh {args[:2]} failed (try {attempt}/{GH_ATTEMPTS}), retrying in {wait:.0f}s: {why}",
            file=sys.stderr,
        )
        time.sleep(wait)
    raise AssertionError("unreachable")


def _gh_runner(args: list) -> None:
    gh_retry(args, timeout=GH_TIMEOUT_SECONDS)


def _gh_release_exists(tag: str, repo: str) -> bool:
    """Return True if a GitHub release for *tag* already exists on *repo*.

    Only a confirmed "release not found" (see :func:`_why_not_found`) means no: any other failure is
    retried, then raised. Read as "no", a network error would create a tag that exists, or publish a
    one-season manifest over a full one.
    """
    try:
        gh_retry(["release", "view", tag, "--repo", repo, "--json", "tagName"], timeout=GH_TIMEOUT_SECONDS)
    except subprocess.CalledProcessError as exc:
        if "release not found" in (exc.stderr or "").lower():
            return False
        raise
    return True


def upload_artifacts(
    models_dir,
    tag: str,
    repo: str,
    *,
    pattern: str | None = None,
    dry_run: bool = False,
    runner=None,
    exists_check=None,
) -> dict:
    """Upload each discovered artifact to the *tag* release on *repo*.

    By default (``pattern=None``) the uploaded set is each ``*.ubj`` model plus
    its ``.json`` card sidecar (:func:`plan_uploads`).  Pass *pattern* to upload
    a flat glob instead (e.g. ``"roster_*.parquet"`` or ``"players.parquet"``);
    no card-sidecar pairing is done in that mode.

    The release is created if it does not already exist (``gh release upload``
    does not create one), so a single call is self-sufficient.  *runner* and
    *exists_check* are injectable for hermetic testing.

    Args:
        models_dir: Directory containing the artifact files.
        tag: GitHub release tag (e.g. ``"nfl_model_artifacts"``).
        repo: GitHub repository slug (e.g. ``"sportsdataverse/sportsdataverse-data"``).
        pattern: Optional glob (relative to *models_dir*) selecting a flat set of
            files to upload. When ``None``, falls back to the ``*.ubj`` + card
            discovery in :func:`plan_uploads`.
        dry_run: When True, print what would be done without touching the network.
        runner: Callable ``(args: list) -> None`` that executes a ``gh`` sub-command
            (injectable for testing; defaults to :func:`_gh_runner`).
        exists_check: Callable ``(tag: str, repo: str) -> bool`` that checks whether
            the release already exists (injectable for testing; defaults to
            :func:`_gh_release_exists`).

    Returns:
        A dict with keys ``uploaded`` (int), ``files`` (list[str]),
        ``tag`` (str), and ``created_release`` (bool).
    """
    run = runner or _gh_runner
    exists = exists_check or _gh_release_exists
    if pattern is None:
        files = plan_uploads(models_dir)
    else:
        files = sorted(Path(models_dir).glob(pattern))
    created_release = False

    if dry_run:
        print(f"[dry-run] would ensure release {repo}:{tag} exists")
    elif not exists(tag, repo):
        body = _RELEASE_BODY.get(tag, f"{tag} (auto-created by nfl_model_publish).")
        run(["release", "create", tag, "--repo", repo, "--title", tag, "--notes", body])
        created_release = True

    uploaded = 0
    for f in files:
        if dry_run:
            print(f"[dry-run] would upload {f} -> {repo}:{tag}")
            continue
        run(["release", "upload", tag, str(f), "--repo", repo, "--clobber"])
        uploaded += 1

    # stamp LAST so the timestamp describes a finished upload, and only when
    # something actually uploaded -- a stamp on a no-op run would claim data
    # moved when it did not
    if uploaded:
        upload_release_sidecars(tag, runner=run, pkg_function=PKG_FUNCTION.get(tag), repo=repo)

    return {
        "uploaded": uploaded,
        "files": [str(f) for f in files],
        "tag": tag,
        "created_release": created_release,
    }
