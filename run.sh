#!/bin/bash
# Quick run for dev / without systemd
set -e
ROOT="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
source "$ROOT/.venv/bin/activate" 2>/dev/null || true
# Check calibration exists
if [ ! -f "$ROOT/data/calibration/homography.npz" ]; then
  echo "[run] No calibration found - run: python calibrate.py --full"
fi
exec python "$ROOT/pi_system/src/main.py" --config "$ROOT/config.yaml" "$@"
