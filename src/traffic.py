from __future__ import annotations

import random

from .config import Config
from .models import Frame


def generate_frames(cfg: Config, device_ids: list[str], rng: random.Random) -> list[Frame]:
    frames: list[Frame] = []
    interval = cfg.traffic.uplink_interval_s
    if interval <= 0:
        raise ValueError("traffic.uplink_interval_s must be positive")

    seq_by_device = {dev: 0 for dev in device_ids}
    for dev in device_ids:
        t = rng.uniform(0.0, interval) if cfg.traffic.random_initial_offset else 0.0
        while t < cfg.simulation.duration_s:
            seq = seq_by_device[dev]
            payload = make_payload(cfg, dev, seq, rng)
            frames.append(Frame(
                frame_id=f"{dev}-{seq}",
                device_id=dev,
                seq=seq,
                gen_time_s=t,
                raw_payload=payload,
            ))
            seq_by_device[dev] += 1
            jitter = rng.uniform(-cfg.traffic.jitter_s, cfg.traffic.jitter_s) if cfg.traffic.jitter_s > 0 else 0.0
            t += max(0.001, interval + jitter)

    frames.sort(key=lambda f: f.gen_time_s)
    return frames


def make_payload(cfg: Config, device_id: str, seq: int, rng: random.Random) -> bytes:
    size = cfg.payload.lorawan_phy_payload_bytes
    mode = cfg.payload.mode
    if size <= 0:
        return b""

    if mode == "structured":
        return _structured_payload(device_id, seq, size)
    if mode == "pattern":
        return _pattern_payload(device_id, seq, size)
    if mode == "random":
        return bytes(rng.getrandbits(8) for _ in range(size))
    if mode == "mixed":
        if rng.random() < cfg.payload.mixed_compressible_ratio:
            return _structured_payload(device_id, seq, size)
        return bytes(rng.getrandbits(8) for _ in range(size))
    raise ValueError(f"Unsupported payload.mode: {mode}")


def _structured_payload(device_id: str, seq: int, size: int) -> bytes:
    # 模拟网关能看到的结构化传感器明文或二次封装明文。
    # 这种数据包含重复 key、设备号、测量类型，LZW 能利用这些重复短语。
    dev_num = int(device_id[1:]) if device_id[1:].isdigit() else 0
    temp = 20.0 + (dev_num % 10) * 0.3 + (seq % 5) * 0.1
    hum = 55.0 + (dev_num % 8) * 0.5
    base = (
        f"dev={device_id};type=env;temp={temp:.1f};hum={hum:.1f};"
        f"bat=3.{dev_num % 10};seq={seq};"
    ).encode("ascii")
    if len(base) >= size:
        return base[:size]
    repeated = (base * ((size // len(base)) + 2))[:size]
    return repeated


def _pattern_payload(device_id: str, seq: int, size: int) -> bytes:
    dev_num = int(device_id[1:]) if device_id[1:].isdigit() else 0
    pattern = bytes([(dev_num % 256), (seq % 256), 0xAA, 0x55, 0xAA, 0x55])
    return (pattern * ((size // len(pattern)) + 1))[:size]
