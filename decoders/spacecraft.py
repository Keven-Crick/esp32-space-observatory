"""spacecraft.py: the satellites overhead, who runs them and what they are. Orbital elements are public files of CelesTrak, fetched once a day (Direct to Cell every 4 hours); without a network the last good copy is used.
Operator, type and generation come from the table RULES below (name of the satellite -> text), launch number and orbit from the elements themselves. Standard library only.
sgp4_passes.py leaves out the pull of Moon and Sun; against the reference library that costs at most 0.23 degrees within a day, also for GPS and geostationary orbits (checked 2026-12-25).
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import csv, datetime, http.client, io, math, os, re, time, urllib.request
import sgp4_passes as P
URL = "https://celestrak.org/NORAD/elements/gp.php?%s&FORMAT=csv"; AGENT = "esp32-space-observatory/1.6.23 (+https://github.com/Keven-Crick/esp32-space-observatory)"
# csv: FORMAT=tle leaves out every satellite with a catalogue number from 100000 on, and those are the new ones since summer 2026
# id: name, downlink used for the Doppler prediction in MHz, queries, names to keep
GROUPS = {
    "d2c": ("Starlink Direct to Cell", 1992.5, ["GROUP=starlink"], r"\[DTC\]"),
    "sxm": ("SiriusXM", 2332.5, ["NAME=SXM", "NAME=XM-5", "NAME=FM-5", "NAME=FM-6"], r"^(SXM-\d+|XM-5\b|FM-[56]\b)"),
    "gps": ("GPS", 1575.42, ["GROUP=gps-ops"], None), "glo": ("GLONASS", 1602.0, ["GROUP=glo-ops"], None), "gal": ("Galileo", 1575.42, ["GROUP=galileo"], None), "bds": ("BeiDou", 1561.098, ["GROUP=beidou"], None),
    "iss": ("Stations", 145.8, ["GROUP=stations"], r"^(ISS \(ZARYA\)|CSS \(TIANHE\))"),
    "wx": ("Weather", 1700.0, ["GROUP=weather"], r"^(NOAA|METEOR|METOP|GOES|EWS-G|DMSP|WSF|FENGYUN|HIMAWARI|METEOSAT|ELEKTRO|ARKTIKA|MTG)"),
    "com": ("Iridium, Globalstar, AST", 1626.0, ["GROUP=iridium-NEXT", "GROUP=globalstar", "GROUP=ast"], None)}
FREQ = (("IRIDIUM", 1626.0), ("GLOBALSTAR", 2491.0), ("NOAA 2", 7812.0), ("METEOR", 137.9), ("CSS", 400.0))
RULES = [(re.compile(a), b, c) for a, b, c in (
    (r"^DEMO", "nobody", "invented for the demo"), (r"^STARLINK", "SpaceX", "Starlink v2 Mini, Direct to Cell"), (r"^SXM-7", "SiriusXM", "Maxar SSL-1300, radio payload failed in 2021"), (r"^SXM-", "SiriusXM", "Maxar SSL-1300"), (r"^XM-5", "SiriusXM", "Loral SSL-1300, spare"), (r"^FM-", "SiriusXM", "Sirius FM, Loral SSL-1300"),
    (r"^GPS BIIRM", "US Space Force", "GPS Block IIR-M"), (r"^GPS BIIR", "US Space Force", "GPS Block IIR"), (r"^GPS BIIF", "US Space Force", "GPS Block IIF"), (r"^GPS BIII", "US Space Force", "GPS Block III"),
    (r"^COSMOS .*K\)", "Roscosmos", "GLONASS-K"), (r"^COSMOS", "Roscosmos", "GLONASS-M"), (r"^GSAT01", "European Union, ESA", "Galileo IOV"), (r"^GSAT02", "European Union, ESA", "Galileo FOC"), (r"^BEIDOU-3", "China, CNSA", "BeiDou-3"), (r"^BEIDOU", "China, CNSA", "BeiDou-2"),
    (r"^ISS", "NASA, Roscosmos, ESA, JAXA, CSA", "International Space Station"), (r"^CSS", "China, CMSA", "Tiangong space station"), (r"^NOAA", "NOAA", "JPSS polar orbiter"), (r"^GOES", "NOAA", "GOES-R geostationary"), (r"^EWS-G", "US Space Force", "former GOES, geostationary"),
    (r"^DMSP|^WSF", "US Space Force", "military weather satellite"), (r"^METEOR", "Roscosmos", "Meteor-M polar orbiter"), (r"^ELEKTRO|^ARKTIKA", "Roscosmos", "weather satellite"), (r"^METOP", "EUMETSAT", "MetOp polar orbiter"), (r"^METEOSAT|^MTG", "EUMETSAT", "Meteosat geostationary"),
    (r"^FENGYUN", "China, CMA", "Fengyun weather satellite"), (r"^HIMAWARI", "Japan, JMA", "Himawari geostationary"), (r"^IRIDIUM", "Iridium", "Iridium NEXT, Thales Alenia Space"), (r"^GLOBALSTAR", "Globalstar", "second generation, Thales Alenia Space"),
    (r"^BLUEWALKER", "AST SpaceMobile", "BlueWalker 3 test satellite"), (r"^BLUEBIRD|^SPACEMOBILE", "AST SpaceMobile", "BlueBird"), (r".*", "not listed", "not listed"))]


def pause(folder):
    """seconds until CelesTrak may be asked again, 0 = now. The file holds that moment, for all groups and also after a restart. One further away than refused() ever sets comes from a clock that was wrong"""
    try:
        with open(folder + "/.celestrak_backoff") as f: t = float(f.read()) - time.time()
    except (OSError, ValueError): return 0
    return t if 0 < t <= 21600 else 0


def refused(folder, e, log):
    """CelesTrak said no (403, 429) or is overloaded (5xx). Its rules (celestrak.org/usage-policy.php): stop asking at the first error, for 2 hours or 15 minutes; an address with 50 errors in 2 hours ends in its firewall. So no group is asked before the pause is over"""
    q = (e.headers or {}).get("Retry-After") or ""; wait = max(60, min(int(q[:9]), 21600)) if q.isdecimal() else 7200 if e.code < 500 else 900; path = folder + "/.celestrak_backoff"
    try:
        with open(path + ".tmp", "w") as f: f.write("%.3f\n" % (time.time() + wait))
        os.replace(path + ".tmp", path)
    except OSError as x: log("the pause for CelesTrak could not be kept:", type(x).__name__, x)
    log("CelesTrak %s (HTTP %d); pausing orbital-element refresh for %s. Reception and ListenToSpace sharing continue normally.%s" % ("rate-limited" if e.code < 500 else "overloaded", e.code, "%d hours" % (wait // 3600) if wait > 3600 and not wait % 3600 else "%d minutes" % math.ceil(wait / 60), "" if os.path.exists(folder + "/d2c.tle") else " Until then satellites are counted, not named."))


def two_lines(q):
    """a row of the CSV -> the two lines of a TLE, to the last character those that CelesTrak itself makes. From 100000 on the number begins with a letter, where they make none"""
    n, at = int(q["NORAD_CAT_ID"]), datetime.datetime.fromisoformat(q["EPOCH"]); cid = "%05d" % n if n < 100000 else P.LETTERS[n // 10000 - 10] + "%04d" % (n % 10000)
    plain = lambda x: ("%+.8f" % float(x)).replace("+0", " ").replace("-0", "-"); line = lambda t: t + str(sum(int(c) if c.isdigit() else c == "-" for c in t) % 10)
    def short(x): m, e = ("%+.4e" % float(x)).replace("+", " ", 1).split("e"); return m.replace(".", "") + ("%+d" % (int(e) + 1) if float(x) else "+0")      # -.12345E-4 is -12345-4
    return (line("1 %s%s %-8s %s%012.8f %s %s %s %s %4d" % (cid, q["CLASSIFICATION_TYPE"], q["OBJECT_ID"][2:4] + q["OBJECT_ID"][5:], at.strftime("%y"), (at - datetime.datetime(at.year, 1, 1)).total_seconds() / 86400 + 1, plain(q["MEAN_MOTION_DOT"]), short(q["MEAN_MOTION_DDOT"]), short(q["BSTAR"]), q["EPHEMERIS_TYPE"], int(q["ELEMENT_SET_NO"]) % 10000)),
            line("2 %s %8.4f %8.4f %07d %8.4f %8.4f %11.8f%5d" % (cid, float(q["INCLINATION"]), float(q["RA_OF_ASC_NODE"]), int(float(q["ECCENTRICITY"]) * 1e7 + .001), float(q["ARG_OF_PERICENTER"]), float(q["MEAN_ANOMALY"]), float(q["MEAN_MOTION"]), int(q["REV_AT_EPOCH"]) % 100000)))


def elements(text, keep):
    """the answer of CelesTrak -> name and two lines for each satellite whose name fits, as the files here have always kept them"""
    out = ""
    for q in csv.DictReader(io.StringIO(text)):
        try:
            if keep.search(q["OBJECT_NAME"]): out += "%s\n%s\n%s\n" % (q["OBJECT_NAME"].strip(), *two_lines(q))
        except (KeyError, TypeError, ValueError, IndexError): continue
    return out


def fetch(gid, folder, log=print):
    """today's elements of one group, or the last good copy -> list of (name, line 1, line 2)"""
    path = "%s/%s.tle" % (folder, gid); os.makedirs(folder, mode=0o750, exist_ok=True); age = time.time() - os.path.getmtime(path) if os.path.exists(path) else 1e9
    limit = 14400 if gid == "d2c" else 86400; keep = re.compile(GROUPS[gid][3] or ".")
    if age > limit and not pause(folder):
        b = ""
        try:
            for q in GROUPS[gid][2]:
                with urllib.request.urlopen(urllib.request.Request(URL % q, headers={"User-Agent": AGENT}), timeout=30) as r:
                    raw = r.read(16 << 20); left = getattr(r, "length", None)      # read(n) says nothing when the connection ends early. length is what was announced and did not come
                    if left: raise http.client.IncompleteRead(raw, left)
                b += elements(raw.decode("ascii", "replace"), keep); time.sleep(1)
            if not b: raise ValueError("no elements")
            with open(path + ".tmp", "w") as f: f.write(b)
            os.replace(path + ".tmp", path)
        except (OSError, ValueError, http.client.HTTPException) as e:
            code = getattr(e, "code", 0)                                  # of an HTTPError
            if code in (403, 429) or code >= 500: refused(folder, e, log)
            else:
                log("elements of", gid, "not refreshed:", type(e).__name__, e)
                if os.path.exists(path): os.utime(path, (time.time() - limit + 7200,) * 2)      # ask again in two hours; the age shown to people comes from the elements
    try:
        with open(path) as f: L = [l.rstrip() for l in f]
    except FileNotFoundError: return []
    out = {}
    for i in range(0, len(L) - 2, 3):
        if L[i + 1][:2] == "1 " and L[i + 2][:2] == "2 " and keep.search(L[i]): out[L[i + 1][2:7]] = (L[i].split("[")[0].strip(), L[i + 1], L[i + 2])
    return list(out.values())


class Craft:
    def __init__(s, gid, name, a, b):
        s.sat = P.Sat(name, a, b); s.gid, s.name, s.norad = gid, name, s.sat.norad; y = a[9:11].strip(); s.cospar = "%s%s-%s" % ("19" if int(y) > 56 else "20", y, a[11:17].strip()) if y.isdigit() else None
        s.inc = round(math.degrees(s.sat.i), 1); s.period = 2 * math.pi / s.sat.n; s.mhz = next((f for k, f in FREQ if name.startswith(k)), GROUPS[gid][1]); s.operator, s.type = next((o, t) for r, o, t in RULES if r.search(name))

    def look(s, t):
        """elevation, azimuth, range km, Doppler Hz at its own frequency, altitude km, speed km/s"""
        r, v = s.sat.rv(t); el, az, km, fd = P.look_rv(r, v, t); return el, az, km, fd * s.mhz * 1e6 / P.FC, math.dist(r, (0, 0, 0)) - 6371.0, math.dist(v, (0, 0, 0))

    def card(s): return [s.norad, s.cospar, s.operator, s.type, s.inc, round((s.sat.a0 - 1) * P.RE), round(s.period, 1)]


def catalogue(folder, log=print, groups=GROUPS):
    out = []
    for gid in groups:
        for t in fetch(gid, folder, log):
            try: out.append(Craft(gid, *t))
            except (ValueError, ZeroDivisionError): log("bad elements:", t[0])
    return out


def parse(gid, text):
    """elements that are already here, for example the invented ones of positioning/demo_constellation.py"""
    L = text.splitlines(); return [Craft(gid, L[i].split("[")[0].strip(), L[i + 1], L[i + 2]) for i in range(0, len(L) - 2, 3)]
