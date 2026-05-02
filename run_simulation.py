from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.config import apply_overrides, build_config, load_yaml
from src.experiment import make_common_topology_and_frames, make_cfg_for_algorithm, run_once
from src.metrics import write_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Gateway Mesh simulator with baseline, LZW, dedup and LDF-LZW algorithms")
    parser.add_argument("--config", default="config/default.yaml", help="Path to YAML config")
    parser.add_argument("--algorithm", choices=["baseline", "lzw", "dedup", "ldf_lzw"], default=None,
                        help="Override algorithm.name")
    parser.add_argument("--set", action="append", default=[], help="Override config, e.g. --set network.num_devices=200")
    args = parser.parse_args()

    data = load_yaml(args.config)
    if args.set:
        data = apply_overrides(data, args.set)

    if args.algorithm:
        out_dir = data.get("simulation", {}).get("output_dir", "results/default")
        data.setdefault("algorithm", {})["name"] = args.algorithm
        data.setdefault("simulation", {})["output_dir"] = str(Path(out_dir) / args.algorithm)

    cfg = build_config(data)
    topology, frames = make_common_topology_and_frames(cfg)
    result = run_once(cfg, topology, frames)

    out = Path(cfg.simulation.output_dir)
    summary = write_outputs(result, cfg, out)

    if cfg.plots.enabled:
        try:
            from src.plotting import plot_all
            plot_all(result, cfg, out)
        except ModuleNotFoundError as e:
            print(f"Plot skipped because dependency is missing: {e}")

    print(f"\n=== Gateway Mesh Simulation: {cfg.algorithm.name} ===")
    print(f"Output directory: {out}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
