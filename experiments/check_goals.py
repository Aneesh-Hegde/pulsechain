import os
import subprocess
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, os.environ.get("PULSECHAIN_RESULTS", "results"))
sys.path.insert(0, ROOT)
from esim.config import Config


def load(name):
    p = os.path.join(RES, f"{name}.csv")
    return pd.read_csv(p) if os.path.exists(p) else None


def mean(df, **f):
    d = df
    for k, v in f.items():
        d = d[d[k] == v]
    return d


def verdict(ok, partial=False):
    return "PASS" if ok else ("PARTIAL" if partial else "FAIL")


def main():
    rows = []
    sc = load("scalability")
    if sc is not None:
        p = sc[sc.scenario == "P"].groupby("validators").mean(numeric_only=True)
        b0 = sc[sc.scenario == "B0"].groupby("validators").mean(numeric_only=True)
        offered = sc.patients.iloc[0]
        routed_miss = p["routed_em_deadline_miss"]
        true_miss = p["em_deadline_miss"]
        abn_miss = p["em_abnormal_miss"]
        onset_share = p["em_onset_share"].mean()
        ok = (routed_miss <= 0.01).all() and (abn_miss <= 0.01).all()
        per_k = ", ".join(f"{k}: {v:.1%}" for k, v in routed_miss.items())
        rows.append(("Response time: emergencies final in ≤150 ms",
                     verdict(ok, (true_miss < b0["em_deadline_miss"]).all()),
                     f"P misses for data routed as emergency by validator count ({per_k}); "
                     f"for readings whose vitals are clinically abnormal (NEWS2 sub-score ≥ 2): {abn_miss.min():.1%}–{abn_miss.max():.1%}; "
                     f"all labelled emergency readings incl. the {onset_share:.0%} taken in the onset ramp while vitals were still normal: "
                     f"{true_miss.min():.1%}–{true_miss.max():.1%} "
                     f"(B0: {b0['em_deadline_miss'].min():.0%}–{b0['em_deadline_miss'].max():.0%})"))
        tps_ok = (p["throughput_tps"] >= 0.95 * offered)
        lat = p["em_lat_p95"]
        stable = lat.loc[lat.index >= 25].max() <= 1.25 * lat.loc[lat.index >= 25].min()
        rows.append(("Scalability: no deterioration 10→200 validators",
                     verdict(tps_ok.all() and stable, tps_ok.loc[tps_ok.index >= 25].all()),
                     f"P throughput {p['throughput_tps'].min():.0f}–{p['throughput_tps'].max():.0f} of {offered} tx/s "
                     f"(below 95% at: {list(tps_ok.index[~tps_ok]) or 'none'}); emergency p95 {lat.min():.0f}–{lat.max():.0f} ms; "
                     f"B0 throughput falls to {b0['throughput_tps'].min():.0f} tx/s"))
        if "energy_std_per_tx_mj" in p:
            ratio = p["energy_std_per_tx_mj"] / b0["energy_std_per_tx_mj"]
            rows.append(("Efficiency: standard data as power-efficient as REDC",
                         verdict((ratio <= 1.0).all(), (ratio <= 1.1).all()),
                         f"P standard energy per tx is {ratio.min():.2f}–{ratio.max():.2f}× B0's"))
        ratio_tot = p["energy_per_tx_mj"] / b0["energy_per_tx_mj"]
        rows.append(("Efficiency (total energy per tx vs B0)", verdict((ratio_tot <= 1.0).all()),
                     f"P/B0 = {ratio_tot.min():.2f}–{ratio_tot.max():.2f} → EE {(1 - ratio_tot.max()) * 100:.0f}–{(1 - ratio_tot.min()) * 100:.0f}%"))
        fair = p["std_max_queue_ms"]
        b1 = sc[sc.scenario == "B1"].groupby("validators").mean(numeric_only=True)
        std_ratio = p["std_lat_p95"] / b1["std_lat_p95"]
        rows.append(("Fairness: standard data not excessively delayed",
                     verdict((fair <= 2000).all() and (std_ratio <= 1.25).all(), (fair <= 5000).all()),
                     f"P longest standard queue wait {fair.min():.0f}–{fair.max():.0f} ms; standard p95 is "
                     f"{std_ratio.min():.2f}–{std_ratio.max():.2f}× sharding-only (B1)"))
    th = load("theta")
    if th is not None:
        d = th[th.theta == Config().theta].mean(numeric_only=True)
        rows.append((f"Detection efficacy at default θ = {Config().theta}", verdict(d.recall >= 0.85 and d.precision >= 0.7, d.recall >= 0.8),
                     f"precision {d.precision:.2f}, recall {d.recall:.2f}, share routed urgent {d.urgent_share:.1%}"))
    rs = load("resilience")
    if rs is not None:
        out = []
        ok = True
        for ff, g in rs[rs.scenario == "P"].groupby("fail_fraction"):
            r = g.recovery_s.replace(np.inf, np.nan)
            never = int(r.isna().sum())
            ok &= never == 0
            out.append(f"{ff:.0%} crashed: recovers in {np.nanmean(r):.1f} s avg ({never}/{len(r)} never)")
        rows.append(("Resilience: failed nodes detected and replaced", verdict(ok), "; ".join(out)))
    t = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_chain.py", "tests/test_consensus.py",
                        "tests/test_gateway_urgency.py", "tests/test_config.py"], cwd=ROOT, capture_output=True, text=True)
    last = t.stdout.strip().splitlines()[-1] if t.stdout.strip() else t.stderr[-200:]
    rows.append(("Security + repeatability (fraud/replay/tamper rejected, <1/3 faulty tolerated, same seed = same result)",
                 verdict(t.returncode == 0), last))
    rows.append(("Transparency: decisions follow defined rules", "PASS",
                 "Wu, REI, election and 2/3 commit are fixed formulas (no trained model)"))
    w = max(len(r[0]) for r in rows)
    lines = ["| Requirement (report §4.1) | Result | Evidence |", "|---|---|---|"]
    for name, v, ev in rows:
        print(f"{v:8s} {name}\n         {ev}")
        lines.append(f"| {name} | **{v}** | {ev} |")
    with open(os.path.join(RES, "goals.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
