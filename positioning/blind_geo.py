"""blind_geo.py : where on Earth is the receiver? Uses nothing but the decoded broadcasts of Direct to Cell satellites and a public TLE file.
No receiver coordinate, region or country appears here; every search starts from the whole globe.
usage: blind_geo.py INPUT.jsonl TLE OUT.json [--boot N] [--fc-mhz MHZ] [--drag F]
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only

INPUT: one JSON object per line with ts_utc, enb_id (satellite number), tac, doppler_hz, drift_hz_s, mib_sigma, and optional fc_mhz (default 1992.5, or --fc-mhz).
This is also why the raw log of a receiver is private: whoever has it can run this program.

Models
  V  visibility: every DTC satellite above the local horizon at a listening time is a trial, decoded or not (logistic in local sky position)
  P  pass timing: strongest MIB of a pass against the time of closest approach
  D  Doppler: f = D_i(R) - D_i(B) + f0, D_i(P) = -(fc/c) range rate to P, B = beam centre that the satellite compensates for.
     Beams with the same tracking area code (TAC) are assumed to be aimed around one unknown fixed point per TAC, scatter s km. All points are solved with R."""
import json, sys, datetime, numpy as np
import orbit; from orbit import CKM, FC, K, ground, frame, move, gcd
EPS = 1e-4; NU = 4.0; SF, SD = 60.0, 8.0; H = 2.0; LOCKKM = 60.0
def load(p, fc_mhz=FC / 1e6):
    with open(p) as fh: R = [json.loads(l) for l in fh]
    ts = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    fc = np.array([float(fc_mhz) if r.get("fc_mhz") is None else float(r["fc_mhz"]) for r in R], float)
    return dict(t=np.array([ts(r["ts_utc"]) for r in R]), sat=np.array([r["enb_id"] for r in R]), f=np.array([r["doppler_hz"] for r in R], float), fd=np.array([r["drift_hz_s"] for r in R], float), mib=np.array([r["mib_sigma"] for r in R], float), tac=np.array([r["tac"] for r in R]), fc_mhz=fc)
def take(o, m): return {k: v[m] for k, v in o.items()}
def passes(o, gap=600):
    """pass number of every row: same satellite, no gap above 10 min"""
    q = np.lexsort((o["t"], o["sat"])); new = np.r_[True, (np.diff(o["sat"][q]) != 0) | (np.diff(o["t"][q]) > gap)]; p = np.empty(len(q), int); p[q] = np.cumsum(new) - 1; return p

# ---------------------------------------------------------------- V: visibility
class Vis:
    def __init__(s, o, S):
        o = take(o, np.array([int(v) in S.ix for v in o["sat"]], bool))
        if not len(o["t"]): raise ValueError("no observations match TLE")
        q = np.argsort(o["t"]); t = o["t"][q]; g = np.cumsum(np.r_[0, np.diff(t) > 15]); s.T = np.array([t[g == k].mean() for k in range(g[-1] + 1)]); i = np.array([S.ix[int(v)] for v in o["sat"][q]])
        s.Y = np.zeros((len(s.T), len(S.num)), bool); s.Y[g, i] = True; s.X = S.ecef(np.arange(len(S.num))[None], s.T[:, None])[0]; s.dk, s.di = np.nonzero(s.Y); s.w = np.ones(len(s.T)); s.nd = len(s.dk)
    def above(s, lat, lon):
        """share of decodes with the satellite above the horizon, for arrays of places"""
        X = s.X[s.dk, s.di]; P = ground(lat, lon); U = frame(lat, lon)[2]; return ((X @ U.T - (P * U).sum(-1)) > 0).mean(0)
    def fit(s, lat, lon, kind, beta=False):
        P = ground(lat, lon); E, N, U = frame(lat, lon); D = s.X - P; h = D @ U; k, i = np.nonzero(h > 0); D = D[k, i]; r = np.linalg.norm(D, axis=1); u, e, n = h[k, i] / r, D @ E / r, D @ N / r
        y = s.Y[k, i].astype(float); w = s.w[k]; c = [np.ones_like(u), u, u * u, u ** 3]
        if kind != "iso": c += [e, n, e * u, n * u]
        if kind == "flex": c += [e * e - n * n, e * n, u ** 4, e * u * u, n * u * u, (e * e - n * n) * u, e * n * u, e ** 3 - 3 * e * n * n, 3 * e * e * n - n ** 3]
        A = np.stack(c, 1); b = np.zeros(A.shape[1]); b[0] = -2; old = b.copy(); last = -1e99; R = 1e-3 * np.eye(len(b))
        below = float((s.w[:, None] * (s.Y & (h <= 0))).sum())
        if not len(k):
            L = below * np.log(EPS); return (L, old) if beta else L
        for _ in range(40):
            z = np.clip(A @ b, -30, 30); p = 1 / (1 + np.exp(-z)); L = float((w * (y * z - np.logaddexp(0, z))).sum()) - 0.5 * b @ R @ b
            if L < last: b = 0.5 * (b + old); continue
            if L - last < 1e-3: last = L; old = b; break
            last = L; old = b; b = b + np.linalg.solve((A * (w * p * (1 - p))[:, None]).T @ A + R, A.T @ (w * (y - p)) - R @ b)
        L = last + below * np.log(EPS); return (L, old) if beta else L
    def null(s): p = float(np.clip(s.Y.sum() / s.Y.size, 1e-12, 1 - 1e-12)); return float((s.w[:, None] * np.where(s.Y, np.log(p), np.log1p(-p))).sum())
def climb(fun, lat, lon, step=80.0, end=2.0):
    """pattern search on the ground"""
    b = fun(lat, lon)
    while step > end:
        for a in range(8):
            q = move(lat, lon, step * np.cos(a * np.pi / 4), step * np.sin(a * np.pi / 4)); v = fun(*q)
            if v > b: b, lat, lon = v, *q; break
        else: step /= 2
    return b, float(lat), float((lon + 180) % 360 - 180)
def globe(d):
    la = np.arange(-90 + d / 2, 90, d); return np.array([(a, o) for a in la for o in np.arange(-180, 180, d / max(np.cos(np.radians(a)), 0.02))]).T
def region(v):
    """places on the globe that keep (almost) every decode above the horizon, area in km2"""
    la, lo = globe(1.0); f = np.concatenate([v.above(la[k:k + 2000], lo[k:k + 2000]) for k in range(0, len(la), 2000)]); m = f >= f.max() - 0.005; return la[m], lo[m], float(f.max()), float(m.sum() * 111.2 ** 2)
def maxmin(v, la, lo):
    """place where the lowest decoded satellite (0.5 % left out) stands highest"""
    X = v.X[v.dk, v.di]
    def q(a, o): P = ground(a, o); D = X - P; return float(np.percentile(D @ frame(a, o)[2] / np.linalg.norm(D, axis=1), 0.5))
    k = np.argmax([q(a, o) for a, o in zip(la, lo)]); return climb(q, la[k], lo[k])
def visfix(v, la, lo, kind):
    j = np.linspace(0, len(la) - 1, min(len(la), 60)).astype(int); L = [v.fit(la[k], lo[k], kind) for k in j]; B = [climb(lambda a, o: v.fit(a, o, kind), la[j[k]], lo[j[k]]) for k in np.argsort(L)[::-1][:2]]; return max(B)

# ---------------------------------------------------------------- P: pass timing from the MIB strength
class Peak:
    def __init__(s, o, S):
        o = take(o, np.array([int(v) in S.ix for v in o["sat"]], bool))
        s.X, s.t0, s.tm = [], [], []
        if len(o["t"]):
            p = passes(o)
            for k in range(p.max() + 1):
                q = np.nonzero(p == k)[0]; t = o["t"][q]; m = o["mib"][q]; u = np.unique(np.round(t / 15)); a = np.array([m[np.round(t / 15) == x].max() for x in u]); c = np.array([t[np.round(t / 15) == x].mean() for x in u])
                if len(u) < 4 or a.argmax() in (0, len(u) - 1): continue
                g = c[0] + np.arange(-600, 601, 10.0); s.X.append(S.ecef(np.full(len(g), S.ix[int(o["sat"][q[0]])]), g)[0]); s.t0.append(g); s.tm.append((c * a ** 2).sum() / (a ** 2).sum())
        s.n = len(s.X); s.X, s.t0, s.tm = map(np.array, (s.X, s.t0, s.tm)); s.w = np.ones(s.n)
    def miss(s, lat, lon):
        r = np.linalg.norm(s.X - ground(lat, lon), axis=-1); k = np.clip(r.argmin(1), 1, r.shape[1] - 2); j = np.arange(s.n); a, b, c = r[j, k - 1], r[j, k], r[j, k + 1]; d = a - 2 * b + c; step = np.where(d > 0, np.clip(0.5 * (a - c) / np.where(d > 0, d, 1.0), -1.0, 1.0), 0.0); return s.tm - (s.t0[j, k] + 10 * step)
    def score(s, lat, lon): return -float((s.w * np.log1p((s.miss(lat, lon) / 40.0) ** 2)).sum())

# ---------------------------------------------------------------- D: Doppler with one unknown ground anchor per TAC
class Dop:
    def __init__(s, o, S, nmin=5, group=None, fc_mhz=FC / 1e6):
        keep = np.array([int(v) in S.ix for v in o["sat"]], bool); o = take(o, keep); g = o["tac"] if group is None else np.asarray(group)[keep]; u, k, n = np.unique(g, return_inverse=True, return_counts=True); m = n[k] >= nmin; o = take(o, m); s.tac, s.k = np.unique(g[m], return_inverse=True); s.o = o; s.f, s.fd = o["f"], o["fd"]; s.n = len(s.f); s.K = len(s.tac); s.w = np.ones(s.n)
        fc = np.asarray(o["fc_mhz"], float) if "fc_mhz" in o else np.full(s.n, float(fc_mhz), float)
        if not np.all(np.isfinite(fc) & (fc > 0)): raise ValueError("fc_mhz must be positive and finite")
        s.Kv = fc * 1e6 / CKM
        i = np.array([S.ix[int(v)] for v in o["sat"]], int); s.XV = [S.ecef(i, o["t"] + d) for d in (-H, 0, H)]
    def d(s, P, E=None, N=None):
        """Doppler and rate towards the ground points P (one per row, or one for all); with E, N also the 2x2 derivative per km east/north"""
        F, G = [], []
        for X, V in s.XV:
            D = X - P; r = np.linalg.norm(D, axis=1); rr = (D * V).sum(1) / r; F.append(-s.Kv * rr)
            if E is not None: g = s.Kv[:, None] * (V - (rr / r)[:, None] * D) / r[:, None]; G.append(np.stack([(g * E).sum(1), (g * N).sum(1)], 1))
        a = F[1], (F[2] - F[0]) / (2 * H); return a if E is None else (*a, np.stack([G[1], (G[2] - G[0]) / (2 * H)], 1))
    def resid(s, x):
        """x = lat, lon, f0, then lat, lon per TAC"""
        B = x[3:].reshape(-1, 2)[s.k]; e, n, _ = frame(x[0], x[1]); fR, dR, JR = s.d(ground(x[0], x[1]), e, n); e, n, _ = frame(B[:, 0], B[:, 1]); fB, dB, JB = s.d(ground(B[:, 0], B[:, 1]), e, n); return np.stack([s.f - (fR - fB + x[2]), s.fd - (dR - dB)], 1), JR, JB
    def cov(s, JB, sc): C = sc * sc * JB @ JB.transpose(0, 2, 1); C[:, 0, 0] += SF ** 2; C[:, 1, 1] += SD ** 2; return C
    def like(s, r, JB, sc):
        C = s.cov(JB, sc); m = np.einsum("ni,nij,nj->n", r, np.linalg.inv(C), r); return float((s.w * (-0.5 * np.log(np.linalg.det(C)) - 0.5 * (NU + 2) * np.log1p(m / NU) - np.log(2 * np.pi))).sum()), m
    def scatter(s, r, JB):
        a = np.geomspace(3, 1500, 24); L = [s.like(r, JB, q)[0] for q in a]; k = int(np.argmax(L)); a = np.geomspace(a[max(k - 1, 0)], a[min(k + 1, 23)], 15); L = [s.like(r, JB, q)[0] for q in a]; return float(a[int(np.argmax(L))])
    def solve(s, x, it=60, fixed=False):
        """iteratively reweighted Gauss-Newton; a 1000 km wide prior ties every anchor to R so that no anchor can run away"""
        x = x.copy(); nx = len(x); sc = 60.0; pr = 1 / 1000.0 ** 2; ib = 3 + 2 * s.k
        for j in range(it):
            r, JR, JB = s.resid(x); sc = s.scatter(r, JB); C = s.cov(JB, sc); L, m = s.like(r, JB, sc); W = np.linalg.inv(C) * (s.w * (NU + 2) / (NU + m))[:, None, None]
            JA = np.concatenate([JR, np.zeros((s.n, 2, 1))], 2); JA[:, 0, 2] = 1; A = np.zeros((nx, nx)); g = np.zeros(nx); WA = W @ JA; WB = -W @ JB; A[:3, :3] = np.einsum("nki,nkj->ij", JA, WA); g[:3] = np.einsum("nki,nk->i", WA, r); gb = np.einsum("nki,nk->ni", WB, r); AB = np.einsum("nki,nkj->nij", JA, WB); BB = -np.einsum("nki,nkj->nij", JB, WB)
            for a in range(2):
                np.add.at(g, ib + a, gb[:, a])
                for q in range(3): c = np.bincount(s.k, AB[:, q, a], s.K); A[q, 3 + a::2] += c; A[3 + a::2, q] += c
                for b in range(2): A[np.arange(3 + a, nx, 2), np.arange(3 + b, nx, 2)] += np.bincount(s.k, BB[:, a, b], s.K)
            c = np.cos(np.radians(x[0])); dl = (x[4::2] - x[1] + 180) % 360 - 180; off = np.stack([dl * 111.2 * c, (x[3::2] - x[0]) * 111.2], 1)
            for a in range(2):
                I = np.arange(3 + a, nx, 2); A[I, I] += pr; A[a, a] += pr * s.K; A[a, I] -= pr; A[I, a] -= pr; g[I] -= pr * off[:, a]; g[a] += pr * off[:, a].sum()
            A[np.arange(nx), np.arange(nx)] *= 1 + 1e-6; A[2, 2] += 1e-6
            if fixed: A[:2] = 0; A[:, :2] = 0; A[0, 0] = A[1, 1] = 1; g[:2] = 0
            q = np.linalg.solve(A, g); big = max(np.abs(q[:2]).max(), np.abs(q[3:]).max()); q[:2] *= min(1, 60 / max(np.abs(q[:2]).max(), 1e-9)); z = q[3:].reshape(-1, 2); z *= np.minimum(1, 120 / np.maximum(np.linalg.norm(z, axis=1), 1e-9))[:, None]
            x[0], x[1] = move(x[0], x[1], q[0], q[1]); x[2] += q[2]; x[3::2], x[4::2] = move(x[3::2], x[4::2], z[:, 0], z[:, 1])
            if big < 0.05: break
        r, JR, JB = s.resid(x); sc = s.scatter(r, JB); L, m = s.like(r, JB, sc); return dict(x=x, L=L, s=sc, it=j + 1, A=A, resid=r, m=m)
    def coarse(s, la, lo, step=75.0, keep=4):
        """global start: R over the whole visible region, every anchor over the same map plus a margin, robust cost"""
        c0, o0 = float(np.median(la)), float(np.degrees(np.angle(np.exp(1j * np.radians(lo)).mean()))); rad = min(max(gcd(c0, o0, la, lo).max(), 300) + 700, 3000); a = np.arange(-rad, rad + 1, step); e, n = [q.ravel() for q in np.meshgrid(a, a)]; m = np.hypot(e, n) <= rad; e, n = e[m], n[m]; gla = c0 + n / 111.2; ok = np.abs(gla) < 80; gla, e = gla[ok], e[ok]; glo = o0 + e / (111.2 * np.cos(np.radians(gla))); P = ground(gla, glo)
        big = np.bincount(s.k); use = np.nonzero(big >= 8)[0]; use = use if len(use) else np.arange(s.K); sel = np.concatenate([np.nonzero(s.k == k)[0][:: max(1, big[k] // 30)] for k in use]); F = []
        for X, V in s.XV: X, V = X[sel], V[sel]; D = X[:, None] - P[None]; F.append(-s.Kv[sel, None] * np.einsum("ngi,ni->ng", D, V) / np.linalg.norm(D, axis=2))
        f, fd = F[1].astype("f4"), ((F[2] - F[0]) / (2 * H)).astype("f4"); sf_c = (s.Kv[sel] / K)[:, None].astype("f4"); near = np.array([gcd(p, q, la, lo).min() < 1.1 * 111.2 for p, q in zip(gla, glo)]); I = np.nonzero(near)[0]; kk = s.k[sel]; cost = np.zeros(len(I))
        for j, i in enumerate(I):
            a = (s.f[sel] - f[:, i])[:, None] + f; b = (s.fd[sel] - fd[:, i])[:, None] + fd; q = np.log1p((a / (1500 * sf_c)) ** 2 / NU + (b / (60 * sf_c)) ** 2 / NU)
            for k in use: cost[j] += q[kk == k].sum(0).min()
        out = []
        for j in np.argsort(cost):
            i = I[j]
            if any(gcd(gla[i], glo[i], *y[:2]) < 2.5 * step for y in out): continue
            x = np.zeros(3 + 2 * s.K); x[:2] = gla[i], glo[i]; a = (s.f[sel] - f[:, i])[:, None] + f; b = (s.fd[sel] - fd[:, i])[:, None] + fd; q = np.log1p((a / (1500 * sf_c)) ** 2 / NU + (b / (60 * sf_c)) ** 2 / NU); x[3::2], x[4::2] = x[0], x[1]
            for k in use: z = int(q[kk == k].sum(0).argmin()); x[3 + 2 * k], x[4 + 2 * k] = gla[z], glo[z]
            out.append(x)
            if len(out) == keep: break
        return out
    def fix(s, la, lo): return max((s.solve(x) for x in s.coarse(la, lo)), key=lambda q: q["L"])

# ---------------------------------------------------------------- uncertainty: blocks of 30 minutes drawn with replacement
def blocks(t, rng, size=1800.0): b = np.floor(t / size).astype(int); u, k = np.unique(b, return_inverse=True); return np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u))[k].astype(float)
def ellipse(P, lat, lon):
    P = np.array(P)
    if len(P) < 2: return dict(semi_major_95_km=0.0, semi_minor_95_km=0.0, major_axis_bearing_deg=0.0, cov_en_km2=[[0.0, 0.0], [0.0, 0.0]], draws=len(P), draw_mean_minus_fix_km=[0.0, 0.0])
    e = (P[:, 1] - lon + 180) % 360 - 180; X = np.stack([e * 111.2 * np.cos(np.radians(lat)), (P[:, 0] - lat) * 111.2], 1); C = np.cov(X.T); return cov2ell(C) | dict(cov_en_km2=C.round(2).tolist(), draws=len(P), draw_mean_minus_fix_km=X.mean(0).round(2).tolist())
def cov2ell(C): v, W = np.linalg.eigh(C); return dict(semi_major_95_km=round(float(np.sqrt(5.991 * max(v[1], 0))), 1), semi_minor_95_km=round(float(np.sqrt(5.991 * max(v[0], 0))), 1), major_axis_bearing_deg=round(float(np.degrees(np.arctan2(W[0, 1], W[1, 1])) % 180), 0))
def row(lat, lon, **k): return dict(lat=round(float(lat), 4), lon=round(float((lon + 180) % 360 - 180), 4), **k)

def estimate(o, S, boot=0, seed=1, full=True, fc_mhz=FC / 1e6):
    """everything, from the whole globe, for one set of observations"""
    o = take(o, np.array([int(v) in S.ix for v in o["sat"]], bool))
    if not len(o["t"]): raise ValueError("no observations match TLE")
    rng = np.random.default_rng(seed); v = Vis(o, S); la, lo, top, area = region(v); out = dict(rows=len(o["t"]), satellites=len(set(o["sat"].tolist())), listening_times=len(v.T), best_share_above_horizon=round(top, 4), region_area_km2=round(area)); L0 = v.null()
    if full:
        c = np.angle(np.exp(1j * np.radians(lo)).mean()); out["V0_region_centre"] = row(la.mean(), np.degrees(c)); a = maxmin(v, la, lo); out["V1_highest_lowest_satellite"] = row(a[1], a[2], lowest_elevation_deg=round(float(np.degrees(np.arcsin(np.clip(a[0], -1.0, 1.0)))), 1))
        pk = Peak(o, S)
        if pk.n >= 10:
            j = np.linspace(0, len(la) - 1, min(len(la), 200)).astype(int); q = j[int(np.argmax([pk.score(la[i], lo[i]) for i in j]))]; b = climb(pk.score, la[q], lo[q], 120); r = row(b[1], b[2], passes=pk.n, median_abs_miss_s=round(float(np.median(np.abs(pk.miss(b[1], b[2])))), 1))
            if boot >= 2: r["ellipse"] = ellipse([[(setattr(pk, "w", blocks(pk.tm, rng)), climb(pk.score, b[1], b[2], 60, 4))[1][1:]][0] for _ in range(boot)], b[1], b[2])
            out["P_mib_peak_timing"] = r
    for kind in ("iso", "window", "flex") if full else ("window",):
        v.w[:] = 1; b = visfix(v, la, lo, kind); r = row(b[1], b[2], logL_gain_over_null_per_decode=round((b[0] - L0) / v.nd, 4))
        if kind == "window": q = v.fit(b[1], b[2], kind, True)[1]; r["window_faces_deg"] = round(float(np.degrees(np.arctan2(q[4] + 0.5 * q[6], q[5] + 0.5 * q[7])) % 360))
        if boot >= 2: r["ellipse"] = ellipse([[(setattr(v, "w", blocks(v.T, rng)), climb(lambda a, o: v.fit(a, o, kind), b[1], b[2], 60, 4))[1][1:]][0] for _ in range(boot)], b[1], b[2])
        out["V_" + kind] = r
    v.w[:] = 1; d = Dop(o, S, fc_mhz=fc_mhz); b = d.fix(la, lo); out["D_tac_anchors"] = r = row(*b["x"][:2], f0_hz=round(float(b["x"][2]), 1), anchors=d.K, rows=d.n, scatter_km=round(b["s"], 1), logL_per_row=round(b["L"] / d.n, 4)); r["share_above_horizon_at_fix"] = round(float(v.above(*b["x"][:2, None])[0]), 4)
    if boot >= 2:
        D = []
        for _ in range(boot):
            d.w = blocks(d.o["t"], rng); z = d.solve(b["x"], 25)["x"][:2]; D.append(z)
        r["ellipse"] = ellipse(D, *b["x"][:2])
    d.w[:] = 1; r["LOCK"] = bool(r["share_above_horizon_at_fix"] >= 0.99 and r["scatter_km"] <= LOCKKM); out["_"] = dict(vis=v, dop=d, fix=b, reg=(la, lo)); return out
def clean(o): return {k: v for k, v in o.items() if k != "_"}
if __name__ == "__main__":
    opt = lambda k, cast, d: cast(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
    n = opt("--boot", int, 0); fc = opt("--fc-mhz", float, FC / 1e6); dr = opt("--drag", float, 1.0)
    if not (np.isfinite(fc) and fc > 0): raise SystemExit("--fc-mhz must be positive")
    if not np.isfinite(dr): raise SystemExit("--drag must be finite")
    S = orbit.Sats(sys.argv[2], drag=dr); q = estimate(load(sys.argv[1], fc_mhz=fc), S, n, fc_mhz=fc)
    with open(sys.argv[3], "w") as fh: json.dump(clean(q), fh, indent=1)
    print(json.dumps(clean(q), indent=1))
