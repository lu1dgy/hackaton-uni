#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMEXPR_MAX_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-learning/AlgaDoc-evaluation"
mkdir -p "$TMPDIR"
export XDG_CACHE_HOME="$TMPDIR" MPLCONFIGDIR="$TMPDIR" JOBLIB_TEMP_FOLDER="$TMPDIR" ALGADOC_RESEARCH="$TMPDIR"
export PYTHONPATH="$HOME/.cache/algadoc/research/deps"
PY="$HOME/.cache/algadoc/venv/bin/python3"
case "${1:-all}" in
  all)
    for task in freeze calendar score coverage export verify; do "$PY" -B "AlgaDoc-$task.py"; done ;;
  freeze|calendar|score|coverage|export|verify)
    exec "$PY" -B "AlgaDoc-$1.py" ;;
  *) echo "Unknown step" >&2; exit 2 ;;
esac
