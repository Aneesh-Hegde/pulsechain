import json
from dataclasses import dataclass, field, asdict, replace

import numpy as np

SCENARIOS = ("B0", "B1", "B2", "P")


@dataclass(frozen=True)
class Config:
    scenario: str = "P"
    seed: int = 1
    sim_time: float = 120.0
    warmup: float = 10.0

    patients: int = 200
    emergency_fraction: float = 0.05
    episode_min: float = 30.0
    episode_max: float = 120.0
    sensor_fault_rate: float = 0.10
    sensors_per_vital: int = 5
    sample_hz: float = 1.0
    device_rate_limit_hz: float = 2.0
    device_to_gateway_ms: tuple = (2.0, 5.0)
    gateway_proc_ms: float = 1.0

    validators: int = 50
    reserve_fraction: float = 0.2
    emergency_shards: int = 2
    standard_shards: int = 4
    emergency_validator_fraction: float = 0.3
    min_shard_size: int = 4
    epoch_s: float = 300.0

    rei_standard: tuple = (0.4, 0.4, 0.2)
    rei_emergency: tuple = (0.1, 0.8, 0.1)
    difficulty_delta: float = 0.05
    rei_target: float = 1.0

    theta: float = 0.4
    pipeline_depth: int = 4
    wu_weights: tuple = (0.4, 0.2, 0.2, 0.2)
    aging_eta: float = 0.5
    trend_window_s: float = 10.0

    block_size_standard: int = 50
    block_size_emergency: int = 5
    batch_timeout_ms: float = 100.0
    deadline_ms: float = 150.0

    link_latency_ms: tuple = (10.0, 100.0)
    link_jitter: float = 0.2
    bandwidth_bps: float = 1e9
    message_drop: float = 0.0
    retransmit_ms: float = 50.0
    tx_bytes: int = 320
    vote_bytes: int = 160
    header_bytes: int = 256
    verify_ms: float = 0.3
    hash_ms: float = 0.01
    sign_ms: float = 0.5
    view_change_ms: float = 500.0

    e_cpu_j: float = 1e-4
    e_tx_j_per_byte: float = 5e-8
    e_rx_j_per_byte: float = 5e-8

    heartbeat_s: float = 1.0
    heartbeat_misses: int = 3
    fail_at: float = -1.0
    fail_fraction: float = 0.0
    slow_fraction: float = 0.0
    slow_factor: float = 5.0

    anchor_s: float = 60.0
    real_crypto: bool = False

    def with_(self, **kw):
        return replace(self, **kw)

    def to_dict(self):
        return asdict(self)

    def rng(self, stream: int):
        return np.random.default_rng([self.seed, stream])

    def __post_init__(self):
        if self.scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {self.scenario}")
        if not 0 < self.theta <= 1:
            raise ValueError("theta must be in (0, 1]")
        if self.validators < self.min_shard_size:
            raise ValueError("need at least min_shard_size validators")

    @property
    def sharded(self):
        return self.scenario in ("B1", "P")

    @property
    def urgency(self):
        return self.scenario in ("B2", "P")


def load(path, **overrides):
    with open(path) as f:
        raw = json.load(f)
    raw.update(overrides)
    for k, v in list(raw.items()):
        if isinstance(v, list):
            raw[k] = tuple(v)
    return Config(**raw)
