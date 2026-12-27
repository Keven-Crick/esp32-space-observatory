"""demo_constellation.py: an invented Direct to Cell constellation as TLE text, for demos and tests. No real satellite is in it.
Two shells at 360 km (43 and 53 degrees), 672 satellites named DEMOSAT-9xxxx. Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, math
GEO = (("DEMOGEO-1", -20.0), ("DEMOGEO-2", 15.0), ("DEMOGEO-3", 120.0), ("DEMOGEO-4", -95.0))


def line(s): return s + str(sum(int(c) if c.isdigit() else c == "-" for c in s) % 10)


def elements(name, num, epoch, inc, node, ecc, argp, anom, rev_day, bstar):
    d = datetime.datetime.fromtimestamp(epoch, datetime.UTC); day = d.timetuple().tm_yday + (d.hour * 3600 + d.minute * 60 + d.second) / 86400
    if bstar:
        sgn = "-" if bstar < 0 else " "; ab = abs(bstar); e = math.floor(math.log10(ab)) + 1; mv = round(ab / 10 ** e * 1e5)
        if mv >= 100000: mv //= 10; e += 1
        if e < -9: mv, e = 0, 0
        elif e > 9: mv, e = 99999, 9
        bs = "%s%05d%s%d" % (sgn, mv, "-" if e <= 0 else "+", abs(e))
    else: bs = " 00000-0"
    return "%-24s\n%s\n%s\n" % (name, line("1 %05dU 30001A   %02d%012.8f  .00000000  00000+0 %s 0  999" % (num, d.year % 100, day, bs)), line("2 %05d %8.4f %8.4f %07d %8.4f %8.4f %11.8f%5d" % (num, inc, node % 360, round(ecc * 1e7), argp % 360, anom % 360, rev_day, 1)))


def text(epoch, bstar=7e-4):
    n = math.sqrt(398600.8 / (6378.135 + 360) ** 3) * 86400 / (2 * math.pi); out, k = [], 90001
    for s, (inc, planes, per) in enumerate(((43.0, 28, 12), (53.0, 28, 12))):
        for p in range(planes):
            for q in range(per): out.append(elements("DEMOSAT-%d [DTC]" % k, k, epoch, inc, 360 / planes * p + 5 * s, 0.0002, 90, 360 / per * q + 360 / (planes * per) * 5 * p, n + 0.01 * s, bstar)); k += 1
    return "".join(out)


def geo_text(epoch):
    """a few invented geostationary satellites at round longitudes, for the sky view"""
    T = (epoch / 86400 + 2440587.5 - 2451545.0); g = (280.46061837 + 360.98564736629 * T) % 360
    return "".join(elements(n, 99001 + i, epoch, 0.05, 0, 0.0001, 0, g + lon, 1.00273791, 0) for i, (n, lon) in enumerate(GEO))
