"""aim.py: one signal, measured about ten times a second, so that somebody who holds an antenna in one hand sees on the page whether it got better.

What can be aimed at: SiriusXM, a GPS module if there is one, the satellite frequency, the phone masts of the band with the most energy, and up to four masts that this station has decoded. One at a time.
The values live in memory only, those of the last minute, and only the page of this station gets them. They are in no file, no log and no report.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import collections, datetime, math, random, threading, time
import bands
LONGEST, ALONE, PATIENCE, KEEP, LISTENERS = 900, 60, 60, 60, 8            # s until it ends by itself, s without a page that listens (a phone locks its screen meanwhile), s for the station to get free; s of values for a page that comes late; pages at a time
MASTS = ("2110-2180", "2110-2170", "1930-1990", "1805-1880", "2496-2690", "2620-2690", "2300-2400")      # cellular bands of decoders/bands.py. Before the first sweep the first one that the region has
DAY = 86400
GOOD_FOR = dict(siriusxm="Stands still in the southern sky. The best target for satellites, if your window sees the south.", gnss="For the antenna of the GPS module, which is another receiver than the ESP32.",
                satellite="Comes and goes with every satellite. Compare over a minute or two, not over seconds.", **dict.fromkeys(("masts", "mast"), "Shows within a second whether the antenna works. The best place for a mast is not the best one for satellites."))


def energy(r):
    """how far a sweep of a whole band stands above what is there without a signal, in dB: above the control, or without one above its own quietest tenth"""
    mean = lambda L: 10 * math.log10(sum(10 ** (v / 10) for v in L) / len(L)); return mean(r["avg_db"]) - (mean(r["ctl_db"]) if r.get("ctl_db") else sorted(r["avg_db"])[len(r["avg_db"]) // 10])


def targets(cfg, sweeps, towers, gnss, now=None):
    """what the page can offer, the best one for satellites first: an antenna that is turned to a mast may see less of the sky. sweeps: band -> its last sweep; towers: rows of survey.py; gnss: is there a GPS module"""
    now = time.time() if now is None else now; mine = [k for k in MASTS if k in bands.REGIONS[cfg["REGION"]]]; k = max((k for k in mine if k in sweeps), key=lambda k: energy(sweeps[k]), default=mine[0]); a, z = map(int, k.split("-"))
    T = [dict(id="siriusxm:2330", kind="siriusxm", name="SiriusXM, 2330.2 MHz", mhz=list(bands.SDARS[0][:2]))] * (cfg["REGION"] == "US") + [dict(id="gnss", kind="gnss", name="GPS module")] * bool(gnss)
    T += [dict(id="sat:%.10g" % f, kind="satellite", name="Starlink Direct to Cell, %.10g MHz" % f, mhz=[f - 2.5, f + 2.5]) for f in map(float, (cfg["SAT_FREQS_MHZ"] or "%.10g" % cfg["SAT_FREQ_MHZ"]).split(","))]
    T.append(dict(id="masts:" + k, kind="masts", name="Phone masts, %d to %d MHz" % (a, z), mhz=[a, z])); seen = set()
    for q in sorted((q for q in towers if q["tech"] == "LTE" and q["decoded"] != "sync" and now - datetime.datetime.fromisoformat(q["last_seen_utc"]).timestamp() < DAY), key=lambda q: -999 if q["best_snr_db"] is None else q["best_snr_db"], reverse=True):
        f, w = q["freq_mhz"], (q["bandwidth_mhz"] or 10) / 2
        if f not in seen and len(seen) < 4: seen.add(f); T.append(dict(id="mast:%.1f:%d" % (f, q["pci"]), kind="mast", name="%s, %.10g MHz" % (q["network"] or "LTE cell %d" % q["pci"], f), mhz=[round(f - w, 2), round(f + w, 2)]))      # several cells on one frequency are one level, that of all of them
    return [dict(t, good_for=GOOD_FOR[t["kind"]]) for t in T]


class Aim:
    """what is aimed at now, and the pages that listen. offer() -> the list of targets; health() -> the last word of the receiver, or None"""
    def __init__(s, orders, offer, health): s.new, s.orders, s.offer, s.health = threading.Condition(), orders, offer, health; s.on = s.state = None; s.values, s.events, s.n = collections.deque(), collections.deque(maxlen=50), 0; s.pages, s.alone, s.until = 0, 0.0, 0.0

    def list(s):
        """the targets, and always the one that is on, although the strongest band may be another one by now"""
        T, on = s.offer(), s.on; return T + [on] * bool(on and on["id"] not in [t["id"] for t in T])

    def tell(s, r): s.n += 1; s.events.append((s.n, r)); s.new.notify_all()
    def say(s, state, why=None): s.state = dict(t=round(time.time(), 2), id=s.on["id"], state=state, why=why); s.tell(s.state)

    def start(s, id):
        """the order of the page; None ends it. ValueError: a sentence why not"""
        if id is None: return s.end()
        on = next((t for t in s.list() if t["id"] == id), None)
        if not on: raise ValueError("target: one of those in /api/aim, or null")
        if why := s.obstacle(): raise ValueError(why)
        with s.new:
            now = time.monotonic(); s.until, s.alone = now + LONGEST, now
            if s.on and s.on["id"] == id: return
            if not s.state or s.state["id"] != id: s.values.clear()        # each target has a scale of its own
            s.on, s.since = on, now; s.say("starting"); threading.Thread(target=s.watch, args=(on,), daemon=True).start()

    def end(s, why=None, on=None):
        """why: a sentence, if nobody asked for it. on: only if this is still the target"""
        with s.new:
            if s.on and on in (None, s.on): s.say("ended", why); s.on = None

    def put(s, on, **v):
        """one value. False once this is not the target any more: who measures stops then"""
        with s.new:
            if s.on is not on: return False
            if s.state["state"] == "starting": s.say("running")
            t = round(time.time(), 2); s.values.append(dict(t=t, id=on["id"], **v)); s.tell(s.values[-1])
            while s.values[0]["t"] < t - KEEP: s.values.popleft()
            return True

    def obstacle(s):
        """why nothing can be measured now, or None"""
        if s.orders.paused: return "The station is paused. Press Resume, then it can aim"
        h = s.health() or {}; return {"no board": "There is no receiver: %s" % h.get("what"), "stopped": "The receiver has stopped: %s" % h.get("what"), "cooling": "The board is %.0f degrees warm and has to cool down" % (h.get("die_temp_c") or 0)}.get(h.get("state"))

    def left(s):
        """s until it ends by itself, or None"""
        with s.new: return max(0, round((s.until if s.pages else min(s.until, s.alone + ALONE)) - time.monotonic())) if s.on else None

    def watch(s, on):
        """ends it when it is time. Not left to the thread that measures: that one may be waiting for the board, or gone"""
        while s.on is on:
            now = time.monotonic(); why = s.obstacle() or ("It ran for %d minutes. Start it again if you need longer" % (LONGEST // 60) if now > s.until else "No page was listening any more" if not s.pages and now > s.alone + ALONE else "The station did not get free within a minute. Try it again" if s.state["state"] == "starting" and now > s.since + PATIENCE else None)
            if why: return s.end(why, on)
            time.sleep(.5)

    def listen(s):
        """for one page: a list with the last state and the values of the last minute, then each value and state as it comes, and None after a second without any"""
        with s.new: s.pages += 1; n = s.n; first = [s.state] * bool(s.state) + [v for v in s.values if v["t"] > time.time() - KEEP]
        try:
            yield first
            while True:
                with s.new: s.n > n or s.new.wait(1); news, n = [r for k, r in s.events if k > n], s.n
                yield from news or [None]
        finally:
            with s.new: s.pages -= 1; s.alone = time.monotonic()


def demo(aim, stop):
    """a thread for --demo. Nobody measures these values: they go up and down as if somebody turned an antenna, found a good place and lost it again. Satellites with invented numbers"""
    SKY = (("GP", 5, 46), ("GP", 12, 44), ("BD", 19, 43), ("GA", 27, 41), ("GP", 24, 40), ("GL", 3, 38), ("BD", 36, 36), ("GP", 29, 33), ("GA", 7, 31), ("GP", 15, 28), ("BD", 11, 25), ("GQ", 2, 22)); noise = random.Random(1).gauss; on = None
    while not stop.wait(.1):
        if aim.on is not on: on, t0, k = aim.on, time.monotonic(), 0
        t = time.monotonic() - t0 if on else 0
        if t < 1.5: continue                                              # a real station needs about as long to begin
        turn = math.sin(t / 3.1) * math.cos(t / 11) + .35 * math.sin(t / 1.3)      # -1.35 to 1.35: the wrong way, the right way
        if on["kind"] == "gnss":
            if t < 1.5 + k: continue
            k += 1; S = [(l, n, round(c - 9 + 7 * turn + noise(0, 1))) for l, n, c in SKY]; S = sorted((q for q in S if q[2] > 11), key=lambda q: -q[2]); used = sum(q[2] > 24 for q in S); fix = used > 3
            aim.put(on, valid=int(fix), mode=3 if fix else 1, used=used * fix, hdop=round(.6 + 6 / used, 1) if fix else None, pps=fix, ppm=round(-1.23 + noise(0, .01), 2) if fix else None, sats=S)
        else:
            low, span = dict(masts=(13, 9), mast=(9, 8), satellite=(1.2, 1.1), siriusxm=(3.5, 2.5))[on["kind"]]; db = max(-.3, low + span * turn) + noise(0, .15); aim.put(on, db=round(db, 1), own=round(.4 + .1 * math.sin(t // 15), 1), clip=db > 23)
