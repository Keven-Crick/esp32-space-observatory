#!/usr/bin/env python3
"""test_live_path.py [ROUNDS] [--save FILE]: observatory/receiver.py against the synthetic board, from the serial port to the records. Exit code 0 only if everything that is
in the synthetic sky is found and nothing else is, the clock error is measured, the 40 ms lock hits SIB1, and a board whose audit counter moved, or that restarted in the middle of a round, stops the receiver.
Two rounds with an ESP32-S3 in Europe: its bands, Band 3 cut at 1830 MHz, and satellites on another frequency. One round more with a synthetic ESP32-S3 in the US: another CPU clock, no antenna switch, and the comb of false lines that Wi-Fi beacons make, which the second sweep must keep below a line.
A GPS module on an S3: its pulses give the crystal error, and the position that it sends stays nowhere. This compiles firmware/fs_nmea.h with cc.
Aiming an antenna, with a C6 and an S3: the values follow the board, it ends by itself, and the normal work goes on.
--save writes the records with their time offsets (samples/demo_feed.jsonl). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import copy, datetime, functools, json, math, operator, pathlib, struct, subprocess, sys, tempfile, termios, threading, time
R = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(R), str(R.parent / "observatory")]
import receiver, settings, aim                                                                      # receiver first: it knows where bands.py is
from synthetic_board import SyntheticBoard
receiver.SEARCH = dict(US=[2140, 1960, 1948], EU=[2650, 1842])                                      # the frequencies where the synthetic world has something, and one where it has not


def pause():
    """paused from the start: the port is never opened. Resumed, paused again in the middle of a round: it is closed. Resumed: a new connection"""
    ports, seen, orders, stop, board = [], [], receiver.Orders(), threading.Event(), SyntheticBoard(); real, tool = receiver.Board, receiver.tool

    def opened(port): b = real(port); ports.append(b.p); return b

    def emit(r):
        if r["type"] != "health" or r["state"] not in ("paused", "calibrating") or seen[-1:] == [r["state"]]: return
        seen.append(r["state"]); free.append(not any(p.is_open for p in ports)); orders.paused = r["state"] == "calibrating" and len(seen) < 4
        if len(seen) == 4: stop.set()
    free = []; orders.paused = True; receiver.Board = opened; receiver.tool = lambda *a, **k: dict(pss_top=[(0, 0.0)])      # no tower: the calibration would go on
    try:
        with tempfile.TemporaryDirectory() as d: cfg = settings.load({"DATA_DIR": d}); cfg["SERIAL_PORT"] = board.port; receiver.Receiver(cfg, emit, orders, stop).run()
    finally: receiver.Board, receiver.tool = real, tool; board.close()
    return seen == ["paused", "calibrating"] * 2 and free == [True, False] * 2 and len(ports) == 2


def loud():
    """a tower that overloads the receiver at the usual gain, recorded and decoded for real: a lower gain is found, and with it the clock error and the tower"""
    L = []; board = SyntheticBoard(loud=True)
    try:
        with tempfile.TemporaryDirectory() as d: cfg = settings.load({"DATA_DIR": d}); cfg["SERIAL_PORT"] = board.port; receiver.Receiver(cfg, L.append).run(1)
    finally: board.close()
    C = [r for r in L if r["type"] == "cell"]; G = [int(c.split()[2]) for c in board.commands if c.startswith("GAIN MANUAL")]
    return {"overloading tower: clock error measured": abs([r["clock_ppm"] for r in L if r["type"] == "health"][-1] - 2.5) < .15, "overloading tower: decoded in a normal look": {(r["fc_mhz"], r["pci"], r["tier"]) for r in C if r["tech"] == "LTE"} == {(2142.0, 150, "MIB")}, "overloading tower: 75, then 60, then 45": G[:4] == [75, 60, 45, 45]}


def s3():
    """-> checks of one round with an ESP32-S3. The clock error is given, the calibration has been tested with the C6"""
    L, low = [], []; board = SyntheticBoard(chip="esp32s3"); orders = receiver.Orders(); tool = receiver.tool

    def told(name, *a, **k):
        if name == "c6_live_det": low.append((round(board.low), round((float(a[2]) - 1992.5) * 1e6)))
        return tool(name, *a, **k)
    receiver.tool = told
    try:
        with tempfile.TemporaryDirectory() as d: cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5"}); cfg["SERIAL_PORT"] = board.port; receiver.Receiver(cfg, L.append, orders).run(1)
    finally: receiver.tool = tool; board.close()
    of = lambda t: [r for r in L if r["type"] == t]; B = {r["band"]: r for r in of("band")}; W = of("sat_dwell"); false = [q["freq_mhz"] for b in B.values() for q in b["lines"] if not q["internal"] and not any(abs(q["freq_mhz"] - f) < w + 1 for f, w, _ in board.LINES)]
    return {"S3: satellites named by SIB1": {(r["pci"], r["sib1"]["enb_id"]) for r in of("sat_detection") if r["sib1"]} == {(211, 90007), (87, 90007), (340, 90031)}, "S3: 40 ms lock at 240 MHz": W[0]["mode"] == "locked 40 ms" and W[0]["locked_hits"][0] >= .98 * W[0]["locked_hits"][1],
            "S3: its LO is 259 Hz below the setting, and the decoder is told " + str(low): set(low) == {(259, 259)},
            "S3: no control is claimed": len(B) >= 3 and all(b["control"] is None and b["ctl_db"] is None and b["external_excess_db"] is None and not any(q["internal"] is False for q in b["lines"]) for b in B.values()), "S3: the Wi-Fi comb makes no line " + str(false[:5]): not false,
            "sdars": [(r["lo_mhz"], r["snapshots"], [(c["mhz"], c["found"]) for c in r["carriers"]]) for r in of("sdars")] == [(2333, receiver.SDARS_FRAMES, [(2330.207, True), (2335.305, True)])],      # goes into a check of main()
            "S3: chip and missing switch reported": any(r.get("chip") == "esp32s3" and r["antenna_switch"] is False for r in of("health")), "S3: antenna switch never asked for, 3rd harmonic not offered": not any(c.startswith("ANT") for c in board.commands) and "5745-5825" not in orders.BANDS}


def eu():
    """-> checks of two rounds with an ESP32-S3 and REGION=EU, satellites on 2112.55 MHz, a tower in Band 3 and a 5G cell in Band 7"""
    L = []; board = SyntheticBoard(chip="esp32s3", sat=2112.55, tower=1842.0, nr=2649.85)
    try:
        with tempfile.TemporaryDirectory() as d:
            cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5", "REGION": "eu", "SAT_FREQ_MHZ": "2112.55"}); cfg["SERIAL_PORT"] = board.port; R = receiver.Receiver(cfg, L.append); R.orders.focus("1805-1880"); R.run(2)

            def reaches(mhz, chip):
                try: receiver.Receiver({**cfg, "SAT_FREQ_MHZ": mhz}, None).suit(chip); return True
                except ValueError as e: return "SAT_FREQ_MHZ" not in str(e)
            limits = [reaches(*q) for q in ((1810.0, "esp32s3"), (1810.0, "esp32c6"), (2690.0, "esp32s3"), (2800.0, "esp32s3"), (2800.0, "esp32c6"))]
    finally: board.close()
    of = lambda t: [r for r in L if r["type"] == t]; B = {r["band"]: r for r in of("band")}; b = B["1805-1880"]; C = of("cell"); W = of("sat_dwell"); tuned = [int(c.split()[1]) / (1000 if c[:2] == "PN" else 1) for c in board.commands if c[:3] in ("PN ", "FRE")]
    return {"EU: satellites named by SIB1 on 2112.55 MHz": {(r["pci"], r["sib1"]["enb_id"], r["fc_mhz"]) for r in of("sat_detection") if r["sib1"]} == {(211, 90007, 2112.55), (87, 90007, 2112.55), (340, 90031, 2112.55)}, "EU: 40 ms lock there": any(w["mode"] == "locked 40 ms" and w["locked_hits"][0] >= .98 * w["locked_hits"][1] for w in W),
            "EU: Band 3 from 1830 to 1880 MHz on an S3, with the tower in it": b["f0_mhz"] == 1830 and b["f0_mhz"] + b["step_mhz"] * (len(b["avg_db"]) - 1) == 1880 and len(b["avg_db"]) == len(b["peak_db"]) and 1837 < b["f0_mhz"] + b["step_mhz"] * b["avg_db"].index(max(b["avg_db"])) < 1847, "EU: never tuned below 1830 MHz": min(tuned) >= 1830,
            "EU: only bands of the region": len(B) >= 4 and not of("sdars") and set(B) <= set(receiver.bands.REGIONS["EU"]) == set(R.orders.BANDS[2:]) and R.orders.BANDS[1] == "2112.55", "EU: LTE tower in Band 3": {(r["fc_mhz"], r["pci"], r["band"]) for r in C if r["tech"] == "LTE"} == {(1842.0, 150, "1.8 GHz (3)")}, "EU: 5G cell in Band 7": {(r["fc_mhz"], r["pci"], r["band"]) for r in C if r["tech"] == "5G NR"} == {(2649.85, 123, "2.6 GHz (7)")},
            "SAT_FREQ_MHZ is held against the range of the chip": limits == [False, True, True, False, True]}


def gps():
    """-> checks of a GPS module on an ESP32-S3: its text goes through the reader of the firmware, its pulses over the serial line"""
    nmea = lambda *L: "".join("$%s*%02X\r\n" % (l, functools.reduce(operator.xor, l.encode())) for l in L); at = "1234.5678,N,09876.5432,W"      # no such place
    text = nmea("GNGGA,010203.000,%s,1,12,0.9,777.7,M,-333.3,M,," % at, "GNGLL,%s,010203.000,A,A" % at, "GPGSA,A,2,01,14,,,,,,,,,,,8.33,2.71,5.77", "BDGSA,A,3,06,,,,,,,,,,,,8.33,2.71,5.77", "GPGSV,2,1,05,01,83,271,57,14,83,271,57,30,83,271,,46,83,271,57,1", "GPGSV,2,2,05,194,83,271,57,1", "BDGSV,1,1,02,06,83,271,57,16,83,271,,1", "GLGSV,1,1,01,72,83,271,57,1", "GAGSV,1,1,01,336,83,271,57,7", "GAGSV,1,1,01,336,83,271,57,2", "GNRMC,010203.000,A,%s,0.00,0.00,311230,,,A" % at)
    main = '#include "fs_nmea.h"\nint main(int n, char **v) { (void)v; static nmea_t g; static char t[640]; int c; nmea_loud(&g, n > 1); while ((c = getchar()) != EOF) if (nmea_char(&g, (char)c)) g.line++; nmea_list(&g, t, sizeof t); printf("%s|", t); nmea_said(&g.last, t, sizeof t); printf("%s|", t); nmea_strengths(&g, t, sizeof t); printf("%s", t); nmea_loud(&g, false); return fwrite(&g, sizeof g, 1, stderr) != 1; }\n'
    with tempfile.TemporaryDirectory() as d:
        exe = pathlib.Path(d) / "nmea"; subprocess.run(["cc", "-Wall", "-Werror", "-I", str(R.parent / "firmware"), "-x", "c", "-", "-o", str(exe)], input=main, text=True, check=True); reader = lambda t, *a: subprocess.run([str(exe), *a], input=t.encode(), capture_output=True, check=True)
        q, aim, early = reader("half a sentence*00\r\n" + text * 2), reader(text * 2, "loud"), reader(text, "loud").stdout; void, wrong = reader(text + nmea("GNRMC,010204.000,V,,,,,,,311230,,,N")).stdout, reader(text.replace(",A,1", ",A,2")).stdout; odd = reader(nmea("G GSV,1,1,01,09,83,271,57,1", "1PGSV,1,1,01,09,83,271,57,1") + text).stdout == reader(text).stdout
    says = q.stdout.decode().split("|"); board = SyntheticBoard(chip="esp32s3", gps=says); board.t = 40.0
    quick, receiver.quick = receiver.quick, lambda port: True              # as if it were on a COM socket with the bridge for 2 Mbaud
    try: b = receiver.Board(board.port); crystal, said, lines = receiver.gps_clock.read(b, 1000.0); quiet = receiver.gps_clock.strengths(b); board.gps = aim.stdout.decode().split("|"); strong = receiver.gps_clock.strengths(b); b.close(); left = termios.tcgetattr(board.slave)[6]
    finally: receiver.quick = quick; board.close()
    ppm, drift = crystal.at(1000.0); told = q.stdout + json.dumps([said, lines[-1][1]]).encode(); secret = [v for v in (1234, 5678, 9876, 5432, 777, 333, 83, 271, 57) if struct.pack("<H", v) in q.stderr or b"%d" % v in q.stderr or b"%d" % v in told]; print("     GPS module:", says, said, "%.4f ppm" % ppm)
    return {"GPS: the pulses give the crystal error": abs(ppm - 2.5) < .002 and abs(drift) < 1e-4, "GPS: the satellites of the module are told, those without a signal are not": said == dict(valid=True, used=12, heard={"GPS": [1, 14], "BeiDou": [6], "Galileo": [36], "GLONASS": [8], "QZSS": [2]}),
            "GPS: position, elevation, azimuth and signal strength are nowhere, not even in the memory of the reader " + str(secret): secret == [], "GPS, control: no valid position, or a wrong checksum": b"|0 0 0 0|" in void and wrong.startswith(b"good=10 ") and b"|0 0 0 0|" in wrong,
            "GPS: strengths only for whoever asks for them, to aim the antenna, whole seconds only, and nothing of them is left in the reader afterwards": quiet == {} and early.endswith(b"|sats=-") and strong == {"GP": {1: 57, 14: 57}, "BD": {6: 57}, "GL": {8: 57}, "GA": {36: 57}, "GQ": {2: 57}} and struct.pack("<B", 57) * 2 not in aim.stderr and all(b"%d" % v not in aim.stderr for v in (83, 271)),
            "GPS, control: a sentence with more than letters in its name, although the checksum is right": odd,
            "COM socket: 2 Mbaud while the receiver has the board, and afterwards the old rate and a port as it was before": [c for c in board.commands if c.startswith(("BAUD", "PPS"))] == ["BAUD 921600", "BAUD 2000000", "PPS 120", "BAUD 921600"] and b.fast is False and not b.p.is_open and (left[termios.VMIN], left[termios.VTIME]) == (1, 0),
            "GPS: every second becomes a line for the station that shares: kind of position, and the numbers of all five systems": len(lines) == 39 and lines[-1][1] == dict(h=999.4, valid=1, mode=3, used=12, prn=dict(GP=[1, 14], BD=[6], GA=[36], GL=[8], GQ=[2])) and lines[0][1]["h"] == 961.4}


def late(sky=True, fails=False, until=1e9, pause=0, mast=False, amp=.08):
    """a weak satellite, or a mast of 10 MHz, that comes on after the short look: only the whole blind recording shows it. pause: seconds that the computer needs to decode that, while the satellite drifts on. -> records, bursts asked for, error"""
    class Late(SyntheticBoard):
        def signal(s, t): return 0 if s.rx == s.lo and (not sky or not 13.5 <= t[0] < until) else super().signal(t)
        def burst(s, count, *a):
            if fails and sum(c.startswith("TB ") for c in s.commands) == 3: return s.out(b"ERR synthetic\n")
            super().burst(count, *a)
    L = []; board = Late(); board.sky = [copy.copy(board.tower if mast else board.sky[0])]; board.sky[0].amp *= amp; board.sky[0].mhz = 1992.5; error = None; tool, clock, runs = receiver.tool, time.monotonic, []

    def slow(*a, **k):
        runs.append(a)
        if pause and len(runs) == 2: board.t += pause; time.monotonic = lambda: clock() + pause      # the clocks of the board and of the computer
        return tool(*a, **k)
    receiver.tool = slow
    if pause: board.sky[0].a = -40.0
    try:
        with tempfile.TemporaryDirectory() as d:
            cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5"}); cfg["SERIAL_PORT"] = board.port; R = receiver.Receiver(cfg, L.append); R.survey = lambda: None
            try: R.run(1)
            except RuntimeError as e: error = str(e)
    finally: receiver.tool, time.monotonic = tool, clock; board.close()
    return [r for r in L if r["type"] == "sat_detection"], [r for r in L if r["type"] == "sat_dwell"], sum(c.startswith("TB ") for c in board.commands), error


def second():
    """-> checks of the second look: a cell that only the whole blind recording shows is aimed at right away"""
    S, W, n, _ = late(); print("     late beam:", [(r["pci"], r["mib_sigma"], bool(r["sib1"])) for r in S], [(w["mode"], w["locked_hits"]) for w in W], n, "bursts"); S0, W0, n0, _ = late(sky=False); S1, W1, n1, e1 = late(fails=True); S2, _, n2, _ = late(until=19.5, amp=.104); S3, W3, _, _ = late(pause=30); S4, W4, n4, _ = late(mast=True); print("     beam that ended:", [(r["pci"], r["mib_sigma"]) for r in S2], n2, "bursts")
    return {"second look: SIB1 of a beam that came on late": [(r["pci"], (r["sib1"] or {}).get("enb_id")) for r in S] == [(211, 90007)], "second look: on SIB1": len(W) == 1 and n == 3 and (W[0]["locked_hits"] or [0, 1])[0] >= .98 * (W[0]["locked_hits"] or [0, 1])[1],
            "second look: none at an empty sky": (S0, [w["mode"] for w in W0], n0) == ([], ["blind"], 2), "second look: also if the beam seems to have ended, which interference can feign": [r["pci"] for r in S2] == [211] and n2 == 3, "second look: after 30 s of decoding on a slow computer still on SIB1, and named": [(r["pci"], (r["sib1"] or {}).get("enb_id")) for r in S3] == [(211, 90007)] and W3[0]["span_s"] > 50 and W3[0]["locked_hits"][0] >= .98 * W3[0]["locked_hits"][1],
            "second look: none at a mast, whose SIB1 cannot be read": [(r["pci"], r["rb"], r["sib1"]) for r in S4] == [(150, 50, None)] and [w["mode"] for w in W4] == ["blind"] and n4 == 2, "second look: if it fails, the first finding is kept": [(r["pci"], r["sib1"]) for r in S1] == [(211, None)] and len(W1) == 1 and n1 == 3 and "synthetic" in (e1 or "")}


def aiming():
    """-> checks of aiming (aim.py) with the whole receiver. It takes the board out of the middle of a recording; a carrier that rises on the board rises as much in the values; without a page that listens it ends, and the normal work goes on.
    A transmit attempt in a spectrum stops the receiver here, too"""
    def station(board, d): L = []; cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5"}); cfg["SERIAL_PORT"] = board.port; A = aim.Aim(receiver.Orders(), lambda gnss: aim.targets(cfg, {}, [], gnss), lambda: next((r for r in reversed(L) if r["type"] == "health"), None)); R = receiver.Receiver(cfg, L.append, A.orders); R.aim = A; return L, A, R

    def until(f):
        e = time.monotonic() + 60
        while not f() and time.monotonic() < e: time.sleep(.02)
        return bool(f())
    alone = aim.ALONE; over = lambda db: 10 * math.log10(1 + 10 ** (db / 10)); out = {}
    try:
        for chip in ("esp32c6", "esp32s3"):
            board = SyntheticBoard(chip=chip); looks = lambda: sum(c.startswith("TB ") for c in board.commands); V = {}; aim.ALONE = alone
            try:
                with tempfile.TemporaryDirectory() as d:
                    L, A, R = station(board, d); t = threading.Thread(target=R.run); t.start(); until(looks); page = A.listen(); next(page); A.start("siriusxm:2330"); e = time.monotonic() + 90
                    for db in (0, 9):
                        board.LINES = [(f, w, db if f == 2330.207 else x) for f, w, x in board.LINES]; V[db] = []
                        while len(V[db]) < 12 and time.monotonic() < e: r = next(page); V[db] += [r] * bool(r and "db" in r)
                        sent = V.setdefault("sent", board.seq)
                    n = looks(); aim.ALONE = 0; page.close(); ended = until(lambda: not A.on) and A.state["why"]; on = until(lambda: looks() > n); R.stop.set(); R.b.leave = lambda: True; t.join(60); left = [p.name for p in pathlib.Path(d).iterdir()]
            finally: board.close()
            a, b = (sorted(r["db"] for r in V[db][-5:])[2] for db in (0, 9)); print("     aiming, %s: %.1f dB, then %.1f, own %s, after %d snapshots" % (chip, a, b, V[9][-1]["own"], sent))
            out["aiming, %s: a carrier that rises from 0 to 9 dB over the noise rises as much in the values" % chip] = abs(b - a - over(9) + over(0)) < .5 and abs(a - over(0)) < (.5 if chip == "esp32c6" else 1.5)
            out["aiming, %s: what the board hears by itself, only with an antenna switch" % chip] = {type(r["own"]) for r in V[9]} == {float if chip == "esp32c6" else type(None)} and abs(V[9][-1]["own"] or 0) < .5
            out["aiming, %s: it does not wait for the end of a recording, ends without a page that listens, and the normal work goes on" % chip] = sent < receiver.BLIND and ended == "No page was listening any more" and on and [r["what"] for r in L if r["type"] == "health"][-1] == "1992.5 MHz satellites"
            out["aiming, %s: the values are in no file and in no record for the log" % chip] = left == [] and not any({"db", "own", "sats"} & r.keys() for r in L)
        board = SyntheticBoard(chip="esp32s3", gps=("good=99 sats=GP01,GP14,BD06", "1 3 12 7", "sats=GP01:38,GP14:41,BD06:33")); board.t = 40.0; aim.ALONE = alone; V = None
        try:
            with tempfile.TemporaryDirectory() as d:
                L, A, R = station(board, d); t = threading.Thread(target=R.run); t.start(); until(A.pins); page = A.listen(); next(page); A.start("gnss"); e = time.monotonic() + 60
                while not V and time.monotonic() < e: V = (next(page) or {}).get("sats")
                page.close(); R.stop.set(); R.b.leave = lambda: True; t.join(60); kept = [json.loads(l) for l in open(pathlib.Path(d) / "gnss.jsonl")]
            out["aiming the GPS module on an ESP32-S3: how strong its satellites are reaches the page, the strongest first, and no file and no record"] = V == [["GP", 14, 41], ["GP", 1, 38], ["BD", 6, 33]] and bool(kept) and all(q.keys() == {"h", "valid", "mode", "used", "prn"} and q["prn"] == dict(GP=[1, 14], BD=[6]) for q in kept) and not any("sats" in r for r in L)
        finally: board.close()
        board = SyntheticBoard(sabotage="pn"); code = None; aim.ALONE = alone
        try:
            with tempfile.TemporaryDirectory() as d:
                L, A, R = station(board, d); A.start("siriusxm:2330")
                try: R.run(1)
                except SystemExit as e: code = e.code
                out["aiming: a transmit attempt in the first spectrum stops the receiver"] = code == 7 and L[-1]["state"] == "stopped" and sum(c.startswith("PN ") for c in board.commands) == 1 and until(lambda: not A.on) and A.state["why"].startswith("The receiver has stopped")
        finally: board.close()
    finally: aim.ALONE = alone
    return out


def main():
    a = sys.argv[1:]; save = a[a.index("--save") + 1] if "--save" in a else None; rounds = int(a[0]) if a and a[0].isdigit() else 2; L = []
    with tempfile.TemporaryDirectory() as d:
        cfg = settings.load({"DATA_DIR": d}); board = SyntheticBoard()
        try: cfg["SERIAL_PORT"] = board.port; receiver.Receiver(cfg, L.append).run(rounds); left = [p.name for p in pathlib.Path(d).iterdir()]
        finally: board.close()
        bad = SyntheticBoard(sabotage=True); stopped = False
        try:
            cfg["SERIAL_PORT"] = bad.port
            try: receiver.Receiver(cfg, lambda r: None).run(1)
            except SystemExit as e: stopped = e.code == 7
        finally: bad.close()
        bad_pn = SyntheticBoard(sabotage="pn"); pn_stopped = False
        try:
            cfg["SERIAL_PORT"] = bad_pn.port
            try: receiver.Receiver(cfg, lambda r: None).run(1)
            except SystemExit as e: pn_stopped = e.code == 7
        finally: bad_pn.close()
        restarts = SyntheticBoard(sabotage="restart"); said = []; restart_stopped = accepted = False
        try:
            cfg["SERIAL_PORT"] = restarts.port
            try: receiver.Receiver(cfg, said.append).run(1)
            except SystemExit as e: restart_stopped = e.code == 7 and any(r["type"] == "band" for r in said) and said[-1]["state"] == "stopped" and "boot_cal_tones=58 after_boot_blocked=0 " in said[-1]["what"] and "was 57 before" in said[-1]["what"]
            b = receiver.Board(restarts.port); accepted = [b.audit()["boot_cal_tones"] for _ in range(2)] == [58, 58]; b.p.close()      # a new connection starts with the number it finds
        finally: restarts.close()
        left_after = sorted(p.name for p in pathlib.Path(d).iterdir())
        S3 = {**s3(), **eu(), **gps(), **loud(), **second(), **aiming()}; receiver.SEARCH = dict(US=[1948]); free = pause()
    of = lambda t: [r for r in L if r["type"] == t]; S = of("sat_detection"); C = of("cell"); sib = {(r["pci"], r["sib1"]["enb_id"]) for r in S if r["sib1"]}; W = of("sat_dwell"); B = {r["band"]: r for r in of("band")}
    checks = {"clock error measured": abs(next(r["clock_ppm"] for r in reversed(of("health"))) - 2.5) < .15, "satellite cells": {r["pci"] for r in S} == {211, 87, 340}, "satellites named by SIB1": sib == {(211, 90007), (87, 90007), (340, 90031)},
              "40 ms lock": any(w["mode"] == "locked 40 ms" and w["locked_hits"][0] >= .98 * w["locked_hits"][1] for w in W), "LTE tower": {(r["fc_mhz"], r["pci"]) for r in C if r["tech"] == "LTE"} == {(2142.0, 150)}, "network of the tower": [r["plmns"] for r in of("cell_sib1")][:1] == [["001-01"]],
              "5G cell": {(r["fc_mhz"], r["pci"]) for r in C if r["tech"] == "5G NR"} == {(1947.85, 123)}, "Bluetooth packets": bool(of("ble")) and all(r["crc_ok"] for r in of("ble")), "panoramas": "2400-2484" in B and len(B) >= 4, "radio carriers": all(c["excess_db"] > 1.5 for c in B["2320-2345"]["carriers"]) and all(abs(c["excess_db"]) < 1 for c in B["2320-2345"]["repeater_bands"]),
              "SiriusXM: an S3 proves both carriers by their modulation, a board with a switch never looks for it": S3.pop("sdars") and not of("sdars") and "FREQ 2333" not in board.commands,
              "raw recordings removed": left == ["clock.json"] and left_after == ["clock.json"], "audit stops the receiver": stopped and pn_stopped, "a board that restarts in the middle of a round stops the receiver": restart_stopped, "a new connection accepts it": accepted, "pause frees the serial port, resume takes it back": free, "every command is a receive command": {c.split()[0] for c in board.commands} <= {"SYNC", "TEMP", "TXAUDIT", "FSID", "ANT", "FREQ", "GAIN", "BANDWIDTH", "TB", "PN"}, **S3}
    for k, v in checks.items(): print("PASS" if v else "FAIL", k)
    if save:
        L = L[next(i for i, r in enumerate(L) if r["type"] == "health" and r["state"] == "receiving"):]      # without the calibration at the start
        t0 = min(r["ts_utc"] for r in L if r["type"] != "sat_detection"); f = lambda s: datetime.datetime.fromisoformat(s).timestamp()
        with open(save, "w") as o:
            last = 0.0
            for r in L:
                if r["type"] != "sat_detection": last = f(r["ts_utc"]) - f(t0)
                r = {k: v for k, v in r.items() if k not in ("ts_utc", "port")}; o.write(json.dumps(dict(at=round(last, 1), **r), separators=(",", ":")) + "\n")
    return not all(checks.values())


if __name__ == "__main__": sys.exit(main())
