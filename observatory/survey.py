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
            "310-210": "T-Mobile US (Direct to Cell code)", "310-260": "T-Mobile US", "310-410": "AT&T", "310-830": "T-Mobile US (Direct to Cell code)", "311-480": "Verizon",
            "311-580": "UScellular (T-Mobile US)", "311-588": "UScellular (T-Mobile US)", "311-589": "UScellular (T-Mobile US)", "312-190": "T-Mobile US (Direct to Cell code)", "313-100": "FirstNet (AT&T)",
            "440-55": "KDDI au", "505-01": "Telstra", "505-02": "Optus", "505-03": "Vodafone Australia", "505-11": "Telstra (Direct to Cell code)",
            "722-07": "Movistar Argentina", "722-070": "Movistar Argentina", "722-310": "Claro Argentina", "722-34": "Personal Argentina", "722-341": "Personal Argentina",
            "724-02": "TIM Brazil", "724-03": "TIM Brazil", "724-04": "TIM Brazil",
            "724-05": "Claro Brazil", "724-38": "Claro Brazil", "724-39": "Claro Brazil",
            "724-06": "Vivo Brazil", "724-10": "Vivo Brazil", "724-11": "Vivo Brazil", "724-23": "Vivo Brazil",
            "724-21": "Ligue Telecom", "724-32": "Algar Telecom", "724-33": "Algar Telecom", "724-34": "Algar Telecom"}
# who makes the Bluetooth devices around here, by the number in their packets: the common ones of the list of the Bluetooth SIG (company_identifiers.yaml, 31 December 2026)
MAKERS = {"0002": "Intel", "0006": "Microsoft", "000A": "Qualcomm", "000D": "Texas Instruments", "000F": "Broadcom", "001D": "Qualcomm", "0046": "MediaTek", "0047": "Bluegiga", "004C": "Apple", "0057": "Harman", "0059": "Nordic Semiconductor", "0075": "Samsung", "0078": "Nike", "0087": "Garmin",
          "009E": "Bose", "00C4": "LG", "00CD": "Microchip", "00E0": "Google", "0103": "Bang & Olufsen", "012D": "Sony", "0131": "Cypress", "0157": "Huami (Amazfit)", "0171": "Amazon", "01AB": "Meta", "01DA": "Logitech", "022B": "Tesla", "027D": "Huawei", "02E5": "Espressif", "02FF": "Silicon Labs",
          "038F": "Xiaomi", "0494": "Sennheiser", "0499": "Ruuvi", "05A7": "Sonos", "067C": "Tile", "0822": "Adafruit", "FFFF": "Test packets"}


def names(state):
    """the names behind the codes that are in the lists now, for the page"""
    P = {p for r in state["cell_sib1"] for p in r.get("plmns") or ()} | {p for r in state["sat_detection"] for p in (r.get("sib1") or {}).get("plmns") or ()}; C = {str(q[0]) for r in state["ble"] for q in r.get("companies") or ()}
    return dict(networks={p: NETWORKS[p] for p in sorted(P) if p in NETWORKS}, makers={c: MAKERS[c] for c in sorted(C) if c in MAKERS})


def slot(t): return datetime.datetime.fromtimestamp(t // 600 * 600, datetime.UTC).strftime("%Y-%m-%dT%H:%MZ")
def higher(a, b): return a if b is None or isinstance(b, bool) or not math.isfinite(b) or b <= -99 else b if a is None else max(a, b)      # -99: c6_band_det could not tell
def _finite(v):
    if isinstance(v, bool): raise ValueError("boolean")
    f = float(v)
    if not math.isfinite(f): raise ValueError("non-finite")
    return f


def sampling_images(rows, sib1=()):
    """LTE keys to hide, not erase. Compare peak SNR per carrier across sweeps.
    At 16 MS/s a strong signal can turn up one sample rate away on another tuning.
    """
    peaks, identities = {}, {}
    for r in rows:
        pci = r.get("pci")
        if r.get("tech") != "LTE" or type(pci) is not int: continue
        f = r.get("freq_mhz", r.get("fc_mhz"))
        if f is None: continue
        if r.get("decoded") == "SIB1": identities[f, pci] = r
        group = peaks.setdefault(pci, {})
        snr = higher(group.get(f), r.get("best_snr_db", r.get("snr_db")))
        if snr is not None: group[f] = snr
    for r in sib1:
        identities[r.get("fc_mhz"), r.get("pci")] = r
    images = set()
    for pci, group in peaks.items():
        for f, weak in group.items():
            for g, strong in group.items():
                if strong < weak + 6 or not math.isclose(abs(f - g), 16, rel_tol=0, abs_tol=.3 + 1e-12): continue
                a, b = identities.get((f, pci), {}), identities.get((g, pci), {})
                if a.get("cell_id_hex") and b.get("cell_id_hex") and a["cell_id_hex"] != b["cell_id_hex"]: continue
                if a.get("plmns") and b.get("plmns") and set(a["plmns"]).isdisjoint(b["plmns"]): continue
                images.add((f, pci))
                break
    return images


class Survey:
    """add(record) takes every record of the receiver, in any order, and keeps what belongs into the tables. sat_mhz: the satellite frequency, for records that do not name theirs"""
    def __init__(s, sat_mhz=None, sat_freqs=()): s.lock, s.sat_mhz, s.sats, s.cells, s.passes = threading.Lock(), sat_mhz, ({sat_mhz} | {float(x) for x in sat_freqs if x is not None}) - {None}, {}, {}      # sats: the frequencies on which satellites were looked for

    def add(s, r):
        f = dict(cell=s.tower, cell_sib1=s.tower, sat_detection=s.satellite, sat_dwell=s.dwell).get(r.get("type"))
        if not f: return
        t = datetime.datetime.fromisoformat(r["ts_utc"]).timestamp()
        with s.lock: f(r, t)

    def dwell(s, r, t):
        if r.get("fc_mhz") is not None: s.sats.add(_finite(r["fc_mhz"]))

    def row(s, table, key, t, new):
        """the row of this key, moved to the end"""
        q = table.pop(key, None) or dict(new, t0=t, t1=t); q["t0"], q["t1"] = min(q["t0"], t), max(q["t1"], t); table[key] = q
        if len(table) > MOST: del table[next(iter(table))]
        return q

    def tower(s, r, t):
        named = r["type"] == "cell_sib1"; tech, f = "LTE" if named else str(r["tech"]), _finite(r["fc_mhz"])
        if isinstance(r["pci"], bool): raise ValueError("boolean pci")
        pci = r["pci"] if r["pci"] is None else int(r["pci"])
        bw = r.get("bw_mhz"); bw = None if bw is None else _finite(bw) if isinstance(bw, float) else (int(bw) if not isinstance(bw, bool) else (_ for _ in ()).throw(ValueError("boolean bw")))
        plmns = [str(p) for p in r["plmns"]] if named else []; snr = higher(None, r.get("snr_db")); depth = "SIB1" if named else "MIB" if r["tier"] == "MIB" else "sync"      # all of it before the table is touched: a damaged record of a log changes nothing
        key = (tech, f, pci); prev = s.cells.get(key); newer = prev is None or t >= prev["t1"]
        q = s.row(s.cells, key, t, dict(tech=tech, freq_mhz=f, band=None, pci=pci, decoded=depth, plmns=[], bandwidth_mhz=None, best_snr_db=None, looks=0))
        q["decoded"] = max(q["decoded"], depth, key=DEPTH.index); q["plmns"] = (plmns or q["plmns"]) if newer else (q["plmns"] or plmns)
        if named and r.get("cell_id_hex") and (newer or not q.get("cell_id_hex")): q["cell_id_hex"] = r["cell_id_hex"]
        if not named:
            q["looks"] += 1; q["band"] = (r.get("band") or q["band"]) if newer else (q["band"] or r.get("band"))
            q["bandwidth_mhz"] = (bw or q["bandwidth_mhz"]) if newer else (q["bandwidth_mhz"] or bw); q["best_snr_db"] = higher(q["best_snr_db"], snr)

    def satellite(s, r, t):
        m, f = r.get("match") or {}, r.get("fc_mhz")
        f = _finite(f) if f is not None else s.sat_mhz
        if f is not None: s.sats.add(f)
        if not m.get("name"): return      # it may be a tower on the same frequency
        if isinstance(r["pci"], bool): raise ValueError("boolean pci")
        n, pci, sigma, plmns, moving = str(m["name"]), int(r["pci"]), higher(None, r.get("mib_sigma")), [str(p) for p in (r.get("sib1") or {}).get("plmns") or ()], m["tier"] == attribution.MOVING
        ks = [k for k in s.passes if k[0] == n and s.passes[k]["t0"] - attribution.SAME_PASS < t < s.passes[k]["t1"] + attribution.SAME_PASS]      # every pass bridged by this timestamp (matters when files are read out of order)
        k = ks[0] if ks else (n, t)
        if len(ks) > 1:
            q = s.passes[k]
            for j in ks[1:]:
                o = s.passes.pop(j)
                if o["t1"] >= q["t1"] and o["plmns"]: q["plmns"] = o["plmns"]
                elif not q["plmns"]: q["plmns"] = o["plmns"]
                q["t0"], q["t1"] = min(q["t0"], o["t0"]), max(q["t1"], o["t1"]); q["decodes"] += o["decodes"]; q["cells"] |= o["cells"]
                q["best_mib_sigma"] = higher(q["best_mib_sigma"], o["best_mib_sigma"]); q["norad"] = q["norad"] or o["norad"]; q["freq_mhz"] = q["freq_mhz"] or o["freq_mhz"]
                if o["proof"] == attribution.MOVING: q["proof"] = attribution.MOVING
        prev = s.passes.get(k); newer = prev is None or t >= prev["t1"]
        q = s.row(s.passes, k, t, dict(satellite=n, norad=m.get("norad"), proof=attribution.PASS, freq_mhz=f, plmns=[], cells=set(), decodes=0, best_mib_sigma=None))
        q["decodes"] += 1; q["cells"].add(pci); q["best_mib_sigma"] = higher(q["best_mib_sigma"], sigma); q["plmns"] = (plmns or q["plmns"]) if newer else (q["plmns"] or plmns)
        if moving: q["proof"] = attribution.MOVING

    def rows(s, kind):
        """the table, with exactly the columns of TABLES[kind]: towers by frequency, passes by time. LTE on the satellite frequency is left out, because the search for towers sees satellites there, too.
        Those of Telstra send on two: who looks for them on one gets neither among the towers"""
        two = set(carriers.D2C)
        with s.lock: sats = s.sats | (two if s.sats & two else set()); L = [dict(q) for q in (s.cells if kind == "towers" else s.passes).values() if kind == "passes" or q["tech"] != "LTE" or all(abs(q["freq_mhz"] - f) >= .5 for f in sats)]
        if kind == "towers":
            images = sampling_images(L)
            L = [q for q in L if q["tech"] != "LTE" or (q["freq_mhz"], q["pci"]) not in images]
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
