import argparse
import json
import os
import sys
import time
from multiprocessing import Pool

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from esim.config import Config, SCENARIOS
from esim.metrics import run, timeline

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.environ.get("PULSECHAIN_RESULTS", "results"))
VALIDATORS = (10, 25, 50, 100, 150, 200)


def job(kw):
    kw = dict(kw)
    want_tl = kw.pop("_timeline", False)
    cfg = Config(**kw)
    s, sim = run(cfg)
    s.update({k: kw[k] for k in kw if k not in s})
    if want_tl:
        t, tps, em = timeline(sim)
        s["_timeline"] = {"t": t.tolist(), "tps": tps.tolist(), "em_p95": [None if x != x else x for x in em]}
    return s


def grid(name, seeds, sim_time, **axes):
    keys = list(axes)
    out = [{}]
    for k in keys:
        out = [dict(o, **{k: v}) for o in out for v in axes[k]]
    return [dict(o, seed=s, sim_time=sim_time, _exp=name) for o in out for s in range(1, seeds + 1)]


def experiments(seeds, long_time, short_time):
    return {
        "scalability": grid("scalability", seeds, long_time, scenario=SCENARIOS, validators=VALIDATORS, patients=(500,)),
        "scalability_light": grid("scalability_light", seeds, short_time, scenario=SCENARIOS, validators=VALIDATORS, patients=(200,)),
        "load": grid("load", seeds, short_time, scenario=SCENARIOS, validators=(100,), patients=(100, 250, 500, 750, 1000)),
        "theta": grid("theta", seeds, short_time, scenario=("P",), validators=(100,), patients=(500,), theta=(0.4, 0.5, 0.6, 0.7, 0.8)),
        "sensor_faults": grid("sensor_faults", seeds, short_time, scenario=("P",), validators=(100,), patients=(500,), sensor_fault_rate=(0.05, 0.1, 0.2, 0.3)),
        "emergency_rate": grid("emergency_rate", seeds, short_time, scenario=("B1", "P"), validators=(100,), patients=(500,), emergency_fraction=(0.01, 0.05, 0.1, 0.2)),
        "resilience": grid("resilience", seeds, 100.0, scenario=SCENARIOS, validators=(100,), patients=(500,), fail_at=(40.0,), fail_fraction=(0.1, 0.2, 0.34)),
        "drop": grid("drop", seeds, short_time, scenario=SCENARIOS, validators=(100,), patients=(500,), message_drop=(0.0, 0.01, 0.02)),
    }


def clean(kw):
    return {k: v for k, v in kw.items() if not k.startswith("_")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--long", type=float, default=1800.0)
    ap.add_argument("--short", type=float, default=120.0)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--procs", type=int, default=max(os.cpu_count() - 2, 1))
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    exps = experiments(a.seeds, a.long, a.short)
    for name, jobs in exps.items():
        if a.only and name not in a.only:
            continue
        t0 = time.time()
        payload = []
        for j in jobs:
            kw = clean(j)
            if name == "resilience" and j["seed"] == 1:
                kw["_timeline"] = True
            payload.append(kw)
        with Pool(a.procs) as p:
            rows = p.map(job, payload, chunksize=1)
        tl = {f"{r['scenario']}_{r['fail_fraction']}": r.pop("_timeline") for r in rows if "_timeline" in r}
        if tl:
            with open(os.path.join(OUT, f"{name}_timelines.json"), "w") as f:
                json.dump(tl, f)
        pd.DataFrame(rows).to_csv(os.path.join(OUT, f"{name}.csv"), index=False)
        print(f"{name}: {len(rows)} runs in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
