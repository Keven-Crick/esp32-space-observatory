#!/usr/bin/env python3
"""test_live_path.py [ROUNDS] [--save FILE]: observatory/receiver.py against the synthetic board, from the serial port to the records. Exit code 0 only if everything that is
in the synthetic sky is found and nothing else is, the clock error is measured, the 40 ms lock hits SIB1, and a board whose audit counter moved stops the receiver.
--save writes the records with their time offsets (samples/demo_feed.jsonl). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, json, pathlib, sys, tempfile
R = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(R), str(R.parent / "observatory")]
import receiver, settings
from synthetic_board import SyntheticBoard
receiver.SEARCH = [2140, 1960, 1948]                                      # the frequencies where the synthetic world has something, and one where it has not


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
        left_after = sorted(p.name for p in pathlib.Path(d).iterdir())
    of = lambda t: [r for r in L if r["type"] == t]; S = of("sat_detection"); C = of("cell"); sib = {(r["pci"], r["sib1"]["enb_id"]) for r in S if r["sib1"]}; W = of("sat_dwell"); B = {r["band"]: r for r in of("band")}
    checks = {"clock error measured": abs(next(r["clock_ppm"] for r in reversed(of("health"))) - 2.5) < .15, "satellite cells": {r["pci"] for r in S} == {211, 87, 340}, "satellites named by SIB1": sib == {(211, 90007), (87, 90007), (340, 90031)},
              "40 ms lock": any(w["mode"] == "locked 40 ms" and w["locked_hits"][0] >= .98 * w["locked_hits"][1] for w in W), "LTE tower": {(r["fc_mhz"], r["pci"]) for r in C if r["tech"] == "LTE"} == {(2142.0, 150)}, "network of the tower": [r["plmns"] for r in of("cell_sib1")][:1] == [["001-01"]],
              "5G cell": {(r["fc_mhz"], r["pci"]) for r in C if r["tech"] == "5G NR"} == {(1947.85, 123)}, "Bluetooth packets": bool(of("ble")) and all(r["crc_ok"] for r in of("ble")), "panoramas": "2400-2484" in B and len(B) >= 4, "radio carriers": all(c["excess_db"] > 1.5 for c in B["2320-2345"]["carriers"]) and all(abs(c["excess_db"]) < 1 for c in B["2320-2345"]["repeater_bands"]),
              "raw recordings removed": left == ["clock.json"] and left_after == ["clock.json"], "audit stops the receiver": stopped and pn_stopped, "every command is a receive command": {c.split()[0] for c in board.commands} <= {"SYNC", "TEMP", "TXAUDIT", "FSID", "ANT", "FREQ", "GAIN", "BANDWIDTH", "TB", "PN"}}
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
