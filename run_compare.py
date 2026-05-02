from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.config import apply_overrides, build_config, load_yaml
from src.experiment import ALGORITHMS, make_common_topology_and_frames, make_cfg_for_algorithm, run_once
from src.metrics import add_improvement_fields, compute_summary, write_comparison, write_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Run baseline/lzw/dedup/ldf_lzw on the same topology and traffic")
    parser.add_argument("--config", default="config/default.yaml")
    parser.add_argument("--output", default="results/compare")
    parser.add_argument("--algorithms", default=",".join(ALGORITHMS))
    parser.add_argument("--set", action="append", default=[], help="Override config")
    parser.add_argument("--save-details", action="store_true", help="Save transmissions/deliveries/frames CSV for every algorithm")
    args = parser.parse_args()

    base = load_yaml(args.config)
    if args.set:
        base = apply_overrides(base, args.set)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    common_cfg = build_config(base)
    topology, frames = make_common_topology_and_frames(common_cfg)
    algorithms = [x.strip() for x in args.algorithms.split(",") if x.strip()]

    summaries = []
    for alg in algorithms:
        run_dir = out / alg
        cfg = make_cfg_for_algorithm(base, alg, run_dir)
        result = run_once(cfg, topology, frames)
        summary = compute_summary(result, cfg)
        summaries.append(summary)
        if args.save_details:
            write_outputs(result, cfg, run_dir)
        if cfg.plots.enabled:
            try:
                from src.plotting import plot_all
                plot_all(result, cfg, run_dir)
            except ModuleNotFoundError as e:
                print(f"Plot skipped for {alg}: {e}")
        print(f"{alg:8s} tx={summary['mesh_tx_count']:6d}, bytes={summary['mesh_tx_bytes']:8d}, "
              f"pdr={summary['pdr_unique']:.3f}, dup_uploads={summary['duplicate_uploads']}")

    add_improvement_fields(summaries)
    csv_path = write_comparison(out, summaries)
    try:
        from src.plotting import plot_comparison
        plot_comparison(csv_path, out)
    except ModuleNotFoundError as e:
        print(f"Comparison plots skipped: {e}")

    print(f"\n=== Comparison finished ===")
    print(f"Output directory: {out}")
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
