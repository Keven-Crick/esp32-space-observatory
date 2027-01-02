"""synth.py : synthetic archives for a receiver at any known place, for the demo and its controls. T: listening times.
Assumptions: decode chance rises with elevation and towards a random window direction; 40 tracking areas at random places up to 700 km away; beams aimed 35 km (1 sigma, per axis) around them; satellite removes the Doppler of the beam centre; detector range +-6.5 kHz.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import numpy as np; from orbit import CKM, FC, ground, frame, move
def make(S, T, lat, lon, seed, per_dwell=1.75, fc_mhz=FC / 1e6):
    g = np.random.default_rng(seed); R = ground(lat, lon); E, N, U = frame(lat, lon); az = g.uniform(0, 2 * np.pi); f0 = g.normal(0, 150); na = 40
    freqs = tuple(float(x) for x in (fc_mhz if isinstance(fc_mhz, (list, tuple, np.ndarray)) else (fc_mhz,)))
    if not freqs or not all(np.isfinite(x) and x > 0 for x in freqs): raise ValueError("fc_mhz must be positive and finite")
    rad = 700 * np.sqrt(g.uniform(0, 1, na)); rad[:3] = g.uniform(5, 60, 3); th = g.uniform(0, 2 * np.pi, na); ala, alo = move(lat, lon, rad * np.cos(th), rad * np.sin(th)); pop = np.exp(-rad / 150) + 0.01
    X, V = S.ecef(np.arange(len(S.num))[None], T[:, None]); D = X - R; r = np.linalg.norm(D, axis=2); u, e, n = D @ U / r, D @ E / r, D @ N / r; z = 4 * u + 2.2 * (e * np.sin(az) + n * np.cos(az)); z[u <= np.sin(np.radians(3))] = -99
    lo, hi = -20.0, 10.0
    for _ in range(50): a = (lo + hi) / 2; lo, hi = (a, hi) if (1 / (1 + np.exp(-(z + a)))).sum() / len(T) < per_dwell else (lo, a)
    hit = g.uniform(size=z.shape) < 1 / (1 + np.exp(-(z + a))); o = {k: [] for k in ("t", "sat", "f", "fd", "mib", "tac", "fc_mhz")}
    def dop(i, t, P, k_fc):
        q = []
        for h in (-2, 0, 2): x, v = S.ecef(np.array([i]), np.array([t + h])); d = x[0] - P; q.append(-k_fc * (d @ v[0]) / np.linalg.norm(d))
        return q[1], (q[2] - q[0]) / 4
    for k, i in zip(*np.nonzero(hit)):
        for _ in range(g.integers(1, 4)):
            c = g.choice(na, p=pop / pop.sum()); b = move(ala[c], alo[c], *g.normal(0, 35, 2)); t = T[k] + g.uniform(-1, 1); fc = freqs[0] if len(freqs) == 1 else freqs[g.integers(0, len(freqs))]; k_fc = fc * 1e6 / CKM; fr, dr = dop(i, t, R, k_fc); fb, db = dop(i, t, ground(*b), k_fc); f = fr - fb + f0 + g.normal(0, 30)
            if abs(f) > 6500: continue
            m = 60 * np.exp(0.6 * z[k, i] / 4) * 500 / r[k, i] * np.exp(g.normal(0, 0.25)); p = dict(t=t, sat=S.num[i], f=round(f / 10) * 10.0, fd=round((dr - db + g.normal(0, 5)) / 5) * 5.0, mib=max(m, 15), tac=1 + c, fc_mhz=fc)
            for q in o: o[q].append(p[q])
    return {q: np.array(v) for q, v in o.items()}
