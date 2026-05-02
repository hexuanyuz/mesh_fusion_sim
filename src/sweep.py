from __future__ import annotations

import argparse
import csv
from pathlib import Path

from .config import apply_overrides, build_config, load_yaml
from .experiment import ALGORITHMS, make_common_topology_and_frames, make_cfg_for_algorithm, run_once
from .metrics import add_improvement_fields, compute_summary, write_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Run parameter sweep for Gateway Mesh fusion algorithms")
    parser.add_argument("--config", default="config/default.yaml")
    parser.add_argument("--output", default="results/sweep")
    parser.add_argument("--algorithms", default=",".join(ALGORITHMS))
    parser.add_argument("--duplicate-factors", default="1,2,3,4,5")
    parser.add_argument("--num-devices", default="20,50,100")
    parser.add_argument("--payload-modes", default="structured")
    parser.add_argument("--payload-sizes", default="80")
    parser.add_argument("--seeds", default="1,2,3")
    parser.add_argument("--save-each-run", action="store_true", help="Save detailed CSV files for every run")
    args = parser.parse_args()

    base = load_yaml(args.config)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    algorithms = _parse_str_list(args.algorithms)
    duplicate_factors = _parse_int_list(args.duplicate_factors)
    num_devices_values = _parse_int_list(args.num_devices)
    payload_modes = _parse_str_list(args.payload_modes)
    payload_sizes = _parse_int_list(args.payload_sizes)
    seeds = _parse_int_list(args.seeds)

    rows = []
    total = len(algorithms) * len(duplicate_factors) * len(num_devices_values) * len(payload_modes) * len(payload_sizes) * len(seeds)
    idx = 0

    for mode in payload_modes:
        for psize in payload_sizes:
            for nd in num_devices_values:
                for dup in duplicate_factors:
                    for seed in seeds:
                        # 对同一组参数，先构造公共拓扑和流量，再跑多个算法。
                        common_overrides = [
                            f"network.num_devices={nd}",
                            f"network.duplicate_factor={dup}",
                            f"payload.mode={mode}",
                            f"payload.lorawan_phy_payload_bytes={psize}",
                            f"simulation.seed={seed}",
                            "plots.enabled=false",
                        ]
                        common_data = apply_overrides(base, common_overrides)
                        common_cfg = build_config(common_data)
                        topology, frames = make_common_topology_and_frames(common_cfg)

                        group_summaries = []
                        for alg in algorithms:
                            idx += 1
                            run_dir = out / f"mode_{mode}_bytes_{psize}_devices_{nd}_dup_{dup}_seed_{seed}_{alg}"
                            cfg = make_cfg_for_algorithm(common_data, alg, run_dir)
                            result = run_once(cfg, topology, frames)
                            summary = compute_summary(result, cfg)
                            summary["seed"] = seed
                            rows.append(summary)
                            group_summaries.append(summary)

                            if args.save_each_run:
                                write_outputs(result, cfg, run_dir)

                            print(f"[{idx}/{total}] alg={alg}, mode={mode}, bytes={psize}, "
                                  f"devices={nd}, dup={dup}, seed={seed}, "
                                  f"pdr={summary['pdr_unique']:.3f}, tx={summary['mesh_tx_count']}, "
                                  f"bytes={summary['mesh_tx_bytes']}")
                        add_improvement_fields(group_summaries)

    # 对全表做一个粗略 improvement 字段没有严格意义，因为有多组 baseline；保留原始 summary。
    csv_path = out / "sweep_results.csv"
    _write_csv(csv_path, rows)
    try:
        from .plotting import plot_sweep
        plot_sweep(csv_path, out)
    except ModuleNotFoundError as e:
        print(f"Plot skipped because dependency is missing: {e}")
    print(f"\nSweep finished: {csv_path}")


def _parse_int_list(raw: str) -> list[int]:
    return [int(x.strip()) for x in raw.split(",") if x.strip()]


def _parse_str_list(raw: str) -> list[str]:
    return [x.strip() for x in raw.split(",") if x.strip()]


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    fieldnames: list[str] = []
    for row in rows:
        for k in row.keys():
            if k not in fieldnames:
                fieldnames.append(k)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
