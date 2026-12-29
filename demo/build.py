import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd

from esim.config import Config
from esim.sim import Simulation
from esim.vitals import VITALS

HR, SPO2 = VITALS.index("hr"), VITALS.index("spo2")
START, LENGTH = 10.0, 40.0
PATIENTS, VALIDATORS, SEED, EM_RATE = 16, 20, 8, 0.15


def num(v, nd=0):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), nd)


def capture(scenario, crash):
    cfg = Config(scenario=scenario, patients=PATIENTS, validators=VALIDATORS, sim_time=START + LENGTH, seed=SEED,
                 emergency_fraction=EM_RATE, anchor_s=10.0,
                 fail_at=START + LENGTH / 2 if crash else -1.0, fail_fraction=0.34 if crash else 0.0)
    sim = Simulation(cfg).run()
    nodes = {n.nid: n for n in sim.nodes}
    swaps = {}
    for t, sh, old, new in sim.monitor.replacements:
        swaps.setdefault(sh, []).append((t, old, new))
    lanes = []
    for sh in sim.shards:
        slots = []
        for nid in [m.nid for m in sh.members]:
            hist = [(0.0, nid)]
            for t, old, new in swaps.get(sh.name, []):
                if new == nid:
                    hist = [(0.0, old), (t, new)]
            slots.append([{"from": round(t, 3), "nid": n, "L": round(nodes[n].L),
                           "failed": None if nodes[n].failed_at is None else round(nodes[n].failed_at, 3)}
                          for t, n in hist])
        blocks = [{"t": round(b.t_created, 4), "p": b.producer, "n": len(b.tx_hashes)}
                  for b in sh.chain.blocks if START <= b.t_created <= cfg.sim_time + 1]
        lanes.append({"name": sh.name, "kind": sh.kind, "slots": slots, "blocks": blocks,
                      "avgL": round(sum(nodes[s[-1]["nid"]].L for s in slots) / max(len(slots), 1))})
    txs = [{"p": t.patient, "g": round(t.t_gen, 4), "c": None if t.t_commit is None else round(t.t_commit, 4),
            "s": t.shard, "u": bool(t.urgent), "e": bool(t.truth), "w": round(float(t.wu), 2),
            "hr": num(t.vitals[HR]), "o2": num(t.vitals[SPO2])}
           for t in sim.txs if t.t_gen >= START]
    anchors = [{"t": round(a.t, 3), "root": a.root[:10], "n": len(a.block_refs)}
               for a in sim.audit.anchors if a.t > START + 1e-6]
    data = {"lanes": lanes, "txs": txs, "anchors": anchors, "single": scenario == "B0",
            "fail_at": cfg.fail_at if crash else None,
            "crashed": sum(1 for n in sim.nodes if n.failed_at is not None)}
    data["events"] = narrate(data, scenario, sim, crash)
    return data


def narrate(d, scenario, sim, crash):
    ev = []
    by_p = {}
    for x in sorted(d["txs"], key=lambda x: x["g"]):
        by_p.setdefault(x["p"], []).append(x)
    for p, xs in by_p.items():
        prev_e = False
        flagged_this_episode = False
        warned = False
        for x in xs:
            bed = f"Bed {p + 1}"
            if x["e"] and not prev_e:
                flagged_this_episode, warned = False, False
            if x["e"] and not x["u"] and not warned and not flagged_this_episode:
                ev.append({"t": x["g"], "k": "warn", "text": f"{bed} is starting to deteriorate. Its first readings "
                           "still look normal, so the gateway cannot flag them yet."})
                warned = True
            if x["e"] and x["u"] and not flagged_this_episode:
                flagged_this_episode = True
                vit = ", ".join(v for v in (f"heart rate {x['hr']:.0f} bpm" if x["hr"] else "",
                                            f"oxygen {x['o2']:.0f}%" if x["o2"] else "") if v)
                if scenario == "P":
                    route = "so it goes to the emergency lane."
                else:
                    route = "but REDC has no fast lane, so it joins the same line as routine readings."
                ev.append({"t": x["g"] + 0.004, "k": "flag", "text": f"{bed}: {vit}. Urgency score {x['w']:.2f} "
                           f"is above the 0.4 threshold, {route}"})
                if x["c"] is not None:
                    ms = (x["c"] - x["g"]) * 1000
                    ok = ms <= 150
                    ev.append({"t": x["c"], "k": "ok" if ok else "late",
                               "text": f"{bed}'s urgent reading is on the blockchain after {ms:.0f} ms, "
                                       + ("within the 150 ms deadline." if ok else f"{ms - 150:.0f} ms past the 150 ms deadline.")})
            prev_e = x["e"]
    for a in d["anchors"]:
        ev.append({"t": a["t"], "k": "seal", "text": f"Audit chain sealed one fingerprint covering {a['n']} new blocks "
                   "from every shard. Any change to a stored reading would now be detected."})
    if crash and d["fail_at"]:
        ev.append({"t": d["fail_at"], "k": "crash", "text": f"{d['crashed']} of {VALIDATORS} validators just crashed."})
        reps = sorted(sim.monitor.replacements)
        if reps:
            ev.append({"t": round(reps[0][0], 3), "k": "heal", "text": "The health monitor noticed three missed "
                       f"heartbeats and swapped in {len(reps)} reserve validators. Saving resumes."})
    return sorted(ev, key=lambda e: e["t"])


def official():
    path = os.path.join(ROOT, "results", "scalability.csv")
    if not os.path.exists(path):
        return None
    d = pd.read_csv(path)
    d = d[d.validators == 100].groupby("scenario").mean(numeric_only=True)
    return {
        "ontime": {"B0": round(100 * (1 - d.loc["B0", "em_deadline_miss"])), "P": round(100 * (1 - d.loc["P", "em_deadline_miss"])),
                   "P_flagged": round(100 * (1 - d.loc["P", "routed_em_deadline_miss"]))},
        "tps": {"B0": round(d.loc["B0", "throughput_tps"]), "P": round(d.loc["P", "throughput_tps"])},
        "energy": {"B0": round(d.loc["B0", "energy_per_tx_mj"], 1), "P": round(d.loc["P", "energy_per_tx_mj"], 1)},
    }


def main():
    out = os.path.join(ROOT, "demo", "pulsechain.html")
    data = {"start": START, "end": START + LENGTH, "patients": PATIENTS, "validators": VALIDATORS,
            "sets": {f"{m}_{c}": capture(sc, c == "crash") for m, sc in (("redc", "B0"), ("pulse", "P"))
                     for c in ("normal", "crash")},
            "official": official()}
    with open(os.path.join(ROOT, "demo", "template.html")) as f:
        html = f.read().replace("__DATA__", json.dumps(data, separators=(",", ":")))
    with open(out, "w") as f:
        f.write(html)
    print(out)


if __name__ == "__main__":
    main()
