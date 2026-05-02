from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

NodeKind = Literal["relay", "border", "device"]


@dataclass(frozen=True)
class Position:
    x: float
    y: float


@dataclass(frozen=True)
class Node:
    node_id: str
    kind: NodeKind
    pos: Position


@dataclass(frozen=True)
class Frame:
    frame_id: str
    device_id: str
    seq: int
    gen_time_s: float
    raw_payload: bytes

    @property
    def phy_payload_bytes(self) -> int:
        return len(self.raw_payload)


@dataclass(frozen=True)
class EncodedPayload:
    encoded_bytes: bytes
    raw_len: int
    compressed: bool
    compressed_len: int
    header_len: int
    algorithm: str

    @property
    def encoded_len(self) -> int:
        return len(self.encoded_bytes)

    @property
    def saved_bytes(self) -> int:
        return self.raw_len - self.encoded_len


@dataclass(frozen=True)
class MeshCopy:
    # 原始 End Device 上行帧 ID。真实系统里应使用 hash(PHYPayload) 作为 source_key。
    frame_id: str
    # source_key 用于同源去重；仿真中等价于 frame_id。
    source_key: str
    # 这个 Mesh 副本由哪个 Relay 最初封装。
    origin_relay_id: str
    # copy_id 对应“完整 Mesh 副本”。原始 Mesh 的缓存主要能识别这个粒度。
    copy_id: str
    encoded_payload: EncodedPayload


@dataclass
class Transmission:
    tx_id: int
    copy: MeshCopy
    sender_id: str
    start_s: float
    end_s: float
    channel: int
    hop_count: int
    packet_bytes: int
    candidate_receivers: tuple[str, ...]
    cancelled: bool = False


@dataclass
class Delivery:
    frame_id: str
    source_key: str
    copy_id: str
    border_id: str
    origin_relay_id: str
    receive_time_s: float
    hop_count: int
    delay_s: float
    compressed: bool
    packet_bytes: int


@dataclass
class FrameResult:
    frame_id: str
    device_id: str
    seq: int
    gen_time_s: float
    initial_receivers: list[str] = field(default_factory=list)
    delivered: bool = False
    first_delivery_time_s: float | None = None
    first_delivery_delay_s: float | None = None
    border_delivery_count: int = 0
