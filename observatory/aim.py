"""aim.py: one signal, measured about ten times a second, so that somebody who holds an antenna in one hand sees on the page whether it got better.

What can be aimed at: SiriusXM, a GPS module if there is one, the satellite frequency, the phone masts of the band with the most energy, and up to four masts that this station has decoded. One at a time.
Only the thread of receiver.py may use the board, so measure() runs there and the normal work rests meanwhile. A GPS module on USB has a thread of its own and disturbs nothing.
The values live in memory only, those of the last minute, and only the page of this station gets them. They are in no file, no log and no report.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import collections, datetime, math, random, re, statistics as st, threading, time
import bands, gps_clock
LONGEST, ALONE, PATIENCE, KEEP, LISTENERS = 900, 60, 60, 60, 8            # s until it ends by itself, s without a page that listens (a phone locks its screen meanwhile), s for the station to get free; s of values for a page that comes late; pages at a time
MASTS = ("2110-2180", "2110-2170", "1930-1990", "1805-1880", "2496-2690", "2620-2690", "2300-2400")      # cellular bands of decoders/bands.py. Before the first sweep the first one that the region has
DAY = 86400
GOOD_FOR = dict(siriusxm="Stands still in the southern sky. The best target for satellites, if your window sees the south.", gnss="For the antenna of the GPS module, which is another receiver than the ESP32.",
                satellite="Comes and goes with every satellite. Compare over a minute or two, not over seconds.", **dict.fromkeys(("masts", "mast"), "Shows within a second whether the antenna works. The best place for a mast is not the best one for satellites."))
GAINS, FULL, HIGH, LOW = (60, 45, 30), .002, 85, 66                       # below the gain of the band; the share of clipped samples from which a signal is too strong; dB of fill() above which the gain goes a step down, and below which up again: full is about 87, a step 15
WIFI = 2364, 2520                                                         # MHz: a tuning in between, 36 MHz around the band from 2400 to 2484, is never the quiet one. Wi-Fi next to the board fills the converter there for a moment, again and again
WINDOW, FEWEST, SLOW, FRESH = .3, 9, 1, 5                                 # s that one value is made of, because a hand is not faster, and at least so many looks: Wi-Fi next to the board hits single ones with up to 15 dB, and more than half have to be free of it. But never more than SLOW s, for a board that needs a third of a second for each. FRESH looks come first after the start and after each change of the gain
CURVE = 4                                                                 # dB by which the curve of the receiver itself can differ between a target and the quiet tuning: 3.1 on one ESP32-S3, from 2108 to 2163 MHz. Only an antenna switch tells it from a signal
LOOKS = 8                                                                 # of 12.8 us in each spectrum. More would make it last longer than a burst of Wi-Fi, and then more of them are hit by one
# One tuning shows 40 MHz. Its pieces of 1 MHz, by their distance from it; the 2 MHz in its middle hold its DC offset
PIECES = {k: [i for i, d in bands.USE if k <= d < k + 1] for k in (*range(-17, -1), *range(1, 17))}


def pieces(codes):
    """the level of each piece in dB, without its 3 highest bins: there a crystal harmonic can be, or a tooth of the comb that Wi-Fi beacons make on whole MHz from the tuning (bands.py)"""
    return {k: sum(sorted(codes[i] for i in I)[1:-3]) / (len(I) - 4) / 2 for k, I in PIECES.items()}


def mean(L): return 10 * math.log10(st.fmean(10 ** (v / 10) for v in L))      # of levels in dB
def fill(p): return mean(p.values())                                       # how full the converter is with this tuning, by its pieces


def energy(r):
    """how far a sweep of a whole band stands above its control, the same sweep with the antenna switched off, in dB"""
    return mean(r["avg_db"]) - mean(r["ctl_db"])


def targets(cfg, sweeps, towers, gnss, switch=True):
    """what the page can offer, the best one for satellites first: an antenna that is turned to a mast may see less of the sky. sweeps: band -> its last sweep; towers: rows of survey.py; gnss: is there a GPS module; switch: has the board an antenna switch. Without one there is no whole band in the list: nobody could tell such a wide signal from the curve of the receiver. One ESP32-S3 hears 7 dB more noise at 2496 than at 2690 MHz, and that looked stronger than every mast"""
    now = time.time(); mine = [k for k in MASTS if k in bands.REGIONS[cfg["REGION"]]]; k = max((k for k in mine if sweeps.get(k, {}).get("ctl_db")), key=lambda k: energy(sweeps[k]), default=mine[0]); a, z = map(int, k.split("-"))
    T = [dict(id="siriusxm:2330", kind="siriusxm", name="SiriusXM, 2330.2 MHz", mhz=list(bands.SDARS[0][:2]))] * (cfg["REGION"] == "US") + [dict(id="gnss", kind="gnss", name="GPS module")] * bool(gnss)
    T += [dict(id="sat:%.10g" % f, kind="satellite", name="Starlink Direct to Cell, %.10g MHz" % f, mhz=[round(f - 2.5, 2), round(f + 2.5, 2)]) for f in map(float, (cfg["SAT_FREQS_MHZ"] or "%.10g" % cfg["SAT_FREQ_MHZ"]).split(","))]
    T += [dict(id="masts:" + k, kind="masts", name="Phone masts, %d to %d MHz" % (a, z), mhz=[a, z])] * bool(switch); seen = set()
    for q in sorted((q for q in towers if q["tech"] == "LTE" and q["decoded"] != "sync" and now - datetime.datetime.fromisoformat(q["last_seen_utc"]).timestamp() < DAY), key=lambda q: -999 if q["best_snr_db"] is None else q["best_snr_db"], reverse=True):
        f, w = q["freq_mhz"], (q["bandwidth_mhz"] or 10) / 2
        if f not in seen and len(seen) < 4: seen.add(f); T.append(dict(id="mast:%.1f:%d" % (f, q["pci"]), kind="mast", name="%s, %.10g MHz" % (q["network"] or "LTE cell %d" % q["pci"], f), mhz=[round(f - w, 2), round(f + w, 2)]))      # several cells on one frequency are one level, that of all of them
    return [dict(t, good_for=GOOD_FOR[t["kind"]]) for t in T]


class Meter:
    """how far a target stands above the noise of the receiver, by panoramas of its tuning together with the quietest tuning around.

    That one is needed because a cellular band in a city is full from end to end: beside the target there is often nothing quiet. Both are parts of one panorama, so a gain that drifts with the temperature moves both alike and does not
    look like a better place. What the tunings differ in anyway, the filter and the noise at each frequency, is measured once, at the start: with the antenna released, or without an antenna switch from the lowest parts of what the
    antenna hears. So the scale of a target stays the same for as long as the board is connected, but without a switch its 0 is a guess, good to a few dB.
    Its unit is the noise at the first gain, also after a step to another one: there the receiver has another noise of its own, and the same signal would seem to be another one"""
    def __init__(s, b, region, on, ant):
        s.b, s.ant, s.seen, s.hush, s.calm, s.unit, s.steps = b, ant, collections.deque(maxlen=40), collections.deque(maxlen=FEWEST), collections.deque(maxlen=15), 0.0, {}; (a, z), (lo, hi) = on["mhz"], bands.reach(b.chip); wide = on["kind"] == "masts"
        if wide: a, z = max(a, lo - 17), min(z, hi + 17); n = max(2, math.ceil((z - a) / 33)); f = max(lo, a + 16.5); half = int(500 * (min(hi, z - 16.5) - f) / (n - 1)); K = range(-2, 2 * n + 1)      # as many tunings side by side as the band needs, and the next one on both sides
        else:
            if on["kind"] != "siriusxm": a, z = a + (z - a) / 20, z - (z - a) / 20      # LTE leaves a tenth of its channel empty
            n, f, half, K = 1, a - 1 if a - 1 >= lo else z + 1, 12000, range(-5, 6)     # the tuning beside the target, not in it
        f = round(1000 * f); G = [f + k * half for k in K if 1000 * lo <= f + k * half <= 1000 * hi]; s.at = [f + 2 * half * i for i in range(n)]      # kHz
        s.most = next((bands.BANDS[k][3] for k in bands.REGIONS[region] if float(k[:4]) <= (a + z) / 2 <= float(k[5:])), 75); s.mid = min(max((a + z) / 2, lo, 1842), hi)      # FREQ is where it calibrates, and below 1842 MHz it alone would do so somewhere else, see receiver.py. PN finds its tunings by itself
        look = lambda *q: {round(1000 * f): pieces(c) for f, _, c in s.pan(*q, 512, 16, 1, 300, 0)}
        for s.gain in (s.most, *(g for g in GAINS if g < s.most)):
            s.tune()
            if min(max(map(fill, look(f, 2 * half, n).values())) for _ in range(3)) < HIGH: break

        def sweep():
            """the pieces of each tuning, of five looks the second lowest: Wi-Fi next to the board can lift all of them by 20 dB, but only for a moment"""
            L = [look(G[0], half, len(G)) for _ in range(5)]; return {j: {k: sorted(q[j][k] for q in L)[1] for k in PIECES} for j in G}
        A, C, s.first = sweep(), None, s.gain
        if b.switch: b.antenna(2); C = sweep(); b.antenna(ant)
        N = C or A; M = {j: st.median(p.values()) for j, p in N.items()}; s.shape = {k: st.median(p[k] - M[j] for j, p in N.items()) for k in PIECES}; s.zero = {j: sorted(p[k] - s.shape[k] for k in PIECES)[len(PIECES) // 4] for j, p in N.items()}
        beside = lambda j: {k: A[j][k] - (C[j][k] if C else s.shape[k]) for k in PIECES if not a - 2 < j / 1000 + k < z + 1}      # what the antenna adds in each piece that is not the target; without a switch, how high it is
        far = lambda j: min(abs(j - t) for t in s.at) / (1e5 if C else 2e4)   # dB: rather a near one, above all without a control, where the noise at another frequency may only look lower
        rest = [j for j in G if j not in s.at and (not wide or j in (f - 2 * half, s.at[-1] + 2 * half))]; s.quiet = min([j for j in rest if not WIFI[0] < j / 1000 < WIFI[1]] or rest, key=lambda j: st.median(beside(j).values()) + far(j)); Q = beside(s.quiet); s.still = [k for k in Q if Q[k] <= st.median(Q.values())]
        s.zero.update({j: s.zero[s.quiet] + (0 if C else CURVE) for j in s.at if s.zero[j] > s.zero[s.quiet] + (3 if C else CURVE)})      # so high that even the lowest part of this tuning must be a signal. A strong one leaks through an open switch, too. Without a switch only what is more than the curve
        J = sorted([*s.at, s.quiet]); s.args = [J[0], J[1] - J[0], len(J), 512, LOOKS, 1, 300, 0]; s.parts = {j: [k for k in PIECES if a - .01 <= j / 1000 + k <= z - .99] for j in s.at}

    def pan(s, *q):
        """bands.pn(), and once more if a byte got lost on the way: with thousands of them that happens. It may be the count of transmit attempts in the last line that is missing. The count never goes back, so the next one tells it, too"""
        for n in range(4):
            try: n and s.b.sync(); return bands.pn(s.b, q, 3)
            except Exception as e:                                        # termios.error, of a board that is unplugged, is no OSError
                if re.search(r"tones_after=0*[1-9]", str(e)): raise
                if n == 3: raise RuntimeError("the board stopped answering while aiming (%s)" % e) from e

    def tune(s):
        """the board as this target needs it. The normal work leaves it on something else"""
        s.b.antenna(s.ant)
        for c in ("BANDWIDTH 40", "FREQ %d" % s.mid, "GAIN MANUAL %d" % s.gain): s.b.cmd(c)

    def look(s):
        """one panorama -> how high each piece of each tuning is and how high the quiet ones are, in dB; how full the fullest tuning is; the share of clipped samples.
        A converter that is too full takes just that share of its power from a signal that is like noise, as those of all targets are. So it is given back"""
        L = [(round(1000 * f), min(.9, n / 512 / LOOKS), pieces(c)) for f, n, c in s.pan(*s.args)]; X = {(j, k): v - s.shape[k] - s.zero[j] - 10 * math.log10(1 - n) for j, n, p in L for k, v in p.items()}
        return X, st.fmean(X[s.quiet, k] for k in s.still), max(fill(p) for *_, p in L), max(n for _, n, _ in L)

    def of(s, X, quiet):
        """what a signal adds to the quiet level in each tuning of the target, in units of the noise at the first gain"""
        return [(st.fmean(10 ** (X[j, k] / 10) for k in K) - 10 ** (quiet / 10)) / 10 ** (s.unit / 10) for j, K in s.parts.items()]

    def level(s):
        """one panorama -> of(), and whether the signal was too strong. When nearly all of the last ten looks were almost that, the gain goes a step down, and up again when there is room for it. Three of five were not enough: that is often only Wi-Fi"""
        X, quiet, full, clip = s.look(); s.seen.append(99 if clip > FULL else full); R = list(s.seen); s.hush.append(quiet); usual = st.median(s.hush); quiet = usual if quiet > usual + 3 else quiet      # a burst on the quiet tuning: with it the signal would seem to be gone
        if s.gain == s.first and (full < HIGH or not s.calm): s.calm.append(quiet); s.unit = st.median(s.calm)      # the very first look counts even if it is too full: without any, the unit would be another one
        v = s.of(X, quiet)
        if len(R) > 9 and sorted(R[-10:])[2] > HIGH: s.step(max((g for g in GAINS if g < s.gain), default=None))
        elif len(R) == 40 and sorted(R)[-5] < LOW: s.step(min((g for g in (*GAINS, s.most) if g > s.gain), default=None))
        return v, clip > FULL

    def step(s, g):
        """to another gain. That changes a signal by about as many dB as the numbers of the two differ. How many it really are is measured the first time that something stands out at both: five times back and forth, by the ten pieces that stand out most"""
        if not g: return
        to, D = lambda q: s.b.cmd("GAIN MANUAL %d" % q), []; more = lambda v, q: 10 * math.log10(10 ** (v / 10) - 10 ** (q / 10))      # what a signal adds to the quiet level q
        for _ in range(5 * ((s.gain, g) not in s.steps)):
            X, q, _, n = s.look(); to(g); Y, p, _, m = s.look(); to(s.gain)
            D += [more(X[i], q) - more(Y[i], p) for high, i in sorted((min(X[i] - q, Y[i] - p), i) for i in X)[-10:] if high > 4 and max(n, m) < .5]
        if len(D) > 9: s.steps[s.gain, g] = st.median(D); s.steps[g, s.gain] = -s.steps[s.gain, g]
        to(g); s.unit -= s.steps.get((s.gain, g), s.gain - g); s.gain = g; s.seen.clear(); s.hush.clear()

    def steady(s, V):
        """several of() -> how many dB the target stands above the noise. The median of each tuning by itself: a burst of Wi-Fi lifts one of them for a moment, and of the seven in a wide band that is nearly always the case for one"""
        return round(10 * math.log10(max(.1, 1 + st.fmean([st.median(v) for v in zip(*V)], map(len, s.parts.values())))), 1) + 0.0      # + 0.0: no -0.0

    def own(s):
        """the same with the antenna released: what the board hears by itself. None without a switch"""
        if not s.b.switch: return None
        s.b.antenna(2)
        try: return s.steady([s.of(*s.look()[:2]) for _ in range(5)])
        finally: s.b.antenna(s.ant)


class Aim:
    """what is aimed at now, and the pages that listen. offer(gnss) -> the list of targets; health() -> the last word of the receiver, or None. board: whether the target needs the board; usb: when a GPS module on USB was heard last"""
    def __init__(s, orders, offer, health): s.new, s.orders, s.offer, s.health = threading.Condition(), orders, offer, health; s.on = s.state = None; s.board, s.usb, s.gsv = False, -math.inf, -math.inf; s.offered, s.meters = {}, {}; s.values, s.events, s.n = collections.deque(), collections.deque(maxlen=50), 0; s.pages, s.alone, s.until = 0, 0.0, 0.0

    def list(s):
        """the targets, and always the one that is on, although the strongest band may be another one by now"""
        T, on = s.offer(time.monotonic() - s.usb < 30 or s.pins()), s.on; s.offered.update({t["id"]: t for t in T}); return T + [on] * bool(on and on["id"] not in [t["id"] for t in T])

    def pins(s): return bool((s.health() or {}).get("gps"))                # is there a GPS module on the pins of an ESP32-S3
    def tell(s, r): s.n += 1; s.events.append((s.n, r)); s.new.notify_all()
    def say(s, state, why=None): s.state = dict(t=round(time.time(), 2), id=s.on["id"], state=state, why=why); s.tell(s.state)

    def start(s, id):
        """the order of the page; None ends it. ValueError: a sentence why not"""
        if id is None: return s.end()
        s.list(); on = s.offered.get(id)                                  # also one that the page still shows, although a sweep has just found a stronger one
        if not on: raise ValueError("target: one of those in /api/aim, or null")
        board = on["kind"] != "gnss" or s.pins() and time.monotonic() - s.usb > 30
        if why := s.obstacle(board): raise ValueError(why)
        with s.new:
            now = time.monotonic(); s.until, s.alone = now + LONGEST, now
            if s.on and s.on["id"] == id: return
            if not s.state or s.state["id"] != id: s.values.clear()        # each target has a scale of its own
            s.on, s.board, s.since = on, board, now; s.say("starting"); threading.Thread(target=s.watch, args=(on,), daemon=True).start()

    def end(s, why=None, on=None):
        """why: a sentence, if nobody asked for it. on: only if this is still the target"""
        with s.new:
            if s.on and on in (None, s.on): s.say("ended", why); s.on, s.board = None, False

    def put(s, on, **v):
        """one value, if this is still the target"""
        with s.new:
            if s.on is not on: return
            if s.state["state"] == "starting": s.say("running")
            t = round(time.time(), 2); s.values.append(dict(t=t, id=on["id"], **v)); s.tell(s.values[-1])
            while s.values[0]["t"] < t - KEEP: s.values.popleft()

    def obstacle(s, board):
        """why nothing can be measured now, or None"""
        if s.orders.paused: return "The station is paused. Press Resume, then it can aim"
        if not board: return "The GPS module does not answer any more" if time.monotonic() - s.usb > 10 else None
        h = s.health() or {}; return {"no board": "There is no receiver: %s" % h.get("what"), "error": "The receiver cannot work now: %s" % h.get("what"), "stopped": "The receiver has stopped: %s" % h.get("what"), "cooling": "The board is %.0f degrees warm and has to cool down" % (h.get("die_temp_c") or 0)}.get(h.get("state"))

    def left(s):
        """s until it ends by itself, or None"""
        with s.new: return max(0, round((s.until if s.pages else min(s.until, s.alone + ALONE)) - time.monotonic())) if s.on else None

    def watch(s, on):
        """ends it when it is time. Not left to the thread that measures: that one may be waiting for the board, or gone"""
        while s.on is on:
            now = time.monotonic(); why = s.obstacle(s.board) or ("It ran for %d minutes. Start it again if you need longer" % (LONGEST // 60) if now > s.until else "No page was listening any more" if not s.pages and now > s.alone + ALONE else "The station did not get free within a minute. Try it again" if s.state["state"] == "starting" and now > s.since + PATIENCE else None)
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

    def measure(s, R):
        """with the board of the receiver R, until something else is the target -> what was done, for its log. A chip that measures without a pause gets warm, so its temperature is looked at every second"""
        on, b = s.on, R.b
        if not on: return "aiming was over before it began"
        t0 = time.monotonic(); radio = on["kind"] != "gnss"; m = s.meters.get(on["id"]); own = last = None; looks = sent = fresh = 0; L = collections.deque(); seen = news = slot = check = t0; lo, hi = bands.reach(b.chip)
        if radio and not (lo <= on["mhz"][1] + 1 and on["mhz"][0] - 1 <= hi): s.end("This board cannot tune to %s. It reaches from %d to %d MHz" % (on["name"], lo, hi), on)      # found by another board, less than a day ago
        elif radio and m and m.b is b: m.tune()
        elif radio:
            m = s.meters[on["id"]] = Meter(b, R.region, on, R.cfg["ANTENNA"])
            with s.new: s.values.clear()                                  # after a new connection its 0 may be another one
        while s.on is on and not R.stop.is_set():
            now = time.monotonic()
            if now >= check:
                warm = b.temp(); check = now + 1
                if warm >= R.hot: s.end("The board is %.0f degrees warm and has to cool down" % warm, on); break
            if now >= news:
                R.vital.update(die_temp_c=b.temp(), tx_audit=b.audit()); R.health("receiving", "aiming an antenna", **R.vital); news = now + 15      # not at what: pictures and a foreign page that may read get this text, too
                if radio: R.pulses(); own = m.own()                       # pulses: so that no second of a GPS module on the same board is missing in gnss.jsonl
            if radio:
                gain = m.gain; v, full = m.level(); now = time.monotonic(); looks += 1; fresh += 1
                if m.gain != gain: L.clear(); fresh = 0; continue         # what makes the gain change is a look that something disturbed, often Wi-Fi
                L.append((now, v, full))
                while L[0][0] < now - (WINDOW if len(L) > FEWEST else SLOW): L.popleft()
                if now >= slot and fresh >= FRESH: slot = max(slot + .1, now); sent += 1; s.put(on, db=m.steady(v for _, v, _ in L), own=own, clip=2 * sum(full for *_, full in L) > len(L))
                continue
            R.pulses(); crystal, S = R.said; cn0 = gps_clock.strengths(b)      # a GPS module on the pins of an ESP32-S3: its last second. cn0: how strong its satellites are. {}: not yet, or it hears none; None: a firmware from before, which does not say it
            if S and S[0][0] != last and (cn0 != {} or now > t0 + 4): (last, q), seen = S[0], now; sent += 1; s.put(on, valid=q["valid"], mode=q["mode"], used=q["used"], hdop=None, pps=bool(crystal), ppm=round(crystal.at(time.time())[0], 2) if crystal else None, sats=sorted(([k, n, (cn0 or {}).get(k, {}).get(n)] for k, v in q["prn"].items() for n in v), key=lambda x: -(x[2] or 0)))
            elif now > seen + 10: s.end("The GPS module does not answer any more", on)
            R.stop.wait(max(0, now + 1 - time.monotonic()))
        t = time.monotonic() - t0; return "aimed at %s for %.0f s: %d values" % (on["id"], t, sent) + (" from %d spectra, gain %d, quiet tuning %.1f MHz" % (looks, m.gain, m.quiet / 1000) if m else "")

    def module(s, q):
        """a second of a GPS module on USB, from the thread that reads it (gnss_pipe.py). Some modules say only every five seconds how strong the satellites are. The seconds between are left out: they would look like an antenna that does not move"""
        now = s.usb = time.monotonic(); on = s.on; s.gsv = now if q["gsv"] else s.gsv
        if on and on["kind"] == "gnss" and not s.board and (q["gsv"] or now > s.gsv + 10): s.put(on, valid=q["valid"], mode=q["mode"], used=q["used"], hdop=q["hdop"], pps=None, ppm=None, sats=sorted(([k, n, c] for k, v in q["prn"].items() for n, c in v.items()), key=lambda x: -x[2]))


def demo(aim, stop):
    """a thread for --demo. Nobody measures these values: they go up and down as if somebody turned an antenna, found a good place and lost it again. Satellites with invented numbers"""
    SKY = (("GP", 5, 46), ("GP", 12, 44), ("BD", 19, 43), ("GA", 27, 41), ("GP", 24, 40), ("GL", 3, 38), ("BD", 36, 36), ("GP", 29, 33), ("GA", 7, 31), ("GP", 15, 28), ("BD", 11, 25), ("GQ", 2, 22)); noise = random.Random(1).gauss; on = None
    while not stop.wait(.1):
        aim.usb = time.monotonic()                                        # there is a GPS module, and it needs no board
        if aim.on is not on: on, t0, k = aim.on, time.monotonic(), 0
        t = time.monotonic() - t0 if on else 0
        if t < 1.5: continue                                              # a real station needs about as long to begin
        turn = math.sin(t / 3.1) * math.cos(t / 11) + .35 * math.sin(t / 1.3)      # -1.35 to 1.35: the wrong way, the right way
        if on["kind"] == "gnss":
            if t < 1.5 + k: continue
            k += 1; S = [(l, n, round(c - 9 + 7 * turn + noise(0, 1))) for l, n, c in SKY]; S = sorted((q for q in S if q[2] > 11), key=lambda q: -q[2]); used = sum(q[2] > 24 for q in S); fix = used > 3
            aim.put(on, valid=int(fix), mode=3 if fix else 1, used=used * fix, hdop=round(.6 + 6 / used, 1) if fix else None, pps=fix, ppm=round(-1.23 + noise(0, .01), 2) if fix else None, sats=S)
        else:
            low, span = dict(masts=(13, 9), mast=(9, 8), satellite=(1.2, 1.1), siriusxm=(3.5, 2.5))[on["kind"]]; v = max(-.3, low + span * turn) + noise(0, .15); aim.put(on, db=round(v, 1), own=round(.4 + .1 * math.sin(t // 15), 1), clip=v > 23)
