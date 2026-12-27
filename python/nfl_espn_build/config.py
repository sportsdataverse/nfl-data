"""Dataset registry for the ``espn_nfl_*`` processed-game family.

The NFL twin of ``cfbfastR-cfb-data``'s ``cfb_data_build.config``: one
:class:`DatasetSpec` per released dataset, built one of two ways from a
per-game *final* payload (the ``NFLPlayProcess`` output, see
:mod:`nfl_espn_build.process`):

* ``block`` set -- a generic flatten of a (possibly nested) list-of-dicts block
  (``flat_block_frame``): the ten ``advBoxScore`` sections and the per-play
  participants.
* ``reshaper`` set -- a bespoke per-game reshape registered in
  :mod:`nfl_espn_build.reshapers` (pbp, team/player box pivots, drives).

The cfb family gets its finals from ``cfbfastR-cfb-raw`` (the scraper runs the
processor); ``nfl-raw`` is scraping-only, so here the processor runs in this
repo over the committed ESPN summaries + play participants and caches the
final per game.
"""

from __future__ import annotations

import functools
import json
import os
from dataclasses import dataclass
from importlib import metadata

#: Bumped when ``nfl_model_pbp`` moves, or a file's shape changes in a way the
#: sdv-py commit in the stamp does not show. An ESPN-only sdv-py fix needs no
#: bump: cached finals whose ``processing_version`` differs are reprocessed.
#: 2: NFLPlayProcess scoring_opp read the home-oriented start.yardLine
#:    instead of start.yardsToEndzone (sportsdataverse-py, 2026-09-15).
#: 3: play_participants rows carry {type}_position_id (sportsdataverse-py
#:    usage box, 2026-09-15) -- the position-group splits need them.
#: 4: the football-sources NFL game-state sweep (sportsdataverse-py #504 and
#:    #519, merged to main via #531). Replayed over 13 real nfl-raw summaries
#:    2002-2026: EP_start changes on 1,828/1,857 rows, EPA on 1,685,
#:    end.TimeSecsRem on 1,760 (N8 end clock), wp_before on 1,124 and
#:    wp_after on 1,700; the frame gains a ``roof`` column; the N5 dedupe fix
#:    recovers real plays the old filter dropped (163 -> 177 in one game).
#:    Every 0.1.4+8dbbfa2e.3 final must rebuild.
#: 5: the final carries a ``qa`` block -- the per-game
#:    ``sportsdataverse.validation.validate_game`` report, flattened by
#:    :func:`nfl_espn_build.qa.qa_row` and cut into ``espn_nfl_qa`` (V2).
#: 6: REPROCESS run #1 (sdv-py quality program): the lock moves to sdv-py 425745d294,
#:    which carries devel-nfl 2.1-2.28 (line-yards band, half-end EP/WP, pre-2009 and
#:    2009+ punt end states, kickoff touchbacks, td_play on reversed scores, Float64
#:    EP/WP), devel-cfb's three NFL hunks and the QBR re-save. Every 5 final must rebuild.
#: 7: the lock moves to sdv-py 699409c9b8: the next-snap end spot (#1025, #1026), the
#:    nflfastR-aligned EP refit with EP's nflfastR roof mapping, and ESPN roofs read from the
#:    venue id (#1027). Every 6 final must rebuild.
#: 8: the lock moves to sdv-py 8ba6275421: the Shield parser at nflverse parity (#1028) --
#:    drive_* from Shield's drive records in nflverse's format (text yard lines), relocated
#:    clubs folded to LA / LAC / LV, playoff weeks 18-22, qb_dropback before fix_scrambles.
#:    nfl_model_pbp 1999-2026 republishes in one pass. Every 7 final must rebuild.
#: 9: the lock moves to sdv-py 702b2cca15: an ESPN game with no (or an unknown) venue id takes the
#:    home team's roof, which EP/WP/CP read (#1029); Shield neutral sites stay outdoors. Every 8
#:    final must rebuild.
#: 10: the lock moves to sdv-py af7f867320: Shield venue uuids carry their real roof (#1032), so
#:     Shield-built nfl_model_pbp games at domes and retractables no longer score outdoors.
#:     Every 9 final must rebuild.
#: 11: nfl_model_pbp gains nflfastR clean_pbp's ``passer`` / ``passer_id`` / ``rusher`` / ``rusher_id`` /
#:     ``receiver`` / ``receiver_id`` (native_pbp.cli._add_player_ids), naming the target on the 2003-2008
#:     incompletions whose Shield stats carry none, and making a 1999-2005 charted scramble's QB the
#:     passer (nflfastR #536). The lock is already at sdv-py d192fe2d, past af7f867: ESPN game-path
#:     and CPOE parity with a refit cp_model (#1037) and Shield kick/penalty classes (#1138) moved
#:     output without a bump. Every 10 final must rebuild. Known difference from nflverse: 2020 HOU's
#:     David and Duke Johnson share one rusher_id (35 carries; the Shield desc has no jersey numbers).
#: 12: Shield ``UNSPECIFIED`` plays with stats and a penalty or no pass / rush / punt / FG attempt are
#:     ``no_play`` (was null), as in nflfastR's ``translate_play_type_nfl`` (sdv-py #1238, lock at
#:     118e7737). On 2025 that is 111 rows, and all 135 ``UNSPECIFIED`` rows match nflverse; the 10 with
#:     no stats stay null. ep / wp / wpa / vegas_wp do not change on any row. Every 11 final must rebuild.
#: 13: the lock moves to sdv-py main 2974302a00: ESPN credits the intended receiver on an interception and
#:     never a text fragment as a receiver (#1248); the box score counts kneels as rushes, leaves INT returns
#:     out of passing Yards and adds net pass yards (#1247); play-participant columns stay String when the
#:     athlete lookup is empty (#1251). ESPN-only changes; nfl_model_pbp moves with the sha. Every 12 final
#:     must rebuild.
#: 14: the lock moves to sdv-py main 0e664cfaef: play_type_nfl / aborted_play on the Shield and ESPN processors
#:     (#1255), ESPN cpoe in percentage points (#1261), nflverse play_by_play columns on the Shield path and
#:     nflfastR's try EP (#1265), espn_nfl_pbp_nflverse (#1266); with this repo's game-metadata and jersey
#:     columns (#100), nfl_model_pbp 2026 (cut at 18bd7e81) is 430 columns where 1999-2025 (2974302a) are 335,
#:     on the same rev 13. Every 13 final must rebuild.
#:     Re-locked before the rev-14 reprocess (only the scheduled 2026 builds had published rev 14, espn at
#:     0e664cfa and model_pbp at main), to sdv-py main 3684a3e9ab (#1270, #1273, #1274). Those mostly change
#:     the sdv-py-runtime espn_nfl_pbp_nflverse view and build_nfl_season; this repo's output changes only
#:     by the processor's nflverse_game_id, which stamp_identity overwrites when the crosswalk has an id
#:     (the column also moves into the processor's header block). Same rev: the new sha moves the stamp.
#:     Re-locked to sdv-py main 5be846a67c: ``stuffed_run`` / ``stopped_run`` count any rush, kneels excluded
#:     (#1334, moves espn_nfl_adv_team's rushing_stuff / rushing_stopped too); pass_depth / pass_direction anchor
#:     on the charted-pass phrase (#1355), which also reads the 2002-04 feed's "to the" / "across the" (#1373);
#:     a lateral's credited catcher / carrier / returner reads the box
#:     score's full name (#1359). Same rev: the new sha moves the stamp, so every 3684a3e9 final rebuilds.
#:     Re-locked to sdv-py main 604fcff052 (#1382): on the Shield path (nfl_model_pbp) a postseason overtime
#:     holds three timeouts a pair of periods and the count never goes negative; no espn_nfl_* column moves.
#:     Same rev: the new sha moves the stamp.
#: 15: the lock moves to sdv-py main ebb2538070 (0.2.0). On a non-play row, nfl_model_pbp's home_wp /
#:     vegas_home_wp / wpa / vegas_wpa and *_wp_post take their team from the row wp is filled from (#1450,
#:     nflfastR #606): measured against 604fcff0, 2025 moves wpa on 158 rows, home_wp on 100, *_wp_post on 58,
#:     and no column outside the wp / wpa family. The shape moves too: 1999-2025 (604fcff0) lack
#:     kickoff_short_of_landing_zone / kickoff_landing_zone_touchback / kickoff_end_zone_touchback, which the
#:     2026 builds since #1443 carry. Every 14 final must rebuild, espn_nfl_* included (one rev covers both).
#: 16: the lock moves to sdv-py main 09ceb8da45 (0.2.0). nfl_model_pbp's fourth-down pair reads fd_model /
#:     wp_model from the nfl_model_artifacts release instead of the frozen nfl_4th_down_models tag (#1469,
#:     #1470): measured against ebb25380, 2025 keeps its 46631 rows and shape and moves go_boost /
#:     go_wp / wp_succeed / first_down_prob on all 4290 fourth downs (go_boost by 0.43 mean, 3.46 max),
#:     make_fg_wp / fg_wp / wp_fail / miss_fg_wp on ~4200, punt_wp on 3081, the *_wp_diff trio on
#:     1709-3584, and fourth_down_recommendation on 279 (go 2008 -> 2122), no column outside that family.
#:     The rest since ebb25380 (game story, the site.api 403 retry #1476, other leagues) reaches no column
#:     this repo builds. Every 15 final must rebuild, espn_nfl_* included (one rev covers both).
#:     The models are fetched at run time from a mutable release, so neither the lock nor this rev pins
#:     them: rev 16 means fd_model.ubj sha256:a14f3e1e71fb... and wp_model.ubj sha256:912dacb9d8c1...
#:     (nfl_model_artifacts, uploaded 2026-12-03 07:36Z). Replacing either asset needs a new rev.
#: 17: the lock moves to sdv-py main 035fc894d5 (0.2.0), the December 2026 rebuild. Measured on offline
#:     builds of 1999-2026 against the published files (1999-2025 on 37cdc64c.16, 2026 on 485d631b.16):
#:     every nfl_model_pbp season keeps its rows, columns and types (1,264,845 rows).
#:     Added to this rev after that measurement: 2011 has 45 rows fewer, because native_pbp/repeats.py drops
#:     the plays the feed lists twice in 2011_13_DET_NO.
#:     espn_nfl_pbp: yardsAfterCatch and penalty.yards (2025 on) and pointAfterAttempt.id / .value (2021 on)
#:     become Int64, they were Float64 (sdv-py #1880); values do not change. In nfl_model_pbp, 1999-2025 move wp / vegas_wp on 4200-5400 rows a
#:     season and wpa on 5900-7300 (kickoffs, extra points and overtime, #1671 #1675 #1684): the mean gap to
#:     nflverse on those rows halves, 0.0236 to 0.0118 in wp. ``rush`` / ``rush_epa`` move on 260-460 rows a
#:     season (3 to 54 in 2000-2002; runs a penalty wiped out, ``native_pbp.cli._rush_from_rusher``), and jersey numbers, stadium
#:     names and the 1999-2005 feed columns follow nflverse (#1782). ep, epa and cp do not move but on a few rows: the EP
#:     booster stays 5fa5abcbc4cd (the 1999-2019 refit is not shipped, owner decision 2026-12-23). The punt table is the
#:     2010-2025 fit 1325157d4002, so ``punt_wp`` and what follows from it move. ``yards_gained`` is 0 instead of null on 422,000 rows with no gain (and 2 on 1,114 good two-point tries), which fixes 31,000
#:     ``fixed_drive_result`` and 15,500 ``series_result`` values, and a row with no team no longer carries a score
#:     margin or timeouts (sdv-py #1837), except 37 rows of 2000 that come from nflverse with one.
#:     The ESPN family takes the possession, play-type and yardage repairs (#1732 #1759 #1770 #1773), and its usage
#:     tables settle yards against ESPN's own player lines (#1829, ``build.UsageCache.box``). Every 16 final
#:     must rebuild, espn_nfl_* included (one rev covers both).
#:     The rows of 1999-2002 taken from nflverse also carry #147: ``kick_distance`` is null on 3,222 extra points and
#:     4 nullified kickoffs, player names in 2001-2002 use the spacing their play text uses, and 2 passers of 2001 are filled in.
#:     Three plays of 2004-2005 with an illegal forward pass past the line are runs, not passes (#1898).
#:     ESPN play text is read again (#1896 #1898 #1899). On 495 games of 2002-2026, 479 player lines (rushing, receiving,
#:     passing) match ESPN's box that did not, 4 no longer do, and QA errors go from 210 to 192. A pass or pick typed by the
#:     fumble after it is a pass, a fumbled snap is a run for no yards, and an extra point on its own row counts as a try.
#:     An extra point with a foul after it has EPA 0.08 (most had -5.92), and a touchdown whose try reads "is Good" ends at 7
#:     points, not 6. ``xp_pct`` of espn_nfl_adv_st_kickers has values in 2002-2004, where it was empty. Known fault: two
#:     plays whose text ESPN cut off before "No Play" now count as passes (320909005 play 448, 331229004 play 3543).
#:     Still 17, the combined December 2026 rebuild: the lock moves to sdv-py main 7f7b0d956c (sportsdataverse-py #1928, #1969,
#:     #1970, #2037, #2080, #2086). The rev stays 17: nfl_model_pbp does not move, and ``pbp-manifest --check`` compares the rev, so 18 would
#:     fail every play-by-play season. The commit in the stamp marks the new ESPN files.
#:     espn_nfl_pbp marks about 10,200 forced fumbles of 2005-2026 (33 before; ESPN's 2002-2004 text never says who forced one),
#:     and havoc plays go from 138,429 to about 143,900 (+4.0%). Runners, returners and recoverers with a surname of two or three
#:     words get their name and id in 2002-2004, and about 830 returns with no returner get one. The special-teams tables follow,
#:     and so does ``fumbles`` / ``havoc_total*`` in espn_nfl_adv_defensive. Paper Index shares move 0.6 of 100 on average.
#:     In 16 games of 2009-2013 that ESPN wrote in full names, names take the short form of those years: "Eric Decker" is now
#:     "E.Decker" on about 665 plays, and other name columns follow. Names of 2014 on stay full. In these games accepted
#:     penalties are now read, so espn_nfl_adv_team fills in, and turnover, receiving and usage rows follow.
#:     #1928 also corrects a few play types: the two cut-off plays named above are No Plays again, an incompletion ESPN labels
#:     an interception is an incompletion, and a run that ends in an illegal forward pass is a run.
#:     #1957 corrects win probability around at least four extra points (300912014, 310925029, 320923022, 331110033).
#:     #2037 reads an overturned pass as ruled and starts 2005 midfield snaps at the 50. #2080 counts ties, and #2086 gives
#:     target depth from the NFL's air yards (nfl-data #154).
#:     Rebuild nfl_team_summaries (stage 06) after the ESPN files: deserved_wins and the luck columns read ``havoc``.
#:     Still 17: scoring plays of 2014 on start at the NFL's snap clock in espn_nfl_* (``nfl_feed.snap_clocks``), so their
#:     EPA and win probability move a little. nfl_model_pbp does not move.
SCHEMA_REV = 17


def strict_inputs() -> bool:
    """``SDV_PY_MODELS_STRICT`` is on, as in the reprocess scripts: an input that cannot be read fails the
    season. The daily jobs leave it off and publish without the columns that input feeds (or, without the
    NFL's snap clocks, with ESPN's clock on scoring plays)."""
    return os.environ.get("SDV_PY_MODELS_STRICT", "").strip().lower() in ("1", "true", "yes")


@functools.lru_cache(maxsize=1)
def _sdv_git_sha() -> str:
    """Short commit of a git-installed sportsdataverse; ``""`` for a PyPI install.

    Both cron workflows install sdv-py from git ``main`` (the producer surface
    lands there before a release), so the version string alone cannot tell two
    library states apart -- ``0.1.4`` covers every commit between releases, and
    a lock bump alone would leave every final's stamp unchanged and reprocess
    would skip all of them. Same local-segment convention as
    ``cfbfastR-cfb-raw``'s ``PROCESSING_VERSION``.
    """
    try:
        raw = metadata.distribution("sportsdataverse").read_text("direct_url.json") or "{}"
        return str(json.loads(raw).get("vcs_info", {}).get("commit_id", ""))[:8]
    except Exception:  # noqa: BLE001 -- absent file / PyPI install / editable oddities
        return ""


def processing_version() -> str:
    """``<sdv-py version>+[<sdv-py git sha>.]<SCHEMA_REV>``.

    Stamped on every cached final, in every written parquet's file-level
    metadata, and in each dataset's manifest row, so a release tag always says
    which library state cut each season.
    """
    try:
        sdv = metadata.version("sportsdataverse")
    except metadata.PackageNotFoundError:  # pragma: no cover - editable oddities
        sdv = "unknown"
    return f"{sdv}+" + ".".join(p for p in (_sdv_git_sha(), str(SCHEMA_REV)) if p)


@dataclass(frozen=True)
class DatasetSpec:
    """How to build one released dataset from a final payload.

    Attributes:
        dataset: directory name under the output root and the registry key.
        stem: output file stem (``{stem}_{season}.parquet``).
        tag: the ``sportsdataverse-data`` release tag.
        block: nested key path to a list-of-dicts block for the generic
            flatten (e.g. ``("advBoxScore", "team")``); ``None`` for bespoke.
        reshaper: key into :data:`nfl_espn_build.reshapers.RESHAPERS`;
            ``None`` for generic-flatten datasets.
    """

    dataset: str
    stem: str
    tag: str
    block: tuple[str, ...] | None = None
    reshaper: str | None = None
    #: a ``sportsdataverse.football.usage_box`` section computed at BUILD time
    #: from the final's plays + participants (never read from the cache, so
    #: the installed sdv-py's definitions always win without a reprocess)
    usage_section: str | None = None
    #: sum the per-game usage rows into one season leaderboard
    aggregate: bool = False
    #: a ``sportsdataverse.football.tendencies`` cut over the season's plays:
    #: ``"team"`` (season x team), ``"coach"`` (season x team x head coach) or
    #: ``"careers"`` (every written coach season summed per coach, one file)
    tendencies: str | None = None
    #: ``sportsdataverse.analytics.rolling_windows`` over the WRITTEN pbp seasons through
    #: the build season (:mod:`nfl_espn_build.rolling`), not the season's finals
    rolling: bool = False


def _adv(section: str, key: str | None = None) -> DatasetSpec:
    key = key or section
    return DatasetSpec(
        f"adv_{key}", f"adv_{key}", f"espn_nfl_adv_{key}", block=("advBoxScore", section)
    )


REGISTRY: dict[str, DatasetSpec] = {
    # --- bespoke per-game reshapers -------------------------------------
    "pbp": DatasetSpec("pbp", "play_by_play", "espn_nfl_pbp", reshaper="pbp"),
    # report-only data-integrity gate (V2); one row per validated game
    "qa": DatasetSpec("qa", "espn_nfl_qa", "espn_nfl_qa", reshaper="qa"),
    "team_box": DatasetSpec("team_box", "team_box", "espn_nfl_team_box", reshaper="team_box"),
    "player_box": DatasetSpec(
        "player_box", "player_box", "espn_nfl_player_box", reshaper="player_box"
    ),
    "drives": DatasetSpec("drives", "drives", "espn_nfl_drives", reshaper="drives"),
    # --- generic flatten (top-level block) ------------------------------
    "play_participants": DatasetSpec(
        "play_participants",
        "play_participants",
        "espn_nfl_play_participants",
        block=("play_participants",),
    ),
    # --- generic flatten (advBoxScore sections; same keys as the cfb family) --
    "adv_team": _adv("team"),
    "adv_passing": _adv("pass", "passing"),
    "adv_rushing": _adv("rush", "rushing"),
    "adv_receiving": _adv("receiver", "receiving"),
    "adv_defensive": _adv("defensive"),
    "adv_turnover": _adv("turnover"),
    "adv_drives": _adv("drives"),
    "adv_situational": _adv("situational"),
    "adv_defensive_players": _adv("defensive_players"),
    "adv_specialists": _adv("specialists"),
}

#: usage / situational sections (sportsdataverse.football.usage_box), per game
#: and as season leaderboards
_USAGE_SECTIONS = (
    ("player_usage", "player_usage", "players"),
    ("position_group_usage", "position_group_usage", "position_groups"),
    ("tackles", "tackles", "tackles"),
    ("position_group_tackles", "position_group_tackles", "position_group_tackles"),
    ("team_usage", "team_usage", "teams"),
    ("drive_scripting", "drive_scripting", "drive_scripting"),
    ("st_kickers", "st_kickers", "st_kickers"),
    ("st_punters", "st_punters", "st_punters"),
    ("st_returners", "st_returners", "st_returners"),
    ("st_blocks", "st_blocks", "st_blocks"),
    ("st_team", "st_team", "st_team"),
)
for _section, _adv_key, _lb_key in _USAGE_SECTIONS:
    REGISTRY[f"adv_{_adv_key}"] = DatasetSpec(
        f"adv_{_adv_key}", f"adv_{_adv_key}", f"espn_nfl_adv_{_adv_key}", usage_section=_section
    )
    REGISTRY[f"usage_{_lb_key}"] = DatasetSpec(
        f"usage_{_lb_key}",
        f"usage_{_lb_key}",
        f"espn_nfl_usage_{_lb_key}",
        usage_section=_section,
        aggregate=True,
    )

#: team / coach tendencies (sportsdataverse.football.tendencies), shims 61-63
REGISTRY["team_tendencies"] = DatasetSpec(
    "team_tendencies", "team_tendencies", "espn_nfl_team_tendencies", tendencies="team"
)
REGISTRY["coach_tendencies"] = DatasetSpec(
    "coach_tendencies", "coach_tendencies", "espn_nfl_coach_tendencies", tendencies="coach"
)
REGISTRY["coach_careers"] = DatasetSpec(
    "coach_careers", "coach_careers", "espn_nfl_coach_careers", tendencies="careers"
)

#: last-N-events form per player / team (shim 64); tag nfl_rolling_windows, the
#: twin of cfbfastR-cfb-data's cfb_rolling_windows (no espn_ prefix on either)
REGISTRY["rolling_windows"] = DatasetSpec(
    "rolling_windows", "rolling_windows", "nfl_rolling_windows", rolling=True
)

#: The ten advanced-box datasets, in the cfb stage-04 order.
ADV_ORDER: list[str] = [
    "adv_team",
    "adv_passing",
    "adv_rushing",
    "adv_receiving",
    "adv_defensive",
    "adv_turnover",
    "adv_drives",
    "adv_situational",
    "adv_defensive_players",
    "adv_specialists",
]

#: The eleven per-game usage / special-teams datasets (shims 30-40) and their season leaderboards (50-60).
USAGE_ADV_ORDER: list[str] = [f"adv_{k}" for _, k, _ in _USAGE_SECTIONS]
USAGE_LEADERBOARD_ORDER: list[str] = [f"usage_{k}" for _, _, k in _USAGE_SECTIONS]

#: Team then coach seasons, then careers (which reads the written coach seasons).
TENDENCIES_ORDER: list[str] = ["team_tendencies", "coach_tendencies", "coach_careers"]

#: Build order for a full run (the numbered shims in ``python/`` follow it).
ALL_ORDER: list[str] = [
    "pbp",
    "qa",
    "team_box",
    "player_box",
    *ADV_ORDER,
    "play_participants",
    "drives",
    *USAGE_ADV_ORDER,
    *USAGE_LEADERBOARD_ORDER,
    *TENDENCIES_ORDER,
    # last: it reads the pbp this run just wrote
    "rolling_windows",
]
