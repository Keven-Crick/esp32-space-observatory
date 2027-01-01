"""records.py: what this station has reached so far, and which way its window looks. Both take days to grow, longer than the log goes back, so they have a file of their own: DATA_DIR/records.json, for this user only.

Nothing of it leaves this computer, and guests do not get it: the directions in which an antenna hears well are those of its window, and the satellites of many days together tell where it is.
Three things are kept. The satellites and masts that were heard, with the first and the last time, so that the page can say what is new. The last three days by the hour, so that it can say whether today is better than
the day before. And the window: the sky in fields of 10 by 10 degrees, how often a satellite stood in each of them while the receiver looked, and how often it was read there. It starts anew when the owner says that the
antenna has moved.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import copy, datetime, json, math, os, statistics as st, threading, time
import evidence, member_sender, survey
from evidence import when
DAY, HOURS, MOST, PAUSE = 86400, 72, 4000, 300                              # s; hours that are kept; satellites, and masts, that are kept; s between two writes: a power cut costs no more than that
EMPTY = dict(v=1, first=None, best=None, craft={}, masts={}, hours={}, window=dict(since=None, d2c={}, gnss={}), before=None)
HOUR = dict(looks=0, hits=0, cells=0, broadcasts=0, craft={}, sxm=False, gnss=False)      # looks at the satellite frequency; those in which a broadcast was read; cells and broadcasts in them; name of a satellite -> its highest step in evidence.py. log: only in the hours that history() has read
LOGGED = (b'{"type":"sat_d', b'{"type":"cell', b'{"type":"sdars"', b'{"type":"band","band":"2320-2345"')
field = lambda el, az: str(min(8, int(el // 10)) * 36 + int(az % 360 // 10))


def better(a, b):
    """whether the hours of one day read more than those of another: 1, 0 for about the same, -1, and None as long as there are too few. Hours, because the looks within one pass are not independent of each other. Not the hours from the log of an older version: its looks were longer, so more of them read something"""
    A, B = ([h["hits"] / h["looks"] for h in L if h["looks"] >= 20 and not h.get("log")] for L in (a, b))
    if min(len(A), len(B)) < 12: return None
    d = st.fmean(A) - st.fmean(B); return 0 if abs(d) <= 2 * math.sqrt(st.variance(A) / len(A) + st.variance(B) / len(B)) else 1 if d > 0 else -1


class Records:
    """add() takes every record of server.Store. up(t) -> [(name, elevation, azimuth)] of the satellites that could be read at that moment. mhz: where satellites are looked for, because a mast that seems to be there is one of them.
    path: None keeps all in memory, for the demo"""
    def __init__(s, path, mhz=(), up=lambda t: ()):
        s.lock, s.path, s.mhz, s.up, s.written, s.changed = threading.Lock(), path, mhz, up, time.monotonic(), False; s.look = {old: [None, {}, False] for old in (False, True)}      # the last look, live and in the log that history() reads at the same time: its number, name -> field of those that were up, whether a broadcast was read in it
        try: s.d = {**copy.deepcopy(EMPTY), **json.loads(path.read_text())}; s.fresh = False
        except (AttributeError, OSError, TypeError, ValueError): s.d = copy.deepcopy(EMPTY); s.fresh = True      # no file yet, or a damaged one

    def history(s, files):
        """the first start with this version: what the log still has. files: (path, bytes), oldest first; what is added to a file later comes through add(). Not the window, because where the satellites stood back then is not in the log"""
        for f, size in files:
            try:
                with open(f, "rb") as h:
                    for l in h:
                        if (size := size - len(l)) < 0: break
                        if l.startswith(LOGGED):
                            try: s.add(json.loads(l), old=True)
                            except (KeyError, TypeError, ValueError): continue
            except OSError: continue

    def hour(s, t): return s.d["hours"].setdefault(str(int(t // 3600)), copy.deepcopy(HOUR))

    def add(s, r, old=False):
        k = r["type"]
        if k not in ("sat_dwell", "sat_detection", "cell", "cell_sib1", "sdars") and not (k == "band" and r["band"] == "2320-2345"): return
        t = when(r["ts_utc"]); up = s.up(t) if k == "sat_dwell" and not old else ()
        with s.lock:
            s.changed = True; h = s.hour(t)
            if old: h["log"] = True
            if k == "sat_dwell":
                h["looks"] += 1; s.look[old] = [r.get("dwell"), {n: field(el, az) for n, el, az in up}, False]
                if not old: s.seen("d2c", s.look[old][1].values(), t)      # the map takes nothing from the old log, so it did not begin there either
            elif k == "sat_detection": s.satellite(r, t, h, s.look[old])
            elif k in ("band", "sdars"): h["sxm"] = h["sxm"] or bool(evidence.siriusxm(dict(bands={"2320-2345": r} if k == "band" else {}, sdars=[r] if k == "sdars" else []), t))
            else: s.mast(r, t)
            for q in ("craft", "masts"):
                if len(s.d[q]) > MOST: del s.d[q][min(s.d[q], key=lambda n: s.d[q][n][1])]
        if not old and time.monotonic() - s.written > PAUSE: s.keep()

    def satellite(s, r, t, h, look):
        n, m = evidence.step(r), r.get("match") or {}; h["cells"] += 1
        if n < evidence.READ: return
        h["broadcasts"] += 1; h["hits"] += not look[2]; look[2] = True; name = m.get("name")
        if not s.d["first"] or t < s.d["first"]["t"]: s.d["first"] = dict(t=t, name=name)
        if not name: return
        db = round(member_sender.snr_db(r, m["el"]), 1) if m.get("el") is not None and m["el"] > 5 and r.get("pbch") and r.get("mib_sigma") else None; c = s.d["craft"].setdefault(name, [t, t, 0, n, None])
        c[:] = [min(c[0], t), max(c[1], t), c[2] + 1, max(c[3], n), survey.higher(c[4], db)]; h["craft"][name] = max(n, h["craft"].get(name, 0))
        if n == evidence.MOVES and db is not None and (not s.d["best"] or db > s.d["best"]["db"]): s.d["best"] = dict(t=t, name=name, db=db)
        f = look[1].pop(name, None) if r.get("dwell") == look[0] else None    # pop: two beams of one satellite are one
        if f in s.d["window"]["d2c"]: s.d["window"]["d2c"][f][1] += 1

    def mast(s, r, t):
        if r["type"] == "cell" and r.get("tier") != "MIB" or any(abs(r["fc_mhz"] - f) < .5 for f in s.mhz): return      # only its synchronisation signals: that can be noise
        k = "%s %.10g %s" % (r.get("tech", "LTE"), r["fc_mhz"], r["pci"]); c = s.d["masts"].setdefault(k, [t, t, None, None]); c[:] = [min(c[0], t), max(c[1], t), (r.get("plmns") or [c[2]])[0], survey.higher(c[3], r.get("snr_db"))]

    def seen(s, who, fields, t):
        w = s.d["window"]; w["since"] = w["since"] or t
        for f in fields: w[who].setdefault(f, [0, 0])[0] += 1

    def module(s, up, t):
        """up: [(elevation, azimuth, whether the GPS module hears it)] of all navigation satellites, about once a minute. Its antenna is another one, so it has a map of its own"""
        with s.lock:
            s.changed = True; s.seen("gnss", [field(el, az) for el, az, _ in up], t)
            for el, az, heard in up:
                if heard: s.d["window"]["gnss"][field(el, az)][1] += 1; s.hour(t)["gnss"] = True

    def moved(s, t):
        """the owner has moved the antenna: the window is another one now"""
        with s.lock: s.d["before"], s.d["window"], s.changed = dict(s.d["window"], until=t), dict(since=t, d2c={}, gnss={}), True
        s.save()

    def keep(s):
        """save(), for those who must go on without it: the receiver does not stop because a disk is full. The next try is five minutes later"""
        try: s.save()
        except OSError as e: print("records.json was not saved:", e.strerror, flush=True)

    def save(s):
        with s.lock:
            s.written = time.monotonic()
            for h in [h for h in s.d["hours"] if int(h) < time.time() // 3600 - HOURS]: del s.d["hours"][h]
            if not (s.path and s.changed): return
            text, s.changed = json.dumps(s.d, separators=(",", ":"), allow_nan=False), False
        tmp = s.path.with_suffix(".tmp")
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: f.write(text)
        os.replace(tmp, s.path)

    def page(s, now, fleet=()):
        """for the page of the owner. fleet: the names of all satellites that this receiver could read"""
        with s.lock: d = copy.deepcopy(s.d)
        rows = [dict(tech="LTE", freq_mhz=float(k.split()[1]), pci=int(k.split()[2]), plmns=[c[2]] if c[2] else [], best_snr_db=c[3]) for k, c in d["masts"].items() if k.startswith("LTE ")]
        for f, pci in survey.sampling_images(rows): d["masts"].pop("LTE %.10g %s" % (f, pci), None)      # the same mast a second time, 16 MHz away
        fresh = lambda q: sorted(([n, *c] for n, c in d[q].items() if now - c[0] < DAY), key=lambda c: -c[1]); H = {int(h): v for h, v in d["hours"].items()}; h = int(now // 3600); today = h - h % 24
        L = lambda a, z: [H[q] for q in range(a, z) if q in H]

        def total(a, z, names=False):
            """the hours from a up to z together"""
            V, C = L(a, z), {}
            for v in V:
                for n, q in v["craft"].items(): C[n] = max(q, C.get(n, 0))
            P = sorted(n for n, q in C.items() if q == evidence.MOVES); return dict({k: sum(v[k] for v in V) for k in ("looks", "hits", "cells", "broadcasts")}, satellites=len(C), proven=P if names else len(P), sxm=any(v["sxm"] for v in V), gnss=any(v["gnss"] for v in V), log=any(v.get("log") for v in V))
        return dict(first=d["first"], best=d["best"], fleet=len(set(fleet)), read=sum(c[3] == evidence.MOVES for n, c in d["craft"].items() if n in set(fleet)), since=min((c[0] for q in ("craft", "masts") for c in d[q].values()), default=None), craft=fresh("craft"), masts=fresh("masts"),
                    days=[total(h - 23, h + 1), total(h - 47, h - 23)], better=better(L(h - 23, h + 1), L(h - 47, h - 23)), hours=[[q, v["looks"], v["hits"], len(v["craft"])] for q in range(h - 47, h + 1) if (v := H.get(q))],
                    dates=[dict(total(a, a + 24, True), day=datetime.datetime.fromtimestamp(a * 3600, datetime.UTC).strftime("%Y-%m-%d")) for a in (today, today - 24)], window=d["window"], before=d["before"])
