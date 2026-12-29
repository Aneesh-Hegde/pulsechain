import numpy as np

from esim.config import Config
from esim.vitals import Population, news2_subscores, fuse, PLAUSIBLE


def run(cfg, secs):
    pop = Population(cfg, cfg.rng(1))
    truth, labels, raw = [], [], []
    for _ in range(secs):
        x, a = pop.step(1.0)
        truth.append(x)
        labels.append(a)
        raw.append(pop.sense(x))
    return np.array(truth), np.array(labels), raw


def test_news2_hand_cases():
    normal = news2_subscores([16, 98, 120, 75, 36.8])[0]
    assert normal.tolist() == [0, 0, 0, 0, 0]
    bad = news2_subscores([26, 90, 88, 135, 39.5])[0]
    assert bad.tolist() == [3, 3, 3, 3, 2]
    edge = news2_subscores([9, 92, 101, 41, 35.1])[0]
    assert edge.tolist() == [1, 2, 1, 1, 1]
    edge2 = news2_subscores([21, 94, 220, 111, 38.1])[0]
    assert edge2.tolist() == [2, 1, 3, 2, 1]


def test_vitals_stay_plausible():
    truth, _, _ = run(Config(patients=300, emergency_fraction=0.2, seed=2), 600)
    lo, hi = PLAUSIBLE[:, 0], PLAUSIBLE[:, 1]
    assert ((truth >= lo) & (truth <= hi)).mean() > 0.999


def test_emergency_fraction_matches_config():
    for f in (0.05, 0.2):
        _, lab, _ = run(Config(patients=500, emergency_fraction=f, seed=3), 1500)
        got = lab[300:].mean()
        assert abs(got - f) < max(0.25 * f, 0.01), (f, got)


def test_sensor_fault_rate_matches_config():
    cfg = Config(patients=200, sensor_fault_rate=0.2, seed=4)
    pop = Population(cfg, cfg.rng(1))
    rates = []
    for _ in range(400):
        x, _ = pop.step(1.0)
        pop.sense(x)
        rates.append((pop.fault_kind >= 0).mean())
    assert abs(np.mean(rates[100:]) - 0.2) < 0.02


def test_median_filter_recovers_truth_under_faults():
    cfg = Config(patients=300, sensor_fault_rate=0.3, seed=5)
    truth, _, raw = run(cfg, 200)
    errs, miss = [], []
    for x, r in zip(truth[50:], raw[50:]):
        med, missing, _ = fuse(r)
        ok = ~missing
        rel = np.abs(med - x) / np.abs(x)
        errs.append(np.nanmean(np.where(ok, rel, np.nan)))
        miss.append(missing.mean())
    assert np.mean(errs) < 0.02
    assert np.mean(miss) < 0.1


def test_fuse_flags_missing_and_impossible():
    r = np.full((1, 5, 5), np.nan)
    r[0, :, :] = [[16] * 5, [98] * 5, [120] * 5, [75] * 5, [36.8] * 5]
    r[0, 3, :3] = np.nan
    r[0, 1, :] = [98, 98, 98, 500, 500]
    med, missing, conflict = fuse(r)
    assert missing[0, 3] and not missing[0, 1]
    assert med[0, 1] == 98
    assert not conflict.any()
