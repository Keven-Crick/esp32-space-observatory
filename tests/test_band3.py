#!/usr/bin/env python3
"""test_band3.py: LTE Band 3, 1805 to 1880 MHz, from the tuning commands to SIB1. No hardware: synthetic towers and satellites, and a synthetic board that tunes like the real ones. There FREQ says OK to less than
1842 MHz and goes elsewhere. Up to v1.5.0 this kept towers below about 1840 MHz and satellites on 1807.6 MHz out of every recording, and all tests passed.
Exit code 0 only if all holds. Needs NumPy, pyserial and the compiled decoders. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import os, pathlib, sys, tempfile
R = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(R), str(R.parent / "observatory")]
import receiver, settings                                                # receiver puts decoders/ on the path
import bands                                                             # noqa: E402
from synthetic_board import M, SyntheticBoard
NEW, OLD = receiver.tuning, lambda lo: ("FREQ %d" % lo,)


def tower(mhz, nrb=50, start=12, nprb=6, cfi=2, amp=3.2): return M.LTE(mhz, nrb, 150, 512, M.sib1_bits("001", "01", 3, 4242 << 8 | 7, 3), start_rb=start, nprb=nprb, cfi=cfi, tau=0.0011, amp=amp)


def refused(f, *a):
    try: f(*a); return False
    except ValueError: return True


def station(d, sat, port=None): cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5", "REGION": "EU", "SAT_FREQ_MHZ": str(sat)}, R); cfg["SERIAL_PORT"] = port; return cfg


def search(chip, sat=1992.5):
    """the Band 3 tunings of the search for towers, or None if this chip cannot have that satellite frequency"""
    with tempfile.TemporaryDirectory() as d: r = receiver.Receiver(station(d, sat), None); return None if refused(r.suit, chip) else [lo for lo in r.search if lo < 1900]


def plan():
    osc = {c: SyntheticBoard.OSC[c][0] for c in ("esp32c6", "esp32s3")}; pll = {lo: int(NEW(lo)[1].split()[1]) / 1000 for lo in (1812, 1811, 1823, 1835)}
    return {"EARFCN 1226 is 1807.6 MHz, and all 750 of the band there and back; control: 1199, 1950, 1226.5, 1804.9, 1880 and 1807.65 MHz are refused": bands.band3_mhz(1226) == 1807.6 and bands.band3_earfcn(1842.5) == 1575 and all(bands.band3_earfcn(bands.band3_mhz(n)) == n for n in range(1200, 1950)) and all(refused(bands.band3_mhz, n) for n in (1199, 1950, 1226.5)) and all(refused(bands.band3_earfcn, f) for f in (1804.9, 1880, 1807.65)),
            "below 1842 MHz SY follows FREQ, with 6/5 of the frequency: in reach of the oscillator of a C6, and from 1830 MHz on of an S3; from 1842 MHz on FREQ alone, as ever": pll == {1812: 2174.4, 1811: 2173.2, 1823: 2187.6, 1835: 2202.0} and [[lo for lo, f in pll.items() if f >= a] for a in osc.values()] == [list(pll), [1835]] and NEW(1841) == ("FREQ 1841", "SY 2209200 1") and NEW(1842) == OLD(1842),
            "towers: a C6 looks for them with all six tunings, an S3 from 1835 MHz on": search("esp32c6") == [1811, 1823, 1835, 1847, 1859, 1871] and search("esp32s3") == [1835, 1847, 1859, 1871],
            "satellites: an S3 takes 1825.5 MHz and more, 1835 to 1865 included; control: 1825.4 and 1807.6 only a C6": all(search("esp32s3", f) for f in (1825.5, 1835, 1850, 1865)) and [bool(search(c, f)) for f in (1825.4, 1807.6) for c in osc] == [True, False] * 2}


def heard(chip, lo, mhz, how=NEW, frames=60):
    """one recording of the live receiver, tower on mhz and satellites on 1807.6 MHz -> (what the decoder for that finds, the LO that the snapshots name)"""
    board = SyntheticBoard(chip=chip, sat=1807.6); board.tower = tower(mhz); receiver.tuning = how
    try:
        with tempfile.TemporaryDirectory() as d:
            r = receiver.Receiver(station(d, 1992.5), None); r.b = receiver.Board(board.port)
            try: p, _ = r.record("x.bin", frames, lo)
            finally: r.release()
            b = pathlib.Path(p).read_bytes(); los = {receiver.HDR.unpack_from(b, i + 13)[7] for i in range(0, len(b), 13 + receiver.HDR.size + M.NS + 4)}
            C = receiver.tool("c6_live_det", p, 2.5, mhz)["cells"] if mhz == 1807.6 else receiver.tool("c6_band_det", "lte", p, lo, 2.5)["cells"]; return [(c.get("fc_mhz", mhz), c["pci"]) for c in C], los
    finally: receiver.tuning = NEW; board.close()


def tunings():
    return {"S3, LO on 1835 MHz: a tower on 1832.5 is found": heard("esp32s3", 1835, 1832.5) == ([(1832.5, 150)], {1835}), "control, FREQ alone as up to v1.5.0: it is not": heard("esp32s3", 1835, 1832.5, OLD) == ([], {1835}),
            "C6, LO on 1811 and 1823 MHz: towers on 1807.5 and 1826.6 are found": heard("esp32c6", 1811, 1807.5) == ([(1807.5, 150)], {1811}) and heard("esp32c6", 1823, 1826.6) == ([(1826.6, 150)], {1823}),
            "control, FREQ alone: of three satellites on 1807.6 MHz a C6 hears none": heard("esp32c6", 1812, 1807.6, OLD, 110) == ([], {1812})}


def uk():
    """one round of a C6 with the UK settings of the README, and a tower on 1832.5 MHz"""
    L = []; board = SyntheticBoard(sat=1807.6, tower=1832.5); board.tower = tower(1832.5); every = receiver.SEARCH; receiver.SEARCH = dict(EU=[1835])
    try:
        with tempfile.TemporaryDirectory() as d: r = receiver.Receiver(station(d, 1807.6, board.port), L.append); r.orders.focus("1805-1880"); r.run(1)
    finally: board.close(); receiver.SEARCH = every
    of = lambda t: [r for r in L if r["type"] == t]; W = of("sat_dwell")[0]; b = {r["band"]: r for r in of("band")}["1805-1880"]
    return {"UK: satellites on 1807.6 MHz named by SIB1, with the 40 ms lock": {(r["pci"], r["sib1"]["enb_id"], r["fc_mhz"]) for r in of("sat_detection") if r["sib1"]} == {(211, 90007, 1807.6), (87, 90007, 1807.6), (340, 90031, 1807.6)} and W["mode"] == "locked 40 ms" and W["locked_hits"][0] >= .98 * W["locked_hits"][1],
            "UK: the panorama shows the tower on 1832.5 MHz": (b["f0_mhz"], b["f0_mhz"] + b["step_mhz"] * (len(b["avg_db"]) - 1)) == (1805, 1880) and 1827 < b["external_peak_mhz"] < 1838,
            "UK: and after the panorama, which ends SY, it is decoded with its network": [(r["fc_mhz"], r["pci"], r["bw_mhz"], r["band"]) for r in of("cell")] == [(1832.5, 150, 10, "1.8 GHz (3)")] and [(r["plmns"], r["tac"]) for r in of("cell_sib1")] == [(["001-01"], 3)]}


def widths():
    """the widths of LTE in Band 3. Every snapshot holds subframe 0 or 5, those with MIB and SIB1, so that few are enough"""
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for mhz, lo, w, t in ((1842.0, 1847, 10, tower(1842.0)), (1855.0, 1859, 15, tower(1855.0, 75, 40, 8)), (1855.0, 1859, 20, tower(1855.0, 100, 48, 8)), (1855.0, 1859, 5, tower(1855.0, 25, 6, cfi=3, amp=1.5))):
            p = os.path.join(d, "%d.bin" % w); M.write(p, lo, [0.01109 + 0.045 * i for i in range(60)], lambda x: t(x, lo), w); sib = lambda **e: [c.get("raw_hex") for c in receiver.tool("tower_sib1", p, lo, 2.5, **e)["cells"]]
            mib = [(c["fc_mhz"], c["pci"], c["bw_mhz"], c["tier"]) for c in receiver.tool("c6_band_det", "lte", p, lo, 2.5)["cells"]] == [(mhz, 150, w, "MIB")]
            if w == 10:
                e = tower(mhz, start=0, nprb=8); q = os.path.join(d, "8.bin"); M.write(q, lo, [0.01109 + 0.045 * i for i in range(60)], lambda x: e(x, lo), w)
                out["10 MHz: SIB1 on 8 resource blocks, no multiple of the block group of 3"] = [c.get("raw_hex") for c in receiver.tool("tower_sib1", q, lo, 2.5)["cells"]] == [e.sib1_hex]
            if w == 10: out["control, wrong RNTI or shuffled snapshots: no SIB1"] = not any(sib(RNTI="0xFFFE") + sib(SHUFFLE="3"))
            if w > 5: out["tower on %.1f MHz, %d MHz wide: MIB, and SIB1 to the bit" % (mhz, w)] = mib and sib() == [t.sib1_hex]
            else: out["5 MHz wide: MIB, but no SIB1 from the decoder for towers; in the format of Direct to Cell and as SAT_FREQ_MHZ, SIB1 to the bit"] = mib and sib() == [None] and [c["sib1_hex"] for c in receiver.tool("c6_live_det", p, 2.5, mhz)["cells"]] == [t.sib1_hex]
        for start, nprb, cfi in ((2, 6, 3), (0, 8, 3), (6, 5, 2), (6, 6, 1)):      # not the format of Direct to Cell over the US: the decoder has to read it from the DCI
            t = tower(1855.0, 25, start, nprb, cfi, 1.5); p = os.path.join(d, "f.bin"); M.write(p, 1859, [0.01109 + 0.045 * i for i in range(60)], lambda x: t(x, 1859), 5)
            out["5 MHz wide, SIB1 on %d blocks from %d on, %d control symbols: to the bit" % (nprb, start, cfi)] = [(c["sib1_hex"], c["sib1_rb_start"], c["dci_1a_confirmed"]) for c in receiver.tool("c6_live_det", p, 2.5, 1855.0)["cells"]] == [(t.sib1_hex, start, True)]
    return out


def main():
    checks = {**plan(), **tunings(), **uk(), **widths()}
    for k, v in checks.items(): print("PASS" if v else "FAIL", k)
    return not all(checks.values())


if __name__ == "__main__": sys.exit(main())
