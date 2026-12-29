import numpy as np

from .chain import LocalChain
from .network import rei, quorum
from .queues import AgingPriorityQueue, FifoQueue


class Shard:
    def __init__(self, env, sim, name, kind, priority, fast_path=False):
        self.env, self.sim, self.name, self.kind = env, sim, name, kind
        cfg = sim.cfg
        self.weights = cfg.rei_emergency if kind == "emergency" else cfg.rei_standard
        self.block_size = cfg.block_size_emergency if kind == "emergency" else cfg.block_size_standard
        self.queue = AgingPriorityQueue(cfg.aging_eta) if priority else FifoQueue()
        self.members = []
        self.chain = LocalChain(name)
        self.D = 1.0
        self.urgent_pending = 0
        self.wake = env.event()
        self.busy_until = 0.0
        self.stalls = 0
        self.fast_path = fast_path
        self.inflight = 0
        self.blocks_inflight = 0
        self.slot = None
        self.pipelined = kind == "emergency" and cfg.scenario == "P" and cfg.pipeline_depth > 1
        self._last_producer = -1
        env.process(self.run())

    def active(self):
        return [m for m in self.members if m.failed_at is None or not self.sim.monitor.detected(m)]

    def push(self, tx):
        tx.shard = self.name
        self.queue.push(tx)
        if tx.urgent:
            self.urgent_pending += 1
        if not self.wake.triggered:
            self.wake.succeed()

    def load(self):
        return len(self.queue) + self.inflight

    def _ready(self):
        cfg = self.sim.cfg
        n = len(self.queue)
        if n == 0:
            return False, None
        if self.kind == "emergency" or n >= self.block_size:
            return True, None
        if self.fast_path and self.urgent_pending > 0:
            return True, None
        oldest = self.queue.oldest_arrival()
        wait = oldest + cfg.batch_timeout_ms / 1000 - self.env.now
        return (wait <= 0), max(wait, 0.0)

    def run(self):
        env, cfg = self.env, self.sim.cfg
        while True:
            ok, wait = self._ready()
            if not ok:
                self.wake = env.event()
                if wait is None:
                    yield self.wake
                else:
                    yield env.any_of([self.wake, env.timeout(wait)])
                continue
            urgent_cut = self.fast_path and self.urgent_pending > 0 and len(self.queue) < self.block_size
            batch = self.queue.pop_n(self.block_size, env.now)
            self._weights_now = self.sim.cfg.rei_emergency if (urgent_cut and self.sim.cfg.scenario == "P") else self.weights
            self.urgent_pending -= sum(1 for t in batch if t.urgent)
            if self.pipelined:
                while self.blocks_inflight >= cfg.pipeline_depth:
                    self.slot = env.event()
                    yield self.slot
                env.process(self._commit(batch))
            else:
                yield from self._commit(batch)

    def _commit(self, batch):
        env = self.env
        self.inflight += len(batch)
        self.blocks_inflight += 1
        delay = yield from self.consensus(len(batch))
        yield env.timeout(delay / 1000)
        self.inflight -= len(batch)
        self.blocks_inflight -= 1
        if self.slot is not None and not self.slot.triggered:
            self.slot.succeed()
        now = env.now
        for t in batch:
            t.t_commit = now
        self.chain.append(self._last_producer, now, [t.hash for t in batch])
        self.sim.on_commit(self, batch, now)

    def consensus(self, n_tx):
        env, cfg, net = self.env, self.sim.cfg, self.sim.net
        while True:
            act = self.active()
            q = quorum(len(act))
            if len(act) < cfg.min_shard_size or not act:
                self.stalls += 1
                yield env.timeout(cfg.view_change_ms / 1000)
                continue
            L_ref = np.mean([m.L for m in act])
            E_ref = np.mean([m.E for m in act])
            score = rei(act, getattr(self, "_weights_now", self.weights), self.D, L_ref, E_ref) + np.array([m.R for m in act])
            order = np.argsort(-score)
            producer = None
            penalty = 0.0
            for i in order:
                cand = act[i]
                if cand.alive:
                    producer = cand
                    break
                cand.rep -= 1.0
                penalty += cfg.view_change_ms
            if producer is None:
                self.stalls += 1
                yield env.timeout(cfg.view_change_ms / 1000)
                continue
            votes, proc, energy = net.round(producer, act, n_tx)
            need = q - 1
            if len(votes) < need:
                self.stalls += 1
                for m in act:
                    if not m.alive:
                        m.rep -= 1.0
                yield env.timeout(cfg.view_change_ms / 1000)
                continue
            commit = (votes[need - 1] if need > 0 else 0.0) + proc + self.D * 1.0 + penalty
            for m in act:
                if not m.alive:
                    m.rep -= 1.0
            producer.R += 0.2 * -((producer.E / E_ref) + (producer.L / L_ref))
            u_avg = float(np.mean(score - np.array([m.R for m in act])))
            self.D = float(np.clip(self.D * (1 + cfg.difficulty_delta * (u_avg - cfg.rei_target)), 0.5, 2.0))
            self._last_producer = producer.nid
            self.sim.energy_by_kind[self.kind] = self.sim.energy_by_kind.get(self.kind, 0.0) + energy
            return commit
