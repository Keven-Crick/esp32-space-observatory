"""sgp4_passes.py: near-Earth SGP4 (Spacetrack Report 3 / Vallado 2006, WGS-72) and passes over a site. Pure standard library.
Call set_site(lat, lon, alt_km) first; the default is 0, 0.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime
from math import sin, cos, sqrt, pi, atan2, asin, radians, degrees
MU, RE = 398600.8, 6378.135; KE = 60.0 / sqrt(RE ** 3 / MU); J2, J3, J4 = 0.001082616, -0.00000253881, -0.00000165597; J3J2 = J3 / J2
FC, C = 1992.5e6, 299792.458


class Sat:
    def __init__(s, name, a, b):
        s.name, s.norad = name, int(a[2:7]); y = int(a[18:20]); e = lambda x: float(x[0] + "." + x[1:6].strip() + "e" + x[6:8].replace(" ", "+")) if x.strip() else 0.0
        s.epoch = datetime.datetime(1900 + y if y >= 57 else 2000 + y, 1, 1, tzinfo=datetime.UTC).timestamp() + (float(a[20:32]) - 1) * 86400; bs = e(a[53:61])
        i, s.O, ec, s.w, s.M, n = radians(float(b[8:16])), radians(float(b[17:25])), float("." + b[26:33]), radians(float(b[34:42])), radians(float(b[43:51])), float(b[52:63]) * 2 * pi / 1440
        s.i, s.e, s.bs = i, ec, bs; s.ci, s.si = c, si = cos(i), sin(i); c2 = c * c; eo2 = ec * ec; om = 1 - eo2; rt = sqrt(om)
        ak = (KE / n) ** (2 / 3); d1 = 0.75 * J2 * (3 * c2 - 1) / (rt * om); d = d1 / ak ** 2; ad = ak * (1 - d * d - d * (1 / 3 + 134 * d * d / 81)); d = d1 / ad ** 2; s.n = n = n / (1 + d); a0 = (KE / n) ** (2 / 3)
        po = a0 * om; p2 = po * po; s.x3 = 3 * c2 - 1; s.x1 = 1 - c2; s.x7 = 7 * c2 - 1; con5 = 1 - 5 * c2; rp = a0 * (1 - ec)
        sf, q4 = 78 / RE + 1, ((120 - 78) / RE) ** 4; per = (rp - 1) * RE
        if per < 156: h = 20.0 if per < 98 else per - 78; q4 = ((120 - h) / RE) ** 4; sf = h / RE + 1
        ts = 1 / (a0 - sf); s.eta = et = a0 * ec * ts; e2 = et * et; ee = ec * et; ps = abs(1 - e2); cf = q4 * ts ** 4; cf1 = cf / ps ** 3.5
        cc2 = cf1 * n * (a0 * (1 + 1.5 * e2 + ee * (4 + e2)) + 0.375 * J2 * ts / ps * s.x3 * (8 + 3 * e2 * (8 + e2))); s.c1 = c1 = bs * cc2
        cc3 = -2 * cf * ts * J3J2 * n * si / ec if ec > 1e-4 else 0.0
        s.c4 = 2 * n * cf1 * a0 * om * (et * (2 + 0.5 * e2) + ec * (0.5 + 2 * e2) - J2 * ts / (a0 * ps) * (-3 * s.x3 * (1 - 2 * ee + e2 * (1.5 - 0.5 * ee)) + 0.75 * s.x1 * (2 * e2 - ee * (1 + e2)) * cos(2 * s.w)))
        s.c5 = 2 * cf1 * a0 * om * (1 + 2.75 * (e2 + ee) + ee * e2); c4 = c2 * c2; t1 = 1.5 * J2 / p2 * n; t2 = 0.5 * t1 * J2 / p2; t3 = -0.46875 * J4 / p2 / p2 * n
        s.md = n + 0.5 * t1 * rt * s.x3 + 0.0625 * t2 * rt * (13 - 78 * c2 + 137 * c4); s.wd = -0.5 * t1 * con5 + 0.0625 * t2 * (7 - 114 * c2 + 395 * c4) + t3 * (3 - 36 * c2 + 49 * c4)
        xh = -t1 * c; s.Od = xh + (0.5 * t2 * (4 - 19 * c2) + 2 * t3 * (3 - 7 * c2)) * c; s.wc = bs * cc3 * cos(s.w); s.mc = -2 / 3 * q4 * ts ** 4 * bs / ee if ec > 1e-4 else 0.0
        s.Oc = 3.5 * om * xh * c1; s.t2 = 1.5 * c1; s.lc = -0.25 * J3J2 * si * (3 + 5 * c) / (1 + c if abs(1 + c) > 1.5e-12 else 1.5e-12); s.ay = -0.5 * J3J2 * si; s.dm = (1 + et * cos(s.M)) ** 3; s.sm = sin(s.M); s.a0 = a0; s.simp = rp < 220 / RE + 1
        if not s.simp:
            c12 = c1 * c1; s.d2 = 4 * a0 * ts * c12; t = s.d2 * ts * c1 / 3; s.d3 = (17 * a0 + sf) * t; s.d4 = 0.5 * t * a0 * ts * (221 * a0 + 31 * sf) * c1; s.t3 = s.d2 + 2 * c12
            s.t4 = 0.25 * (3 * s.d3 + c1 * (12 * s.d2 + 10 * c12)); s.t5 = 0.2 * (3 * s.d4 + 12 * c1 * s.d3 + 6 * s.d2 ** 2 + 15 * c12 * (2 * s.d2 + c12))

    def rv(s, epoch_s):
        """position km and velocity km/s, TEME"""
        t = (epoch_s - s.epoch) / 60; m = s.M + s.md * t; w = s.w + s.wd * t; t2 = t * t; O = s.O + s.Od * t + s.Oc * t2; ta = 1 - s.c1 * t; te = s.bs * s.c4 * t; tl = s.t2 * t2; mm = m; aw = w
        if not s.simp:
            dw = s.wc * t; dm = s.mc * ((1 + s.eta * cos(m)) ** 3 - s.dm); mm = m + dw + dm; aw = w - dw - dm; t3 = t2 * t; t4 = t3 * t
            ta -= s.d2 * t2 + s.d3 * t3 + s.d4 * t4; te += s.bs * s.c5 * (sin(mm) - s.sm); tl += s.t3 * t3 + t4 * (s.t4 + t * s.t5)
        if ta <= 0: raise ValueError("decayed")
        am = s.a0 * ta * ta; n = KE / am ** 1.5; e = max(1e-6, s.e - te)
        if e >= 1.0: raise ValueError("decayed")
        mm += s.n * tl; ax = e * cos(aw); k = 1 / (am * (1 - e * e)); ay = e * sin(aw) + k * s.ay
        xl = mm + aw + O + k * s.lc * ax; u = (xl - O) % (2 * pi); E = u
        for _ in range(10):
            se, ce = sin(E), cos(E); den = 1 - ce * ax - se * ay
            if abs(den) < 1e-12: break
            d = (u - ay * ce + ax * se - E) / den; d = max(-0.95, min(0.95, d)); E += d
            if abs(d) < 1e-12: break
        se, ce = sin(E), cos(E); ec, es = ax * ce + ay * se, ax * se - ay * ce; el2 = ax * ax + ay * ay
        if el2 >= 1.0: raise ValueError("decayed")
        pl = am * (1 - el2); r = am * (1 - ec)
        if pl <= 0 or r <= 0: raise ValueError("decayed")
        rd = sqrt(am) * es / r; rv = sqrt(pl) / r; b = sqrt(1 - el2); q = es / (1 + b)
        su = am / r * (se - ay - ax * q); cu = am / r * (ce - ax + ay * q); u = atan2(su, cu); s2, c2 = 2 * su * cu, 1 - 2 * su * su; t1 = 0.5 * J2 / pl; t2 = t1 / pl
        rk = r * (1 - 1.5 * t2 * b * s.x3) + 0.5 * t1 * s.x1 * c2; u -= 0.25 * t2 * s.x7 * s2; O += 1.5 * t2 * s.ci * s2; i = s.i + 1.5 * t2 * s.ci * s.si * c2; dr = rd - n * t1 * s.x1 * s2 / KE; df = rv + n * t1 * (s.x1 * c2 + 1.5 * s.x3) / KE
        so, co, si, ci, su, cu = sin(O), cos(O), sin(i), cos(i), sin(u), cos(u); mx, my = -so * ci, co * ci; U = (mx * su + co * cu, my * su + so * cu, si * su); V = (mx * cu - co * su, my * cu - so * su, si * cu); g = RE * KE / 60
        return [rk * x * RE for x in U], [(dr * x + df * y) * g for x, y in zip(U, V)]


def _site(lat, lon, ALT):
    a, f = 6378.137, 1 / 298.257223563; la, lo = radians(lat), radians(lon); e2 = f * (2 - f); N = a / sqrt(1 - e2 * sin(la) ** 2)
    return ((N + ALT) * cos(la) * cos(lo), (N + ALT) * cos(la) * sin(lo), (N * (1 - e2) + ALT) * sin(la)), (cos(la) * cos(lo), cos(la) * sin(lo), sin(la)), (-sin(lo), cos(lo), 0.0), (-sin(la) * cos(lo), -sin(la) * sin(lo), cos(la))


def set_site(lat, lon, alt_km=0.0):
    """the place all look angles and passes refer to"""
    global S0, UP, EA, NO
    S0, UP, EA, NO = _site(lat, lon, alt_km)


set_site(0.0, 0.0); dot = lambda a, b: a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; WE = 7.292115e-5


def gmst(t):
    T = (t / 86400 + 2440587.5 - 2451545.0) / 36525; return radians(((67310.54841 + (876600 * 3600 + 8640184.812866) * T + 0.093104 * T * T) % 86400) / 240)


def look_rv(r, v, t):
    """elevation deg, azimuth deg, range km, natural Doppler Hz at 1992.5 MHz from TEME state"""
    th = gmst(t); c, s = cos(th), sin(th); X = (c * r[0] + s * r[1], -s * r[0] + c * r[1], r[2]); V = (c * v[0] + s * v[1] + WE * X[1], -s * v[0] + c * v[1] - WE * X[0], v[2])
    D = (X[0] - S0[0], X[1] - S0[1], X[2] - S0[2]); R = sqrt(dot(D, D))
    if R == 0: return 90.0, 0.0, 0.0, 0.0
    return degrees(asin(max(-1.0, min(1.0, dot(D, UP) / R)))), degrees(atan2(dot(D, EA), dot(D, NO))) % 360, R, -dot(D, V) / R / C * FC


def look(sat, t):
    """elevation deg, azimuth deg, range km, natural Doppler Hz at 1992.5 MHz"""
    r, v = sat.rv(t); return look_rv(r, v, t)


def elevation(sat, t, site):
    """elevation deg seen from another place than that of set_site; site = _site(lat, lon, alt_km)"""
    r, _ = sat.rv(t); th = gmst(t); c, s = cos(th), sin(th); D = (c * r[0] + s * r[1] - site[0][0], -s * r[0] + c * r[1] - site[0][1], r[2] - site[0][2]); return degrees(asin(max(-1.0, min(1.0, dot(D, site[1]) / sqrt(dot(D, D))))))


def load(path):
    with open(path) as f: L = [l.rstrip("\n") for l in f]
    return [Sat(L[i].split("[")[0].strip(), L[i + 1], L[i + 2]) for i in range(0, len(L) - 2, 3) if "DTC" in L[i]]


def passes(sats, t0, hours, min_el=25.0):
    """every pass above min_el that peaks after t0; 30 s scan, then refined to about 0.1 s"""
    out = []; iso = lambda t: datetime.datetime.fromtimestamp(t, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"); n = int(hours * 120) + 1
    for s in sats:
        E = []; k = 0
        while k < n:                                  # a satellite far below the horizon cannot rise within the skipped time
            e = look(s, t0 + 30 * k)[0]; E.append((k, e)); k += 1 if e > -12 else 4 if e > -35 else 12
        for (a, x), (b, y), (c, z) in zip(E, E[1:], E[2:]):
            if not (y >= x and y > z and y > min_el - 12): continue
            lo, hi = t0 + 30 * a, t0 + 30 * c
            while hi - lo > 0.2:
                p, q = lo + (hi - lo) * 0.382, lo + (hi - lo) * 0.618
                if look(s, p)[0] < look(s, q)[0]: lo = p
                else: hi = q
            tp = 0.5 * (lo + hi); el, az, R, _ = look(s, tp)
            if el < min_el: continue
            ed = []
            for sg in (-1, 1):
                u, v = 0.0, 300.0
                while look(s, tp + sg * v)[0] > min_el and v < 43200.0: v *= 2
                while v - u > 0.5:
                    m = 0.5 * (u + v)
                    if look(s, tp + sg * m)[0] > min_el: u = m
                    else: v = m
                ed.append(tp + sg * u)
            out.append(dict(sat=s.name, norad=s.norad, peak_utc=iso(tp), peak_epoch=round(tp, 1), max_el_deg=round(el, 1), az_peak_deg=round(az, 1), bearing=("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int((az + 22.5) // 45) % 8],
                            rise25_utc=iso(ed[0]), set25_utc=iso(ed[1]), set25_epoch=round(ed[1], 1), range_km=round(R), doppler_rise_hz=round(look(s, ed[0])[3]), doppler_set_hz=round(look(s, ed[1])[3]), tle_age_h=round((tp - s.epoch) / 3600, 1)))
    return sorted(out, key=lambda o: o["peak_epoch"])
