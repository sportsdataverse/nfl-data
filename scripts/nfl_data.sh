#!/usr/bin/env bash
# Numbered NFL data-pipeline stages driver — run all stages in order, or a subset.
#
# Usage:
#   scripts/nfl_data.sh                  # all stages in numbered order
#   scripts/nfl_data.sh 01 05            # by stage number
#   scripts/nfl_data.sh ep xyac          # by model name
#   scripts/nfl_data.sh --force 06       # pass --force through to the stages
#   NFL_DATA_ARGS="--nrounds 5" scripts/nfl_data.sh 06   # extra stage args
#   NFL_DATA_ARGS="--seasons 2025" scripts/nfl_data.sh 10 11 12 13 14
#     (stages 10-14 require --seasons and take no --force, so a no-argument run
#      of every stage needs NFL_DATA_ARGS and fails at stage 10 without it)
#
# Stage list = python/nfl_data_NN_<stage>.py (single home:
# models/manifest.yaml; tests/test_model_manifest.py keeps them in lockstep).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PY="${NFL_DATA_PYTHON:-}"
if [ -z "${PY}" ]; then
  for cand in .venv/Scripts/python.exe .venv/bin/python; do
    if [ -x "${cand}" ]; then PY="${cand}"; break; fi
  done
fi
if [ -z "${PY}" ]; then
  echo "FATAL: no venv python found (uv sync first, or set NFL_DATA_PYTHON)" >&2
  exit 1
fi

FORCE=""
if [ "${1:-}" = "--force" ]; then FORCE="--force"; shift; fi

mapfile -t ALL < <(ls python/nfl_data_[0-9][0-9]_*.py | sort)

SELECTED=()
if [ "$#" -eq 0 ]; then
  SELECTED=("${ALL[@]}")
else
  for want in "$@"; do
    hit=""
    for f in "${ALL[@]}"; do
      base="$(basename "${f}" .py)"
      num="${base:9:2}"
      model="${base:12}"
      if [ "${want}" = "${num}" ] || [ "${want}" = "${model}" ] || [ "${want}" = "${base}" ]; then
        SELECTED+=("${f}")
        hit=1
        break
      fi
    done
    if [ -z "${hit}" ]; then
      echo "FATAL: unknown stage '${want}' (numbers 01-14 or stage names)" >&2
      exit 1
    fi
  done
fi

rc=0
for f in "${SELECTED[@]}"; do
  mod="$(basename "${f}" .py)"
  echo "== ${mod}"
  # shellcheck disable=SC2086
  PYTHONPATH=python "${PY}" -m "${mod}" ${FORCE} ${NFL_DATA_ARGS:-} || {
    rc=$?
    echo "== ${mod} FAILED (rc=${rc})"
    break
  }
done
exit "${rc}"
