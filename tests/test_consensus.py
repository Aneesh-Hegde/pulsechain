import math

import numpy as np
import pytest

from esim.config import Config
from esim.network import Node, Network, quorum, rei
from esim.metrics import run, summarize
from esim.sim import Simulation
from esim.chain import AuditChain


def small(**kw):
    base = dict(patients=60, validators=20, sim_time=30.0, warmup=5.0, seed=1)
    base.update(kw)
    return Config(**base)


def test_quorum_is_two_thirds_ceiling():
    assert [quorum(n) for n in (3, 4, 6, 7, 9, 10)] == [2, 3, 4, 5, 6, 7]


def test_message_count_and_energy_eq_4_8():
    cfg = Config(link_jitter=0.0)
    net = Network(cfg, np.random.default_rng(0))
    nodes = [Node(i, 20.0, 1.0) for i in range(4)]
    votes, proc, e = net.round(nodes[0], nodes, 10)
    n = 4
    assert net.messages == (n - 1) + n * (n - 1)
    blk = cfg.header_bytes + 10 * cfg.tx_bytes
    cpu = (1 + 10 * 0.02 + 3) + 3 * (2 + 10 * 0.02 + 3)
    tx = 3 * blk + 3 * cfg.vote_bytes + 3 * 3 * cfg.vote_bytes
    rx = 3 * cfg.vote_bytes + 3 * (blk + 3 * cfg.vote_bytes)
    expect = cfg.e_cpu_j * cpu + cfg.e_tx_j_per_byte * tx + cfg.e_rx_j_per_byte * rx
    assert e == pytest.approx(expect)
    assert proc == pytest.approx(3 * cfg.verify_ms)
    assert len(votes) == 3 and all(v >= 40.0 for v in votes)


def test_emergency_weights_prefer_fast_nodes():
    fast_hungry = Node(0, 10.0, 1.5)
    slow_frugal = Node(1, 90.0, 0.5)
    nodes = [fast_hungry, slow_frugal]
    e = rei(nodes, (0.1, 0.8, 0.1), 1.0, 50.0, 1.0)
    s = rei(nodes, (0.4, 0.4, 0.2), 1.0, 50.0, 1.0)
    assert e[0] > e[1]
    assert (e[0] - e[1]) > (s[0] - s[1])


def test_fastest_validators_go_to_emergency_shards():
    sim = Simulation(small(scenario="P", validators=40))
    em = [n.L for s in sim.shards if s.kind == "emergency" for n in s.members]
    st = [n.L for s in sim.shards if s.kind == "standard" for n in s.members]
    assert max(em) <= min(st)
    assert all(len(s.members) >= sim.cfg.min_shard_size for s in sim.shards)


def test_validator_count_and_balance():
    for sc in ("B0", "B1", "B2", "P"):
        sim = Simulation(small(scenario=sc, validators=40))
        assert sum(len(s.members) for s in sim.shards) == 40
        sizes = [len(s.members) for s in sim.shards if s.kind == "standard"]
        assert max(sizes) - min(sizes) <= 1


def test_no_transaction_lost_and_chain_valid():
    s, sim = run(small(scenario="P"))
    committed = sum(1 for t in sim.txs if t.t_commit is not None)
    queued = sum(len(sh.queue) for sh in sim.shards)
    in_flight = len(sim.txs) - committed - queued
    assert 0 <= in_flight <= sum(sh.block_size for sh in sim.shards)
    assert all(sh.chain.valid() for sh in sim.shards)
    hashes = [h for sh in sim.shards for b in sh.chain.blocks for h in b.tx_hashes]
    assert len(hashes) == len(set(hashes)) == committed


def test_load_balanced_across_like_shards():
    s, sim = run(small(scenario="B1", validators=40, patients=150))
    per = [sum(len(b.tx_hashes) for b in sh.chain.blocks) for sh in sim.shards]
    assert max(per) / min(per) < 1.3


def test_deterministic_given_seed():
    a, _ = run(small(scenario="P", seed=4))
    b, _ = run(small(scenario="P", seed=4))
    c, _ = run(small(scenario="P", seed=5))
    same = lambda x, y: x == y or (x != x and y != y)
    assert all(same(a[k], b[k]) for k in a)
    assert not all(same(a[k], c[k]) for k in a)


def test_minority_crash_keeps_committing():
    s, sim = run(small(scenario="B0", validators=30, fail_at=12.0, fail_fraction=0.2, sim_time=30.0))
    assert s["backlog_frac"] < 0.05
    assert s["replacements"] >= 5


def test_majority_crash_stalls_then_recovers_via_monitor():
    cfg = small(scenario="B0", validators=30, fail_at=12.0, fail_fraction=0.5, sim_time=40.0)
    s, sim = run(cfg)
    assert s["stalls"] > 0
    first_rep = min(t for t, *_ in sim.monitor.replacements)
    assert cfg.fail_at + cfg.heartbeat_s * cfg.heartbeat_misses <= first_rep <= cfg.fail_at + 5
    assert math.isfinite(s["recovery_s"]) and s["recovery_s"] < 10
    late = [t for t in sim.txs if t.t_gen > 25 and t.t_gen < 35]
    assert all(t.t_commit is not None for t in late)


def test_no_commits_until_failed_nodes_detected():
    cfg = small(scenario="B0", validators=12, fail_at=10.0, fail_fraction=0.5, reserve_fraction=0.0, sim_time=25.0)
    s, sim = run(cfg)
    detect = cfg.fail_at + cfg.heartbeat_s * cfg.heartbeat_misses
    blind = [n for (tc, n, _) in sim.commit_log if cfg.fail_at + 0.5 < tc < detect]
    assert sum(blind) == 0
    assert sum(n for (tc, n, _) in sim.commit_log if tc > detect + 1) > 0


def test_never_commits_below_a_min():
    cfg = small(scenario="B0", validators=12, fail_at=10.0, fail_fraction=0.75, reserve_fraction=0.0, sim_time=25.0)
    s, sim = run(cfg)
    assert sum(n for (tc, n, _) in sim.commit_log if tc > cfg.fail_at + 0.5) == 0
    assert s["backlog_frac"] > 0.3


def test_audit_proof_for_committed_tx():
    cfg = small(scenario="P", anchor_s=10.0)
    s, sim = run(cfg)
    chains = [sh.chain for sh in sim.shards]
    a = sim.audit.anchors[0]
    shard, height, _ = a.block_refs[0]
    blk = next(c for c in chains if c.shard == shard).blocks[height]
    tx = blk.tx_hashes[0]
    proof = sim.audit.prove(chains, shard, height, tx)
    assert AuditChain.verify_proof(tx, proof, chains, shard, height, a.root)


def test_reelection_keeps_fastest_in_emergency_shards():
    cfg = small(scenario="P", validators=40, patients=150, epoch_s=20.0, sim_time=70.0)
    sim = Simulation(cfg)
    before = sorted(n.nid for s in sim.shards if s.kind == "emergency" for n in s.members)
    sim.run()
    after = sorted(n.nid for s in sim.shards if s.kind == "emergency" for n in s.members)
    assert before == after
    em = [n.L for s in sim.shards if s.kind == "emergency" for n in s.members]
    st = [n.L for s in sim.shards if s.kind == "standard" for n in s.members]
    assert max(em) <= min(st)


def test_faulty_node_loses_reputation_and_is_not_reelected():
    cfg = small(scenario="B0", validators=20, epoch_s=15.0, fail_at=5.0, fail_fraction=0.1, sim_time=25.0)
    s, sim = run(cfg)
    crashed = [n for n in sim.nodes if not n.alive]
    assert crashed and all(n.role != "validator" for n in crashed)


def test_small_network_uses_compact_fast_lane():
    s, sim = run(small(scenario="P", validators=10, patients=200))
    assert sim.compact and [sh.kind for sh in sim.shards] == ["emergency", "emergency", "standard", "standard"]
    assert sim.shards[0].members == sim.shards[1].members
    em = sim.shards[0].members
    assert len(em) == 5 and max(n.L for n in em) <= min(n.L for n in sim.nodes if n.role == "validator" and n not in em)
    assert sum(len(sh.members) for sh in sim.shards[2:]) == 10
    assert s["backlog_frac"] < 0.01 and s["routed_em_deadline_miss"] < 0.05


def test_pipelined_emergency_lane_meets_deadline_on_slow_small_network():
    s, sim = run(Config(scenario="P", validators=10, patients=500, sim_time=60, seed=5))
    assert all(sh.chain.valid() for sh in sim.shards)
    assert s["routed_em_deadline_miss"] < 0.01 and s["em_abnormal_miss"] < 0.01
