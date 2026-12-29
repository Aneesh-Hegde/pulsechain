import math

import numpy as np


class Node:
    __slots__ = ("nid", "L", "E", "R", "rep", "alive", "slow", "failed_at", "role", "shard")

    def __init__(self, nid, L, E):
        self.nid, self.L, self.E, self.R, self.rep = nid, L, E, 0.0, 0.0
        self.alive, self.slow, self.failed_at = True, False, None
        self.role, self.shard = "reserve", None

    def latency(self, factor):
        return self.L * (factor if self.slow else 1.0)


def make_nodes(cfg, rng):
    total = int(math.ceil(cfg.validators * (1 + cfg.reserve_fraction)))
    lo, hi = cfg.link_latency_ms
    L = rng.uniform(lo, hi, total)
    E = rng.uniform(0.5, 1.5, total)
    return [Node(i, float(L[i]), float(E[i])) for i in range(total)]


def rei(nodes, weights, D, L_ref, E_ref):
    a, b, g = weights
    return np.array([a / (n.E / E_ref) + b / (n.L / L_ref) + g / D for n in nodes])


def quorum(active):
    return int(math.ceil(2 * active / 3))


class Network:
    def __init__(self, cfg, rng):
        self.cfg, self.rng = cfg, rng
        self.energy_j = 0.0
        self.messages = 0
        self.bytes = 0

    def delay(self, a, b):
        c = self.cfg
        base = (a.latency(c.slow_factor) + b.latency(c.slow_factor)) / 2
        return base * (1 + c.link_jitter * self.rng.uniform(-1, 1))

    def round(self, producer, members, n_tx):
        c = self.cfg
        n = len(members)
        blk_bytes = c.header_bytes + n_tx * c.tx_bytes
        upload = (n - 1) * blk_bytes * 8 / c.bandwidth_bps * 1000
        validate = n_tx * c.hash_ms + c.verify_ms
        votes = []
        for m in members:
            if m is producer:
                continue
            if not m.alive:
                continue
            arrive = self.delay(producer, m) + upload
            v = arrive + validate * (c.slow_factor if m.slow else 1.0) + self.delay(m, producer)
            if c.message_drop > 0 and self.rng.random() < c.message_drop:
                v += c.retransmit_ms + self.delay(m, producer)
            votes.append(v)
        votes.sort()
        msgs = (n - 1) + n * (n - 1)
        self.messages += msgs
        self.bytes += (n - 1) * blk_bytes + n * (n - 1) * c.vote_bytes
        ops = 0.0
        e = 0.0
        for m in members:
            if not m.alive:
                continue
            if m is producer:
                k = 1 + n_tx * 0.02 + (n - 1)
                tx_b = (n - 1) * blk_bytes + (n - 1) * c.vote_bytes
                rx_b = (n - 1) * c.vote_bytes
            else:
                k = 1 + 1 + n_tx * 0.02 + (n - 1)
                tx_b = (n - 1) * c.vote_bytes
                rx_b = blk_bytes + (n - 1) * c.vote_bytes
            ops += k
            e += c.e_cpu_j * k * m.E + c.e_tx_j_per_byte * tx_b + c.e_rx_j_per_byte * rx_b
        self.energy_j += e
        proc = (n - 1) * c.verify_ms
        return votes, proc, e
