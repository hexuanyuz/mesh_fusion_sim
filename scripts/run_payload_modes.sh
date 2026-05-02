#!/usr/bin/env bash
set -euo pipefail
python -m src.sweep --config config/default.yaml --output results/sweep_payload_modes --duplicate-factors 3 --num-devices 50 --payload-modes structured,random,mixed,pattern --payload-sizes 40,80,120 --seeds 1,2,3
