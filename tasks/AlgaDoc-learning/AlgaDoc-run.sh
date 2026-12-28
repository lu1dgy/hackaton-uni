#!/bin/bash
set -eu
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$HOME/.cache/algadoc/parallel/AlgaDoc-learning" PYTHONPATH="$HOME/.cache/algadoc/research/deps"
export XDG_CACHE_HOME="$TMPDIR" MPLCONFIGDIR="$TMPDIR" JOBLIB_TEMP_FOLDER="$TMPDIR"
mkdir -p "$TMPDIR"
cd "$(dirname "$0")"
exec "$HOME/.cache/algadoc/venv/bin/python3" -B -u "AlgaDoc-$1.py" "${@:2}"
