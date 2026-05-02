#!/usr/bin/env bash
set -euo pipefail
python -m src.sweep --config config/default.yaml --output results/sweep_default --duplicate-factors 1,2,3,4,5 --num-devices 20,50,100 --payload-modes structured --payload-sizes 120 --seeds 1,2,3
