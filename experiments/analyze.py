import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, os.environ.get("PULSECHAIN_RESULTS", "results"))
FIG = os.path.join(RES, "figures")
COLORS = {"B0": "#888888", "B1": "#E08E2B", "B2": "#7A4FA0", "P": "#2E7D4F"}
LABELS = {"B0": "B0 REDC (single chain)", "B1": "B1 sharding only", "B2": "B2 urgency only", "P": "P proposed"}
T95 = {2: 12.71, 3: 4.30, 4: 3.18, 5: 2.78, 6: 2.57, 7: 2.45, 8: 2.36, 9: 2.31, 10: 2.26}


def ci(x):
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 2:
        return (x.mean() if len(x) else np.nan), 0.0
    return x.mean(), T95.get(len(x), 1.96) * x.std(ddof=1) / np.sqrt(len(x))


def agg(df, by, cols):
    rows = []
    for key, g in df.groupby(by):
        key = key if isinstance(key, tuple) else (key,)
        r = dict(zip(by, key))
        for c in cols:
            m, h = ci(g[c])
            r[c], r[c + "_ci"] = m, h
        rows.append(r)
    return pd.DataFrame(rows)


def add_ee(df, keys):
    base = df[df.scenario == "B0"].set_index(keys + ["seed"])["energy_per_tx_mj"]
    idx = df.set_index(keys + ["seed"]).index
    b = base.reindex(idx).to_numpy()
    df = df.copy()
    df["ee_pct"] = (b - df["energy_per_tx_mj"].to_numpy()) / b * 100
    return df


def line(ax, a, x, y, scen, logy=False):
    for s in scen:
        d = a[a.scenario == s].sort_values(x)
        if d.empty:
            continue
        ax.errorbar(d[x], d[y], yerr=d[y + "_ci"], marker="o", ms=4, capsize=3, color=COLORS[s], label=LABELS[s])
    if logy:
        ax.set_yscale("log")
    ax.grid(alpha=0.3)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, name), dpi=150)
    plt.close(fig)


def fmt(m, h, p=0):
    return f"{m:.{p}f} ± {h:.{p}f}" if np.isfinite(m) else "–"


def table(a, x, cols, scen=("B0", "B1", "B2", "P"), p=None):
    p = p or {}
    head = f"| {x} | scenario | " + " | ".join(c for c, _ in cols) + " |"
    sep = "|" + "---|" * (len(cols) + 2)
    lines = [head, sep]
    for xv in sorted(a[x].unique()):
        for s in scen:
            r = a[(a[x] == xv) & (a.scenario == s)]
            if r.empty:
                continue
            r = r.iloc[0]
            lines.append(f"| {xv} | {s} | " + " | ".join(fmt(r[c], r[c + '_ci'], p.get(c, 0)) for c, _ in cols) + " |")
    return "\n".join(lines)


def main():
    os.makedirs(FIG, exist_ok=True)
    md = []
    cols = ["throughput_tps", "em_lat_mean", "em_lat_p95", "em_deadline_miss", "routed_em_deadline_miss",
            "em_abnormal_miss", "std_lat_p95", "std_max_queue_ms", "energy_per_tx_mj", "ee_pct", "backlog_frac"]

    for name, title in (("scalability", "500 patients, 30-min runs"), ("scalability_light", "200 patients, 120-s runs")):
        path = os.path.join(RES, f"{name}.csv")
        if not os.path.exists(path):
            continue
        df = add_ee(pd.read_csv(path), ["validators", "patients"])
        a = agg(df, ["validators", "scenario"], cols)
        a.to_csv(os.path.join(RES, f"{name}_summary.csv"), index=False)
        fig, ax = plt.subplots(2, 2, figsize=(11, 8))
        line(ax[0, 0], a, "validators", "em_lat_p95", COLORS, logy=True)
        ax[0, 0].axhline(150, ls="--", c="r", lw=1)
        ax[0, 0].set(title="Emergency latency (p95)", xlabel="validators", ylabel="ms (log)")
        line(ax[0, 1], a, "validators", "em_deadline_miss", COLORS)
        ax[0, 1].set(title="Emergencies missing 150 ms deadline", xlabel="validators", ylabel="fraction")
        line(ax[1, 0], a, "validators", "throughput_tps", COLORS)
        ax[1, 0].set(title="Throughput", xlabel="validators", ylabel="tx/s")
        line(ax[1, 1], a, "validators", "energy_per_tx_mj", COLORS, logy=True)
        ax[1, 1].set(title="Energy per committed tx", xlabel="validators", ylabel="mJ (log)")
        ax[0, 0].legend(fontsize=8)
        fig.suptitle(f"Scalability ({title}, mean ± 95% CI over 10 seeds)")
        save(fig, f"{name}.png")
        md.append(f"## Scalability: {title}\n\n" + table(a, "validators", [
            ("throughput_tps", "TPS"), ("em_lat_p95", "em p95 ms"), ("em_deadline_miss", "em miss"),
            ("std_lat_p95", "std p95 ms"), ("energy_per_tx_mj", "mJ/tx"), ("ee_pct", "EE % vs B0"), ("backlog_frac", "backlog")],
            p={"em_deadline_miss": 2, "backlog_frac": 2, "energy_per_tx_mj": 1, "ee_pct": 1}))

    path = os.path.join(RES, "load.csv")
    if os.path.exists(path):
        df = add_ee(pd.read_csv(path), ["validators", "patients"])
        a = agg(df, ["patients", "scenario"], cols)
        fig, ax = plt.subplots(1, 2, figsize=(11, 4))
        line(ax[0], a, "patients", "em_lat_p95", COLORS, logy=True)
        ax[0].axhline(150, ls="--", c="r", lw=1)
        ax[0].set(title="Emergency latency p95 vs load (100 validators)", xlabel="patients", ylabel="ms (log)")
        line(ax[1], a, "patients", "throughput_tps", COLORS)
        ax[1].plot(sorted(a.patients.unique()), sorted(a.patients.unique()), "k:", lw=1, label="offered load")
        ax[1].set(title="Throughput vs load", xlabel="patients", ylabel="tx/s")
        ax[1].legend(fontsize=8)
        save(fig, "load.png")
        md.append("## Load sweep (100 validators)\n\n" + table(a, "patients", [
            ("throughput_tps", "TPS"), ("em_lat_p95", "em p95 ms"), ("em_deadline_miss", "em miss"),
            ("std_lat_p95", "std p95 ms"), ("backlog_frac", "backlog")], p={"em_deadline_miss": 2, "backlog_frac": 2}))

    for name, x, label in (("theta", "theta", "threshold θ"), ("sensor_faults", "sensor_fault_rate", "sensor fault rate"),
                           ("emergency_rate", "emergency_fraction", "emergency fraction")):
        path = os.path.join(RES, f"{name}.csv")
        if not os.path.exists(path):
            continue
        df = pd.read_csv(path)
        c2 = ["precision", "recall", "urgent_share", "em_deadline_miss", "routed_em_deadline_miss", "em_lat_p95", "std_lat_p95", "std_max_queue_ms"]
        c2 = [c for c in c2 if c in df]
        a = agg(df, [x, "scenario"], c2)
        fig, ax = plt.subplots(1, 2, figsize=(11, 4))
        p = a[a.scenario == "P"].sort_values(x)
        for c, col in (("precision", "#365F92"), ("recall", "#C0392B"), ("urgent_share", "#888888")):
            if c in p:
                ax[0].errorbar(p[x], p[c], yerr=p[c + "_ci"], marker="o", capsize=3, color=col, label=c)
        ax[0].set(title=f"Detection vs {label} (P)", xlabel=label)
        ax[0].legend(fontsize=8)
        ax[0].grid(alpha=0.3)
        line(ax[1], a, x, "em_deadline_miss", COLORS)
        ax[1].set(title=f"Emergency deadline miss vs {label}", xlabel=label, ylabel="fraction")
        ax[1].legend(fontsize=8)
        save(fig, f"{name}.png")
        cols_t = [(c, c) for c in ("precision", "recall", "urgent_share", "em_deadline_miss", "em_lat_p95", "std_lat_p95", "std_max_queue_ms") if c in a]
        md.append(f"## Sweep: {label} (100 validators, 500 patients)\n\n" + table(a, x, cols_t, scen=tuple(sorted(a.scenario.unique())),
                  p={"precision": 2, "recall": 2, "urgent_share": 3, "em_deadline_miss": 2}))

    path = os.path.join(RES, "resilience.csv")
    if os.path.exists(path):
        df = pd.read_csv(path)
        df["recovery_s"] = df["recovery_s"].replace(np.inf, np.nan)
        a = agg(df, ["fail_fraction", "scenario"], ["recovery_s", "em_deadline_miss", "throughput_tps", "backlog_frac"])
        rec = df.groupby(["fail_fraction", "scenario"])["recovery_s"].apply(lambda s: int(s.isna().sum())).rename("never_recovered")
        a = a.merge(rec.reset_index(), on=["fail_fraction", "scenario"])
        md.append("## Resilience (crash at t = 40 s, 100 validators, 500 patients)\n\n" + table(a, "fail_fraction", [
            ("recovery_s", "recovery s"), ("em_deadline_miss", "em miss"), ("throughput_tps", "TPS"), ("backlog_frac", "backlog")],
            p={"recovery_s": 1, "em_deadline_miss": 2, "backlog_frac": 2}) +
            "\n\nRuns that never regained 90% throughput: " + ", ".join(f"{r.scenario}@{r.fail_fraction}: {r.never_recovered}/10" for r in a.itertuples() if r.never_recovered))
        tl_path = os.path.join(RES, "resilience_timelines.json")
        if os.path.exists(tl_path):
            tl = json.load(open(tl_path))
            fig, ax = plt.subplots(1, 2, figsize=(11, 4))
            for s in COLORS:
                k = f"{s}_0.34"
                if k in tl:
                    ax[0].plot(tl[k]["t"], tl[k]["tps"], color=COLORS[s], label=LABELS[s])
                    em = np.array([np.nan if v is None else v for v in tl[k]["em_p95"]], dtype=float)
                    ax[1].plot(tl[k]["t"], em, color=COLORS[s], label=LABELS[s])
            for x in ax:
                x.axvline(40, ls="--", c="r", lw=1)
                x.grid(alpha=0.3)
            ax[0].set(title="Throughput after 34% of validators crash", xlabel="time (s)", ylabel="tx/s")
            ax[1].set(title="Emergency latency p95 per second", xlabel="time (s)", ylabel="ms", yscale="log")
            ax[0].legend(fontsize=8)
            save(fig, "resilience.png")

    path = os.path.join(RES, "drop.csv")
    if os.path.exists(path):
        df = pd.read_csv(path)
        a = agg(df, ["message_drop", "scenario"], ["em_lat_p95", "em_deadline_miss", "throughput_tps"])
        md.append("## Message drop (100 validators, 500 patients)\n\n" + table(a, "message_drop", [
            ("em_lat_p95", "em p95 ms"), ("em_deadline_miss", "em miss"), ("throughput_tps", "TPS")], p={"em_deadline_miss": 2}))

    with open(os.path.join(RES, "tables.md"), "w") as f:
        f.write("# Generated result tables (mean ± 95% CI, 10 seeds)\n\n" + "\n\n".join(md) + "\n")
    print("wrote", len(md), "tables")


if __name__ == "__main__":
    main()
