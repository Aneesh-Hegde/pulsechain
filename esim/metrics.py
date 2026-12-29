import numpy as np

from .sim import Simulation, DRAIN_S


def _pct(a, q):
    return float(np.percentile(a, q)) if len(a) else float("nan")


def summarize(sim: Simulation):
    cfg = sim.cfg
    end = cfg.sim_time + DRAIN_S
    win = [t for t in sim.txs if cfg.warmup <= t.t_gen <= cfg.sim_time]
    lat = np.array([((t.t_commit if t.t_commit is not None else end) - t.t_gen) * 1000 for t in win])
    done = np.array([t.t_commit is not None for t in win])
    truth = np.array([t.truth for t in win])
    urgent = np.array([t.urgent for t in win])
    abn = np.array([t.abnormal for t in win])
    routed = urgent if cfg.urgency else truth
    qwait = np.array([((t.t_commit if t.t_commit is not None else end) - t.t_arr) * 1000 for t in win])
    committed = sum(n for (tc, n, _) in sim.commit_log if cfg.warmup <= tc <= cfg.sim_time)
    dur = cfg.sim_time - cfg.warmup
    n_done = int(done.sum())
    em = lat[truth]
    st = lat[~truth]
    out = {
        "scenario": cfg.scenario, "seed": cfg.seed, "validators": cfg.validators,
        "patients": cfg.patients, "theta": cfg.theta,
        "tx_generated": len(win), "tx_committed": n_done,
        "backlog_frac": float(1 - done.mean()) if len(done) else 0.0,
        "throughput_tps": committed / dur,
        "em_lat_mean": float(em.mean()) if len(em) else float("nan"),
        "em_lat_p95": _pct(em, 95), "em_lat_p99": _pct(em, 99),
        "em_deadline_miss": float((em > cfg.deadline_ms).mean()) if len(em) else float("nan"),
        "routed_em_deadline_miss": float((lat[routed] > cfg.deadline_ms).mean()) if routed.any() else float("nan"),
        "em_abnormal_miss": float((lat[abn] > cfg.deadline_ms).mean()) if abn.any() else float("nan"),
        "em_onset_miss": float((lat[truth & ~abn] > cfg.deadline_ms).mean()) if (truth & ~abn).any() else float("nan"),
        "em_onset_share": float((truth & ~abn).sum() / max(truth.sum(), 1)),
        "std_lat_mean": float(st.mean()) if len(st) else float("nan"),
        "std_lat_p95": _pct(st, 95), "std_lat_p99": _pct(st, 99),
        "std_max_queue_ms": float(qwait[~urgent].max()) if (~urgent).any() else float("nan"),
        "energy_j": sim.net.energy_j,
        "energy_std_per_tx_mj": sim.energy_by_kind.get("standard", 0.0) / max(sum(1 for t in win if t.t_commit is not None and not (cfg.scenario == "P" and t.urgent)), 1) * 1000,
        "em_routed_p95": _pct(lat[routed], 95) if routed.any() else float("nan"),
        "energy_per_tx_mj": sim.net.energy_j / max(n_done, 1) * 1000,
        "messages": sim.net.messages,
        "stalls": sum(s.stalls for s in sim.shards),
        "replacements": len(sim.monitor.replacements),
        "shards": len(sim.shards),
    }
    if cfg.urgency:
        tp = int((urgent & truth).sum())
        fp = int((urgent & ~truth).sum())
        fn = int((~urgent & truth).sum())
        out["precision"] = tp / max(tp + fp, 1)
        out["recall"] = tp / max(tp + fn, 1)
        out["urgent_share"] = float(urgent.mean())
    return out


def timeline(sim: Simulation, bin_s=1.0):
    cfg = sim.cfg
    end = cfg.sim_time + DRAIN_S
    nb = int(np.ceil(end / bin_s))
    tps = np.zeros(nb)
    for tc, n, _ in sim.commit_log:
        tps[min(int(tc / bin_s), nb - 1)] += n / bin_s
    em = [[] for _ in range(nb)]
    for t in sim.txs:
        if t.truth and t.t_commit is not None:
            em[min(int(t.t_gen / bin_s), nb - 1)].append((t.t_commit - t.t_gen) * 1000)
    em_p95 = np.array([np.percentile(x, 95) if x else np.nan for x in em])
    return np.arange(nb) * bin_s, tps, em_p95


def recovery_time(sim: Simulation, bin_s=1.0, frac=0.9):
    cfg = sim.cfg
    if cfg.fail_at < 0:
        return float("nan")
    t, tps, _ = timeline(sim, bin_s)
    window = tps[(t >= cfg.warmup) & (t < cfg.fail_at)]
    if not len(window):
        return float("nan")
    pre = window.mean()
    after = np.where((t >= cfg.fail_at) & (t < cfg.sim_time))[0]
    dipped = False
    for i in after:
        if tps[i] < frac * pre:
            dipped = True
        elif dipped and tps[i] >= frac * pre and (i + 2 >= len(tps) or tps[i + 1] >= frac * pre):
            return float(t[i] - cfg.fail_at)
    return 0.0 if not dipped else float("inf")


def run(cfg):
    sim = Simulation(cfg).run()
    s = summarize(sim)
    s["recovery_s"] = recovery_time(sim)
    return s, sim
