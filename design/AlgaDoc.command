#!/bin/bash
# Start AlgaDoc on this Mac. The offline archive works without Python.
set -e
cd "$(dirname "$0")"
url="http://127.0.0.1:8123"
port=8123
target="$url/"
separate=no
if [ "$1" = "--history" ]; then target="$url/#satellite/kinneret-tal-a"; fi
if status=$(curl -fsS --max-time 2 "$url/observations/status" 2>/dev/null); then
  if [[ "$status" != *'"outlook": true'* ]]; then
    port=8124
    url="http://127.0.0.1:$port"
    target="$url/"
    if [ "$1" = "--history" ]; then target="$url/#satellite/kinneret-tal-a"; fi
    if status=$(curl -fsS --max-time 2 "$url/observations/status" 2>/dev/null) && [[ "$status" == *'"outlook": true'* ]]; then
      if [ "$1" != "--no-open" ]; then open "$target"; fi
      exit 0
    fi
  elif [ "$1" = "--history" ] && [[ "$status" != *'"satellite_history": true'* ]]; then
    # Leave a running earlier build and its subscriptions alone.
    separate=yes
  elif [[ "$status" != *'"integration": 3'* || "$status" != *'"risk": true'* ]] ||
     ! curl -fsS --max-time 3 "$url/monitoring" >/dev/null 2>&1; then
    echo "An older or incomplete AlgaDoc server is running on port 8123. Stop it and reopen AlgaDoc.command."
    exit 1
  else
    if [ "$1" != "--no-open" ]; then open "$target"; fi
    exit 0
  fi
fi
venv="$HOME/.cache/algadoc/venv"
if [ ! -x "$venv/bin/python3" ]; then
  python3 -m venv "$venv"
fi
if ! "$venv/bin/python3" -c 'import certifi, numpy, requests, rasterio, h5py' 2>/dev/null; then
  "$venv/bin/python3" -m pip install --disable-pip-version-check -r globe/requirements.txt
fi
if [ "$separate" = yes ]; then
  echo "The running atlas will stay open. Satellite history will use a separate local workspace."
  exec "$venv/bin/python3" -B globe/serve_depth.py --port 0 --cache-dir "$HOME/.cache/algadoc/history-session" --open-history
fi
if [ "$1" != "--no-open" ]; then
  (
    for i in {1..30}; do
      if curl -fsS --max-time 1 "$url/depth/status" >/dev/null 2>&1; then open "$target"; break; fi
      sleep .3
    done
  ) &
fi
if [ "$port" = 8124 ]; then
  exec "$venv/bin/python3" -B globe/serve_depth.py --port "$port" --cache-dir "$HOME/.cache/algadoc/outlook-session"
fi
exec "$venv/bin/python3" -B globe/serve_depth.py --port "$port"

