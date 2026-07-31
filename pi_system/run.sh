#!/bin/bash
# Quick runner - activates venv and runs system
cd "$(dirname "$0")"
source .venv/bin/activate
python src/main.py --config config.yaml
