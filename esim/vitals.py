import warnings

import numpy as np

VITALS = ("rr", "spo2", "sbp", "hr", "temp")
BASE_MEAN = np.array([16.0, 97.5, 122.0, 74.0, 36.8])
BASE_SD_POP = np.array([1.5, 0.8, 10.0, 7.0, 0.25])
NOISE_SD = np.array([0.6, 0.4, 2.5, 2.0, 0.05])
PLAUSIBLE = np.array([[2, 70], [50, 100], [40, 280], [20, 250], [30, 43]], dtype=float)
CONFLICT_TOL = np.array([4.0, 3.0, 15.0, 15.0, 0.6])

PROFILES = {
    "tachy": np.array([22.0, 95.0, 105.0, 142.0, 37.0]),
    "hypoxia": np.array([27.0, 87.0, 118.0, 118.0, 37.0]),
    "shock": np.array([24.0, 93.0, 84.0, 128.0, 36.6]),
    "sepsis": np.array([25.0, 94.0, 98.0, 124.0, 39.4]),
}
RAMP_S = 8.0


def news2_subscores(v):
    v = np.atleast_2d(v)
    rr, spo2, sbp, hr, t = v.T
    s = np.zeros_like(v, dtype=float)
    s[:, 0] = np.select([rr <= 8, rr <= 11, rr <= 20, rr <= 24], [3, 1, 0, 2], 3)
    s[:, 1] = np.select([spo2 <= 91, spo2 <= 93, spo2 <= 95], [3, 2, 1], 0)
    s[:, 2] = np.select([sbp <= 90, sbp <= 100, sbp <= 110, sbp <= 219], [3, 2, 1, 0], 3)
    s[:, 3] = np.select([hr <= 40, hr <= 50, hr <= 90, hr <= 110, hr <= 130], [3, 1, 0, 1, 2], 3)
    s[:, 4] = np.select([t <= 35.0, t <= 36.0, t <= 38.0, t <= 39.0], [3, 1, 0, 1], 2)
    nan = np.isnan(v)
    s[nan] = np.nan
    return s


class Population:
    def __init__(self, cfg, rng):
        n = cfg.patients
        self.cfg, self.rng, self.n = cfg, rng, n
        self.baseline = BASE_MEAN + rng.normal(0, 1, (n, 5)) * BASE_SD_POP * 0.5
        self.baseline[:, 1] = np.minimum(self.baseline[:, 1], 99.5)
        self.state = self.baseline.copy()
        mean_ep = (cfg.episode_min + cfg.episode_max) / 2
        f = min(max(cfg.emergency_fraction, 1e-6), 0.95)
        self.onset_rate = f / (mean_ep * (1 - f))
        self.ep_start = np.full(n, -np.inf)
        self.ep_end = np.full(n, -np.inf)
        self.ep_target = np.zeros((n, 5))
        shape = (n, 5, cfg.sensors_per_vital)
        self.fault_kind = np.full(shape, -1)
        self.stuck = np.zeros(shape)
        self.spike = np.zeros(shape)
        self.t = 0.0

    def in_episode(self, t):
        return (t >= self.ep_start) & (t < self.ep_end)

    def step(self, dt):
        cfg, rng, n = self.cfg, self.rng, self.n
        self.t += dt
        t = self.t
        idle = ~self.in_episode(t) & (t >= self.ep_end)
        start = idle & (rng.random(n) < self.onset_rate * dt)
        if start.any():
            k = start.sum()
            names = list(PROFILES)
            pick = rng.integers(0, len(names), k)
            self.ep_start[start] = t
            self.ep_end[start] = t + rng.uniform(cfg.episode_min, cfg.episode_max, k)
            self.ep_target[start] = np.stack([PROFILES[names[i]] for i in pick]) + rng.normal(0, 1, (k, 5)) * NOISE_SD
        active = self.in_episode(t)
        frac = np.clip((t - self.ep_start) / RAMP_S, 0, 1)[:, None]
        target = np.where(active[:, None], self.baseline + frac * (self.ep_target - self.baseline), self.baseline)
        pull = 0.3 if dt >= 1 else 0.3 * dt
        self.state += (target - self.state) * pull + rng.normal(0, 1, (n, 5)) * NOISE_SD * np.sqrt(dt)
        return self.state.copy(), active

    def sense(self, truth, dt=1.0):
        cfg, rng = self.cfg, self.rng
        n, m = self.n, cfg.sensors_per_vital
        r = truth[:, :, None] + rng.normal(0, 1, (n, 5, m)) * NOISE_SD[None, :, None] * 0.5
        f = cfg.sensor_fault_rate
        leave = min(0.1 * dt, 1.0)
        enter = min(f * leave / max(1 - f, 1e-9), 1.0)
        u = rng.random((n, 5, m))
        was = self.fault_kind >= 0
        now = np.where(was, u >= leave, u < enter)
        newk = now & ~was
        self.fault_kind[newk] = rng.integers(0, 3, newk.sum())
        self.fault_kind[~now] = -1
        self.stuck[newk] = r[newk]
        self.spike[newk] = np.where(rng.random(newk.sum()) < 0.5, -1, 1) * rng.uniform(0.3, 0.8, newk.sum())
        k = self.fault_kind
        r = np.where(k == 0, self.stuck, r)
        r = np.where(k == 1, r * (1 + self.spike), r)
        r = np.where(k == 2, np.nan, r)
        return r


def fuse(readings):
    r = readings.copy()
    lo, hi = PLAUSIBLE[None, :, 0, None], PLAUSIBLE[None, :, 1, None]
    r[(r < lo) | (r > hi)] = np.nan
    valid = (~np.isnan(r)).sum(axis=2)
    med = _median(r, valid)
    with np.errstate(invalid="ignore"):
        support = (np.abs(r - med[:, :, None]) <= CONFLICT_TOL[None, :, None]).sum(axis=2)
    missing = valid < 3
    conflict = ~missing & (support < 3)
    med[missing] = np.nan
    return med, missing, conflict


def _median(r, valid):
    out = np.full(r.shape[:2], np.nan)
    ok = valid > 0
    if ok.any():
        with np.errstate(all="ignore"):
            out[ok] = np.nanmedian(r[ok], axis=1)
    return out
