from __future__ import annotations

import heapq
import random
from dataclasses import dataclass, field

from .airtime import airtime_s, packet_bytes
from .config import Config
from .fusion import CompressionStats, algorithm_uses_dedup, encode_phy_payload, fnv1a64
from .models import Delivery, Frame, FrameResult, MeshCopy, Transmission
from .topology import Topology, mesh_candidate_receivers, nearest_relays_for_device, receiver_can_hear
from .traffic import generate_frames


@dataclass(order=True)
class QueueItem:
    start_s: float
    tx_id: int = field(compare=False)


@dataclass
class SimulationResult:
    algorithm_name: str
    transmissions: list[Transmission]
    deliveries: list[Delivery]
    frame_results: dict[str, FrameResult]
    generated_frames: list[Frame]
    initial_mesh_copies: int
    attempted_receptions: int
    successful_receptions: int
    collision_failed_receptions: int
    topology: Topology
    compression_stats: CompressionStats
    relay_source_dedup_drops: int
    border_source_dedup_drops: int


class MeshSimulator:
    """Gateway Mesh simulator supporting baseline, LZW-only, dedup-only and LZW+dedup.

    baseline:
        原始 Flooding。Relay 只按 copy_id 去重，同一个源帧被多个 Relay 封装后会继续重复扩散。
    lzw:
        只启用自适应 LZW 压缩，不做同源去重。
    dedup:
        不压缩，但 Relay/Border 按 source_key 去重。
    ldf_lzw:
        同时启用自适应 LZW 和同源去重。
    """

    def __init__(self, cfg: Config, topology: Topology, rng: random.Random):
        self.cfg = cfg
        self.topology = topology
        self.rng = rng
        self.use_source_dedup = algorithm_uses_dedup(cfg.algorithm.name)

        self.transmissions: list[Transmission] = []
        self.tx_by_id: dict[int, Transmission] = {}
        # receiver_channel_index[(receiver_id, channel)] -> tx_id list，用于快速判定某接收点的同信道重叠发送。
        self.receiver_channel_index: dict[tuple[str, int], list[int]] = {}
        self.heap: list[QueueItem] = []
        self.next_tx_id = 0

        self.deliveries: list[Delivery] = []
        self.frame_results: dict[str, FrameResult] = {}

        # 原始 Mesh 的 per-copy cache。
        self.relay_seen_copy: dict[str, set[str]] = {rid: set() for rid in topology.relays}
        self.border_seen_copy: dict[str, set[str]] = {bid: set() for bid in topology.borders}

        # 优化算法的 source-level cache。
        self.relay_seen_source: dict[str, set[str]] = {rid: set() for rid in topology.relays}
        self.border_seen_source: dict[str, set[str]] = {bid: set() for bid in topology.borders}

        self.initial_mesh_copies = 0
        self.attempted_receptions = 0
        self.successful_receptions = 0
        self.collision_failed_receptions = 0
        self.relay_source_dedup_drops = 0
        self.border_source_dedup_drops = 0
        self.compression_stats = CompressionStats()

    def run(self, frames: list[Frame] | None = None) -> SimulationResult:
        if frames is None:
            frames = generate_frames(self.cfg, list(self.topology.devices.keys()), self.rng)
        for frame in frames:
            self.frame_results[frame.frame_id] = FrameResult(
                frame_id=frame.frame_id,
                device_id=frame.device_id,
                seq=frame.seq,
                gen_time_s=frame.gen_time_s,
            )
            self._schedule_initial_mesh_copies(frame)

        while self.heap:
            item = heapq.heappop(self.heap)
            tx = self.tx_by_id[item.tx_id]
            if tx.cancelled:
                continue
            self._process_transmission(tx)

        return SimulationResult(
            algorithm_name=self.cfg.algorithm.name,
            transmissions=self.transmissions,
            deliveries=self.deliveries,
            frame_results=self.frame_results,
            generated_frames=frames,
            initial_mesh_copies=self.initial_mesh_copies,
            attempted_receptions=self.attempted_receptions,
            successful_receptions=self.successful_receptions,
            collision_failed_receptions=self.collision_failed_receptions,
            topology=self.topology,
            compression_stats=self.compression_stats,
            relay_source_dedup_drops=self.relay_source_dedup_drops,
            border_source_dedup_drops=self.border_source_dedup_drops,
        )

    def _schedule_initial_mesh_copies(self, frame: Frame) -> None:
        receivers = nearest_relays_for_device(self.topology, frame.device_id, self.cfg.network.duplicate_factor)
        self.frame_results[frame.frame_id].initial_receivers = list(receivers)

        # 真实系统中 source_key = hash(raw LoRaWAN PHYPayload)。仿真为了可解释，保留 frame_id。
        # fnv1a64 仍然被调用，便于输出和论文说明可替换实现。
        _ = fnv1a64(frame.raw_payload)
        source_key = frame.frame_id

        encoded = encode_phy_payload(frame.raw_payload, self.cfg)
        self.compression_stats.add(encoded)

        for rid in receivers:
            copy_id = f"{frame.frame_id}|origin={rid}"
            mesh_copy = MeshCopy(
                frame_id=frame.frame_id,
                source_key=source_key,
                origin_relay_id=rid,
                copy_id=copy_id,
                encoded_payload=encoded,
            )
            self.relay_seen_copy[rid].add(copy_id)
            self.relay_seen_source[rid].add(source_key)
            self.initial_mesh_copies += 1
            self._schedule_broadcast(mesh_copy, rid, frame.gen_time_s, hop_count=1)

    def _schedule_broadcast(self, mesh_copy: MeshCopy, sender_id: str, earliest_start_s: float, hop_count: int) -> None:
        if sender_id not in self.topology.relays:
            return
        if hop_count > self.cfg.mesh.max_hop_count:
            return

        pbytes = packet_bytes(self.cfg.mesh.mesh_overhead_bytes, mesh_copy.encoded_payload.encoded_len)
        duration = airtime_s(pbytes, self.cfg.mesh.data_rate_bps, self.cfg.mesh.fixed_preamble_s)
        backoff = self.rng.uniform(0.0, self.cfg.mesh.random_backoff_s) if self.cfg.mesh.random_backoff_s > 0 else 0.0
        start_s = earliest_start_s + backoff
        end_s = start_s + duration
        channel = self.rng.randrange(self.cfg.mesh.channels)
        candidates = mesh_candidate_receivers(self.topology, sender_id)

        tx = Transmission(
            tx_id=self.next_tx_id,
            copy=mesh_copy,
            sender_id=sender_id,
            start_s=start_s,
            end_s=end_s,
            channel=channel,
            hop_count=hop_count,
            packet_bytes=pbytes,
            candidate_receivers=candidates,
        )
        self.next_tx_id += 1
        self.transmissions.append(tx)
        self.tx_by_id[tx.tx_id] = tx
        for rid in candidates:
            self.receiver_channel_index.setdefault((rid, channel), []).append(tx.tx_id)
        heapq.heappush(self.heap, QueueItem(start_s=tx.start_s, tx_id=tx.tx_id))

    def _process_transmission(self, tx: Transmission) -> None:
        for receiver_id in tx.candidate_receivers:
            self.attempted_receptions += 1
            if self._has_collision(tx, receiver_id):
                self.collision_failed_receptions += 1
                continue

            self.successful_receptions += 1
            if receiver_id in self.topology.relays:
                self._handle_relay_receive(tx, receiver_id)
            elif receiver_id in self.topology.borders:
                self._handle_border_receive(tx, receiver_id)

    def _has_collision(self, tx: Transmission, receiver_id: str) -> bool:
        for other_id in self.receiver_channel_index.get((receiver_id, tx.channel), []):
            if other_id == tx.tx_id:
                continue
            other = self.tx_by_id[other_id]
            if other.cancelled:
                continue
            if not _interval_overlap(tx.start_s, tx.end_s, other.start_s, other.end_s):
                continue
            if receiver_can_hear(self.topology, other.sender_id, receiver_id):
                return True
        return False

    def _handle_relay_receive(self, tx: Transmission, relay_id: str) -> None:
        if self.use_source_dedup and self.cfg.algorithm.dedup_at_relay:
            if tx.copy.source_key in self.relay_seen_source[relay_id]:
                self.relay_source_dedup_drops += 1
                return
            self.relay_seen_source[relay_id].add(tx.copy.source_key)
        else:
            if tx.copy.copy_id in self.relay_seen_copy[relay_id]:
                return
            self.relay_seen_copy[relay_id].add(tx.copy.copy_id)

        next_hop = tx.hop_count + 1
        if next_hop > self.cfg.mesh.max_hop_count:
            return

        self._schedule_broadcast(
            mesh_copy=tx.copy,
            sender_id=relay_id,
            earliest_start_s=tx.end_s + self.cfg.mesh.processing_delay_s,
            hop_count=next_hop,
        )

    def _handle_border_receive(self, tx: Transmission, border_id: str) -> None:
        if self.use_source_dedup and self.cfg.algorithm.dedup_at_border:
            if tx.copy.source_key in self.border_seen_source[border_id]:
                self.border_source_dedup_drops += 1
                return
            self.border_seen_source[border_id].add(tx.copy.source_key)
        else:
            if tx.copy.copy_id in self.border_seen_copy[border_id]:
                return
            self.border_seen_copy[border_id].add(tx.copy.copy_id)

        fr = self.frame_results[tx.copy.frame_id]
        fr.border_delivery_count += 1
        delay = tx.end_s - fr.gen_time_s
        if not fr.delivered:
            fr.delivered = True
            fr.first_delivery_time_s = tx.end_s
            fr.first_delivery_delay_s = delay

        self.deliveries.append(Delivery(
            frame_id=tx.copy.frame_id,
            source_key=tx.copy.source_key,
            copy_id=tx.copy.copy_id,
            border_id=border_id,
            origin_relay_id=tx.copy.origin_relay_id,
            receive_time_s=tx.end_s,
            hop_count=tx.hop_count,
            delay_s=delay,
            compressed=tx.copy.encoded_payload.compressed,
            packet_bytes=tx.packet_bytes,
        ))


def _interval_overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> bool:
    return a_start < b_end and b_start < a_end
