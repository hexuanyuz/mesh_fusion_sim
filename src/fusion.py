from __future__ import annotations

from dataclasses import dataclass

from .config import Config
from .lzw import compress, decompress
from .models import EncodedPayload

MAGIC = b"FZ1"
FLAG_LZW = 0x01
FLAG_VAR_WIDTH = 0x02


@dataclass
class CompressionStats:
    trials: int = 0
    applied: int = 0
    raw_payload_bytes: int = 0
    encoded_payload_bytes: int = 0
    saved_payload_bytes: int = 0

    def add(self, encoded: EncodedPayload) -> None:
        self.trials += 1
        self.raw_payload_bytes += encoded.raw_len
        self.encoded_payload_bytes += encoded.encoded_len
        if encoded.compressed:
            self.applied += 1
            self.saved_payload_bytes += encoded.saved_bytes

    @property
    def applied_ratio(self) -> float | None:
        return self.applied / self.trials if self.trials else None

    @property
    def avg_encoded_payload_bytes(self) -> float | None:
        return self.encoded_payload_bytes / self.trials if self.trials else None

    @property
    def payload_compression_ratio(self) -> float | None:
        if self.raw_payload_bytes == 0:
            return None
        return 1.0 - self.encoded_payload_bytes / self.raw_payload_bytes


def algorithm_uses_lzw(name: str) -> bool:
    return name in {"lzw", "ldf_lzw"}


def algorithm_uses_dedup(name: str) -> bool:
    return name in {"dedup", "ldf_lzw"}


def encode_phy_payload(raw: bytes, cfg: Config) -> EncodedPayload:
    """Transparent payload encoding.

    baseline/dedup: return raw payload unchanged.
    lzw/ldf_lzw: try LZW and use it only when compressed payload + header is smaller enough.
    """
    name = cfg.algorithm.name
    if not algorithm_uses_lzw(name):
        return EncodedPayload(
            encoded_bytes=raw,
            raw_len=len(raw),
            compressed=False,
            compressed_len=len(raw),
            header_len=0,
            algorithm="raw",
        )

    if len(raw) < cfg.algorithm.lzw_min_payload_bytes:
        return EncodedPayload(raw, len(raw), False, len(raw), 0, "raw")

    body = compress(raw)
    header = MAGIC + bytes([FLAG_LZW | FLAG_VAR_WIDTH]) + len(raw).to_bytes(2, "big")
    encoded = header + body
    gain = 1.0 - (len(encoded) / len(raw)) if raw else 0.0

    if len(encoded) < len(raw) and gain >= cfg.algorithm.lzw_min_gain_ratio:
        return EncodedPayload(encoded, len(raw), True, len(body), len(header), "lzw")

    return EncodedPayload(raw, len(raw), False, len(raw), 0, "raw")


def decode_phy_payload(encoded: bytes) -> bytes:
    if len(encoded) < 6 or encoded[:3] != MAGIC:
        return encoded
    flags = encoded[3]
    raw_len = int.from_bytes(encoded[4:6], "big")
    if not (flags & FLAG_LZW):
        raise ValueError(f"Unsupported fusion flags: {flags}")
    return decompress(encoded[6:], expected_len=raw_len)


def fnv1a64(data: bytes) -> int:
    # 真实系统可用该函数对 LoRaWAN PHYPayload 计算 source_key。
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h
