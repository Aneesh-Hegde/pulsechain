import warnings

import numpy as np

from .vitals import news2_subscores

TREND_SCALE = np.array([6.0, 3.0, 20.0, 20.0, 0.6])
BASE_WARMUP_S = 30.0
BASE_ALPHA = 0.01


def _nanmax(a, axis):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nan_to_num(np.nanmax(a, axis=axis), nan=0.0)


class UrgencyScorer:
    def __init__(self, cfg, n):
        self.cfg, self.n = cfg, n
        self.w = np.array(cfg.wu_weights, dtype=float)
        self.hist = []
        self.sum = np.zeros((n, 5))
        self.sumsq = np.zeros((n, 5))
        self.count = np.zeros((n, 5))
        self.mu = None
        self.sd = None

    def components(self, med, t, dt):
        sub = news2_subscores(med) / 3.0
        s = _nanmax(sub, 1)
        lag = int(round(self.cfg.trend_window_s / dt))
        self.hist.append(med)
        if len(self.hist) > lag + 1:
            self.hist.pop(0)
        if len(self.hist) > lag:
            past = self.hist[0]
            tr = _nanmax(np.abs(med - past) / TREND_SCALE, 1)
        else:
            tr = np.zeros(self.n)
        k = np.nansum(sub > 0, axis=1)
        c = np.clip((k - 1) / 2.0, 0, 1)
        b = np.zeros(self.n)
        if t <= BASE_WARMUP_S:
            ok = ~np.isnan(med)
            self.sum += np.where(ok, med, 0)
            self.sumsq += np.where(ok, med ** 2, 0)
            self.count += ok
        else:
            if self.mu is None:
                cnt = np.maximum(self.count, 1)
                self.mu = self.sum / cnt
                self.sd = np.sqrt(np.maximum(self.sumsq / cnt - self.mu ** 2, 0)) + TREND_SCALE / 6
            b = _nanmax(np.abs(med - self.mu) / (3 * self.sd), 1)
        return np.clip(s, 0, 1), np.clip(tr, 0, 1), c, np.clip(b, 0, 1)

    def score(self, med, missing, conflict, t, dt=1.0):
        s, tr, c, b = self.components(med, t, dt)
        wu = self.w[0] * s + self.w[1] * tr + self.w[2] * c + self.w[3] * b
        uncertain = missing.any(axis=1) | conflict.any(axis=1)
        wu = np.where(uncertain, 1.0, wu)
        if self.mu is not None:
            calm = (wu < 0.3) & ~uncertain
            if calm.any():
                m = med[calm]
                ok = ~np.isnan(m)
                self.mu[calm] = np.where(ok, (1 - BASE_ALPHA) * self.mu[calm] + BASE_ALPHA * m, self.mu[calm])
        return np.clip(wu, 0, 1), uncertain
