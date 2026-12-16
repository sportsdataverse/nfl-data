#!/usr/bin/env bash
# Render every docs/models/*.qmd to committed GFM + figures beside the sources.
# docs/models/ is ALSO a Quarto website project (_quarto.yml -> _site html);
# --output-dir . overrides the project output dir so the GFM lands in-tree.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The venv's python: Scripts/ on Windows, bin/ elsewhere (a droplet); QUARTO_PYTHON set by the caller wins.
if [ -z "${QUARTO_PYTHON:-}" ]; then
  for cand in "$ROOT/.venv/Scripts/python.exe" "$ROOT/.venv/bin/python"; do
    if [ -x "$cand" ]; then QUARTO_PYTHON="$cand"; break; fi
  done
fi
export QUARTO_PYTHON="${QUARTO_PYTHON:?no venv python under $ROOT/.venv; uv sync first or set QUARTO_PYTHON}"
QUARTO_BIN="${QUARTO_BIN:-quarto}"
if ! command -v "$QUARTO_BIN" >/dev/null 2>&1; then
  [ -n "${LOCALAPPDATA:-}" ] || { echo "FATAL: quarto not on PATH (set QUARTO_BIN)" >&2; exit 1; }
  QUARTO_BIN="$LOCALAPPDATA/Programs/Quarto/bin/quarto.cmd"
fi
for q in "$ROOT"/docs/models/*.qmd; do
  case "$(basename "$q")" in index.qmd) continue;; esac
  echo "== rendering $q"
  "$QUARTO_BIN" render "$q" --to gfm --output-dir .
done
