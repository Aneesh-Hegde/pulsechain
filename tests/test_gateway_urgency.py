import numpy as np

from esim.config import Config
from esim.chain import Tx
from esim.gateway import Gateway
from esim.queues import AgingPriorityQueue, FifoQueue
from esim.urgency import UrgencyScorer
from esim.vitals import Population


def score_one(vitals, t=60.0, missing=False):
    cfg = Config(patients=1)
    sc = UrgencyScorer(cfg, 1)
    normal = np.array([[16, 98, 120, 75, 36.8]], dtype=float)
    none = np.zeros((1, 5), bool)
    for s in range(1, 41):
        sc.score(normal, none, none, float(s))
    med = np.array([vitals], dtype=float)
    miss = np.zeros((1, 5), bool)
    miss[0, 1] = missing
    wu, unc = sc.score(med, miss, none, t)
    return float(wu[0]), bool(unc[0])


def test_wu_normal_low_severe_high_missing_urgent():
    assert score_one([16, 98, 120, 75, 36.8])[0] < 0.2
    assert score_one([27, 87, 88, 140, 39.5])[0] >= 0.6
    wu, unc = score_one([16, 98, 120, 75, 36.8], missing=True)
    assert wu == 1.0 and unc


def detection(cfg, secs=400):
    pop, gw = Population(cfg, cfg.rng(1)), Gateway(cfg, cfg.rng(2))
    tp = fp = fn = 0
    for _ in range(secs):
        x, a = pop.step(1.0)
        for tx in gw.ingest(pop.t, pop.sense(x), a):
            if pop.t < 40:
                continue
            tp += tx.urgent and tx.truth
            fp += tx.urgent and not tx.truth
            fn += (not tx.urgent) and tx.truth
    return tp / (tp + fp), tp / (tp + fn)


def test_detection_precision_recall_default():
    p, r = detection(Config(patients=300, emergency_fraction=0.05, sensor_fault_rate=0.1, seed=1))
    assert r >= 0.85 and p >= 0.6


def test_detection_clean_sensors():
    p, r = detection(Config(patients=300, emergency_fraction=0.05, sensor_fault_rate=0.0, seed=2))
    assert r >= 0.85 and p >= 0.9


def test_gateway_rate_limit_blocks_flood():
    cfg = Config(patients=4, device_rate_limit_hz=2.0, sensor_fault_rate=0.0)
    pop, gw = Population(cfg, cfg.rng(1)), Gateway(cfg, cfg.rng(2))
    flood = np.array([20, 0, 0, 0])
    sent = []
    for _ in range(10):
        x, a = pop.step(1.0)
        sent += gw.ingest(pop.t, pop.sense(x), a, extra_sends=flood)
    per = np.bincount([t.patient for t in sent], minlength=4)
    assert per[0] <= 2 * 10 + 1 and per[1] == 10
    assert gw.stats["rate_limited"] >= 150


def test_gateway_real_signatures():
    cfg = Config(patients=3, real_crypto=True, sensor_fault_rate=0.0)
    pop, gw = Population(cfg, cfg.rng(1)), Gateway(cfg, cfg.rng(2))
    x, a = pop.step(1.0)
    txs = gw.ingest(pop.t, pop.sense(x), a)
    assert len(txs) == 3 and gw.stats["ok"] == 3
    assert gw.registry.accept(0, 0) == "replay"


def mk(i, wu, t):
    tx = Tx(i, i, 0, t, [0] * 5)
    tx.t_arr, tx.wu = t, wu
    return tx


def test_priority_order_and_fifo():
    q = AgingPriorityQueue(eta=0.5)
    q.push(mk(0, 0.1, 0.0))
    q.push(mk(1, 0.9, 0.0))
    q.push(mk(2, 0.5, 0.0))
    assert [t.tid for t in q.pop_n(3, 0.0)] == [1, 2, 0]
    f = FifoQueue()
    for i in range(3):
        f.push(mk(i, 0.9 - i * 0.1, float(i)))
    assert [t.tid for t in f.pop_n(2, 3.0)] == [0, 1]


def served_time(eta, horizon=20.0):
    q = AgingPriorityQueue(eta)
    q.push(mk(-1, 0.1, 0.0))
    now, i = 0.0, 0
    while now < horizon:
        for _ in range(3):
            q.push(mk(i, 0.95, now))
            i += 1
        now += 0.1
        if q.pop_n(1, now)[0].tid == -1:
            return now
    return None


def test_aging_prevents_starvation():
    with_aging = served_time(0.5)
    assert with_aging is not None and with_aging < 10.0
    assert served_time(0.0) is None
