#!/usr/bin/env python3
"""test_live_path.py [ROUNDS] [--save FILE]: observatory/receiver.py against the synthetic board, from the serial port to the records. Exit code 0 only if everything that is
in the synthetic sky is found and nothing else is, the clock error is measured, the 40 ms lock hits SIB1, and a board whose audit counter moved, or that restarted in the middle of a round, stops the receiver.
Two rounds with an ESP32-S3 in Europe: its bands, Band 3 cut at 1830 MHz, and satellites on another frequency. One round more with a synthetic ESP32-S3 in the US: another CPU clock, no antenna switch, and the comb of false lines that Wi-Fi beacons make, which the second sweep must keep below a line.
--save writes the records with their time offsets (samples/demo_feed.jsonl). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, json, pathlib, sys, tempfile, threading
R = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(R), str(R.parent / "observatory")]
import receiver, settings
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
    L = []; board = SyntheticBoard(chip="esp32s3"); orders = receiver.Orders()
    try:
        with tempfile.TemporaryDirectory() as d: cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5"}); cfg["SERIAL_PORT"] = board.port; receiver.Receiver(cfg, L.append, orders).run(1)
    finally: board.close()
    of = lambda t: [r for r in L if r["type"] == t]; B = {r["band"]: r for r in of("band")}; W = of("sat_dwell"); false = [q["freq_mhz"] for b in B.values() for q in b["lines"] if not q["internal"] and not any(abs(q["freq_mhz"] - f) < w + 1 for f, w, _ in board.LINES)]
    return {"S3: satellites named by SIB1": {(r["pci"], r["sib1"]["enb_id"]) for r in of("sat_detection") if r["sib1"]} == {(211, 90007), (87, 90007), (340, 90031)}, "S3: 40 ms lock at 240 MHz": W[0]["mode"] == "locked 40 ms" and W[0]["locked_hits"][0] >= .98 * W[0]["locked_hits"][1],
            "S3: no control is claimed": len(B) >= 3 and all(b["control"] is None and b["ctl_db"] is None and b["external_excess_db"] is None and not any(q["internal"] is False for q in b["lines"]) for b in B.values()), "S3: the Wi-Fi comb makes no line " + str(false[:5]): not false,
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
            "EU: only bands of the region": len(B) >= 4 and set(B) <= set(receiver.bands.REGIONS["EU"]) == set(R.orders.BANDS[2:]) and R.orders.BANDS[1] == "2112.55", "EU: LTE tower in Band 3": {(r["fc_mhz"], r["pci"], r["band"]) for r in C if r["tech"] == "LTE"} == {(1842.0, 150, "1.8 GHz (3)")}, "EU: 5G cell in Band 7": {(r["fc_mhz"], r["pci"], r["band"]) for r in C if r["tech"] == "5G NR"} == {(2649.85, 123, "2.6 GHz (7)")},
            "SAT_FREQ_MHZ is held against the range of the chip": limits == [False, True, True, False, True]}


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
        S3 = {**s3(), **eu(), **loud()}; receiver.SEARCH = dict(US=[1948]); free = pause()
    of = lambda t: [r for r in L if r["type"] == t]; S = of("sat_detection"); C = of("cell"); sib = {(r["pci"], r["sib1"]["enb_id"]) for r in S if r["sib1"]}; W = of("sat_dwell"); B = {r["band"]: r for r in of("band")}
    checks = {"clock error measured": abs(next(r["clock_ppm"] for r in reversed(of("health"))) - 2.5) < .15, "satellite cells": {r["pci"] for r in S} == {211, 87, 340}, "satellites named by SIB1": sib == {(211, 90007), (87, 90007), (340, 90031)},
              "40 ms lock": any(w["mode"] == "locked 40 ms" and w["locked_hits"][0] >= .98 * w["locked_hits"][1] for w in W), "LTE tower": {(r["fc_mhz"], r["pci"]) for r in C if r["tech"] == "LTE"} == {(2142.0, 150)}, "network of the tower": [r["plmns"] for r in of("cell_sib1")][:1] == [["001-01"]],
              "5G cell": {(r["fc_mhz"], r["pci"]) for r in C if r["tech"] == "5G NR"} == {(1947.85, 123)}, "Bluetooth packets": bool(of("ble")) and all(r["crc_ok"] for r in of("ble")), "panoramas": "2400-2484" in B and len(B) >= 4, "radio carriers": all(c["excess_db"] > 1.5 for c in B["2320-2345"]["carriers"]) and all(abs(c["excess_db"]) < 1 for c in B["2320-2345"]["repeater_bands"]),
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
