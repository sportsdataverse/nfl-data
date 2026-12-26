#!/usr/bin/env bash
# Reprocess the espn_nfl family after an sdv-py lock bump: one season at a time, in order,
#   1. build every dataset at the installed sdv-py (a final whose stamp differs is reprocessed),
#   2. gate it with G-NFL-1 (python -m nfl_espn_build.gate); a failing season stops the chain,
#   3. publish that exact build (--gate-season --publish) + paper_index_games,
#   4. commit + push that season's nfl/espn parquets, "chore(data): espn_nfl family rebuild
#      (Start: Y End: Y) [skip ci]", under the git_pull sweep lock.
# Ascending order matters: rolling_windows reads the WRITTEN pbp seasons 2002..Y. The season-less
# coach_careers table is published once, after the loop, from every rebuilt season.
#
#   bash scripts/reprocess_espn_nfl.sh -s 2002 -e 2026
#   SEASONS="2011 2010" bash scripts/reprocess_espn_nfl.sh      # rerun a list
#   tail -f logs/reprocess_espn_nfl_$(date -u +%Y%m%d).log
#
# Env: ESPN_NFL_WORKERS (processor processes, default 4), NFL_RAW_DIR (default ../nfl-raw).
# Ends with "chain done" and EXIT=0, or EXIT=3 and the seasons whose passing box was held back
# (nfl_espn_build.cli.HELD_EXIT; their other datasets are published), or FAIL and EXIT=1. Git children
# run with the lock fd closed (9>&-).
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

START=""; END=""
while getopts s:e: flag; do
  case "$flag" in s) START=$OPTARG;; e) END=$OPTARG;; *) echo "usage: $0 -s YYYY [-e YYYY]" >&2; exit 2;; esac
done
if [ -n "${SEASONS:-}" ]; then LIST=$SEASONS
elif [ -n "$START" ]; then LIST=$(seq "$START" "${END:-$START}")
else echo "usage: $0 -s YYYY [-e YYYY]  (or SEASONS=\"...\")" >&2; exit 2; fi

PY=.venv/bin/python; OUT=nfl/espn; CACHE=.cache/nfl_espn_final
[ -x "$PY" ] || PY=${PY%/bin/python}/Scripts/python.exe  # a Windows venv (a local run)
command -v flock >/dev/null || flock() { :; }  # no git_pull sweep lock off the droplet
RAW=${NFL_RAW_DIR:-../nfl-raw}; WORKERS=${ESPN_NFL_WORKERS:-4}
mkdir -p logs; LOG="logs/reprocess_espn_nfl_$(date -u +%Y%m%d).log"
# A model sdv-py cannot fetch raises instead of warning and publishing null fourth-down columns under a valid stamp.
# The loaders' disk cache keeps a season for a day, so it could answer with the nfl_model_pbp from before this rebuild.
export PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 PYTHONPATH=python SDV_PY_MODELS_STRICT=1 SDV_PY_NFL_CACHE=memory
export GIT_CONFIG_PARAMETERS="'gc.auto=0'"
exec > >(tee -a "$LOG") 2>&1
ts() { date -u '+%F %T'; }
fail() { echo "[$(ts)Z] FAIL: $*"; echo "EXIT=1"; exit 1; }

stamp=$("$PY" -c 'from nfl_espn_build.config import processing_version; print(processing_version())') \
  || fail "cannot read processing_version"

[ "$(git branch --show-current)" = main ] || fail "nfl-data is not on main: the season would be uploaded, then its push would fail"
# Data relies on raw being done: nfl-raw (the ESPN library + crosswalk/games.json this reads) must be on
# origin/main with no local changes, pulled under the sweep lock so no scrape is mid-commit.
exec 9>/tmp/git_pull_sdv.lock
flock -w 3600 9 || fail "git_pull sweep held its lock for 1h"
[ "$(git -C "$RAW" branch --show-current)" = main ] || fail "nfl-raw is not on main"
[ -z "$(git -C "$RAW" status --porcelain --untracked-files=no)" ] || fail "nfl-raw has local changes"
git -C "$RAW" pull -q --ff-only origin main 9>&- || fail "nfl-raw pull failed"
flock -u 9; exec 9>&-
echo "[$(ts)Z] nfl-raw at $(git -C "$RAW" log -1 --format='%h %s')"
echo "[$(ts)Z] reprocess_espn_nfl start: seasons $(echo $LIST | tr '\n' ' ') stamp=$stamp workers=$WORKERS"

# exit 3 holds back one dataset (cli.HELD_EXIT): the season's others still publish, and the run ends with 3
HELD=""

# Upload and Git push are separate writes. A retry with a passing hold cannot
# repair a partial upload. Leave a marker until this checkout finishes both.
pending=$(git rev-parse --git-path espn-nfl-reprocess.pending) || fail "cannot locate Git directory"
for Y in $LIST; do
  git diff --cached --quiet || fail "$Y: pre-existing staged changes"
  (set -C; printf '%s\n' "$Y" > "$pending") ||
    fail "$Y: cannot create $pending, check for an interrupted season and reconcile releases and Git before retrying (CLAUDE.md)"
  echo "[$(ts)Z] === $Y build, G-NFL-1 gate and publish"
  "$PY" -m nfl_espn_build --dataset all -s "$Y" --raw-dir "$RAW" --cache-dir "$CACHE" --out "$OUT" \
    --workers "$WORKERS" --no-careers --gate-season --publish
  built=$?
  [ "$built" -eq 0 ] || { [ "$built" -eq 3 ] && HELD="$HELD $Y"; } || fail "$Y build, gate or publish"
  "$PY" -m nfl_data_09_paper_index_games --seasons "$Y" --pbp-dir "$OUT/pbp" --out "$OUT/paper_index_games" \
    --publish || fail "$Y paper_index_games publish"

  echo "[$(ts)Z] === $Y commit"
  exec 9>/tmp/git_pull_sdv.lock
  flock -w 3600 9 || fail "$Y: git_pull sweep held its lock for 1h"
  # again: this checkout may have changed branch during the season, and HEAD is what gets pushed
  [ "$(git branch --show-current 9>&-)" = main ] || fail "$Y: nfl-data left main; its release is ahead of the repo"
  # A held passing file may still exist from an interrupted earlier build.
  git diff --cached --quiet 9>&- || fail "$Y: pre-existing staged changes"
  files=()
  for file in "$OUT"/*/*_"$Y".parquet; do
    [ -f "$file" ] || continue
    if [ "$built" -eq 3 ] && [ "$file" = "$OUT/adv_passing/adv_passing_$Y.parquet" ]; then
      continue
    fi
    files+=("$file")
  done
  [ "${#files[@]}" -gt 0 ] || fail "$Y: no season files"
  git add -- "${files[@]}" 9>&- || fail "$Y: staging season files"
  if git diff --cached --quiet 9>&-; then
    echo "[$(ts)Z] $Y: no tracked change"
  else
    git commit -q -m "chore(data): espn_nfl family rebuild (Start: $Y End: $Y) [skip ci]" 9>&- || fail "$Y commit"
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
  rm -- "$pending" || fail "$Y: could not clear $pending"
  echo "[$(ts)Z] $Y done"
done
# coach_careers sums every written coach season: publish it ONCE, from the full rebuilt span
LAST=$(echo $LIST | tr ' ' '\n' | sort -n | tail -1)
echo "[$(ts)Z] === coach_careers 2002-$LAST"
"$PY" -m nfl_espn_build --dataset coach_careers -s 2002 -e "$LAST" --no-process --cache-dir "$CACHE" --out "$OUT" \
  --publish || fail "coach_careers publish"
[ -z "$HELD" ] || { echo "[$(ts)Z] a dataset was held back in:$HELD (see the log)"; echo "EXIT=3"; exit 3; }
echo "[$(ts)Z] chain done"
echo "EXIT=0"
