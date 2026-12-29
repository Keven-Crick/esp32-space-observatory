"""survey.py: what this station has heard, as two small tables to take along: cell towers, and passes of satellites. Behind /api/export/ of server.py and scripts/export_survey.py.

Only what the networks broadcast to everybody, and how well it came in. Left out on purpose, because it tells where the antenna is: coordinates, area codes, cell numbers, Doppler, delays, frame numbers, elevation and
direction. Times are rounded down to ten minutes. What is left still says something about the place: public maps list cell IDs with their frequency, and many passes together narrow it down.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import csv, datetime, io, json, math, threading
import attribution, carriers
TABLES = dict(towers=("tech", "freq_mhz", "band", "pci", "decoded", "plmns", "network", "bandwidth_mhz", "best_snr_db", "looks", "first_seen_utc", "last_seen_utc"),
              passes=("satellite", "norad", "proof", "freq_mhz", "plmns", "network", "cells", "decodes", "best_mib_sigma", "first_heard_utc", "last_heard_utc"))
MOST = 2000                                                              # rows of each table; then the one heard longest ago goes
DEPTH = ("sync", "MIB", "SIB1")                                           # how far a tower was decoded: only its synchronisation signals, its width, its network
# the codes and names of ecr_lookup_plmn in lib/esp32_cell_reader.c. For display only: a tower on the ground can send a Direct to Cell code as well
NETWORKS = {"001-01": "Test network", "234-02": "O2 UK (Direct to Cell code)", "234-10": "O2 UK", "234-15": "Vodafone UK", "234-20": "Three UK", "234-30": "EE", "234-42": "O2 UK (Direct to Cell code)",
            "310-260": "T-Mobile US", "310-410": "AT&T", "310-830": "T-Mobile US (Direct to Cell code)", "311-480": "Verizon", "312-190": "T-Mobile US (Direct to Cell code)", "313-100": "FirstNet (AT&T)",
            "440-55": "KDDI au", "505-01": "Telstra", "505-02": "Optus", "505-03": "Vodafone Australia", "505-11": "Telstra (Direct to Cell code)"}


def slot(t): return datetime.datetime.fromtimestamp(t // 600 * 600, datetime.UTC).strftime("%Y-%m-%dT%H:%MZ")
def higher(a, b): return a if b is None or not math.isfinite(b) or b <= -99 else b if a is None else max(a, b)      # -99: c6_band_det could not tell


class Survey:
    """add(record) takes every record of the receiver, in any order, and keeps what belongs into the tables. sat_mhz: the satellite frequency, for records that do not name theirs"""
    def __init__(s, sat_mhz=None): s.lock, s.sat_mhz, s.sats, s.cells, s.passes = threading.Lock(), sat_mhz, {sat_mhz} - {None}, {}, {}      # sats: the frequencies on which satellites were looked for

    def add(s, r):
        f = dict(cell=s.tower, cell_sib1=s.tower, sat_detection=s.satellite).get(r.get("type"))
        if not f: return
        t = datetime.datetime.fromisoformat(r["ts_utc"]).timestamp()
        with s.lock: f(r, t)

    def row(s, table, key, t, new):
        """the row of this key, moved to the end"""
        q = table.pop(key, None) or dict(new, t0=t, t1=t); q["t0"], q["t1"] = min(q["t0"], t), max(q["t1"], t); table[key] = q
        if len(table) > MOST: del table[next(iter(table))]
        return q

    def tower(s, r, t):
        named = r["type"] == "cell_sib1"; tech, f, pci = "LTE" if named else str(r["tech"]), float(r["fc_mhz"]), r["pci"] if r["pci"] is None else int(r["pci"])
        plmns = [str(p) for p in r["plmns"]] if named else []; snr = higher(None, r.get("snr_db")); depth = "SIB1" if named else "MIB" if r["tier"] == "MIB" else "sync"      # all of it before the table is touched: a damaged record of a log changes nothing
        q = s.row(s.cells, (tech, f, pci), t, dict(tech=tech, freq_mhz=f, band=None, pci=pci, decoded=depth, plmns=[], bandwidth_mhz=None, best_snr_db=None, looks=0))
        q["decoded"] = max(q["decoded"], depth, key=DEPTH.index); q["plmns"] = plmns or q["plmns"]
        if not named: q["looks"] += 1; q["band"] = r.get("band"); q["bandwidth_mhz"] = r.get("bw_mhz") or q["bandwidth_mhz"]; q["best_snr_db"] = higher(q["best_snr_db"], snr)

    def satellite(s, r, t):
        m, f = r.get("match") or {}, r.get("fc_mhz") or s.sat_mhz
        if f: f = float(f); s.sats.add(f)
        if not m.get("name"): return      # it may be a tower on the same frequency
        n, pci, sigma, plmns, moving = str(m["name"]), int(r["pci"]), higher(None, r.get("mib_sigma")), [str(p) for p in (r.get("sib1") or {}).get("plmns") or ()], m["tier"] == attribution.MOVING
        k = next((k for k in reversed(s.passes) if k[0] == n and s.passes[k]["t0"] - attribution.SAME_PASS < t < s.passes[k]["t1"] + attribution.SAME_PASS), (n, t))      # the pass to which this belongs, or a new one
        q = s.row(s.passes, k, t, dict(satellite=n, norad=m.get("norad"), proof=attribution.PASS, freq_mhz=f, plmns=[], cells=set(), decodes=0, best_mib_sigma=None))
        q["decodes"] += 1; q["cells"].add(pci); q["best_mib_sigma"] = higher(q["best_mib_sigma"], sigma); q["plmns"] = plmns or q["plmns"]
        if moving: q["proof"] = attribution.MOVING

    def rows(s, kind):
        """the table, with exactly the columns of TABLES[kind]: towers by frequency, passes by time. LTE on the satellite frequency is left out, because the search for towers sees satellites there, too.
        Those of Telstra send on two: who looks for them on one gets neither among the towers"""
        two = set(carriers.D2C)
        with s.lock: sats = s.sats | (two if s.sats & two else set()); L = [dict(q) for q in (s.cells if kind == "towers" else s.passes).values() if kind == "passes" or q["tech"] != "LTE" or all(abs(q["freq_mhz"] - f) >= .5 for f in sats)]
        for q in L:
            q["network"] = " / ".join(dict.fromkeys(NETWORKS[p] for p in q["plmns"] if p in NETWORKS)) or None; a, z = TABLES[kind][-2:]; q[a], q[z] = slot(q["t0"]), slot(q["t1"])
            if kind == "passes": q["cells"] = len(q["cells"])
        L.sort(key=(lambda q: (q["tech"], q["freq_mhz"], -1 if q["pci"] is None else q["pci"])) if kind == "towers" else lambda q: (q["t0"], q["satellite"])); return [{c: q[c] for c in TABLES[kind]} for q in L]


def cell(v):
    """one value of the CSV. A spreadsheet runs a text that begins with = + - @ or a control character as a formula, so such a text gets an apostrophe in front. Numbers stay numbers"""
    if isinstance(v, list): v = " ".join(map(str, v))
    return "" if v is None else "'" + v if isinstance(v, str) and v[:1] in tuple("=+-@\t\r\n") else v


def dump(kind, rows, form, mode="live"):
    """the table as text, form csv or json"""
    if form == "json": return json.dumps({"mode": mode, kind: rows}, indent=1, allow_nan=False) + "\n"
    o = io.StringIO(); w = csv.writer(o); w.writerow(TABLES[kind]); w.writerows([cell(q[c]) for c in TABLES[kind]] for q in rows); return o.getvalue()
