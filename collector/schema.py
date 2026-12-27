"""schema.py: what a station may report. Station and collector check with the same code: the sender so that nothing else can leave the house, the collector so that nothing else gets in.

On purpose there is no field for Doppler, delay, frame number, tracking area code, cell number, satellite direction or an exact time. Together these say where a receiver
stands to within a few kilometres (positioning/blind_geo.py does it), whatever the coordinates were rounded to. There is none for network names or hardware addresses either.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, math, re
SCHEMA = "space-observatory.ingest.v1"; MAX_BYTES = 16384; CELL = {"grid": 0.5, "coarse": 5.0}
TAGS = ("esp32-c6", "esp32-s3", "esp32", "antenna-ceramic", "antenna-external", "reflector", "lna", "pi5-sdio", "rtlsdr", "flipper", "tablet", "demo")
BANDS = ("2400-2484", "1930-1990", "2110-2180", "2200-2290", "2320-2345", "2496-2690", "5745-5825", "1805-1880", "2110-2170", "2300-2400", "2620-2690")      # the last four: stations with REGION=EU or APAC


class Invalid(ValueError): "not a valid report"


def to_grid(lat, lon, precision):
    """centre of the grid cell, or None. The cell never changes, so a thousand reports say no more than one"""
    if precision == "none": return None
    d = CELL[precision]; f = lambda v, lim: round(min(max(math.floor(v / d) * d, -lim), lim - d) + d / 2, 2); return [f(lat, 90), f(lon, 180)]


def need(ok, what):
    if not ok: raise Invalid(what)
def keys(o, must, may=()):
    need(isinstance(o, dict), "object expected"); need(set(must) <= set(o), "missing: " + ", ".join(sorted(set(must) - set(o)))); extra = set(o) - set(must) - set(may); need(not extra, "unknown field: " + ", ".join(sorted(map(str, extra)))[:80])
def number(v, lo, hi, what, whole=False): need(isinstance(v, int if whole else (int, float)) and not isinstance(v, bool) and lo <= v <= hi, "%s: number from %g to %g" % (what, lo, hi))
def text(v, rx, what, flags=re.ASCII): need(isinstance(v, str) and re.fullmatch(rx, v, flags), what + ": not allowed")


def check(r):
    """the report itself, or Invalid"""
    keys(r, ("schema", "station", "period", "rx_only", "satellites", "bands", "cells")); need(r["schema"] == SCHEMA, "schema"); need(r["rx_only"] is True, "receive-only stations only")
    s = r["station"]; keys(s, ("key", "precision", "grid", "hardware"), ("name",)); text(s["key"], r"[0-9a-f]{32}", "key"); need(s["precision"] in ("grid", "coarse", "none"), "precision"); g = s["grid"]
    if "name" in s: text(s["name"], r"[^\W_][\w .()-]{0,39}", "name", 0)
    if s["precision"] == "none": need(g is None, "grid: must be null")
    else: need(isinstance(g, list) and len(g) == 2, "grid"); number(g[0], -90, 90, "latitude"); number(g[1], -180, 180, "longitude"); need(to_grid(*g, s["precision"]) == g, "grid: not the centre of a cell, the exact place must not be sent")
    need(isinstance(s["hardware"], list) and len(s["hardware"]) <= len(TAGS) and len(set(map(str, s["hardware"]))) == len(s["hardware"]) and all(h in TAGS for h in s["hardware"]), "hardware")
    p = r["period"]; keys(p, ("from", "minutes")); text(p["from"], r"20\d\d-[01]\d-[0-3]\dT[0-2]\d:[0-5]0Z", "from (full 10 minutes)")
    try: t = datetime.datetime.strptime(p["from"], "%Y-%m-%dT%H:%MZ")
    except ValueError: raise Invalid("from (invalid timestamp)")
    need(t.minute % 10 == 0, "from (full 10 minutes)"); number(p["minutes"], 10, 10, "minutes", True)
    q = r["satellites"]; keys(q, ("dwells", "cells", "sib1", "best_sigma"), ("names",)); number(q["dwells"], 0, 1000, "dwells", True); number(q["cells"], 0, 1000, "cells", True); number(q["sib1"], 0, 1000, "sib1", True); number(q["best_sigma"], 0, 10000, "best_sigma")
    if "names" in q: need(s["precision"] == "grid", "names: only with precision grid"); need(isinstance(q["names"], list) and len(q["names"]) <= 64, "names"); [text(n, r"(STARLINK|DEMOSAT)-\d{1,7}", "satellite name") for n in q["names"]]
    need(isinstance(r["bands"], list) and len(r["bands"]) <= len(BANDS), "bands"); seen = set()
    for b in r["bands"]: keys(b, ("band", "floor_db", "excess_db")); need(b["band"] in BANDS and b["band"] not in seen, "band"); seen.add(b["band"]); number(b["floor_db"], -200, 200, "floor_db"); number(b["excess_db"], -200, 200, "excess_db")
    c = r["cells"]; keys(c, ("lte", "nr")); number(c["lte"], 0, 1000, "lte", True); number(c["nr"], 0, 1000, "nr", True); return r
