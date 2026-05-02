from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .config import Config, config_to_dict
from .mesh_simulator import SimulationResult


def result_to_rows(result: SimulationResult) -> dict[str, list[dict[str, Any]]]:
    tx_rows = []
    for tx in result.transmissions:
        tx_rows.append({
            "tx_id": tx.tx_id,
            "algorithm": result.algorithm_name,
            "frame_id": tx.copy.frame_id,
            "source_key": tx.copy.source_key,
            "copy_id": tx.copy.copy_id,
            "origin_relay_id": tx.copy.origin_relay_id,
            "sender_id": tx.sender_id,
            "start_s": tx.start_s,
            "end_s": tx.end_s,
            "duration_s": tx.end_s - tx.start_s,
            "channel": tx.channel,
            "hop_count": tx.hop_count,
            "packet_bytes": tx.packet_bytes,
            "raw_payload_bytes": tx.copy.encoded_payload.raw_len,
            "encoded_payload_bytes": tx.copy.encoded_payload.encoded_len,
            "compressed": tx.copy.encoded_payload.compressed,
            "candidate_receiver_count": len(tx.candidate_receivers),
            "candidate_receivers": ";".join(tx.candidate_receivers),
        })

    delivery_rows = []
    for d in result.deliveries:
        delivery_rows.append({
            "algorithm": result.algorithm_name,
            "frame_id": d.frame_id,
            "source_key": d.source_key,
            "copy_id": d.copy_id,
            "border_id": d.border_id,
            "origin_relay_id": d.origin_relay_id,
            "receive_time_s": d.receive_time_s,
            "hop_count": d.hop_count,
            "delay_s": d.delay_s,
            "compressed": d.compressed,
            "packet_bytes": d.packet_bytes,
        })

    frame_rows = []
    for fr in result.frame_results.values():
        frame_rows.append({
            "algorithm": result.algorithm_name,
            "frame_id": fr.frame_id,
            "device_id": fr.device_id,
            "seq": fr.seq,
            "gen_time_s": fr.gen_time_s,
            "initial_receivers": ";".join(fr.initial_receivers),
            "initial_receiver_count": len(fr.initial_receivers),
            "delivered": fr.delivered,
            "first_delivery_time_s": fr.first_delivery_time_s,
            "first_delivery_delay_s": fr.first_delivery_delay_s,
            "border_delivery_count": fr.border_delivery_count,
        })

    return {"transmissions": tx_rows, "deliveries": delivery_rows, "frames": frame_rows}


def compute_summary(result: SimulationResult, cfg: Config) -> dict[str, Any]:
    generated_frames = len(result.generated_frames)
    mesh_tx_count = len(result.transmissions)
    mesh_tx_bytes = sum(tx.packet_bytes for tx in result.transmissions)
    offered_airtime_s = sum(tx.end_s - tx.start_s for tx in result.transmissions)

    unique_frames_delivered = sum(1 for fr in result.frame_results.values() if fr.delivered)
    border_deliveries_total = len(result.deliveries)
    duplicate_uploads = max(0, border_deliveries_total - unique_frames_delivered)

    delivered_delays = [fr.first_delivery_delay_s for fr in result.frame_results.values() if fr.first_delivery_delay_s is not None]
    avg_delay = sum(delivered_delays) / len(delivered_delays) if delivered_delays else None
    p95_delay = _percentile(delivered_delays, 95) if delivered_delays else None

    raw_packet_bytes = cfg.mesh.mesh_overhead_bytes + cfg.payload.lorawan_phy_payload_bytes
    raw_equivalent_tx_bytes = mesh_tx_count * raw_packet_bytes

    comp = result.compression_stats
    summary = {
        "algorithm": result.algorithm_name,
        "generated_frames": generated_frames,
        "initial_mesh_copies": result.initial_mesh_copies,
        "initial_copy_expansion_factor": _safe_div(result.initial_mesh_copies, generated_frames),
        "mesh_tx_count": mesh_tx_count,
        "mesh_tx_bytes": mesh_tx_bytes,
        "raw_equivalent_mesh_tx_bytes": raw_equivalent_tx_bytes,
        "avg_mesh_tx_per_frame": _safe_div(mesh_tx_count, generated_frames),
        "avg_mesh_bytes_per_frame": _safe_div(mesh_tx_bytes, generated_frames),
        "offered_airtime_s": offered_airtime_s,
        "offered_airtime_ratio_to_sim_time": _safe_div(offered_airtime_s, cfg.simulation.duration_s),
        "attempted_receptions": result.attempted_receptions,
        "successful_receptions": result.successful_receptions,
        "collision_failed_receptions": result.collision_failed_receptions,
        "collision_failure_ratio": _safe_div(result.collision_failed_receptions, result.attempted_receptions),
        "border_deliveries_total": border_deliveries_total,
        "unique_frames_delivered": unique_frames_delivered,
        "pdr_unique": _safe_div(unique_frames_delivered, generated_frames),
        "duplicate_uploads": duplicate_uploads,
        "duplicate_upload_ratio": _safe_div(duplicate_uploads, border_deliveries_total),
        "avg_first_delivery_delay_s": avg_delay,
        "p95_first_delivery_delay_s": p95_delay,
        "compression_trials": comp.trials,
        "compression_applied": comp.applied,
        "compression_applied_ratio": comp.applied_ratio,
        "compression_raw_payload_bytes": comp.raw_payload_bytes,
        "compression_encoded_payload_bytes": comp.encoded_payload_bytes,
        "compression_saved_payload_bytes": comp.saved_payload_bytes,
        "payload_compression_ratio": comp.payload_compression_ratio,
        "avg_encoded_payload_bytes": comp.avg_encoded_payload_bytes,
        "relay_source_dedup_drops": result.relay_source_dedup_drops,
        "border_source_dedup_drops": result.border_source_dedup_drops,
        "max_hop_count": cfg.mesh.max_hop_count,
        "duplicate_factor": cfg.network.duplicate_factor,
        "num_devices": cfg.network.num_devices,
        "num_relays": cfg.network.num_relays,
        "num_borders": cfg.network.num_borders,
        "channels": cfg.mesh.channels,
        "data_rate_bps": cfg.mesh.data_rate_bps,
        "raw_packet_bytes": raw_packet_bytes,
        "phy_payload_bytes": cfg.payload.lorawan_phy_payload_bytes,
        "payload_mode": cfg.payload.mode,
        "mesh_overhead_bytes": cfg.mesh.mesh_overhead_bytes,
    }
    return summary


def add_improvement_fields(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    baseline = next((r for r in rows if r.get("algorithm") == "baseline"), None)
    if not baseline:
        return rows
    for row in rows:
        row["tx_count_reduction_vs_baseline"] = _improvement_lower_better(baseline.get("mesh_tx_count"), row.get("mesh_tx_count"))
        row["tx_bytes_reduction_vs_baseline"] = _improvement_lower_better(baseline.get("mesh_tx_bytes"), row.get("mesh_tx_bytes"))
        row["airtime_reduction_vs_baseline"] = _improvement_lower_better(baseline.get("offered_airtime_s"), row.get("offered_airtime_s"))
        row["delay_reduction_vs_baseline"] = _improvement_lower_better(baseline.get("avg_first_delivery_delay_s"), row.get("avg_first_delivery_delay_s"))
        row["pdr_gain_vs_baseline"] = _gain_higher_better(baseline.get("pdr_unique"), row.get("pdr_unique"))
        row["duplicate_upload_reduction_vs_baseline"] = _improvement_lower_better(baseline.get("duplicate_uploads"), row.get("duplicate_uploads"))
    return rows


def write_outputs(result: SimulationResult, cfg: Config, output_dir: str | Path) -> dict[str, Any]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    rows = result_to_rows(result)
    _write_csv(out / "transmissions.csv", rows["transmissions"])
    _write_csv(out / "deliveries.csv", rows["deliveries"])
    _write_csv(out / "frames.csv", rows["frames"])

    summary = compute_summary(result, cfg)
    with open(out / "summary.json", "w", encoding="utf-8") as f:
        json.dump({"config": config_to_dict(cfg), "summary": summary}, f, ensure_ascii=False, indent=2)
    _write_csv(out / "metrics.csv", [summary])
    return summary


def write_comparison(output_dir: str | Path, summaries: list[dict[str, Any]]) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = add_improvement_fields(summaries)
    csv_path = out / "comparison.csv"
    _write_csv(csv_path, rows)
    md_path = out / "comparison_summary.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Mesh Fusion Simulation Comparison\n\n")
        if rows:
            fields = [
                "algorithm", "mesh_tx_count", "mesh_tx_bytes", "offered_airtime_s", "pdr_unique",
                "duplicate_uploads", "avg_first_delivery_delay_s", "tx_count_reduction_vs_baseline",
                "tx_bytes_reduction_vs_baseline", "airtime_reduction_vs_baseline", "pdr_gain_vs_baseline",
            ]
            f.write("| " + " | ".join(fields) + " |\n")
            f.write("|" + "|".join(["---"] * len(fields)) + "|\n")
            for r in rows:
                f.write("| " + " | ".join(_fmt(r.get(k)) for k in fields) + " |\n")
    return csv_path


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write("")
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


def _safe_div(a: float | int | None, b: float | int | None) -> float | None:
    if a is None or b in (None, 0):
        return None
    return float(a) / float(b)


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    values_sorted = sorted(values)
    if len(values_sorted) == 1:
        return values_sorted[0]
    k = (len(values_sorted) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(values_sorted) - 1)
    if f == c:
        return values_sorted[f]
    return values_sorted[f] * (c - k) + values_sorted[c] * (k - f)


def _improvement_lower_better(base: Any, val: Any) -> float | None:
    try:
        if base in (None, 0) or val is None:
            return None
        return 1.0 - float(val) / float(base)
    except (TypeError, ValueError):
        return None


def _gain_higher_better(base: Any, val: Any) -> float | None:
    try:
        if base is None or val is None:
            return None
        return float(val) - float(base)
    except (TypeError, ValueError):
        return None


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.4f}"
    return str(v)
