#!/usr/bin/env python3
"""test_attribution_cal.py: the crystal correction that follows LTE towers, and what it adds to the question who sent a decode.

No board, no compiled decoder, no network. Time, a crystal, towers and satellites are numbers in here, and receiver.py runs its normal rounds on them. The stand-in for c6_band_det answers as the real one
did on samples/lte_2140.bin: it tells the right error if that is within 1.5 ppm of the value it is given, or within 2 if it is asked to look that far. Further away there is none.
The one for c6_live_det sees 10.4 kHz to both sides, like the real one.
Exit code 0 only if all holds. Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import concurrent.futures, json, math, os, pathlib, random, struct, sys, tempfile, threading, time, types, unittest.mock
R = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R / "observatory"))
import attribution as A, federation, member_sender, receiver, server as page, settings
bad = []; US = receiver.SEARCH["US"]; LTE = [lo for lo in US if not 2500 < lo < 2612]; HOUR = 3600      # LTE: without Band 41, where it has no uplink of its own and is not decoded
STATIC = "4G-calibrated frequency stays near 0 Hz with <15 Hz/s drift: static ground tower likely"; UNMOVED = "number and time fit; no motion seen yet, so a ground station is not excluded"


def check(what, ok): print("PASS" if ok else "FAIL", what); ok or bad.append(what)


class World:
    """what is outside of receiver.py. ppm: error of the crystal. towers: {tuning: sigma of the MIB}, 2 MHz above the tuning or at the frequency at. craft(time): [(number, Hz that are left of its Doppler, Hz/s)]
    loud: {tuning: {gain: clipped values per sample}}, 0 where it says nothing. Above 0.1 no MIB decodes. drift: ppm per s, by which the crystal changes from now on. gps: until when the pulses of a GPS module come, None: there is none
    weak: {tuning: sigma of its synchronisation signal in less than 200 snapshots}, which are too few for the MIB of this tower
    rough: {tuning: (sigma of its MIB, ppm by which its value is off)} in less than 200 snapshots
    number: of the chip, if the board is plugged in with the chip's own USB"""
    number = None
    def __init__(s, ppm, towers=(), craft=lambda t: (), chip="esp32c6", at=None, loud=(), drift=0.0, gps=None, weak=(), rough=()): s.rough, s.drift, s.gps, s.loud, s.heard, s.gains, s.errors, s.weak = dict(rough), drift, gps, dict(loud), 0.0, [], [], dict(weak); s.ppm, s.towers, s.craft, s.chip, s.at, s.temp, s.now, s.looks, s.log, s.sib1 = ppm, dict(towers), craft, chip, at, 41.5, time.time(), [], [], []; s.t0 = s.now
    def time(s): return s.now                                              # receiver.py asks this for the time, not the computer
    def monotonic(s): return s.now
    def tried(s): return [lo for n, lo in s.looks if n == 60]              # tunings of calibrate(), the only one that records 60 snapshots
    def of(s, kind): return [r for r in s.log if r["type"] == kind]
    def error(s): return s.ppm + s.drift * (s.now - s.t0)                  # of the crystal, now
    def board(s, t): t -= s.t0; return t + 1e-6 * (s.ppm + s.drift * t / 2) * t      # the time t on this crystal, which began at t0

    def pulses(s, n):
        """the answer of the firmware to PPS: a pulse at every full second"""
        z = math.floor(min(s.now, s.gps)); P = range(max(math.ceil(s.t0), z - n + 1), z + 1)
        return ["PPS hz=80000000 edges=%d now_us=%d good=99 sats=GP05,BD11" % (len(P), s.board(s.now) * 1e6)] + ["E %d %d" % (round(s.board(k) * 80e6) % 2 ** 32, s.board(k) * 1e6 + 3) for k in P] + ["S %d 1 3 9 3" % (s.board(k + .4) * 1e6) for k in P if k + .4 < s.now] + ["PPSEND"]

    def tool(s, name, *a, **k):
        if name == "c6_live_det":
            C = [(n, round(hz + 1992.5 * (float(a[1]) - s.error())), round(rate - 1992.5 * s.drift)) for n, hz, rate in s.craft(s.now)]
            return dict(utc0=None, span_s=16.0, cells=[dict(number=n, pci=n % 504, mib_sigma=20.0, pbch=40, sss_sigma=20.0, crs_z=90.0, doppler_hz=hz, drift_hz_s=rate, delay_us=1.0, frame_number=1, rb=25, ports=1, utc_of_frame=s.now, utc_of_doppler=s.now, sib1_hex="x", dci_1a_confirmed=True, sib2_hex=None, sib3_hex=None) for n, hz, rate in C if abs(hz) <= 10400])
        if a[0] == "ble": return dict(channel=a[3], listen_ms=80.0, sync=0, crc_ok=0, types={}, companies=[], services=[])
        if name == "tower_sib1": return dict(cells=[dict(fc_mhz=2142.0, pci=150, plmns=["001-01"], tac=1, cell_id_hex="0x0109207", enb_id=4242, raw_hex=h) for h in (s.sib1.pop(0) if s.sib1 else ())])
        if name != "c6_band_det" or a[2] not in s.towers: return dict(pss_top=[[a[2], 5.0]], cells=[])
        s.errors += [a[3]] * isinstance(a[3], int)                         # whole numbers: calibrate() tries them
        if s.heard > .1: return dict(pss_top=[[a[2] + 2.0, 41.0]], cells=[])
        q, fc = float(a[3]), s.at or a[2] + 2.0; k = min((0, -1, 1), key=lambda k: abs(q - s.error() - k * 1e5 / fc)); x = s.error() + k * 1e5 / fc; fc += k / 10      # towers stand every 100 kHz: that far off, one looks like its neighbour, with a weaker MIB
        off = max(0, abs(q - x) - (a[4] if a[4:] else 1.5)); short = s.looks[-1][0] < 200; weak = short and s.weak.get(a[2]); mib, wrong = short and s.rough.get(a[2]) or (s.towers[a[2]], 0.0); return dict(pss_top=[[fc, (weak or (360 if k else 300)) / (1 + 3 * off)]], cells=[] if off or weak or not mib else [lte(x + wrong, round(mib * (.45 if k else 1), 1), fc)])


def lte(ppm, sigma=38.0, fc=2142.0, tier="MIB"): return dict(fc_mhz=fc, pci=150, tier=tier, mib_sigma=sigma, snr_db=9.0, bw_mhz=10, clock_ppm=round(ppm, 1))


class Board:
    mhz, switch, fsid = 160, True, "synthetic"
    def __init__(s, w): s.w, s.chip, s.number, s.p, s.lo, s.gain = w, w.chip, w.number, s, 0, 0
    def close(s): pass
    def antenna(s, n): pass
    def temp(s): return s.w.temp
    def audit(s): return dict(rx_only=True, boot_cal_tones=57, after_boot_blocked=0)
    def cmd(s, c):
        s.lo = int(c.split()[1]) if c.startswith("FREQ") else s.lo; s.gain = int(c.split()[2]) if c.startswith("GAIN") else s.gain
        if c.startswith("PPS"):
            if s.w.gps is None: raise RuntimeError(c + ": ERR command")      # firmware from before
            s.lines = s.w.pulses(int(c.split()[1])); return s.line()
    def line(s): return s.lines.pop(0)
    def burst(s, f, frames, timing=None, enough=None):
        """one snapshot every 40 ms: headers as the firmware sends them, without the samples"""
        s.w.looks.append((frames, s.lo)); s.w.gains.append((frames, s.lo, s.gain)); s.w.heard = s.w.loud.get(s.lo, {}).get(s.gain, 0.0)
        for n in range(1, frames + 1):
            s.w.now += .04; b = receiver.HDR.pack(0x31425346, 0, round((s.w.now - s.w.t0 + 1e4) * 160e6), 0, 163840, 0, 16380, s.lo, 6, 4, 0, s.gain, 0, 0, int(16380 * s.w.heard), 0) + bytes(4); f.write(b"F" + struct.pack("<Id", len(b) + 8, s.w.now) + b)
            if enough and enough(): break
        return n


class Now:
    """instead of a thread: a decoder is done as soon as it is started, because time stands still meanwhile"""
    def submit(s, work, *a, **k):
        q = concurrent.futures.Future()
        try: q.set_result(work(*a, **k))
        except Exception as e: q.set_exception(e)
        return q


class Stop(threading.Event):
    def wait(s, timeout=None): return s.is_set()                           # nobody has to wait in here


def station(w, d, **env): pathlib.Path(d).mkdir(exist_ok=True); r = receiver.Receiver(settings.load({"DATA_DIR": str(d), **env}, root=pathlib.Path(d)), w.log.append, stop=Stop()); r.pool = Now(); return r
def go(r, w, rounds=1, later=0): w.now += later; receiver.time, receiver.tool, receiver.Board = w, w.tool, lambda port: Board(w); r.run(r.k + rounds); return r
def kept(r): f = r.dir / "clock.json"; return json.loads(f.read_text()) if f.exists() else None
def cal(r, *k): c = r.cal(); return tuple(c["cal_" + q] for q in k)


def receiving(d):
    """1. receiver.py: where the correction comes from"""
    everywhere = {lo: 38.0 for lo in US}
    w = World(5.8, craft=lambda t: [(7, 900, 40)]); r = go(station(w, d / "a"), w, 2); H = w.of("health")
    check("no tower in reach: after one search of all 18 tunings where LTE can be decoded 0 ppm is assumed as ever, and the rounds go on", w.tried() == LTE and len(LTE) == 18 and (r.ppm, r.clock) == (0.0, "assumed, no tower found") and len(w.of("sat_dwell")) == 2 and kept(r) is None and cal(r, "source", "age_s", "tower_mib", "tower_ppm") == ("uncalibrated", None, None, None))
    w.looks.clear(); w.log.clear(); go(r, w, 3); none = w.tried(); each = []
    for _ in range(10): w.looks.clear(); go(r, w, 1, later=1801); each.append(w.tried())
    check("it is looked for again, but satellites hardly wait: 3 tunings every 30 minutes, and all of them get their turn", none == [] and {len(q) for q in each} == {3} and set(sum(each[:6], [])) == set(LTE) == set(sum(each, [])) and len(w.of("sat_dwell")) == 13)
    check("control: 5.8 ppm off, a satellite with 900 Hz is outside of the search", not w.of("sat_detection")); w.towers = {2140: 38.0}; r.homes.clear(); go(r, w, 60)
    check("control: at this error the normal looks alone never decode a tower", any(lo == 2140 for n, lo in w.looks if n == 170) and r.source == "uncalibrated")
    n = 0
    while r.source == "uncalibrated" and n < 10: go(r, w, 1, later=1801); n += 1
    D = w.of("sat_detection"); check("a tower appears: the next searches find it with the error unknown, and the satellite is there", n <= 10 and r.ppm == 5.8 and D and D[-1]["doppler_hz"] == 900 and r.clock.startswith("measured 20"))
    check("the old fields stay, the new ones come with every decode and every health record", D[-1]["clock_ppm"] == 5.8 and D[-1]["clock"] == r.clock and all(D[-1][k] == v for k, v in dict(cal_source="4g-tower", cal_tower_mib=38.0, cal_tower_ppm=5.8).items()) and 0 <= D[-1]["cal_age_s"] < 60 and all({"clock", "clock_ppm", "cal_source", "cal_age_s", "cal_tower_mib"} <= set(h) for h in w.of("health")) and bool(json.dumps(w.log, allow_nan=False)))
    check("only the first start says calibrating: any other state than receiving and idle ends a window of the public report", {h["state"] for h in H} == {"calibrating", "receiving", "idle"} and {h["state"] for h in w.of("health")} == {"receiving", "idle"})
    w = World(28.0, {1960: 38.0}, chip="esp32s3"); r = go(station(w, d / "s3"), w); check("ESP32-S3, 28 ppm off", r.ppm == 28.0 and w.tried() == US[:3] and kept(r)["ppm"] == 28.0)
    w = World(3.6, {1936: 38.0}); r = go(station(w, d / "sweep"), w); w.looks.clear(); go(r, w, 2 * len(US)); L = [lo for n, lo in w.looks if n == 170]
    check("a tower is known: every other look goes to it, and the rest still reach all tunings", L.count(1936) == len(US) + 1 and set(L) == set(US))

    check("a known tower that decodes keeps the search away", w.tried() == [])

    w = World(3.6, {1936: 38.0}); r = go(station(w, d / "near"), w); check("ESP32-C6 with an ordinary crystal: errors beyond 12 ppm are not even tried", r.ppm == 3.6 and max(map(abs, w.errors)) <= 12)
    for i, ppm in enumerate((20.7, -31.0)): w = World(ppm, {1936: 38.0}); r = go(station(w, d / ("far%d" % i)), w); check("ESP32-C6, %+.1f ppm off: found in the same recording" % ppm, r.ppm == ppm and w.tried() == [1936])
    w = World(-31.4, {2646: 38.0}); r = go(station(w, d / "twin"), w); check("-31.4 ppm at 2648 MHz looks like +6.4, a neighbour 100 kHz away: the stronger MIB decides", r.ppm == -31.4 and w.tried()[-1] == 2646)
    w = World(6.4, {2646: 38.0}); r = go(station(w, d / "twin2"), w); check("control: +6.4 ppm there stays +6.4", r.ppm == 6.4)
    # Retry with a 22-sigma tower at -30 ppm on 2648 MHz: the 100 kHz twin at +7.76 ppm has higher PSS but MIB < CAL_SIGMA and must not mask the wider +/-40 ppm pass
    w = World(-30.0, {2646: 22.0}); r = station(w, d / "twin_retry"); r.ppm, r.source, r.cal_t, r.clock, r.homes = 0.0, "cached-4g", 0.0, "measured 2026-01-01", [2646]; go(r, w)
    check("retry +/-40 ppm search is not masked by a stronger failed PSS peak (100 kHz twin)", r.ppm == -30.0 and r.source == "4g-tower")
    P = []
    for sigma in (14.0, 0):
        w = World(25.0, {1936: sigma}, chip="esp32s3", rough={1936: (8.3, .4)}); r = go(station(w, d / ("rough%d" % sigma)), w); P.append((r.ppm, w.looks[:2]))
    check("a tower that is only just readable in the first look: the longer one follows, and its value counts, because the first is not exact. If the longer one shows nothing, the first has to do", P == [(q, [(60, 1936), (200, 1936)]) for q in (25.0, 25.4)])
    w = World(25.0, {1948: 14.0, 1960: 38.0}, chip="esp32s3", weak={1948: 15.0}); r = go(station(w, d / "weak"), w)
    check("a tower whose MIB takes more than 60 snapshots, but whose synchronisation signal is there: 200 follow at once, and first of all the error at which that was strongest", r.ppm == 25.0 and w.looks[:3] == [(60, 1936), (60, 1948), (200, 1948)] and w.tried() == US[:2] and w.errors[21:] == [24, -26])      # and once 100 kHz away
    w = World(25.0, {1960: 38.0}, chip="esp32s3"); r = station(w, d / "aim"); A = r.aim = types.SimpleNamespace(board=False, measure=lambda q: (w.looks.append(("aim", 0)), setattr(A, "board", False)))
    r.emit = lambda q: (w.log.append(q), setattr(A, "board", "1960" in str(q.get("what")) and ("aim", 0) not in w.looks)); go(r, w); check("somebody aims in the middle of the first start: the board is free before the next error is tried, and then the search goes on with the same tuning, not from the beginning", r.ppm == 25.0 and w.tried() == [1936, 1948, 1960, 1960] and w.looks.index(("aim", 0)) == 3 and w.errors.count(0) == 1)
    # USB disconnect where port.close() itself raises OSError must not kill Receiver.run()
    err_seen = []; end_disc = threading.Event()
    class _BrokenClose:
        chip, mhz, switch, fsid = "esp32c6", 160, False, "FSID chip=esp32c6"
        class _P:
            def close(self): raise OSError("usb unplugged")
        p = _P()
        def audit(self): return dict(rx_only=1, boot_cal_tones=57, after_boot_blocked=0)
        def temp(self): raise OSError("io error")
        def antenna(self, n): pass
    orig_board = receiver.Board; disc_calls = [0]
    def _mk_board(_port):
        disc_calls[0] += 1
        if disc_calls[0] >= 2: end_disc.set(); raise OSError("stop")
        return _BrokenClose()
    receiver.Board = _mk_board
    try:
        rd = receiver.Receiver(settings.load({"DATA_DIR": str(d / "disc")}, root=d), err_seen.append, stop=end_disc)
        end_disc.wait = lambda _t=None: end_disc.is_set()
        rd.run()
    finally: receiver.Board = orig_board
    check("USB disconnect with failing port.close() retries instead of crashing the receiver thread", disc_calls[0] == 2 and any(r.get("state") == "no board" for r in err_seen))

    over = {75: .8, 60: .3}; w = World(0.4, {1936: 38.0}, loud={1936: over}); r = go(station(w, d / "loud"), w); G = [(n, g) for n, lo, g in w.gains if lo == 1936]
    check("a tower that overloads the receiver: short looks find the gain, and it is recorded again. In the search for the crystal error", r.ppm == 0.4 and G[:4] == [(60, 75), (12, 60), (12, 45), (60, 45)])
    check("and in a normal look, which decodes it", G[4:] == [(170, 75), (12, 60), (12, 45), (170, 45)] and [c["tier"] for c in w.of("cell")] == ["MIB"])
    check("satellites are always recorded with the full gain", {g for n, lo, g in w.gains if lo == r.lo} == {75})
    w = World(0.4, {1936: 38.0}, loud={1936: {75: .8, 60: .5, 45: .15, 30: .3}}); r = go(station(w, d / "deaf"), w); check("none of the gains is good: the one that clips least is used, and the rounds go on", [g for n, lo, g in w.gains if (n, lo) == (60, 1936)][:2] == [75, 45] and len(w.of("sat_dwell")) == 1)
    w = World(0.4, {1936: 38.0}, loud={1936: {75: .05}}); r = go(station(w, d / "ok"), w); check("control: 5 clipped values in 100 samples, a little more than ordinary towers give on an S3, are fine. One recording, nothing extra", [(n, g) for n, lo, g in w.gains if lo == 1936] == [(60, 75), (170, 75)])

    w = World(0.4); r = go(station(w, d / "b"), w); w.towers = everywhere; w.looks.clear(); old = os.umask(0)
    try: go(r, w)
    finally: os.umask(old)
    f = r.dir / "clock.json"
    check("not calibrated, and a normal look decodes a strong tower: its value is used and kept, readable for this user only", r.ppm == 0.4 and cal(r, "source") == ("4g-tower",) and w.tried() == [] and {k: kept(r)[k] for k in ("ppm", "mib_sigma", "die_temp_c")} == dict(ppm=0.4, mib_sigma=38.0, die_temp_c=41.5) and (sys.platform == "win32" or f.stat().st_mode & 0o777 == 0o600) and [p.name for p in r.dir.iterdir()] == ["clock.json"])
    go(r, w, 4); w.ppm = 0.7; go(r, w, 6, later=5 * HOUR); check("it warms up by 0.3 ppm: the value stays, for the sake of Doppler, but is confirmed; the towers' own value is told", r.ppm == 0.4 and cal(r, "tower_ppm") == (0.7,) and cal(r, "age_s")[0] < 60 and kept(r)["ppm"] == 0.4 and receiver.epoch(kept(r)["measured_utc"]) > w.now - 60)
    w.ppm = 1.0; go(r, w, 1); one = r.ppm; w.ppm = 0.7; go(r, w, 4); w.ppm = 0.9; go(r, w, 2); two = r.ppm
    with open(f) as h: go(r, w); check("0.5 ppm away: it takes the median of five, not a single look. Whoever has the old file open still reads all of it: it is replaced, not written over", (one, two, r.ppm) == (0.4, 0.4, 0.9) and kept(r)["ppm"] == 0.9 and json.load(h)["ppm"] == 0.4 and w.tried() == [])
    w.ppm = 3.6; go(r, w, 3); lost = r.ppm; go(r, w, 1, later=7 * HOUR); check("a jump that the normal looks cannot follow: found again when the value is 6 hours old, first where the cells are", lost == 0.9 and r.ppm == 3.6 and len(w.tried()) == 1)
    w.ppm = 4.1; go(r, w, 3); check("0.5 ppm is enough, also where 4.1 - 3.6 is less than that to a computer", 4.1 - 3.6 < 0.5 and r.ppm == 4.1)

    w = World(1.0); r = go(station(w, d / "c"), w); was = r.ppm, r.clock, r.source; nan, inf = float("nan"), float("inf")
    for c in (lte(1.0, 11.9), lte(1.0, nan), {**lte(1.0), "clock_ppm": nan}, {**lte(1.0), "clock_ppm": inf}, lte(60.1), lte(-61.0), lte(1.0, tier="SYNC"), lte(1.0, fc=1992.5)): r.follow([c])
    same = (r.ppm, r.clock, r.source) == was and r.towers == [] and kept(r) is None; r.follow([lte(1.0, 12.0), lte(60.1)]); check("control: weak, not a number, more than 60 ppm, no MIB, or on the satellite frequency: not used. The next good one is", same and r.ppm == 1.0)
    w = World(-0.6, {2116: 90.0}, at=2112.5); r = go(station(w, d / "sat", REGION="EU", SAT_FREQ_MHZ="2112.55"), w, 30); check("control: a satellite whose frequency lies in a cellular band does not become the clock", r.source == "uncalibrated" and r.ppm == 0.0)

    w = World(1.4, everywhere); r = go(station(w, d / "m", CLOCK_PPM="1.0"), w, 5); w.temp = 51.5; go(r, w, 3, later=30 * HOUR); check("control: CLOCK_PPM is never changed, whatever towers say, and nothing is searched or kept", (r.ppm, r.clock) == (1.0, "set by CLOCK_PPM") and cal(r, "source", "age_s") == ("manual", None) and w.tried() == [] and kept(r) is None)

    def warming(name, gps, chip="esp32s3", **env):
        """three rounds, a minute after a start from which the crystal drifts by 24 ppb/s, as measured on an ESP32-S3 that warmed up. The satellite has 900 Hz and does not drift. -> world, receiver, what is said of the satellite"""
        w = World(28.1, everywhere, lambda t: [(7, 900, 0)], chip, drift=-.024, gps=gps); w.now += 60; r = go(station(w, d / name, **env), w, 3); return w, r, [(q["doppler_hz"], q["drift_hz_s"]) for q in w.of("sat_detection")]
    w, r, S = warming("gps", math.inf); check("an ESP32-S3 with a GPS module: the pulses follow the crystal, Doppler and drift come out right, no tower is asked, and the satellites of the module are told", len(S) == 3 and all(abs(hz - 900) <= 2 and rate == 0 for hz, rate in S) and w.tried() == [] and cal(r, "source", "tower_ppm") == ("gps-1pps", None) and abs(r.ppm - w.error()) < .002 and w.of("health")[0]["gps"] == dict(valid=True, used=9, heard=dict(GPS=[5], BeiDou=[11])))
    f = r.dir / "gnss.jsonl"; L = [json.loads(l) for l in open(f)]; T = [l.pop("h") for l in L]; check("every second of the module once in gnss.jsonl, for a station that shares, also across long recordings", len(L) > 90 and all(abs(b - a - 1) < .03 for a, b in zip(T, T[1:])) and 0 < w.now - T[-1] < 15 and all(l == dict(valid=1, mode=3, used=9, prn=dict(GP=[5], BD=[11])) for l in L) and (sys.platform == "win32" or f.stat().st_mode & 0o777 == 0o600))
    receiver.gps_clock.keep(f, [dict(h=i, valid=0) for i in range(60000)]); q = f.read_text().splitlines(); check("after some hours only the last half hour of it stays", [json.loads(q[i])["h"] for i in (0, -1)] == [58200, 59999] and len(q) == 1800 and (sys.platform == "win32" or f.stat().st_mode & 0o777 == 0o600) and sorted(p.name for p in r.dir.iterdir()) == ["clock.json", "gnss.jsonl"])
    check("control: without the module the same crystal makes a drift of 48 Hz/s out of nothing", {rate for _, rate in warming("no_gps", None)[2]} == {48})
    c, m = warming("gps_c6", math.inf, "esp32c6"), warming("gps_manual", math.inf, CLOCK_PPM="28.0"); check("control: a C6 is not asked for pulses, and CLOCK_PPM comes before them", c[1].source == "4g-tower" and not any("gps" in h for h in c[0].of("health")) and (m[1].ppm, m[1].source) == (28.0, "manual") and kept(m[1]) is None)
    class Unplugged(Board):
        """while its first recording was being decoded"""
        asked = 0
        def cmd(s, c):
            s.asked += c.startswith("PPS")
            if s.asked > 2: raise OSError("unplugged")
            return super().cmd(c)
    u = World(27.0, everywhere, lambda t: [(7, 900, 0)], "esp32s3", gps=math.inf); u.now += 60; v = station(u, d / "unplugged"); receiver.time, receiver.tool, receiver.Board = u, u.tool, lambda port: Unplugged(u)
    try: v.run(1); error = None
    except OSError as e: error = str(e)
    check("the board is unplugged before it has told its last pulses: what was found is reported first", error == "unplugged" and [abs(q["doppler_hz"] - 900) <= 2 for q in u.of("sat_detection")] == [True])
    w.ppm, w.drift = 27.0, 0.0; go(r, w); w.gps = w.now; go(r, w, 3, later=60); q = r.ppm, r.source, cal(r, "age_s")[0] >= 60, kept(r)["source"], station(w, d / "gps").source; w.ppm = 27.8; go(r, w, 16)
    check("the pulses stop: their last value goes on, also after a restart, until towers say that it is 0.5 ppm off", q == (27.0, "gps-1pps", True, "gps-1pps", "cached-gps") and (r.source, "source" in kept(r)) == ("4g-tower", False) and abs(r.ppm - 27.8) < .5)

    def cached(name, text, ppm=2.5, towers=(), **k): (d / name).mkdir(); (d / name / "clock.json").write_text(text); w = World(ppm, towers); w.temp = k.get("temp", 41.5); r = station(w, d / name); s = r.cal()["cal_source"]; return go(r, w), w, s
    at = lambda h, **k: json.dumps(dict(ppm=2.5, measured_utc=receiver.utc(time.time() - h * HOUR), mib_sigma=50.7, **k))
    r, w, s = cached("d1", at(1)); check("clock.json without a temperature, as old versions wrote it, an hour old: used at once", s == "cached-4g" == r.source and r.ppm == 2.5 and w.tried() == [] and 3600 <= cal(r, "age_s")[0] < 3700 and cal(r, "tower_mib") == (50.7,))
    r, w, s = cached("d2", at(7)); check("7 hours old and no tower: 3 tunings, then the rounds go on with it", (r.source, r.ppm, len(w.tried())) == ("cached-4g", 2.5, 3) and len(w.of("sat_dwell")) == 1)
    r, w, s = cached("d3", at(7), 5.0, everywhere); check("7 hours old and a tower: measured before the first satellites", (r.source, r.ppm, w.tried(), w.looks[0][0]) == ("4g-tower", 5.0, US[:1], 60))
    r, w, _ = cached("d3w", at(7), 5.0, {lo: 11.9 for lo in US}); check("a retry needs a MIB of 12 sigma: 11.9 keeps the value it has, 12.0 changes it", (r.source, r.ppm, kept(r)["ppm"]) == ("cached-4g", 2.5, 2.5) and cached("d3s", at(7), 5.0, {lo: 12.0 for lo in US})[0].ppm == 5.0)
    r, w, s = cached("d4", at(1, die_temp_c=31.5)); q = cached("d5", at(1, die_temp_c=31.6))[1]; check("the chip is 10 degrees warmer than then: the same. 9.9: not", len(w.tried()) == 3 and q.tried() == [])
    r, w, s = cached("cold", at(1, die_temp_c=41.5), 4.6, everywhere); go(r, w, 4); early = w.tried(); go(r, w, 3)
    check("2.1 ppm away after an hour, at nearly the same temperature, where normal looks decode nothing: looked for again after six of them, and close to the old value first", early == [] and (r.source, r.ppm, len(w.tried())) == ("4g-tower", 4.6, 1) and all(abs(q - 2.5) <= 9 for q in w.errors))
    r, w, s = cached("quiet", at(1, die_temp_c=41.5)); go(r, w, 19); n = len(w.tried()); go(r, w, 1, later=1801); check("control: no tower in reach. 3 tunings, not again before 30 minutes, and the value stays", n == 3 and len(w.tried()) == 6 and (r.source, r.ppm) == ("cached-4g", 2.5))
    r, w, s = cached("d6", '{"ppm": 2.5}'); check("a file without a time counts as old, not as new", s == "cached-4g" and len(w.tried()) == 3 and cal(r, "age_s")[0] > receiver.CAL_AGE)
    check("control: a damaged file or an impossible value is not used", all(s == "uncalibrated" and w.tried() == LTE for _, w, s in (cached("e%d" % i, t) for i, t in enumerate(('{"ppm": NaN}', '{"ppm": 612.0}', '{"ppm"', "[]", '{"ppm": null}')))))

    boards(d, everywhere, cached, at)
    r, w, s = cached("f", at(7)); m = member(d, w); r.emit = lambda q: (w.log.append(q), m.observe(q)); go(r, w); n = len(m.windows); w.looks.clear(); go(r, w, 1, later=1801); check("a search in between leaves the windows of the public report alone", n == 1 and len(w.tried()) == 3 and len(m.windows) == 2); m.observe(dict(type="health", state="calibrating", ts_utc=receiver.utc(w.now))); check("control: the state of the first start would have emptied them", not m.windows)
    # member_sender: non-finite external_excess_db ignored (no OverflowError), and opt-out clears self.blocks
    st_ms = threading.Event(); st_ms.set()
    ms = member_sender.Sender(d / "no_key", "FM18", st_ms); ms.enabled_file, ms.first_full, ms.chip, ms.health = True, 0, "esp32c6", "receiving"
    b0 = 100 * member_sender.BLOCK
    for i in range(12):
        ts = receiver.utc((b0 + i) * member_sender.SLOT + 5)
        ms.observe(dict(type="sat_dwell", ts_utc=ts))
        ms.observe(dict(type="band", band="1930-1990", external_excess_db=float("inf"), ts_utc=ts))
        ms.observe(dict(type="band", band="1930-1990", external_excess_db=float("nan"), ts_utc=ts))
    ms.accepted_slot = (b0 + 24) - 1; rep_ms = ms.report(b0 + 24, 1, 0, {}, (b0 + 25) * member_sender.SLOT)
    check("member_sender ignores non-finite external_excess_db without OverflowError", rep_ms["ant_db"] is None and bool(json.dumps(rep_ms, allow_nan=False)))
    ms.observe(dict(type="sat_dwell", ts_utc=receiver.utc((b0 + 25) * member_sender.SLOT + 5)))
    ms_stop = threading.Event(); ms.stop = ms_stop; orig_wait_ms = ms_stop.wait; ms_ticks = [0]
    def _one_tick(_t=None):
        ms_ticks[0] += 1
        return ms_ticks[0] > 1
    ms_stop.wait = _one_tick; ms.run(); ms_stop.wait = orig_wait_ms
    check("member_sender clears accumulated 4 h blocks on opt-out / missing credential", ms.blocks == {} and ms.windows == {})
    seen = []; r.emit = lambda q: (seen.append(q.get("state")), setattr(r.orders, "paused", "crystal" in str(q.get("what")) and "paused" not in seen)); w.looks.clear(); go(r, w, 1, later=1801); T = w.tried(); check("paused in the middle of a search: the port is freed, the value stays, and afterwards the search goes on with the same tuning, not 30 minutes later with others", "paused" in seen and len(T) == 4 and T[0] == T[1] and len(set(T)) == 3 and r.ppm == 2.5 and [q for q in seen if q][-1] == "idle")


def boards(d, everywhere, cached, at):
    """1a. receiver.py: the correction belongs to one board. A board is (chip, number of the chip or None, ppm). The numbers are invented; None: behind a bridge, which does not tell it"""
    N1, N2 = (":".join("%02X" % q for q in (2, 0, 0, 0, 0, n)) for n in (171, 172)); C6, S3, ONE, TWO = ("esp32c6", None, -30.9), ("esp32s3", None, 25.0), ("esp32c6", N1, -30.9), ("esp32c6", N2, -27.9); n = [0]; E = []
    def plug(r, w, board, running): w.chip, w.number, w.ppm = board; w.looks.clear(); w.log.clear(); return go(r if running else station(w, r.dir), w, later=60)
    def swap(running, *B):
        """one board after the other, with a satellite there all the time. running: the program goes on meanwhile, otherwise it starts again -> what the last one got: its correction, searches for a tower, Doppler; and receiver and world"""
        n[0] += 1; w = World(0, everywhere, lambda t: [(7, 900, 40)]); r = station(w, d / ("swap%d" % n[0])); E.append(w.log)
        for b in B: r = plug(r, w, b, running)
        return (r.ppm, len(w.tried()), [q["doppler_hz"] for q in w.of("sat_detection")]), r, w
    each = lambda *B: [swap(running, *B)[0] for running in (False, True)]
    check("an ESP32-S3 instead of the ESP32-C6, after a restart and while the program runs: its own crystal is measured before the first satellite", each(C6, S3) == [(25.0, 1, [900])] * 2)
    check("and back again", each(C6, S3, C6) == [(-30.9, 1, [900])] * 2)
    check("two boards with the same chip, 3 ppm apart: the number of the chip tells them apart. Without this the satellite is there, 6 kHz beside its Doppler", each(ONE, TWO) == [(-27.9, 1, [900])] * 2)
    check("control: the same board again. Its value is used at once and nothing is searched, whether the computer knows the number of the chip each time, never, or only once", all(each(a, b) == [(-30.9, 0, [900])] * 2 for a, b in ((ONE, ONE), (C6, C6), (ONE, C6), (C6, ONE))))
    check("control, and the limit: two boards with the same chip behind bridges look the same, as before", each(C6, (*C6[:2], -27.9)) == [(-30.9, 0, [-5078])] * 2)
    check("the number is known, then not, then it is another one: still another board", each(ONE, C6, TWO) == [(-27.9, 1, [900])] * 2)

    for running in (False, True):
        _, r, w = swap(running, C6); w.towers = {}; r = plug(r, w, S3, running); none = r.ppm, r.source, kept(r)["ppm"]; r = plug(r, w, C6, running)
        check("no tower in reach, %s: the other board gets 0 ppm as if it were the first one, and the first one its own value again" % ("running" if running else "restarted"), none == (0.0, "uncalibrated", -30.9) and (r.ppm, cal(r, "source"), w.tried()) == (-30.9, ("cached-4g",), []))
    r = swap(True, ONE)[1]; q = kept(r); check("clock.json says which board it was: the chip, and four digits made from its number. The number itself is an address, and is kept nowhere", q.get("chip") == "esp32c6" and len(q.get("board", "")) == 4 and all(c in "0123456789abcdef" for c in q["board"]) and q["board"] != kept(swap(True, TWO)[1])["board"] and "board" not in kept(swap(True, C6)[1]))
    check("and none of it is in any record", len(E) > 20 and not any(x in json.dumps(L) for L in E for x in (N1, N2, N1[:8], '"%s"' % q.get("board"), '"board"')))

    old = cached("old", at(1), 2.5, everywhere); was = old[2], old[0].ppm, old[1].tried(); q = kept(old[0]); old[1].ppm = 9.0; r = plug(old[0], old[1], ("esp32s3", None, 9.0), False)
    check("clock.json as versions before this one wrote it does not say which board. It is used at once, and the next tower adds that", was == ("cached-4g", 2.5, []) and q.get("chip") == "esp32c6" and (r.ppm, len(old[1].tried())) == (9.0, 1))
    r, w, s = cached("strange", at(1, chip=["esp32c6"], board={}), 5.0, everywhere); check("a damaged name of a board counts as another board, and stops nothing", (r.ppm, r.source) == (5.0, "4g-tower"))
    w = World(1.4, everywhere); r = go(station(w, d / "set", CLOCK_PPM="1.0"), w); r = plug(r, w, S3, True); check("control: CLOCK_PPM stays, whatever board is there", (r.ppm, r.source) == (1.0, "manual") and w.tried() == [] and kept(r) is None)
    (r.dir / "clock.json").write_text(at(30, chip="esp32s3")); r = plug(station(w, r.dir, CLOCK_PPM="1.0"), w, S3, True); q = cal(r, "source", "age_s", "tower_mib"); r = plug(r, w, C6, True); check("control: and nothing of clock.json comes with it, such as its age", q == cal(r, "source", "age_s", "tower_mib") == ("manual", None, None) and r.ppm == 1.0)
    w = World(27.0, everywhere, lambda t: [(7, 900, 0)], "esp32s3", gps=math.inf); w.now += 60; r = go(station(w, d / "module"), w); was = r.source; r = plug(r, w, C6, False); check("the value of a GPS module belongs to its board, too", was == "gps-1pps" and (r.ppm, r.source) == (-30.9, "4g-tower"))
    w = World(-30.9, {1811: 38.0}); r = go(station(w, d / "reach", REGION="EU", SAT_FREQ_MHZ="2687.5"), w); near = list(r.homes); w.towers = {1835: 38.0}; r = plug(r, w, S3, True); check("a tower at 1813 MHz that the ESP32-C6 knows is out of reach of an ESP32-S3: not tried there", near == [1811] and r.ppm == 25.0 and not [lo for _, lo in w.looks if lo < 1830])

    port = lambda name, vid, pid, number: types.SimpleNamespace(device="/dev/" + name, vid=vid, pid=pid, serial_number=number); tools = types.SimpleNamespace(comports=lambda: [port("a", 0x303a, 0x1001, N1), port("b", 0x303a, 0x1001, None), port("c", 0x1a86, 0x55d3, N1), port("d", 0x303a, 0x1002, N1), port("e", 0x303a, 0x1001, "7&2c17c71f&0&3"), port("f", None, None, None)])
    with unittest.mock.patch.dict(sys.modules, {"serial": types.ModuleType("serial"), "serial.tools": types.ModuleType("serial.tools"), "serial.tools.list_ports": tools}): U = [receiver.number(receiver.usb("/dev/" + n)) for n in "abcdefg"]; Q = [receiver.quick("/dev/" + n) for n in "abcdefg"]
    check("the number of a chip: only from its own USB, not from a bridge, and only if it is one. Windows makes up others, which change with the socket", U == [N1] + [None] * 6 and Q == [n == "c" for n in "abcdefg"])
    A = receiver.badge; B = lambda chip, number=None: types.SimpleNamespace(chip=chip, number=number); check("the same number in another spelling is the same board, and firmware that does not name its chip fits every board", A(B("esp32s3", N1)) == A(B("esp32s3", N1.replace(":", "").lower())) != A(B("esp32s3", N2)) and A(B("?")) == {})


def padding(d):
    """1b. receiver.py: networks that do not end SIB1 with zeros. The tower of samples/make_samples.py, with other bytes behind the message"""
    m = "40400403000101092078203010828000000000"; n = [0]
    def named(*recordings):
        w = World(3.6, {2140: 38.0}); n[0] += 1; r = station(w, d / ("pad%d" % n[0])); w.sib1 = [[m + e if len(e) < 20 else e for e in q] for q in recordings]
        for _ in range(200):
            if not w.sib1 or w.of("cell_sib1"): break
            go(r, w)
        return len(w.of("cell_sib1")), len(w.sib1)      # cells named, recordings not needed
    check("SIB1 with zeros behind it: named by the first recording", named(["000000"], ["000000"]) == (1, 1))
    check("the same nonzero bytes behind it in two recordings: named by the second", named(["070011"], ["070011"], ["070011"]) == (1, 1))
    check("control, once, twice in one recording, or other bytes every time: not named", named(["070011"]) == named(["070011", "070011"]) == named(["070011"], ["080011"], ["090011"]) == (0, 0))
    later = "48400403000101092078213010828303c07004f71241d9a5"; check("control, a later extension that is cut off, twice: not named", named([later], [later]) == (0, 0))


def member(d, w):
    """the public report of member_sender.py, switched on, without its thread"""
    st = threading.Event(); st.set(); m = member_sender.Sender(d / "none", None, st); m.enabled_file, m.first_full, m.chip = True, 0, "esp32c6"; member_sender.time = w; return m


def judging():
    """2. attribution.py by way of Sky.judge: what the correction adds, under an invented sky whose craft have the names of real ones"""
    T = time.time() - 700; L0 = (51.51, -0.13); page.P.set_site(*L0); sky = page.spacecraft.parse("d2c", page.demo_constellation.text(T).replace("DEMOSAT-", "STARLINK-")); el = lambda c, at: page.P.look(c.sat, T + at)[0]; number = lambda c: int(c.name[9:])
    up = [c for c in sky if min(el(c, 0), el(c, 90)) > 8][:4]; n = number(up[3]); FRESH = dict(clock_ppm=2.5, cal_source="4g-tower", cal_age_s=60, cal_tower_mib=38.0, cal_tower_ppm=2.5)

    def looks(*L, craft=sky, **cal):
        """(seconds, Hz, Hz/s, other fields or number) of one number, after three craft that moved -> its verdicts"""
        K = page.Sky(dict(LAT=L0[0], LON=L0[1]), page.Store(), False, threading.Event()); K.craft = craft
        for at, k, hz, rate, more in (*((i, number(c), 900, 60, {}) for i, c in enumerate(up[:3])), *((at, n, hz, rate, more[0] if more else {}) for at, hz, rate, *more in L)):
            K.store.add(K.judge({**dict(type="sat_detection", ts_utc=receiver.utc(T + at), pci=k % 504, mib_sigma=20.0, fc_mhz=1992.5, doppler_hz=hz, drift_hz_s=rate, sib1=dict(enb_id=k, plmns=["001-01"], dci_1a_confirmed=True)), **{**FRESH, **cal}, **more}))
        return [r["match"] for r in K.store.state()["sat_detection"]][3:]
    tiers = lambda V: [v["tier"] for v in V]; marks = lambda V: [v.get("static_carrier") for v in V]; whys = lambda V: [v["why"] for v in V]

    V = looks((10, 900, -45), (30, 0, -45), (50, -900, -45)); check("a satellite that passes through 0 Hz with 45 Hz/s: named in every look", tiers(V) == [A.MOVING] * 3 and marks(V) == [False] * 3)
    V = looks((10, 0, 25), (30, 0, -25)); check("even one that is found at 0 Hz twice, if it moves with 25 Hz/s", tiers(V) == [A.MOVING] * 2 and marks(V) == [False] * 2)
    V = looks((10, 40, 5), (50, -60, -10), (80, 290, 0)); check("a ground tower with the number of a craft that is up: marked from the second look on, with the reason, and never named", tiers(V) == [A.PASS] * 3 and marks(V) == [False, True, True] and whys(V) == [UNMOVED, STATIC, STATIC] and (V[1]["doppler_hz"], V[1]["cal_source"]) == (-60, "4g-tower"))
    V = looks((10, 100, 10), (30, -150, 12), (50, -900, 40), (70, -1700, 40)); check("a satellite near the centre of its beam looks like one for a moment: with the first motion the mark is gone and the name is there", tiers(V) == [A.PASS] * 2 + [A.MOVING] * 2 and marks(V) == [False, True, False, False])
    none = dict.fromkeys(("cal_source", "cal_age_s", "cal_tower_mib", "cal_tower_ppm")); OLD = {"tier", "name", "norad", "enb", "t", "el", "rate", "why", "agree", "plmns", "fc_mhz"}; tower = ((10, 40, 5), (50, -60, -10)); V = looks(*tower, **none)
    check("no tower was ever found: the verdict by motion alone", tiers(V) == [A.PASS] * 2 and whys(V) == [UNMOVED] * 2 and all(set(v) == OLD for v in V) and looks(*tower, **{**none, "cal_source": "uncalibrated"}) == V and tiers(looks((10, 40, 30), **none)) == [A.MOVING])
    check("control: a correction older than 6 hours says nothing about a frequency; from clock.json and fresh it does", looks(*tower, cal_age_s=6 * HOUR + 1) == V and marks(looks(*tower, cal_source="cached-4g", cal_age_s=6 * HOUR, cal_tower_ppm=None)) == [False, True])
    check("control, just outside: 301 Hz, 15 Hz/s, one look, or 10 minutes between two", not any(any(marks(looks(*q))) for q in (((10, 0, 0), (50, 301, 0)), ((10, 0, 15), (50, 0, 0)), ((10, 0, 0),), ((10, 0, 0), (610, 0, 0)))) and marks(looks((10, 300, 14.9), (609, -300, -14.9))) == [False, True])
    check("control: another number at 0 Hz is no second look", marks(looks((10, 0, 0, dict(sib1=dict(enb_id=number(up[0]) + 200))), (50, 0, 0))) == [False, False])
    check("looks from before the calibration tell about motion only", marks(looks((10, 7000, 5, none), (30, 0, 5), (50, 0, 5))) == [None, False, True] and marks(looks((10, 7000, 20, none), (30, 0, 5), (50, 0, 5))) == [None, False, False])
    off = ((10, -797, 5), (50, -790, 0)); check("0.4 ppm since the last step of the correction, 797 Hz: counted from where the towers are now, the tower is still found", marks(looks(*off, cal_tower_ppm=2.9)) == [False, True] and looks(*off, cal_tower_ppm=2.9)[0]["doppler_hz"] == 0); check("control: without the value of the towers it is not", marks(looks(*off, cal_tower_ppm=None)) == [False, False])
    V = looks(*tower, craft=[c for c in sky if c.name != up[3].name]); check("a tower whose number no craft has: nothing is named, both reasons are told", tiers(V) == [A.CELL] * 2 and whys(V) == ["no Direct to Cell craft has this number", "no Direct to Cell craft has this number; " + STATIC])
    check("with CLOCK_PPM the reason does not speak of 4G, with a GPS module it speaks of GPS", [whys(looks(*tower, cal_source=k, cal_age_s=None, cal_tower_ppm=None))[1] for k in ("manual", "gps-1pps", "cached-gps")] == [STATIC[3:], "GPS-" + STATIC[3:], "GPS-" + STATIC[3:]])

    # whatever is received: the correction never changes who is named, only how it is explained
    g = random.Random(1); same = True; found = 0; craft = [types.SimpleNamespace(gid="d2c", name="STARLINK-%d" % k, norad=k, sat=types.SimpleNamespace(epoch=0, k=k)) for k in range(6)]; NEW = {"doppler_hz", "cal_source", "static_carrier"}
    for _ in range(400):
        P, Q, low = [], [], g.randrange(7)
        for i in range(12):
            a = g.randrange(8), 60.0 * i * g.choice((1, 1, 1, 9)), g.choice((0, 5, -10, 14.9, 15, 20, -25, 40)); look = lambda sat, t: (-5.0 if sat.k == low else 30.0,); P.append(A.judge(*a, P, craft, look)); Q.append(A.judge(*a, Q, craft, look, doppler_hz=g.choice((0, 0, 100, -300, 301, 2000)), cal_source=g.choice(("4g-tower", "4g-tower", "cached-4g", "manual", "uncalibrated", None))))
            p, q = P[-1], Q[-1]; m = q.get("static_carrier"); found += bool(m); same &= all(p[k] == q[k] for k in p if k != "why") and set(q) - set(p) in (set(), NEW) and (q["why"] == p["why"] if not m else q["tier"] != A.MOVING and STATIC[3:] in q["why"])
    check("4,800 random looks: tier, name and all old fields are the same with and without a correction, and nothing marked is ever named (%d marked)" % found, same and found > 50)
    aged = lambda dt: A.judge(0, dt, 60.0, [], craft, lambda sat, t: (30.0,)); old, ahead = aged(86.5 * HOUR), aged(-5 * HOUR)
    check("orbital elements 86.5 h old or 5 h from the future: no craft, and the reason gives the hours", A.AGE == (-4 * HOUR, 72 * HOUR) and all((v["tier"], v["name"], v["norad"], v["el"]) == (A.CELL, None, None, None) for v in (old, ahead, aged(72 * HOUR + 1), aged(-4 * HOUR - 1)))
          and old["why"] == "orbital elements too old (87 h, limit 72 h)" and ahead["why"] == "orbital elements from the future (5 h ahead, limit 4 h)" and aged(72 * HOUR + 1)["why"] == "orbital elements too old (72.1 h, limit 72 h)")
    check("exactly 72 h old or 4 h ahead is still taken", aged(72 * HOUR)["tier"] == aged(-4 * HOUR)["tier"] == A.PASS)
    # Non-finite negative controls for attribution.judge()
    prior = [A.judge(k, 1000.0 + k, 50.0, [], craft, lambda sat, t: (30.0,)) for k in range(3)]
    v_inf_r = A.judge(3, 1010.0, float("inf"), prior, craft, lambda sat, t: (30.0,))
    v_nan_el = A.judge(3, 1010.0, 50.0, prior, craft, lambda sat, t: (float("nan"),))
    e0 = A.judge(3, 1005.0, 5.0, prior, craft, lambda sat, t: (30.0,), doppler_hz=0.0, cal_source="4g-tower")
    v_nan_d = A.judge(3, 1020.0, 5.0, prior + [e0], craft, lambda sat, t: (30.0,), doppler_hz=float("nan"), cal_source="4g-tower")
    v_nan_r = A.judge(3, 1020.0, float("nan"), prior + [e0], craft, lambda sat, t: (30.0,), doppler_hz=0.0, cal_source="4g-tower")
    v_nan_t = A.judge(3, float("nan"), 50.0, prior, craft, lambda sat, t: (30.0,))
    check("attribution negative controls: non-finite rate, elevation, doppler or time never promote to MOVING or static_carrier and stay JSON-safe",
          v_inf_r["tier"] != A.MOVING and v_inf_r["rate"] is None and v_nan_el["tier"] == A.CELL and v_nan_el["el"] is None and not v_nan_d.get("static_carrier") and not v_nan_r.get("static_carrier") and v_nan_t["tier"] == A.CELL and bool(json.dumps([v_inf_r, v_nan_el, v_nan_d, v_nan_r, v_nan_t], allow_nan=False)))
    return sky, el, number


def together(d, sky, el, number):
    """3. from the board to the verdict: a C6 that is 5.8 ppm off, craft overhead, and a ground tower on the satellite frequency"""
    w = World(5.8, craft=lambda t: [(number(c), 900 - 300 * i, 40) for i, c in enumerate(c for c in sky if page.P.look(c.sat, t)[0] > 10)][:5] + [(481234, 0, 5)]); w.now = time.time() - 700
    r = station(w, d / "z"); K = page.Sky(dict(LAT=51.51, LON=-0.13), page.Store(), False, threading.Event()); K.craft = sky; r.emit = lambda q: (w.log.append(q), K.store.add(K.judge(q))); M = lambda: [q["match"] for q in w.of("sat_detection")]
    go(r, w, 3); before = {m["tier"] for m in M()}; seen = len(M()); w.towers = {2140: 38.0}
    for _ in range(10): r.source == "4g-tower" or go(r, w, 1, later=1801)
    w.log.clear(); go(r, w, 4); V = M(); ground = [m for m in V if m["enb"] == 481234]; craft = [m for m in V if m["enb"] != 481234]
    check("not calibrated, nearly everything is outside of the search (%d decodes, none named)" % seen, A.MOVING not in before and seen < 6)
    check("calibrated by itself: %d of %d decodes of craft are named, the ground tower never, and it is called one" % (sum(m["tier"] == A.MOVING for m in craft), len(craft)), r.ppm == 5.8 and len(craft) >= 12 and all(m["tier"] == A.MOVING for m in craft[4:]) and not any(m["static_carrier"] for m in craft) and len(ground) == 4 and {m["tier"] for m in ground} == {A.CELL} and [m["static_carrier"] for m in ground[1:]] == [True] * 3)
    t = json.dumps(federation.summary(settings.load({"DATA_DIR": str(d), "LAT": "51.51", "LON": "-0.13"}, root=d), w.log, 1893456000, "0" * 32)); check("none of it leaves with a report to a collector: a crystal error is a fingerprint of the board", not any(q in t for q in ("cal_", "ppm", "static", "doppler", "clock")) and json.loads(t)["satellites"]["names"])


receiver.log = lambda *a: None; receiver.bands.measure = lambda b, key, ant: dict(type="band", band=key, avg_db=[], control=None); receiver.block = lambda c, k: dict(enb_id=c["number"], plmns=["001-01"], dci_1a_confirmed=True) if k == "sib1" else None
with tempfile.TemporaryDirectory() as t:
    d = pathlib.Path(t); receiver.DEC = d / "decoders"; receiver.DEC.mkdir(); [(receiver.DEC / (n + receiver.EXE)).touch() for n in ("c6_live_det", "c6_band_det", "nr_sync", "tower_sib1")]      # never started
    receiving(d); padding(d); together(d, *judging())
print("PASS" if not bad else "%d FAILED: %s" % (len(bad), bad)); sys.exit(bool(bad))
