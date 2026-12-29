import math

import numpy as np
import simpy

from .chain import AuditChain
from .gateway import Gateway
from .network import Network, make_nodes, rei
from .shard import Shard
from .vitals import Population

DRAIN_S = 5.0


class Monitor:
    def __init__(self, sim):
        self.sim = sim
        self.replacements = []
        sim.env.process(self.run())

    def detected(self, node):
        c = self.sim.cfg
        return node.failed_at is not None and self.sim.env.now - node.failed_at >= c.heartbeat_s * c.heartbeat_misses

    def late(self, node):
        return node.slow and node.L * self.sim.cfg.slow_factor > 250.0

    def run(self):
        env, sim = self.sim.env, self.sim
        while True:
            yield env.timeout(sim.cfg.heartbeat_s)
            for sh in sim.shards:
                for m in list(sh.members):
                    if self.detected(m) or self.late(m):
                        rep = sim.take_reserve()
                        sh.members.remove(m)
                        m.role, m.shard = "removed", None
                        if rep is not None:
                            rep.role, rep.shard = "validator", sh.name
                            sh.members.append(rep)
                        self.replacements.append((env.now, sh.name, m.nid, None if rep is None else rep.nid))


class Simulation:
    def __init__(self, cfg):
        self.cfg = cfg
        self.env = simpy.Environment()
        self.net = Network(cfg, cfg.rng(10))
        self.nodes = make_nodes(cfg, cfg.rng(11))
        self.pop = Population(cfg, cfg.rng(1))
        self.gw = Gateway(cfg, cfg.rng(2))
        self.rng = cfg.rng(3)
        self.txs = []
        self.energy_by_kind = {}
        self.audit = AuditChain()
        self.commit_log = []
        self._build_shards()
        self.monitor = Monitor(self)
        self.env.process(self.generator())
        self.env.process(self.epochs())
        self.env.process(self.anchoring())
        if cfg.fail_at >= 0:
            self.env.process(self.inject_failures())

    def _build_shards(self):
        cfg, env = self.cfg, self.env
        K, m = cfg.validators, cfg.min_shard_size
        self.shards = []
        self.compact = cfg.scenario == "P" and K < 3 * m
        if cfg.scenario == "P" and not self.compact:
            ke = max(int(round(cfg.emergency_validator_fraction * K)), m)
            n_e = max(1, min(cfg.emergency_shards, ke // m))
            n_s = max(1, min(cfg.standard_shards, (K - ke) // m))
            self.layout = ("emergency", n_e, ke), ("standard", n_s, K - ke)
            for i in range(n_e):
                self.shards.append(Shard(env, self, f"E{i + 1}", "emergency", True))
            for i in range(n_s):
                self.shards.append(Shard(env, self, f"S{i + 1}", "standard", True))
        elif self.compact:
            n = max(1, K // m)
            n_e = max(1, cfg.emergency_shards)
            self.layout = (("emergency", n_e, max(m, K // 2)), ("standard", n, K))
            for i in range(n_e):
                self.shards.append(Shard(env, self, f"E{i + 1}", "emergency", True))
            for i in range(n):
                self.shards.append(Shard(env, self, f"S{i + 1}", "standard", True))
        elif cfg.scenario == "B1":
            n = max(1, min(cfg.emergency_shards + cfg.standard_shards, K // m))
            self.layout = (("standard", n, K),)
            for i in range(n):
                self.shards.append(Shard(env, self, f"S{i + 1}", "standard", False))
        else:
            self.layout = (("standard", 1, K),)
            b2 = cfg.scenario == "B2"
            self.shards.append(Shard(env, self, "C", "standard", b2, fast_path=b2))
        self.elect()

    def elect(self):
        cfg = self.cfg
        pool = [n for n in self.nodes if n.alive and n.role != "removed"]
        L_ref = np.mean([n.L for n in pool])
        E_ref = np.mean([n.E for n in pool])
        score = rei(pool, cfg.rei_standard, 1.0, L_ref, E_ref) + np.array([n.rep for n in pool])
        ranked = [pool[i] for i in np.argsort(-score)]
        chosen, rest = ranked[:cfg.validators], ranked[cfg.validators:]
        for n in self.nodes:
            if n.role != "removed":
                n.role, n.shard = "reserve", None
        for sh in self.shards:
            sh.members = []
        for n in pool:
            n.R = 0.0
        if cfg.scenario == "P" and not self.compact:
            (_, n_e, ke), (_, n_s, _) = self.layout
            by_speed = sorted(chosen, key=lambda n: n.L)
            e_sh = [s for s in self.shards if s.kind == "emergency"]
            s_sh = [s for s in self.shards if s.kind == "standard"]
            for i, n in enumerate(by_speed[:ke]):
                e_sh[i % n_e].members.append(n)
            for i, n in enumerate(by_speed[ke:]):
                s_sh[i % n_s].members.append(n)
        elif self.compact:
            by_speed = sorted(chosen, key=lambda n: n.L)
            e_sh = [sh for sh in self.shards if sh.kind == "emergency"]
            for sh in e_sh:
                sh.members = list(by_speed[:self.layout[0][2]])
            std = [sh for sh in self.shards if sh.kind == "standard"]
            for i, n in enumerate(chosen):
                std[i % len(std)].members.append(n)
        elif cfg.scenario == "B1":
            for i, n in enumerate(chosen):
                self.shards[i % len(self.shards)].members.append(n)
        else:
            self.shards[0].members = list(chosen)
        for sh in self.shards:
            for n in sh.members:
                n.role = "validator"
                n.shard = n.shard or sh.name
        self.reserves = [n for n in rest]

    def take_reserve(self):
        live = [n for n in self.reserves if n.alive and n.role == "reserve"]
        if not live:
            return None
        best = min(live, key=lambda n: n.L)
        self.reserves.remove(best)
        return best

    def epochs(self):
        while True:
            yield self.env.timeout(self.cfg.epoch_s)
            self.elect()

    def anchoring(self):
        while True:
            yield self.env.timeout(self.cfg.anchor_s)
            self.audit.anchor(self.env.now, [s.chain for s in self.shards])

    def inject_failures(self):
        cfg = self.cfg
        yield self.env.timeout(cfg.fail_at)
        vals = [n for sh in self.shards for n in sh.members]
        k_fail = int(round(cfg.fail_fraction * len(vals)))
        k_slow = int(round(cfg.slow_fraction * len(vals)))
        idx = self.rng.permutation(len(vals))
        for i in idx[:k_fail]:
            vals[i].alive = False
            vals[i].failed_at = self.env.now
        for i in idx[k_fail:k_fail + k_slow]:
            vals[i].slow = True

    def route(self, tx):
        cfg = self.cfg
        if cfg.scenario == "P":
            kind = "emergency" if tx.urgent else "standard"
            cands = [s for s in self.shards if s.kind == kind]
        else:
            cands = self.shards
        self._rr = getattr(self, "_rr", 0) + 1
        n = len(cands)
        best = min(range(n), key=lambda i: (cands[i].load(), (i - self._rr) % n))
        cands[best].push(tx)

    def generator(self):
        cfg, env = self.cfg, self.env
        dt = 1.0 / cfg.sample_hz
        while env.now < cfg.sim_time:
            x, active = self.pop.step(dt)
            raw = self.pop.sense(x, dt)
            batch = self.gw.ingest(env.now, raw, active, dt, truth_vitals=x)
            batch.sort(key=lambda t: t.t_arr)
            self.txs.extend(batch)
            env.process(self._deliver(batch))
            yield env.timeout(dt)

    def _deliver(self, batch):
        env = self.env
        for tx in batch:
            if tx.t_arr > env.now:
                yield env.timeout(tx.t_arr - env.now)
            self.route(tx)

    def on_commit(self, shard, batch, now):
        self.commit_log.append((now, len(batch), shard.kind))

    def run(self):
        self.env.run(until=self.cfg.sim_time + DRAIN_S)
        return self
