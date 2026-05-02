from __future__ import annotations


def packet_bytes(mesh_overhead_bytes: int, encoded_payload_bytes: int) -> int:
    return int(mesh_overhead_bytes) + int(encoded_payload_bytes)


def airtime_s(packet_bytes_value: int, data_rate_bps: float, fixed_preamble_s: float = 0.0) -> float:
    if data_rate_bps <= 0:
        raise ValueError("data_rate_bps must be positive")
    return fixed_preamble_s + packet_bytes_value * 8.0 / data_rate_bps
