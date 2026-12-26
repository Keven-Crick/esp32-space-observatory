"""orbit.py : TLE reader, near-earth SGP4 (WGS-72, after Vallado et al. 2006), Earth rotation, ground points. NumPy only.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import numpy as np, re, datetime
MU, RE, J2, J3, J4 = 398600.8, 6378.135, 0.001082616, -0.00000253881, -0.00000165597
KE = 60.0 / np.sqrt(RE ** 3 / MU); J3J2 = J3 / J2; TP = 2 * np.pi; D2R = np.pi / 180; WE = 7.292115146706979e-5
FC, CKM = 1992.5e6, 299792.458; K = FC / CKM
class Sats:
    """all elements as arrays; pos(i, t) broadcasts satellite indices i against unix times t and returns ECEF km, km/s"""
    def __init__(s, path, only="DTC", drag=1.0):
        """drag scales the B* term of the elements. 0 is the better model for satellites that hold their orbit with thrusters, see docs/POSITIONING.md"""
        with open(path) as fh: L = fh.read().splitlines()
        A = []; s.num = []
        for a, b, c in zip(L, L[1:], L[2:]):
            m = re.match(r"(?:STARLINK|DEMOSAT)-(\d+)", a)
            if not m or not b.startswith("1 ") or not c.startswith("2 ") or only not in a: continue
            y = int(b[18:20]); ep = datetime.datetime(1900 + y if y >= 57 else 2000 + y, 1, 1, tzinfo=datetime.UTC).timestamp() + (float(b[20:32]) - 1) * 86400
            bs = float(("-" if b[53] == "-" else "") + "0." + b[54:59].strip()) * 10.0 ** int(b[59:61].strip() or "0"); s.num.append(int(m.group(1)))
            A.append((ep, bs * drag, float(c[8:16]) * D2R, float(c[17:25]) * D2R, float("0." + c[26:33].strip()), float(c[34:42]) * D2R, float(c[43:51]) * D2R, float(c[52:63]) * TP / 1440))
        if not A: raise ValueError("no matching satellites in TLE")
        s.num = np.array(s.num); s.ix = {int(v): i for i, v in enumerate(s.num)}; s.init(*np.array(A).T)
    def init(s, ep, bs, inc, node, e, argp, m, nk):
        ci, si = np.cos(inc), np.sin(inc); t2 = ci * ci; x3 = 3 * t2 - 1; b2 = 1 - e * e; b = np.sqrt(b2)
        ak = (KE / nk) ** (2 / 3); d1 = 0.75 * J2 * x3 / (b * b2); d = d1 / ak ** 2; ad = ak * (1 - d * d - d * (1 / 3 + 134 * d * d / 81)); d = d1 / ad ** 2; no = nk / (1 + d)
        ao = (KE / no) ** (2 / 3); po = ao * b2; c42 = 1 - 5 * t2; rp = ao * (1 - e); x1 = 1 - t2; x7 = 7 * t2 - 1
        sf = 78 / RE + 1.0; q4 = ((120 - 78) / RE) ** 4; pe = (rp - 1) * RE; lo = pe < 156
        sk = np.where(lo, np.where(pe < 98, 20.0, pe - 78), 78.0); q4 = np.where(lo, ((120 - sk) / RE) ** 4, q4); sf = np.where(lo, sk / RE + 1, sf)
        pi2 = 1 / po ** 2; ts = 1 / (ao - sf); eta = ao * e * ts; et2 = eta * eta; ee = e * eta; ps = np.abs(1 - et2); cf = q4 * ts ** 4; cf1 = cf / ps ** 3.5
        c2 = cf1 * no * (ao * (1 + 1.5 * et2 + ee * (4 + et2)) + 0.375 * J2 * ts / ps * x3 * (8 + 3 * et2 * (8 + et2))); c1 = bs * c2
        c3 = np.where(e > 1e-4, -2 * cf * ts * J3J2 * no * si / np.maximum(e, 1e-4), 0)
        c4 = 2 * no * cf1 * ao * b2 * (eta * (2 + 0.5 * et2) + e * (0.5 + 2 * et2) - J2 * ts / (ao * ps) * (-3 * x3 * (1 - 2 * ee + et2 * (1.5 - 0.5 * ee)) + 0.75 * x1 * (2 * et2 - ee * (1 + et2)) * np.cos(2 * argp)))
        c5 = 2 * cf1 * ao * b2 * (1 + 2.75 * (et2 + ee) + ee * et2); c4t = t2 * t2
        a1 = 1.5 * J2 * pi2 * no; a2 = 0.5 * a1 * J2 * pi2; a3 = -0.46875 * J4 * pi2 * pi2 * no
        s.md = no + 0.5 * a1 * b * x3 + 0.0625 * a2 * b * (13 - 78 * t2 + 137 * c4t); s.wd = -0.5 * a1 * c42 + 0.0625 * a2 * (7 - 114 * t2 + 395 * c4t) + a3 * (3 - 36 * t2 + 49 * c4t)
        xh = -a1 * ci; s.nd = xh + (0.5 * a2 * (4 - 19 * t2) + 2 * a3 * (3 - 7 * t2)) * ci
        s.omc = bs * c3 * np.cos(argp); s.xmc = np.where(e > 1e-4, -2 / 3 * cf * bs / np.where(ee == 0, 1, ee), 0); s.ncf = 3.5 * b2 * xh * c1; s.t2c = 1.5 * c1
        s.xl = -0.25 * J3J2 * si * (3 + 5 * ci) / (1 + ci); s.ay = -0.5 * J3J2 * si; s.dmo = (1 + eta * np.cos(m)) ** 3; s.smo = np.sin(m); s.simp = rp < 220 / RE + 1
        q = c1 * c1; s.d2 = 4 * ao * ts * q; tt = s.d2 * ts * c1 / 3; s.d3 = (17 * ao + sf) * tt; s.d4 = 0.5 * tt * ao * ts * (221 * ao + 31 * sf) * c1
        s.t3 = s.d2 + 2 * q; s.t4 = 0.25 * (3 * s.d3 + c1 * (12 * s.d2 + 10 * q)); s.t5 = 0.2 * (3 * s.d4 + 12 * c1 * s.d3 + 6 * s.d2 ** 2 + 15 * q * (2 * s.d2 + q))
        s.ep, s.bs, s.inc, s.node, s.e, s.argp, s.m, s.no, s.ao, s.c1, s.c4, s.c5, s.eta, s.ci, s.si, s.x3, s.x1, s.x7 = ep, bs, inc, node, e, argp, m, no, ao, c1, c4, c5, eta, ci, si, x3, x1, x7
    def teme(s, i, t):
        g = lambda k: getattr(s, k)[i]; T = (t - g("ep")) / 60; T2 = T * T; T3 = T2 * T; T4 = T3 * T; f = ~g("simp")
        xm = g("m") + g("md") * T; w = g("argp") + g("wd") * T; nd = g("node") + g("nd") * T + g("ncf") * T2; ta = 1 - g("c1") * T; te = g("bs") * g("c4") * T; tl = g("t2c") * T2
        dl = g("omc") * T + g("xmc") * ((1 + g("eta") * np.cos(xm)) ** 3 - g("dmo")); mm = np.where(f, xm + dl, xm); w = np.where(f, w - dl, w)
        ta = np.where(f, ta - g("d2") * T2 - g("d3") * T3 - g("d4") * T4, ta); te = np.where(f, te + g("bs") * g("c5") * (np.sin(mm) - g("smo")), te); tl = np.where(f, tl + g("t3") * T3 + T4 * (g("t4") + T * g("t5")), tl)
        a = g("ao") * ta ** 2; e = np.maximum(g("e") - te, 1e-6); mm = mm + g("no") * tl; n = KE / a ** 1.5; ci, si = g("ci"), g("si")
        axn = e * np.cos(w); tp = 1 / (a * (1 - e * e)); ayn = e * np.sin(w) + tp * g("ay"); u = np.mod(mm + w + tp * g("xl") * axn, TP); E = u
        for _ in range(8): sE, cE = np.sin(E), np.cos(E); E = E + np.clip((u - ayn * cE + axn * sE - E) / (1 - cE * axn - sE * ayn), -0.95, 0.95)
        sE, cE = np.sin(E), np.cos(E); ec = axn * cE + ayn * sE; es = axn * sE - ayn * cE; el2 = axn ** 2 + ayn ** 2; pl = a * (1 - el2); r = a * (1 - ec); rd = np.sqrt(a) * es / r; rv = np.sqrt(pl) / r; b = np.sqrt(1 - el2); q = es / (1 + b)
        su = a / r * (sE - ayn - axn * q); cu = a / r * (cE - axn + ayn * q); uu = np.arctan2(su, cu); s2 = 2 * su * cu; c2 = 1 - 2 * su * su; k1 = 0.5 * J2 / pl; k2 = k1 / pl; x1, x3, x7 = g("x1"), g("x3"), g("x7")
        mr = r * (1 - 1.5 * k2 * b * x3) + 0.5 * k1 * x1 * c2; uu = uu - 0.25 * k2 * x7 * s2; xn = nd + 1.5 * k2 * ci * s2; xi = g("inc") + 1.5 * k2 * ci * si * c2; mv = rd - n * k1 * x1 * s2 / KE; rvd = rv + n * k1 * (x1 * c2 + 1.5 * x3) / KE
        su, cu, sn, cn, si, ci = np.sin(uu), np.cos(uu), np.sin(xn), np.cos(xn), np.sin(xi), np.cos(xi); U = np.stack([-sn * ci * su + cn * cu, cn * ci * su + sn * cu, si * su], -1); V = np.stack([-sn * ci * cu - cn * su, cn * ci * cu - sn * su, si * cu], -1)
        return mr[..., None] * U * RE, (mv[..., None] * U + rvd[..., None] * V) * RE * KE / 60
    def ecef(s, i, t):
        r, v = s.teme(i, t); d = t / 86400 + 2440587.5 - 2451545.0; T = d / 36525; g = np.radians((67310.54841 + (876600 * 3600 + 8640184.812866) * T + 0.093104 * T * T - 6.2e-6 * T ** 3) / 240 % 360); c, q = np.cos(g), np.sin(g)
        X = np.stack([c * r[..., 0] + q * r[..., 1], -q * r[..., 0] + c * r[..., 1], r[..., 2]], -1); W = np.stack([c * v[..., 0] + q * v[..., 1] + WE * X[..., 1], -q * v[..., 0] + c * v[..., 1] - WE * X[..., 0], v[..., 2]], -1); return X, W
def ground(lat, lon):
    la, lo = np.radians(lat), np.radians(lon); N = 6378.137 / np.sqrt(1 - 0.00669437999 * np.sin(la) ** 2); return np.stack([N * np.cos(la) * np.cos(lo), N * np.cos(la) * np.sin(lo), N * 0.99330562001 * np.sin(la)], -1)
def frame(lat, lon):
    """unit vectors east, north, up"""
    la, lo = np.radians(lat), np.radians(lon); z = np.zeros_like(la * 1.0); return np.stack([-np.sin(lo), np.cos(lo), z], -1), np.stack([-np.sin(la) * np.cos(lo), -np.sin(la) * np.sin(lo), np.cos(la)], -1), np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)
def move(lat, lon, e, n):
    """small step of e, n km"""
    return lat + n / 111.2, lon + e / (111.2 * np.maximum(np.cos(np.radians(lat)), 1e-6))
def gcd(a, b, c, d):
    a, b, c, d = map(np.radians, (a, b, c, d)); return 6371.0 * 2 * np.arcsin(np.minimum(1.0, np.sqrt(np.maximum(0.0, np.sin((c - a) / 2) ** 2 + np.cos(a) * np.cos(c) * np.sin((d - b) / 2) ** 2))))
