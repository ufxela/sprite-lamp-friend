#!/bin/bash
# Sync warp.json helpers - keeps calibration JS and Python in sync
ROOT="$( cd "$( dirname "${BASH_SOURCE[0]}" )/.." && pwd )"
SRC="$ROOT/data/calibration/warp.json"
DST="$ROOT/sprite_projector/warp.json"
if [ -f "$SRC" ]; then cp "$SRC" "$DST" && echo "synced $SRC -> $DST"; else echo "no $SRC yet, calibrate first"; fi

SRC2="$ROOT/data/room/room_model.json"
DST2="$ROOT/sprite_projector/room_model.json"
if [ -f "$SRC2" ]; then cp "$SRC2" "$DST2" && echo "synced $SRC2 -> $DST2"; fi
