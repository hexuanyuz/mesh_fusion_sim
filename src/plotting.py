from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

import matplotlib.pyplot as plt

from .config import Config
from .mesh_simulator import SimulationResult
from .topology import iter_edges


def plot_all(result: SimulationResult, cfg: Config, output_dir: str | Path) -> None:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    plot_topology(result, cfg, out / "topology.png")
    plot_mesh_load(result, cfg, out / "mesh_load_timeline.png")
    plot_delay_histogram(result, out / "delivery_delay_hist.png")


def plot_topology(result: SimulationResult, cfg: Config, path: str | Path) -> None:
    topo = result.topology
    fig, ax = plt.subplots(figsize=(8, 7))

    for a, b in iter_edges(topo):
        if a in topo.relays and b in topo.relays:
            pa = topo.relays[a].pos
            pb = topo.relays[b].pos
        elif a in topo.relays and b in topo.borders:
            pa = topo.relays[a].pos
            pb = topo.borders[b].pos
        else:
            continue
        ax.plot([pa.x, pb.x], [pa.y, pb.y], linewidth=0.4, alpha=0.25)

    rx = [n.pos.x for n in topo.relays.values()]
    ry = [n.pos.y for n in topo.relays.values()]
    bx = [n.pos.x for n in topo.borders.values()]
    by = [n.pos.y for n in topo.borders.values()]
    dx = [n.pos.x for n in topo.devices.values()]
    dy = [n.pos.y for n in topo.devices.values()]

    ax.scatter(dx, dy, s=10, marker=".", label="End Device")
    ax.scatter(rx, ry, s=45, marker="o", label="Relay Gateway")
    ax.scatter(bx, by, s=90, marker="*", label="Border Gateway")

    ax.set_title(f"Simulated Gateway Mesh Topology ({result.algorithm_name})")
    ax.set_xlabel("x / m")
    ax.set_ylabel("y / m")
    ax.set_xlim(0, cfg.network.area_width_m)
    ax.set_ylim(0, cfg.network.area_height_m)
    ax.legend(loc="best")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_mesh_load(result: SimulationResult, cfg: Config, path: str | Path) -> None:
    if not result.transmissions:
        return
    bin_size = cfg.plots.bin_size_s
    max_t = max(tx.end_s for tx in result.transmissions)
    bins = int(max_t // bin_size) + 1
    counts = [0] * bins
    bytes_sum = [0] * bins

    for tx in result.transmissions:
        idx = int(tx.start_s // bin_size)
        counts[idx] += 1
        bytes_sum[idx] += tx.packet_bytes

    xs = [i * bin_size for i in range(bins)]
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(xs, counts, label="Mesh TX count")
    ax.set_title(f"Mesh Transmission Load Over Time ({result.algorithm_name})")
    ax.set_xlabel("time / s")
    ax.set_ylabel(f"TX count per {bin_size:g}s")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)

    bytes_path = Path(path).with_name("mesh_bytes_timeline.png")
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(xs, bytes_sum, label="Mesh TX bytes")
    ax.set_title(f"Mesh Transmission Bytes Over Time ({result.algorithm_name})")
    ax.set_xlabel("time / s")
    ax.set_ylabel(f"bytes per {bin_size:g}s")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best")
    fig.tight_layout()
    fig.savefig(bytes_path, dpi=160)
    plt.close(fig)


def plot_delay_histogram(result: SimulationResult, path: str | Path) -> None:
    delays = [fr.first_delivery_delay_s for fr in result.frame_results.values() if fr.first_delivery_delay_s is not None]
    if not delays:
        return
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.hist(delays, bins=30)
    ax.set_title(f"First Successful Delivery Delay ({result.algorithm_name})")
    ax.set_xlabel("delay / s")
    ax.set_ylabel("frame count")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_comparison(csv_path: str | Path, output_dir: str | Path) -> None:
    rows = _read_csv(csv_path)
    if not rows:
        return
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    _bar(rows, "mesh_tx_count", out / "compare_mesh_tx_count.png", "Mesh TX Count")
    _bar(rows, "mesh_tx_bytes", out / "compare_mesh_tx_bytes.png", "Mesh TX Bytes")
    _bar(rows, "offered_airtime_s", out / "compare_offered_airtime.png", "Offered Airtime / s")
    _bar(rows, "pdr_unique", out / "compare_pdr.png", "Unique PDR")
    _bar(rows, "duplicate_uploads", out / "compare_duplicate_uploads.png", "Duplicate Uploads")
    _bar(rows, "avg_first_delivery_delay_s", out / "compare_avg_delay.png", "Average First Delivery Delay / s")


def plot_sweep(csv_path: str | Path, output_dir: str | Path) -> None:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = _read_csv(csv_path)
    if not rows:
        return

    grouped = defaultdict(list)
    for row in rows:
        key = (row["algorithm"], int(float(row["num_devices"])), int(float(row["duplicate_factor"])))
        grouped[key].append(row)

    agg_rows = []
    for (algorithm, num_devices, dup), items in grouped.items():
        agg_rows.append({
            "algorithm": algorithm,
            "num_devices": num_devices,
            "duplicate_factor": dup,
            "pdr_unique": _mean_field(items, "pdr_unique"),
            "mesh_tx_count": _mean_field(items, "mesh_tx_count"),
            "mesh_tx_bytes": _mean_field(items, "mesh_tx_bytes"),
            "offered_airtime_s": _mean_field(items, "offered_airtime_s"),
            "avg_first_delivery_delay_s": _mean_field(items, "avg_first_delivery_delay_s"),
            "duplicate_upload_ratio": _mean_field(items, "duplicate_upload_ratio"),
            "collision_failure_ratio": _mean_field(items, "collision_failure_ratio"),
        })

    devices_values = sorted({r["num_devices"] for r in agg_rows})
    for nd in devices_values:
        sub = [r for r in agg_rows if r["num_devices"] == nd]
        suffix = f"_devices_{int(nd)}"
        _multi_line(sub, "duplicate_factor", "mesh_tx_count", "algorithm", out / f"tx_count_vs_dup{suffix}.png", "Mesh TX Count vs Duplicate Factor")
        _multi_line(sub, "duplicate_factor", "mesh_tx_bytes", "algorithm", out / f"tx_bytes_vs_dup{suffix}.png", "Mesh TX Bytes vs Duplicate Factor")
        _multi_line(sub, "duplicate_factor", "offered_airtime_s", "algorithm", out / f"airtime_vs_dup{suffix}.png", "Offered Airtime vs Duplicate Factor")
        _multi_line(sub, "duplicate_factor", "pdr_unique", "algorithm", out / f"pdr_vs_dup{suffix}.png", "PDR vs Duplicate Factor")
        _multi_line(sub, "duplicate_factor", "avg_first_delivery_delay_s", "algorithm", out / f"delay_vs_dup{suffix}.png", "Delay vs Duplicate Factor")


def _read_csv(path: str | Path) -> list[dict[str, str]]:
    with open(path, "r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _to_float(raw: str | None) -> float | None:
    if raw in (None, "", "None", "nan"):
        return None
    return float(raw)


def _mean_field(rows: list[dict[str, str]], field: str) -> float:
    vals = []
    for r in rows:
        val = _to_float(r.get(field))
        if val is not None:
            vals.append(val)
    return mean(vals) if vals else float("nan")


def _bar(rows: list[dict[str, str]], field: str, path: Path, title: str) -> None:
    labels = [r["algorithm"] for r in rows]
    values = [_to_float(r.get(field)) or 0.0 for r in rows]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(labels, values)
    ax.set_title(title)
    ax.set_xlabel("algorithm")
    ax.set_ylabel(field)
    ax.grid(True, axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _multi_line(rows: list[dict[str, float | str]], x: str, y: str, group: str, path: Path, title: str) -> None:
    by_group = defaultdict(list)
    for r in rows:
        by_group[str(r[group])].append(r)
    fig, ax = plt.subplots(figsize=(8, 4))
    for g, sub in sorted(by_group.items()):
        sub = sorted(sub, key=lambda r: float(r[x]))
        xs = [float(r[x]) for r in sub]
        ys = [float(r[y]) for r in sub]
        ax.plot(xs, ys, marker="o", label=g)
    ax.set_title(title)
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
