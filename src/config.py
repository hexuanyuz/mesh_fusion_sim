from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict


@dataclass
class SimulationSection:
    seed: int
    duration_s: float
    output_dir: str


@dataclass
class NetworkSection:
    area_width_m: float
    area_height_m: float
    num_relays: int
    num_borders: int
    num_devices: int
    relay_layout: str
    border_layout: str
    relay_comm_range_m: float
    duplicate_factor: int


@dataclass
class MeshSection:
    max_hop_count: int
    data_rate_bps: float
    channels: int
    mesh_overhead_bytes: int
    fixed_preamble_s: float
    processing_delay_s: float
    random_backoff_s: float


@dataclass
class PayloadSection:
    lorawan_phy_payload_bytes: int
    # structured / pattern / random / mixed
    mode: str
    # mixed 模式下，可压缩 payload 的比例，0.0-1.0
    mixed_compressible_ratio: float


@dataclass
class AlgorithmSection:
    # baseline / lzw / dedup / ldf_lzw
    name: str
    lzw_header_bytes: int
    lzw_min_payload_bytes: int
    lzw_min_gain_ratio: float
    dedup_at_relay: bool
    dedup_at_border: bool
    # 真实系统建议使用 TTL；本离散仿真按 frame_id 统计，不强依赖 TTL。
    dedup_ttl_s: float


@dataclass
class TrafficSection:
    uplink_interval_s: float
    jitter_s: float
    random_initial_offset: bool


@dataclass
class PlotsSection:
    enabled: bool
    bin_size_s: float


@dataclass
class Config:
    simulation: SimulationSection
    network: NetworkSection
    mesh: MeshSection
    payload: PayloadSection
    algorithm: AlgorithmSection
    traffic: TrafficSection
    plots: PlotsSection


def load_yaml(path: str | Path) -> Dict[str, Any]:
    """A tiny YAML reader for this project's simple config files.

    It supports only section:, key: value, quoted strings, ints, floats, booleans and comments.
    This keeps the simulator runnable without PyYAML.
    """
    data: dict[str, Any] = {}
    current_section: str | None = None
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip()
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "#" in stripped:
                stripped = stripped.split("#", 1)[0].rstrip()
            if not stripped:
                continue
            if not line.startswith(" ") and stripped.endswith(":"):
                current_section = stripped[:-1]
                data[current_section] = {}
                continue
            if current_section is None:
                raise ValueError(f"Invalid config line outside section: {raw_line}")
            if ":" not in stripped:
                raise ValueError(f"Invalid config line: {raw_line}")
            key, value = stripped.split(":", 1)
            data[current_section][key.strip()] = _parse_value(value.strip())
    return data


def _parse_value(raw: str) -> Any:
    raw = raw.strip()
    if raw == "":
        return None
    if (raw.startswith('"') and raw.endswith('"')) or (raw.startswith("'") and raw.endswith("'")):
        return raw[1:-1]
    low = raw.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("none", "null"):
        return None
    try:
        if any(ch in raw for ch in [".", "e", "E"]):
            return float(raw)
        return int(raw)
    except ValueError:
        return raw


def apply_overrides(data: Dict[str, Any], overrides: list[str]) -> Dict[str, Any]:
    out = copy.deepcopy(data)
    for item in overrides:
        if "=" not in item:
            raise ValueError(f"Invalid override '{item}', expected key.path=value")
        key, raw_value = item.split("=", 1)
        value = _parse_value(raw_value)
        parts = key.split(".")
        cur = out
        for p in parts[:-1]:
            if p not in cur or not isinstance(cur[p], dict):
                cur[p] = {}
            cur = cur[p]
        cur[parts[-1]] = value
    return out


def build_config(data: Dict[str, Any]) -> Config:
    return Config(
        simulation=SimulationSection(**data["simulation"]),
        network=NetworkSection(**data["network"]),
        mesh=MeshSection(**data["mesh"]),
        payload=PayloadSection(**data["payload"]),
        algorithm=AlgorithmSection(**data["algorithm"]),
        traffic=TrafficSection(**data["traffic"]),
        plots=PlotsSection(**data.get("plots", {"enabled": True, "bin_size_s": 5.0})),
    )


def load_config(path: str | Path, overrides: list[str] | None = None) -> Config:
    data = load_yaml(path)
    if overrides:
        data = apply_overrides(data, overrides)
    return build_config(data)


def with_algorithm(cfg_data: Dict[str, Any], name: str) -> Dict[str, Any]:
    out = copy.deepcopy(cfg_data)
    out.setdefault("algorithm", {})["name"] = name
    return out


def config_to_dict(cfg: Config) -> Dict[str, Any]:
    return {
        "simulation": cfg.simulation.__dict__,
        "network": cfg.network.__dict__,
        "mesh": cfg.mesh.__dict__,
        "payload": cfg.payload.__dict__,
        "algorithm": cfg.algorithm.__dict__,
        "traffic": cfg.traffic.__dict__,
        "plots": cfg.plots.__dict__,
    }
