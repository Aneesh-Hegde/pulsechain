import numpy as np

from .chain import Tx, DeviceRegistry
from .crypto import DeviceKey
from .vitals import fuse, news2_subscores
from .urgency import UrgencyScorer


class Gateway:
    def __init__(self, cfg, rng):
        self.cfg, self.rng = cfg, rng
        n = cfg.patients
        self.registry = DeviceRegistry()
        self.keys = {}
        for p in range(n):
            if cfg.real_crypto:
                self.keys[p] = DeviceKey()
                self.registry.register(p, self.keys[p].public)
            else:
                self.registry.register(p, b"")
        self.scorer = UrgencyScorer(cfg, n)
        self.seq = np.zeros(n, dtype=int)
        self.tokens = np.full(n, cfg.device_rate_limit_hz)
        self.next_tid = 0
        self.stats = {"ok": 0, "rate_limited": 0, "replay": 0, "unregistered": 0, "bad_signature": 0}

    def ingest(self, t, raw, truth_labels, dt=1.0, extra_sends=None, truth_vitals=None):
        cfg = self.cfg
        self.tokens = np.minimum(self.tokens + cfg.device_rate_limit_hz * dt, cfg.device_rate_limit_hz)
        med, missing, conflict = fuse(raw)
        wu, uncertain = self.scorer.score(med, missing, conflict, t, dt)
        sends = np.ones(cfg.patients, dtype=int)
        if extra_sends is not None:
            sends = sends + extra_sends
        lo, hi = cfg.device_to_gateway_ms
        abn = (news2_subscores(truth_vitals) >= 2).any(axis=1) if truth_vitals is not None else np.zeros(cfg.patients, bool)
        out = []
        for p in range(cfg.patients):
            for _ in range(sends[p]):
                if self.tokens[p] < 1:
                    self.stats["rate_limited"] += 1
                    continue
                self.tokens[p] -= 1
                t_gen = t + self.rng.uniform(0, dt)
                tx = Tx(self.next_tid, p, int(self.seq[p]), t_gen, med[p].tolist(), bool(truth_labels[p]))
                self.seq[p] += 1
                if cfg.real_crypto:
                    tx.sig = self.keys[p].sign(tx.payload())
                    verdict = self.registry.accept(p, tx.seq, tx.payload(), tx.sig, check_sig=True)
                else:
                    verdict = self.registry.accept(p, tx.seq)
                self.stats[verdict] += 1
                if verdict != "ok":
                    continue
                self.next_tid += 1
                tx.t_arr = t_gen + (self.rng.uniform(lo, hi) + cfg.gateway_proc_ms) / 1000.0
                tx.wu = float(wu[p])
                tx.uncertain = bool(uncertain[p])
                tx.urgent = tx.wu >= cfg.theta
                tx.abnormal = bool(abn[p]) and tx.truth
                out.append(tx)
        return out
