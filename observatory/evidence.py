"""evidence.py: what was heard, and how sure that is. One place for it, so that every page and every picture says the same in the same words.

The ladder has five steps. A satellite that is up is only predicted. Each step above that was measured, and rests on those below it; attribution.py has the tests behind the upper two.
A satellite removes most of the Doppler shift of its own motion before it sends. So a shift that fits its orbit is not a step, and no page may promise one: what tells it from a mast is that its signal drifts.
Two things stand beside the ladder. The satellites of SiriusXM send together, and a carrier does not tell which of them it came from: they are one mark, and no satellite is counted for it.
And a GPS module is another receiver than the ESP32. What it hears is shown as its own, only to the page of this station: together with the time it tells the region.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, json, math, os
import attribution, member_sender
# name, what it says, and what is still open as long as no higher step is reached
STEPS = (("Predicted", "It is above your horizon now, by its public orbit.", "Nothing was received."),
         ("Signal there", "Something sends on its frequency.", "Which satellite it is, is not known."),
         ("Broadcast read", "The board has decoded a message that satellites send.", ""),
         ("Number fits a satellite", "The number in the message belongs to this satellite, and it was up at that moment.", ""),
         ("Moves like a satellite", "The signal drifted as one from orbit does, and as no mast on the ground does.", "If it was there for only one to three seconds, that can be chance."))
SIGNAL, READ, FITS, MOVES = 2, 3, 4, 5
KEYS = dict(GP="gps", BD="bds", GB="bds", GA="gal", GL="glo", GQ="qzs")      # letters in gnss.jsonl -> system in spacecraft.py
MODULE = "GPS module hears it"
when = lambda s: datetime.datetime.fromisoformat(s).timestamp()


def step(r):
    """how far a cell on the satellite frequency got. Without SIB1 it has no number, so it is a signal and nothing more"""
    return SIGNAL if not r.get("sib1") else {attribution.PASS: FITS, attribution.MOVING: MOVES}.get((r.get("match") or {}).get("tier"), READ)


def says(n): return STEPS[n - 1][0]


def newest(L, now, most):
    """what a page gets of the detections L every 3 s: that many of the newest ones, and from the rest of the last hour the best of each satellite. A board can hear more in an hour than should be sent, but the page counts the satellites of that hour"""
    best = {}
    for r in L[:-most]:
        n = (r.get("match") or {}).get("name")
        if n and now - when(r["ts_utc"]) < 3600 and step(r) >= step(best.get(n, r)): best[n] = r
    return [*sorted(best.values(), key=lambda r: r["ts_utc"]), *L[-most:]]


def siriusxm(state, now):
    """the last proof that SiriusXM is on the air, not older than 15 minutes, or None. With an antenna switch: a carrier that is gone when the antenna is off. Without one: its modulation, which no noise has"""
    b = state["bands"].get("2320-2345"); P = [(b["ts_utc"], "it goes when the antenna is switched off")] if b and b.get("control") and any(q["excess_db"] >= member_sender.CARRIER_DB for q in b.get("carriers", ())) else []
    P += [(r["ts_utc"], "it has the modulation of these satellites") for r in state.get("sdars", ()) if any(q.get("found") for q in r["carriers"])]
    t, how = max(P, default=(None, None)); return dict(tier="carrier", step=SIGNAL, says=says(SIGNAL), utc=t, note="A carrier is there: %s. Which of these satellites sends it, is not known." % how) if t and 0 <= now - when(t) < 900 else None


def one_mark(up, sign):
    """the satellites of SiriusXM as one entry of the list, which stands where most of them stand. sign: from siriusxm(). The single ones are its members"""
    L = [c for c in up if c["g"] == "sxm"]
    if not L: return up
    rad = math.radians; near = lambda a, b: math.sin(rad(a["el"])) * math.sin(rad(b["el"])) + math.cos(rad(a["el"])) * math.cos(rad(b["el"])) * math.cos(rad(a["az"] - b["az"])) > .99      # 8 degrees
    best = max(L, key=lambda c: (sum(near(c, q) for q in L), c["el"])); name = "DEMOGEO" if best["name"].startswith("DEMO") else "SiriusXM"
    return [c for c in up if c["g"] != "sxm"] + [dict(best, name=name, short=name, heard=sign, members=[{k: c[k] for k in ("name", "el", "az", "km")} for c in L])]


class Module:
    """what a GPS module hears now, from the end of gnss.jsonl. Who writes that file does not matter: this server, gnss_pipe.py, or the receiver for a module on the pins of an ESP32-S3, which it can ask only between two recordings"""
    def __init__(s, path): s.path = path

    def now(s, t):
        """-> age_s, valid, mode, used, and heard {system: numbers} over the last ten seconds that the file has. None: no module, or no word from it for five minutes"""
        try:
            with open(s.path, "rb") as f: f.seek(max(0, f.seek(0, os.SEEK_END) - 8192)); lines = f.read().splitlines()
        except (OSError, TypeError): return None
        last, heard = None, {}
        for l in reversed(lines):
            try: q = json.loads(l); h, prn = float(q["h"]), dict(q["prn"])
            except (KeyError, TypeError, ValueError): continue            # a line that is just being written, or the first one, cut in two
            last = last or dict(q, h=h)
            if h < last["h"] - 10: break
            for k, v in prn.items():
                if k in KEYS and isinstance(v, list): heard.setdefault(KEYS[k], set()).update(n for n in v if type(n) is int and 0 < n < 64)
        if not last or not -60 < t - last["h"] < 300: return None
        whole = lambda k: last[k] if type(last.get(k)) is int else 0
        return dict(age_s=max(0, round(t - last["h"])), valid=whole("valid"), mode=whole("mode"), used=whole("used"), heard={k: sorted(v) for k, v in heard.items() if v})


def by_module(up, g):
    """marks the satellites that the GPS module hears. A satellite that the ESP32 has heard keeps its own mark"""
    for c in up:
        if g and c["nav"] and not c["heard"] and c["nav"][1] in g["heard"].get(c["nav"][0], ()): c["heard"] = dict(tier="module", step=None, says=MODULE, utc=None, note="Heard by the GPS module, not by the ESP32.")
    return up
