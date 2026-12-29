#!/usr/bin/env python3
"""test_au_preset.py: REGION=AU and SAT_FREQ_MHZ=2622.5 from the settings to the report, and the table of decoders/carriers.py. No hardware: a synthetic ESP32-C6 hears Direct to Cell satellites on 2622.5 MHz, a tower of network 505-03 and a 5G cell.
Then the control that matters around Sydney, Melbourne and Brisbane, with an ESP32-S3: the satellites are silent, and a tower 10 MHz wide on 2625.0 MHz lies across both Direct to Cell channels. It must be found as a tower and never as a satellite.
Exit code 0 only if all holds. Needs NumPy, pyserial and the compiled decoders. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import contextlib, io, pathlib, sys, tempfile
R = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(R), str(R.parent / "observatory"), str(R.parent / "scripts")]
import federation, receiver, settings                                    # receiver puts decoders/ on the path
import antenna_check, bands, carriers, survey                                           # noqa: E402
from synthetic_board import M, SyntheticBoard
AU, SEARCH, CITIES, NAME = bands.REGIONS["AU"], receiver.SEARCH["AU"], carriers.CITIES, carriers.PLMN.get


def reaches(mhz, chip):
    """do the settings and this chip accept the satellite frequency?"""
    with tempfile.TemporaryDirectory() as d:
        try: receiver.Receiver(settings.load({"DATA_DIR": d, "REGION": "AU", "SAT_FREQ_MHZ": str(mhz)}, R), None).suit(chip); return True
        except ValueError: return False


def refused(region):
    try: settings.load({"REGION": region}, R); return False
    except SystemExit: return True


def missed(search):
    """centres of LTE channels, 5 MHz wide or more, that a licence in the table allows and no tuning of the cell search covers"""
    return {f / 2 for q in CITIES.values() for L in q.values() for a, z, _ in L for f in range(2 * a + 5, 2 * z - 4) if not any(abs(lo - f / 2) <= 6.9 for lo in search)}


def towers(sat):
    """what the export calls a tower while satellites are looked for on sat: heard were one cell on each channel of Telstra's satellites, and the tower that lies across both"""
    S = survey.Survey(sat); [S.add(dict(type="cell", tech="LTE", ts_utc=receiver.utc(0), fc_mhz=f, pci=7, tier="MIB", bw_mhz=w)) for f, w in ((2622.5, 5), (2625.0, 10), (2627.5, 5))]; return [q["freq_mhz"] for q in S.rows("towers")]


def plan():
    """the preset and the table, without a receiver"""
    sweep = lambda chip: [(f[9], f[9] + f[10] * (f[11] - 1)) for f in (bands.fit(k, chip) for k in bands.heard_by(chip, "AU"))]; rest = [(2110, 2170), (2200, 2290), (2620, 2690)]; edge = {3: (1805, 1880), 1: (2110, 2170), 7: (2620, 2690)}
    return {"settings: AU in small letters, too; control: AUS, NZ and Australia are refused": settings.load({"REGION": "au"}, R)["REGION"] == "AU" and all(map(refused, ("AUS", "NZ", "Australia"))),
            "sweeps: five bands, and on an S3 Band 3 only from 1830 MHz on": sweep("esp32c6") == [(2400, 2484), (1805, 1880), *rest] and sweep("esp32s3") == [(2400, 2484), (1830, 1880), *rest],
            "2622.5 and 2627.5 MHz are in reach of C6 and S3; control: 1807.5 is not in reach of an S3": carriers.D2C == (2622.5, 2627.5) and all(reaches(f, c) for f in carriers.D2C for c in ("esp32c6", "esp32s3")) and reaches(1807.5, "esp32c6") and not reaches(1807.5, "esp32s3"),
            "the cell search covers every licensed channel; control: with any one tuning less it does not": not missed(SEARCH) and all(missed([q for q in SEARCH if q != lo]) for lo in SEARCH),
            "table: eight cities, blocks in order, inside their band, without overlap": len(CITIES) == 8 and all(edge[b][0] <= L[0][0] and L[-1][1] <= edge[b][1] and all(a < z and w in carriers.PLMN.values() for a, z, w in L) and all(x[1] <= y[0] for x, y in zip(L, L[1:])) for q in CITIES.values() for b, L in q.items()),
            "table: three networks by code; control: other codes have no name": list(map(NAME, ("505-01", "505-02", "505-03"))) == ["Telstra", "Optus", "Vodafone"] and not any(map(NAME, ("505-04", "505-1", "001-01", "310-260"))),
            "table: who is where; control: no holder on a railway frequency and beyond Band 7, no Vodafone in Band 7": [carriers.holder(*q) for q in (("Sydney", 1812.5), ("Sydney", 1842.5), ("Perth", 2140), ("Canberra", 2155), ("Darwin", 1875), ("Sydney", 1872.5), ("Hobart", 2690))] == ["Telstra", "Vodafone", "Optus", "Telstra", "Vodafone", None, None] and not any(w == "Vodafone" for q in CITIES.values() for *_, w in q[7]),
            "Direct to Cell: both channels lie in a block of Telstra in every city": all(carriers.holder(c, f + d) == "Telstra" for c in CITIES for f in carriers.D2C for d in (-2.5, 2.4)) and set(carriers.GROUND) == {"Sydney", "Melbourne", "Brisbane"},
            "export: who looks for satellites on one channel gets neither among the towers, but the tower across both; control: looking elsewhere leaves all three": towers(2622.5) == towers(2627.5) == [2625.0] and towers(1992.5) == [2622.5, 2625.0, 2627.5]}


def listen(chip, rounds, search, mhz, mnc, silent=False, pin="auto"):
    """rounds of the live receiver with one tower -> board, orders, settings, records, records by type. silent: no satellites, only the tower is in their recording"""
    assert set(search) <= set(SEARCH); L = []; board = SyntheticBoard(chip=chip, sat=2622.5, tower=mhz, nr=2649.85); board.tower = M.LTE(mhz, 50, 150, 512, M.sib1_bits("505", mnc, 1, 4242 << 8 | 7, 3), start_rb=12, cfi=2, tau=0.0011, amp=3.2); receiver.SEARCH = dict(AU=search)      # only where the synthetic world has something
    if silent: board.sky = [board.tower]
    try:
        with tempfile.TemporaryDirectory() as d: cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5", "REGION": "AU", "SAT_FREQ_MHZ": "2622.5"}, R); cfg["SERIAL_PORT"] = board.port; r = receiver.Receiver(cfg, L.append); r.orders.focus(pin); r.run(rounds)
    finally: board.close()
    return board, r.orders, cfg, L, lambda t: [q for q in L if q["type"] == t]


cells = lambda of: {(r["tech"], r["fc_mhz"], r["pci"], r["band"]) for r in of("cell")}; names = lambda of: [[NAME(p) for p in r["plmns"]] for r in of("cell_sib1")]


def satellites():
    _, orders, cfg, L, of = listen("esp32c6", 2, [2650, 1847], 1845.0, "03"); r = federation.summary({**cfg, "SHARE_LOCATION_PRECISION": "none"}, L, 1893456000, "0" * 32)      # checked against collector/schema.py in there
    return {"C6: satellites named by SIB1 on 2622.5 MHz": {(r["pci"], r["sib1"]["enb_id"], r["fc_mhz"]) for r in of("sat_detection") if r["sib1"]} == {(211, 90007, 2622.5), (87, 90007, 2622.5), (340, 90031, 2622.5)}, "C6: 40 ms lock there": any(w["mode"] == "locked 40 ms" and w["locked_hits"][0] >= .98 * w["locked_hits"][1] for w in of("sat_dwell")),
            "C6: two rounds sweep all bands of the region and no other": {b["band"] for b in of("band")} == set(AU) and orders.BANDS == ("auto", "2622.5", *AU), "C6: LTE tower in Band 3, 5G cell in Band 7": cells(of) == {("LTE", 1845.0, 150, "1.8 GHz (3)"), ("5G NR", 2649.85, 123, "2.6 GHz (7)")},
            "C6: the network in the SIB1 of the tower is the holder in the table": names(of) == [["Vodafone"]] == [[carriers.holder("Brisbane", 1845.0)]], "the collector as it is takes the report, all five bands in it": {b["band"] for b in r["bands"]} == set(AU) and r["satellites"]["sib1"] > 0}


def tower():
    board, _, _, _, of = listen("esp32s3", 1, [2626], 2625.0, "01", silent=True, pin="1805-1880"); b = {r["band"]: r for r in of("band")}["1805-1880"]; tuned = [int(c.split()[1]) / (1000 if c[:2] == "PN" else 1) for c in board.commands if c[:3] in ("PN ", "FRE")]
    return {"control, S3: a tower on 2625.0 MHz is no satellite on 2622.5": not of("sat_detection") and [w["cells"] for w in of("sat_dwell")] == [0], "and it was loud enough: found as a tower of Telstra in Band 7": cells(of) == {("LTE", 2625.0, 150, "2.6 GHz (7)")} and names(of) == [["Telstra"]],
            "S3: Band 3 swept from 1830 to 1880 MHz, and nothing tuned below": b["f0_mhz"] == 1830 and b["f0_mhz"] + b["step_mhz"] * (len(b["avg_db"]) - 1) == 1880 and min(tuned) >= 1830}


def antenna():
    """scripts/antenna_check.py: its table against bands.py, then a session per region with a synthetic board that has one tower in Band 3"""
    def session(region, tower=1845.0):
        out, keys = io.StringIO(), iter(["", "", "", "", "q"]); board = SyntheticBoard(tower=tower); argv, sys.argv = sys.argv, ["antenna_check.py", board.port, "--region", region.lower()]; antenna_check.input = lambda *_: next(keys)
        try:
            with contextlib.redirect_stdout(out): code = antenna_check.main()
        finally: sys.argv = argv; board.close()
        t = out.getvalue(); return code, {l[2:20].strip(): l.split("  ")[-1] for l in t[t.index("Strongest rise"):].splitlines() if " MHz" in l}, board.commands
    key = lambda B: "%d-%d" % B[7:]; same = all(B[1:6] == (q := bands.BANDS[key(B)])[2:7] and q[8] == 1 or key(B) == "2400-2484" for L in antenna_check.REGIONS.values() for B in L); cell = lambda r: {k for k in bands.REGIONS[r] if k not in ("2200-2290", "2320-2345", "5745-5825") and not (r == "US" and k == "2496-2690")}
    A, U = session("AU"), session("US"); near = lambda q: q in {"clear, at %d MHz" % f for f in range(1841, 1850)}
    return {"antenna check: the bands of each region, tuned as in bands.py": same and set(antenna_check.REGIONS) == set(bands.REGIONS) and all({key(B) for B in L} == cell(r) for r, L in antenna_check.REGIONS.items()), "antenna check, AU: the tower in Band 3 follows the switch": A[0] == 0 and near(A[1]["Cellular 1.8 GHz"]) and "clear" not in A[1]["Cellular 2.1 GHz"],
            "control: with the bands of the US the same tower is not seen": "Cellular 1.8 GHz" not in U[1] and not any(near(v) for v in U[1].values()), "antenna check: the switch ends on the board antenna, and only receive commands were sent": A[2][-1] == "ANT 0" and {c.split()[0] for c in A[2]} <= {"SYNC", "FSID", "BANDWIDTH", "FREQ", "GAIN", "ANT", "PN"}}


def main():
    checks = {**plan(), **satellites(), **tower(), **antenna()}
    for k, v in checks.items(): print("PASS" if v else "FAIL", k)
    return not all(checks.values())


if __name__ == "__main__": sys.exit(main())
