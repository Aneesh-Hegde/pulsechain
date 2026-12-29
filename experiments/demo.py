import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from esim.chain import AuditChain
from esim.config import Config, SCENARIOS
from esim.metrics import run


def main():
    ap = argparse.ArgumentParser(description="Run one scenario and print the key metrics")
    ap.add_argument("--scenario", choices=SCENARIOS, default=None)
    ap.add_argument("--validators", type=int, default=100)
    ap.add_argument("--patients", type=int, default=500)
    ap.add_argument("--time", type=float, default=120.0)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    for sc in ([a.scenario] if a.scenario else SCENARIOS):
        s, sim = run(Config(scenario=sc, validators=a.validators, patients=a.patients, sim_time=a.time, seed=a.seed, anchor_s=20.0))
        print(f"\n== {sc}: {s['shards']} shard(s), {a.validators} validators, {a.patients} patients, {a.time:.0f}s ==")
        print(f"throughput            {s['throughput_tps']:.0f} tx/s (offered {a.patients})")
        print(f"emergency latency     mean {s['em_lat_mean']:.0f} ms, p95 {s['em_lat_p95']:.0f} ms")
        print(f"missed 150 ms         {s['em_deadline_miss'] * 100:.1f}% of true emergencies")
        print(f"standard latency p95  {s['std_lat_p95']:.0f} ms")
        print(f"energy per tx         {s['energy_per_tx_mj']:.2f} mJ")
        if "precision" in s:
            print(f"urgency detection     precision {s['precision']:.2f}, recall {s['recall']:.2f}")
        chains = [sh.chain for sh in sim.shards]
        if sim.audit.anchors:
            anc = sim.audit.anchors[-1]
            shard, height, _ = anc.block_refs[len(anc.block_refs) // 2]
            blk = next(c for c in chains if c.shard == shard).blocks[height]
            proof = sim.audit.prove(chains, shard, height, blk.tx_hashes[0])
            ok = AuditChain.verify_proof(blk.tx_hashes[0], proof, chains, shard, height, anc.root)
            print(f"audit proof           tx in {shard} block {height} verified against anchor: {ok}")
        print(f"chains valid          {all(c.valid() for c in chains)}")


if __name__ == "__main__":
    main()
