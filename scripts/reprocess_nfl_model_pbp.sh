#!/usr/bin/env bash
# Reprocess the native nfl_model_pbp family after an sdv-py lock bump: one season at a time,
#   1. ingest + build model_pbp (--enrich, sdv-py enrich_nfl_pbp), gate it on the schedule's
#      completed games (nfl_model_publish freshness) and publish it with the season's training frame,
#      each as parquet + rds + csv.gz, only the changed files, parquet last (nfl_model_publish seasons),
#   2. stages 06 (season summaries + percentiles), 07 (metric curves), 08 (defense vs position),
#      each built into its own per-season dir and published (stage 06 uploads its whole --out dir,
#      so a shared dir would re-upload every earlier season), then stage 10 (the adjusted-EPA ledger):
#      it reconciles against the nfl_team_summaries asset 06 just uploaded, as the cron does, and does
#      not run when 06 fails (a splits / luck failure stops 06 before any upload; a failed upload can leave
#      some of its tags on the new build, and the ledger behind them until the rerun); a season whose
#      ledger fails (its games do not add up to net_adj_epa, or a read failed) is not published;
#      then stages 12-14 (the team boards: adjusted breakdowns, special teams by phase, team-week
#      profile), each publishing only the season it wrote,
#   3. copy the season's tracked tables and its model_pbp / pbp_train parquets into nfl/<table>/
#      and commit + push them, one season per commit,
#      "chore(data): NFL model_pbp + season summaries rebuild (Start: Y End: Y) [skip ci]".
# A season whose published stamp (nfl_model_pbp_in_data_repo.csv on the tag) already equals the installed
# processing_version is skipped; FORCE=1 rebuilds it anyway. Its manifest row is written only after stages
# 06-08, 10 and 12-14 publish and the commit lands, so a season that failed half-way stays stale and the rerun redoes it.
# Then the gate: every PUBLISHED season 1999..current must be in the manifest on the current SCHEMA_REV
# (nfl_espn_build/config.py), or the chain fails before player-stats / team-stats, which are rebuilt over
# that whole span (each is one all-seasons asset aggregating the pbp release, so a mixed span mixes shapes).
# Last, `nfl_data_10 --check` re-reads every published ledger 1999..current against the published summaries
# and the ledger manifest (a season with no ledger passes only when its summaries rate no team).
# A failing stage stops the chain before the season's manifest row, so the season stays stale and the rerun
# redoes it (one whose stamp was already current, under FORCE=1, still reads as current: rerun it with FORCE=1). The ledger, model_pbp and three team-board manifests are unlocked read-modify-writes: keep a
# reprocess clear of the 20:00 UTC cron, which writes them all.
# Run BEFORE scripts/reprocess_espn_nfl.sh, which reads the published nfl_model_pbp (air yards, CPOE, 2005-2008 play text).
# Stage 06's Paper Index luck columns read espn_nfl_pbp: when its EPA moved, publish stage 06 again afterward (CLAUDE.md).
#
#   bash scripts/reprocess_nfl_model_pbp.sh -s 1999 -e 2026
#   SEASONS="2011 2010" bash scripts/reprocess_nfl_model_pbp.sh
#   FORCE=1 bash scripts/reprocess_nfl_model_pbp.sh -s 2024
#   tail -f logs/reprocess_nfl_model_pbp_$(date -u +%Y%m%d).log
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

START=""; END=""
while getopts s:e: flag; do
  case "$flag" in s) START=$OPTARG;; e) END=$OPTARG;; *) echo "usage: $0 -s YYYY [-e YYYY]" >&2; exit 2;; esac
done
if [ -n "${SEASONS:-}" ]; then LIST=$SEASONS
elif [ -n "$START" ]; then LIST=$(seq "$START" "${END:-$START}")
else echo "usage: $0 -s YYYY [-e YYYY]  (or SEASONS=\"...\")" >&2; exit 2; fi

PY=$PWD/.venv/bin/python; RAW=.cache/nfl_raw; WORK=out/reprocess_model_pbp
[ -x "$PY" ] || PY=${PY%/bin/python}/Scripts/python.exe  # a Windows venv (a local run)
command -v flock >/dev/null || flock() { :; }  # no git_pull sweep lock off the droplet
mkdir -p logs; LOG="logs/reprocess_nfl_model_pbp_$(date -u +%Y%m%d).log"
# A model sdv-py cannot fetch raises instead of warning and publishing null fourth-down columns under a valid stamp.
export PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 SDV_PY_MODELS_STRICT=1
export GIT_CONFIG_PARAMETERS="'gc.auto=0'"
exec > >(tee -a "$LOG") 2>&1
ts() { date -u '+%F %T'; }
fail() { echo "[$(ts)Z] FAIL: $*"; echo "EXIT=1"; exit 1; }
py() { (cd python && "$PY" -m "$@"); }
# same schema (dtypes included: `equals` alone treats Int64 / Int32 / Float64 as equal), rows and
# values; a rebuild of unchanged data differs only in its build-time stamp
same_data() {
  [ -f "$2" ] && "$PY" -c 'import sys, polars as pl; a, b = (pl.read_parquet(p) for p in sys.argv[1:3]); sys.exit(0 if a.schema == b.schema and a.equals(b) else 1)' "$1" "$2"
}
REPO=sportsdataverse/sportsdataverse-data
[ "$(git branch --show-current)" = main ] || fail "nfl-data is not on main: the season would be uploaded, then its push would fail"
CUR=$(date -u +%Y); [ "$((10#$(date -u +%m)))" -lt 3 ] && CUR=$((CUR - 1))

echo "[$(ts)Z] reprocess_nfl_model_pbp start: seasons $(echo $LIST | tr '\n' ' ')"
if [ "${FORCE:-0}" != 1 ]; then
  SPAN=$(printf '%s\n' $LIST | sort -n | sed -n '1p;$p' | paste -sd:)
  STALE=" $(py nfl_model_publish pbp-manifest --stale "$SPAN" --repo $REPO) " || fail "reading the nfl_model_pbp manifest"
  echo "[$(ts)Z] stale in $SPAN (rebuilt):${STALE% }"
fi
for Y in $LIST; do
  if [ "${FORCE:-0}" != 1 ] && [[ "$STALE" != *" $Y "* ]]; then
    echo "[$(ts)Z] $Y: published stamp is current, skipped"; continue
  fi
  LEFT=$(printf '%s\n' $LIST | sed -n "/^$Y\$/,\$p" | paste -sd' ')  # this season and the ones after it
  W=$PWD/$WORK/$Y; rm -rf "${W:?}"; mkdir -p "$W"
  echo "[$(ts)Z] === $Y model_pbp"
  py nfl_data_01_ingest --seasons "$Y" --cache-dir "$PWD/$RAW" || fail "$Y ingest"
  py nfl_data_02_model_pbp build --enrich --seasons "$Y" --raw-dir "$PWD/$RAW" --out "$W/model_pbp" || fail "$Y build"
  ls "$W"/model_pbp/*.parquet >/dev/null 2>&1 || fail "$Y build wrote no parquet"
  # refuse a season behind its schedule (2026-11-19: cached pre-game shells, weeks 1-4 published)
  py nfl_model_publish freshness --parquet-dir "$W/model_pbp" || fail "$Y build is behind the schedule"
  # model_pbp_Y + nfl_pbp_train_Y as parquet + rds + csv.gz; the manifest row is written last, below
  py nfl_model_publish seasons --parquet-dir "$W/model_pbp" --work "$W/seasons" --publish \
    --repo $REPO || fail "$Y model_pbp / pbp_train publish"

  echo "[$(ts)Z] === $Y stages 06-08, 10, 12-14"
  # strict (above): a splits / luck failure stops 06 before it uploads anything, and a failed upload leaves its
  # tags on two builds, so the ledger must not run after either. The daily job is not strict: there 06 uploads
  # its seven tables first and the ledger follows.
  py nfl_data_06_team_summaries --seasons "$Y" --pbp-dir "$W/model_pbp" --out "$W/summaries" --publish \
    || fail "$Y stage 06: model_pbp and pbp_train are published, some summary tags may be, the ledger is not. Rerun: FORCE=${FORCE:-0} SEASONS='$LEFT' bash scripts/reprocess_nfl_model_pbp.sh"
  py nfl_data_07_metric_curves --seasons "$Y" --pbp-dir "$W/model_pbp" --out "$W/curves" --publish \
    || fail "$Y stage 07"
  py nfl_data_08_defense_vs_position --seasons "$Y" --pbp-dir "$W/model_pbp" --out "$W/dvp" --publish \
    || fail "$Y stage 08"
  # the ledger lays out the net_adj_epa 06 just published; without this rerun its --check fails whenever
  # the republish moved net_adj_epa. A week-1 season (no team rated) writes nothing and exits 0.
  py nfl_data_10_team_adjustment_ledger --seasons "$Y" --pbp-dir "$W/model_pbp" --out "$W/ledger" \
    --publish --repo $REPO || fail "$Y stage 10 (see the log above; the summaries are already republished)"
  # the team boards read the same model_pbp (stage 12 writes nothing before a team's second game)
  for b in 12_adjusted_breakdowns 13_special_teams_phase 14_team_week_profile; do
    py "nfl_data_$b" --seasons "$Y" --pbp-dir "$W/model_pbp" --out "$W/boards" --publish --repo $REPO \
      || fail "$Y stage ${b%%_*}"
  done

  echo "[$(ts)Z] === $Y commit"
  exec 9>/tmp/git_pull_sdv.lock
  flock -w 3600 9 || fail "$Y: git_pull sweep held its lock for 1h"
  # again: this checkout may have changed branch during the season, and HEAD is what gets pushed
  [ "$(git branch --show-current 9>&-)" = main ] || fail "$Y: nfl-data left main; its release is ahead of the repo"
  for f in "$W"/summaries/nfl_*/*_"$Y".parquet; do       # nfl_passing/passing_Y -> nfl/passing/
    [ -f "$f" ] || continue
    d=nfl/$(basename "$(dirname "$f")" | sed 's/^nfl_//'); mkdir -p "$d"; cp "$f" "$d/"
  done
  # the repo carries the parquets only (rds / csv.gz ship on the release); a season with no
  # game yet has a model_pbp but no training frame. Unchanged data keeps the committed blob
  # (its stamp may be older; the release manifest is the authority), so FORCE=1 adds no git weight.
  for f in "$W"/seasons/*/*_"$Y".parquet; do
    [ -f "$f" ] || continue
    d=nfl/$(basename "$(dirname "$f")")
    same_data "$f" "$d/$(basename "$f")" && continue
    { mkdir -p "$d" && cp "$f" "$d/"; } || fail "$Y: copying $f"
  done
  git add -- nfl/*/*_"$Y".parquet ':!nfl/espn' 9>&- || fail "$Y: staging season files"
  if git diff --cached --quiet 9>&-; then
    echo "[$(ts)Z] $Y: no tracked change"
  else
    git commit -q -m "chore(data): NFL model_pbp + season summaries rebuild (Start: $Y End: $Y) [skip ci]" 9>&- \
      || fail "$Y commit"
  fi
  # also when nothing changed: a run whose push was rejected left its commit here, already identical
  ahead=$(git rev-list origin/main..HEAD 9>&-) || fail "$Y: cannot compare with origin/main"
  if [ -n "$ahead" ]; then
    pushed=0
    for _ in 1 2 3; do
      git pull -q --no-rebase --no-edit origin main 9>&- && git push -q origin HEAD 9>&- && { pushed=1; break; }
      sleep 20
    done
    [ "$pushed" = 1 ] || fail "$Y push rejected 3 times"
  fi
  flock -u 9; exec 9>&-
  # last: the row says this season finished, so a failure above leaves it stale for the rerun
  py nfl_model_publish pbp-manifest --parquet-dir "$W/model_pbp" --repo $REPO || fail "$Y manifest"
  echo "[$(ts)Z] $Y done"
done

echo "[$(ts)Z] === SCHEMA_REV gate 1999:$CUR"
py nfl_model_publish pbp-manifest --check "1999:$CUR" --repo $REPO \
  || fail "nfl_model_pbp seasons not all on the current SCHEMA_REV; rerun the stale ones first"

# player_stats / team_stats are ONE all-seasons asset each: always rebuild the whole published span
# (1999 to the current season), never just the reprocessed seasons, or the upload drops the rest.
echo "[$(ts)Z] === player-stats / team-stats 1999:$CUR"
py nfl_model_publish player-stats --seasons "1999:$CUR" --out "$PWD/$WORK/player_stats" || fail "player-stats"
py nfl_model_publish team-stats --seasons "1999:$CUR" --out "$PWD/$WORK/team_stats" || fail "team-stats"
echo "[$(ts)Z] === ledger check 1999:$CUR"
py nfl_data_10_team_adjustment_ledger --seasons "1999:$CUR" --check --repo $REPO \
  || fail "nfl_team_adjustment_ledger does not match the published summaries or its manifest"
echo "[$(ts)Z] chain done"
echo "EXIT=0"
