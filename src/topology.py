from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Iterable

from .config import Config
from .models import Node, Position


@dataclass
class Topology:
    relays: dict[str, Node]
    borders: dict[str, Node]
    devices: dict[str, Node]
    relay_neighbors: dict[str, list[str]]
    border_neighbors: dict[str, list[str]]

    @property
    def all_mesh_nodes(self) -> dict[str, Node]:
        return {**self.relays, **self.borders}


def distance(a: Position, b: Position) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _linspace(start: float, stop: float, count: int) -> list[float]:
    if count <= 1:
        return [(start + stop) / 2]
    step = (stop - start) / (count - 1)
    return [start + i * step for i in range(count)]


def _grid_positions(n: int, width: float, height: float) -> list[Position]:
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    xs = _linspace(width * 0.1, width * 0.9, cols)
    ys = _linspace(height * 0.1, height * 0.9, rows)
    positions: list[Position] = []
    for y in ys:
        for x in xs:
            if len(positions) >= n:
                break
            positions.append(Position(float(x), float(y)))
    return positions


def _random_positions(rng: random.Random, n: int, width: float, height: float) -> list[Position]:
    return [Position(rng.uniform(0.0, width), rng.uniform(0.0, height)) for _ in range(n)]


def build_topology(cfg: Config, rng: random.Random) -> Topology:
    net = cfg.network

    if net.relay_layout == "grid":
        relay_positions = _grid_positions(net.num_relays, net.area_width_m, net.area_height_m)
    elif net.relay_layout == "random":
        relay_positions = _random_positions(rng, net.num_relays, net.area_width_m, net.area_height_m)
    else:
        raise ValueError(f"Unsupported relay_layout: {net.relay_layout}")

    relays = {f"R{i}": Node(f"R{i}", "relay", pos) for i, pos in enumerate(relay_positions)}

    if net.border_layout == "center":
        if net.num_borders == 1:
            border_positions = [Position(net.area_width_m / 2, net.area_height_m / 2)]
        else:
            radius = min(net.area_width_m, net.area_height_m) * 0.08
            center = Position(net.area_width_m / 2, net.area_height_m / 2)
            border_positions = []
            for i in range(net.num_borders):
                theta = 2 * math.pi * i / net.num_borders
                border_positions.append(Position(center.x + radius * math.cos(theta), center.y + radius * math.sin(theta)))
    elif net.border_layout == "random":
        border_positions = _random_positions(rng, net.num_borders, net.area_width_m, net.area_height_m)
    else:
        raise ValueError(f"Unsupported border_layout: {net.border_layout}")

    borders = {f"B{i}": Node(f"B{i}", "border", pos) for i, pos in enumerate(border_positions)}

    device_positions = _random_positions(rng, net.num_devices, net.area_width_m, net.area_height_m)
    devices = {f"D{i}": Node(f"D{i}", "device", pos) for i, pos in enumerate(device_positions)}

    mesh_nodes = {**relays, **borders}
    relay_neighbors: dict[str, list[str]] = {rid: [] for rid in relays}
    border_neighbors: dict[str, list[str]] = {bid: [] for bid in borders}

    for rid, relay in relays.items():
        for nid, node in mesh_nodes.items():
            if nid == rid:
                continue
            if distance(relay.pos, node.pos) <= net.relay_comm_range_m:
                relay_neighbors[rid].append(nid)

    for bid, border in borders.items():
        for rid, relay in relays.items():
            if distance(border.pos, relay.pos) <= net.relay_comm_range_m:
                border_neighbors[bid].append(rid)

    return Topology(relays=relays, borders=borders, devices=devices,
                    relay_neighbors=relay_neighbors, border_neighbors=border_neighbors)


def nearest_relays_for_device(topology: Topology, device_id: str, k: int) -> list[str]:
    device = topology.devices[device_id]
    ranked = sorted(topology.relays.values(), key=lambda r: distance(device.pos, r.pos))
    return [r.node_id for r in ranked[:max(0, min(k, len(ranked)))]]


def mesh_candidate_receivers(topology: Topology, sender_id: str) -> tuple[str, ...]:
    if sender_id not in topology.relays:
        return tuple()
    return tuple(topology.relay_neighbors[sender_id])


def receiver_can_hear(topology: Topology, sender_id: str, receiver_id: str) -> bool:
    if sender_id not in topology.relays:
        return False
    return receiver_id in topology.relay_neighbors[sender_id]


def iter_edges(topology: Topology) -> Iterable[tuple[str, str]]:
    for rid, neighbors in topology.relay_neighbors.items():
        for nid in neighbors:
            yield rid, nid
