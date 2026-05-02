from __future__ import annotations

import copy
import random
from pathlib import Path

from .config import Config, build_config, config_to_dict
from .mesh_simulator import MeshSimulator, SimulationResult
from .topology import Topology, build_topology
from .traffic import generate_frames

ALGORITHMS = ["baseline", "lzw", "dedup", "ldf_lzw"]


def make_cfg_for_algorithm(base_data: dict, algorithm: str, output_dir: str | Path | None = None) -> Config:
    data = copy.deepcopy(base_data)
    data.setdefault("algorithm", {})["name"] = algorithm
    if output_dir is not None:
        data.setdefault("simulation", {})["output_dir"] = str(output_dir)
    return build_config(data)


def make_common_topology_and_frames(cfg: Config) -> tuple[Topology, list]:
    topo_rng = random.Random(cfg.simulation.seed)
    topology = build_topology(cfg, topo_rng)
    traffic_rng = random.Random(cfg.simulation.seed + 100_000)
    frames = generate_frames(cfg, list(topology.devices.keys()), traffic_rng)
    return topology, frames


def run_once(cfg: Config, topology: Topology | None = None, frames: list | None = None) -> SimulationResult:
    if topology is None or frames is None:
        topology, frames = make_common_topology_and_frames(cfg)
    tx_rng = random.Random(cfg.simulation.seed + 200_000)
    sim = MeshSimulator(cfg, topology, tx_rng)
    return sim.run(frames=frames)
