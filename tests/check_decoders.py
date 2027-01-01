#!/usr/bin/env python3
"""check_decoders.py: every decoder on the synthetic recordings: what is in them must come out, bit for bit, and the negative controls must stay empty.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import copy, ctypes, json, os, pathlib, random, struct, subprocess, sys, tempfile, zlib
R = pathlib.Path(__file__).resolve().parent.parent; D, S = R / "decoders", R / "samples"; sys.path[:0] = [str(D), str(D / "nr"), str(S), str(R / "positioning"), str(R / "scripts"), str(R / "observatory")]
import make_samples as M                                                 # before NumPy, which it keeps on one thread
import numpy as np
import bands, blind_geo, demo_constellation, firmware_tx_audit, nrmib, orbit, receiver, rrc, sched_sib1, sgp4_passes, sib1_check, sib1head, type0      # noqa: E402
bad = []


def check(what, ok): print("PASS" if ok else "FAIL", what, flush=True); ok or bad.append(what)
def run(*a, **env): r = subprocess.run([str(x) for x in a], capture_output=True, text=True, env={**os.environ, **env}); assert r.returncode == 0, (a, r.stderr[-300:]); return r.stdout
def js(*a, **env): return json.loads(run(*a, **env))
def build(d, name, src, *f): run("gcc", "-O2", "-std=gnu11", "-ffast-math", "-w", *f, "-o", d / name, *[D / s for s in src], "-lm"); return d / name


sat = S / "d2c_1997.bin"; want = {c.pci: c.sib1_hex for c in M.SKY}; A = js(D / "c6_live_det", sat, 2.5); got = {c["pci"]: c for c in A["cells"]}
check("satellites: 3 cells, all SIB1 bytes exact, DCI 1A confirmed", {k: c["sib1_hex"] for k, c in got.items()} == want and all(c["dci_1a_confirmed"] for c in got.values()))
off = {c["pci"]: c for c in js(D / "c6_live_det", sat, 1.5)["cells"]}; check("satellites: Doppler within 10 Hz, drift within 10 Hz/s, delay within 0.5 us; 1 ppm of crystal error moves all Doppler by 2 kHz and no drift", all(abs(got[c.pci]["doppler_hz"] - c.f - c.a * (got[c.pci]["utc_of_doppler"] - M.EPOCH - c.tr)) <= 10 and abs(got[c.pci]["drift_hz_s"] - c.a) <= 10 and abs(off[c.pci]["drift_hz_s"] - c.a) <= 10 and abs(off[c.pci]["doppler_hz"] - got[c.pci]["doppler_hz"] + 1992.5) <= 20 and abs(got[c.pci]["delay_us"] - c.tau * 1e6) < .5 for c in M.SKY))
check("satellites: the tuning is that of the recording, also for a frequency that is a trifle below the step to the next one", {c["pci"]: c["sib1_hex"] for c in js(D / "c6_live_det", sat, 2.5, 1992.49995)["cells"]} == want)
check("SIB1 parses: network 001-01, satellites 90007 and 90031", {(rrc.message(h)["enb_id"], rrc.message(h)["plmn_IdentityList"][0]["mcc"]) for h in want.values()} == {(90007, "001"), (90031, "001")})
P = sched_sib1.plan(sched_sib1.read_cycles(sat), A, 2.5); T, frac, phi0, _ = P[2]; g = 160e6 * (1 + 2.5e-6); hits = sched_sib1.verify_hits(P[1], 2.5, [k * T + (k * frac >> 16) + phi0 for k in range(300, 500)]); c = next(c for c in M.SKY if c.pci == P[0]); ok = 0
for k in range(300, 500):                                                  # against the generator, not against the planner's own formula: is subframe 5 of an even frame inside the snapshot?
    t = (k * T + (k * frac >> 16) + phi0) / g; d = t - c.tr; u = t - (c.tau - (c.f * d + .5 * c.a * d * d) / c.mhz * 1e-6); n = round((u - .005) / .02); ok += -2e-5 < n * .02 + .005 - u + 16e-6 and n * .02 + .006 - u <= 16380 / 16e6 + 2e-6
check("40 ms lock: 200 of 200 snapshots hold all of SIB1 (%s, generator says %d)" % (hits, ok), hits == (200, 0, 200) and ok == 200)
with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t); src = ("c6_live_det.c", "ltedec.c")
    o = M.LTE(1855.0, 25, 150, 512, list(M.TOWER.block), start_rb=0, nprb=8, cfi=2, tau=0.0011, amp=1.5); M.write(t / "o.bin", 1859, [0.01109 + 0.045 * i for i in range(60)], lambda x: o(x, 1859), 5); other = lambda exe, f=t / "o.bin": [(q["pci"], q["sib1_hex"]) for q in js(exe, f, 2.5, 1855)["cells"]]
    check("SIB1 on 8 blocks and 2 control symbols, not as over the US: bytes exact", other(D / "c6_live_det") == [(150, o.sib1_hex)])
    class PhichLTE(M.LTE):                                                  # 5 MHz cell with PHICH Ng=1 (g=4 groups) instead of Ng=1/6 (g=1)
        def pbch(s, sfn):
            b = M.bits(2, 3) + [0, 1, 0] + M.bits(sfn >> 2, 8) + [0] * 10; w = M.tail_biting(b + M.crc(b, 0x1021, 16)); o0 = M.conv_order(40); e = np.array([w[o0[i % 120]] for i in range(1920)]) ^ M.gold(s.pci, 1920); x = M.qpsk(e[480 * (sfn % 4):480 * (sfn % 4) + 480]); re = [(l, s.n // 2 - 36 + k) for l in range(4) for k in range(72) if l > 1 or k % 3 != s.pci % 3]
            return [(7 + l, k, v) for (l, k), v in zip(re, x)]
        def pdcch(s, rv):
            rb, id_, N2 = s.nrb, s.pci, 2 * s.nrb; used = {(id_ % N2 + i * rb // 2) % N2 for i in range(4)}; fr = [k for k in range(N2) if k not in used]; g = (6 * rb + 47) // 48
            for a in range(g): used |= {fr[(id_ + a + i * len(fr) // 3) % len(fr)] for i in range(3)}
            od = [(l, k) for k in range(s.n) for l in range(s.cfi) if (k % 4 == 0 if l else k % 6 == 0 and k // 6 not in used)]; N = len(od); R0 = (N + 31) // 32; z = [32 * q + M.PC[c] - (32 * R0 - N) for c in range(32) for q in range(R0) if 32 * q + M.PC[c] >= 32 * R0 - N]; of = [None] * N
            for i in range(N): of[z[(i + id_) % N]] = od[i]
            r = int(np.ceil(np.log2(rb * (rb + 1) / 2))); n = 15 + r; n += n in (12, 14, 16, 20, 24, 26, 32, 40, 44, 56); b = [0] * n; b[0] = 1; b[2:2 + r] = M.bits(rb * (s.nprb - 1) + s.start, r); b[2 + r:7 + r] = M.bits(6, 5); b[11 + r:13 + r] = M.bits(rv, 2)
            c = b + [x ^ 1 for x in M.crc(b, 0x1021, 16)]; w = M.tail_biting(c); o0 = M.conv_order(len(c)); e = np.array([w[o0[i % len(o0)]] for i in range(72 * s.L)]) ^ M.gold(5 << 9 | id_, 72 * (s.cce + s.L))[72 * s.cce:]; x = M.qpsk(e); out = []
            for i in range(9 * s.L): l, k0 = of[9 * s.cce + i]; ks = [k for k in range(k0, k0 + 6) if k % 3 != id_ % 3] if l == 0 else range(k0, k0 + 4); out += [(l, k, v) for k, v in zip(ks, x[4 * i:4 * i + 4])]
            return out
    p1 = PhichLTE(1855.0, 25, 150, 512, list(M.TOWER.block), start_rb=0, nprb=8, cfi=2, tau=0.0011, amp=1.5); M.write(t / "p1.bin", 1859, [0.01109 + 0.045 * i for i in range(60)], lambda x: p1(x, 1859), 6)
    p1_cells = js(D / "c6_live_det", t / "p1.bin", 2.5, 1855)["cells"]
    check("SIB1 with PHICH Ng=1 (g=4 groups) via DCI 1A: bytes exact", [(q["pci"], q["sib1_hex"], q["dci_1a_confirmed"]) for q in p1_cells] == [(150, p1.sib1_hex, True)])
    # two parts of 7 and 5 s with the same satellite, and 12 s between them. What the second part adds to the MIB shows whether the cell was followed to it
    cell = copy.copy(M.SKY[0]); cell.a, cell.amp, cell.cache = -40.0, .5, {}; step = .03624; part = lambda a, z: [a + step * i for i in range(int((z - a) / step))]; there = lambda x, a, z: cell(x, 1997) if x[0] < a or x[0] >= z else 0 * x

    def mib(starts, signal): M.write(t / "gap.bin", 1997, starts, signal, 7); q = js(D / "c6_live_det", t / "gap.bin", 2.5)["cells"]; return q[0]["mib_sigma"] if [k["pci"] for k in q] == [211] else 0
    gone = mib(part(.01, 24), lambda x: there(x, 7, 19)); paused = mib(part(.01, 7) + part(19, 24), lambda x: cell(x, 1997)); still = mib(part(.01, 7) + part(19, 24), lambda x: cell(x if x[0] < 7 else x - 12, 1997)); both = mib(part(.01, 7) + part(19, 34), lambda x: there(x, 7, 29)); seen = " (MIB %.0f, %.0f)"
    check("12 s in which nothing was recorded, because the computer was decoding: the cell is followed across" + seen % (paused, gone), gone > 40 and paused > 1.2 * gone)
    check("control, 12 s recorded without the cell: it is given up after 9 s, and also when 10 s without it follow such a pause" + seen % (gone, both), gone > 40 and .95 < both / gone < 1.05)
    check("control, a cell for which no time passed in the pause is not taken for it: the pause counts as time" + seen % (still, gone), gone > 40 and .95 < still / gone < 1.05)
    # Doppler and drift can only be found together, and only in a window that is not cut short by a pause: 1 s, a pause, then 10 s
    fast = [copy.copy(k) for k in M.SKY[1:]]
    for k, f, a in zip(fast, (-500, -1900), (-115, 120)): k.f, k.a, k.tr, k.amp, k.cache = f, a, 20.0, .3, {}
    M.write(t / "fast.bin", 1997, part(.01, 1) + part(14.3, 24.3), lambda x: sum(k(x, 1997) for k in fast), 9); q = {k["pci"]: k["drift_hz_s"] for k in js(D / "c6_live_det", t / "fast.bin", 2.5)["cells"]}; q = [q.get(k.pci) for k in fast]
    check("satellites that drift by -115 and 120 Hz/s, after a pause: within 15 Hz/s %s" % q, None not in q and all(abs(v - k.a) <= 15 for v, k in zip(q, fast)))
    # the first look of an ESP32-S3 over its UART, one snapshot every 186 ms: a piece of 2 s and a window of 8 s would hold too few of them, and the weak satellite never reaches the 4.5 sigma of the SSS that are asked for at a normal pace
    slow = [copy.copy(k) for k in M.SKY[:2]]; look = lambda n, signal, seed: (M.write(t / n, 1997, [.01 + .18624 * i for i in range(110)], signal, seed), {q["pci"]: q["sib1_hex"] for q in js(D / "c6_live_det", t / n, 2.5)["cells"]})[1]
    for k, a in zip(slow, (.4, .14)): k.amp, k.cache = a, {}
    q = look("slow.bin", lambda x: sum(k(x, 1997) for k in slow), 12); n = look("none.bin", lambda x: 0 * x, 11); check("110 snapshots in 20 s: a strong satellite with its SIB1 and a weak one, no other cell; control, noise: no cell", sorted(q) == [87, 211] and q[211] == want[211] and not n)
    # up to 10.4 kHz of Doppler, as with a crystal that is 1 to 2 ppm off. From 7.5 kHz the PSS filter for 0 Hz has its highest peak at a wrong place; a strong cell a little beyond 6 kHz used to come out with a wrong Doppler and drift
    starts = [.01 + .03624 * i for i in range(300)]
    for what, pci, f, amp in (("strong satellite at 7.2 kHz", 154, 7200., 1.), ("weak satellite at -9.5 kHz", 160, -9500., .15)):
        k = M.LTE(2687.5, 25, pci, 512, list(M.TOWER.block), start_rb=0, nprb=8, cfi=2, tau=.0019, doppler=f, drift=-60., t_ref=5.4, amp=amp); M.write(t / "far.bin", 2692, starts, lambda x: k(x, 2692), 11); q = js(D / "c6_live_det", t / "far.bin", 2.5, 2687.5)["cells"]
        check(what + ": Doppler within 20 Hz, drift within 10 Hz/s, SIB1 bytes exact %s" % [(c["pci"], c["doppler_hz"], c["drift_hz_s"]) for c in q], len(q) == 1 and q[0]["pci"] == pci and abs(q[0]["doppler_hz"] - f + 60 * (q[0]["utc_of_doppler"] - M.EPOCH - 5.4)) <= 20 and abs(q[0]["drift_hz_s"] + 60) <= 10 and q[0]["sib1_hex"] == k.sib1_hex)
    M.write(t / "far.bin", 2692, starts, lambda x: 0 * x, 13); check("control, noise alone on 2687.5 MHz: no cell", js(D / "c6_live_det", t / "far.bin", 2.5, 2687.5)["cells"] == [])
    # a busy sky. The false peaks of two strong satellites far away must not push out the weak one nearby, which has the same PSS. The one at 5.6 kHz is there for 3 s only, and the filters for 0 and 8.4 kHz both hear it. The last one is beyond the search, and must not come out with a wrong Doppler
    busy = [M.LTE(2687.5, 25, pci, 100, M.sib1_bits("001", "01", 1, 90007 << 8 | pci % 256, 25), tau=tau, doppler=f, drift=a, t_ref=5.4, amp=amp) for pci, tau, f, a, amp in ((154, .0019, 7200., -60., 1.), (211, .00321, 7000., 40., 1.), (301, .0052, 900., 20., .25), (87, .0043, 5600., -60., .6), (260, .0061, 11300., 30., 1.))]
    M.write(t / "busy.bin", 2692, starts, lambda x: sum(k(x, 2692) for k in busy if k.pci != 87 or 3 <= x[0] < 6), 21); q = {c["pci"]: c for c in js(D / "c6_live_det", t / "busy.bin", 2.5, 2687.5)["cells"]}
    err = {k.pci: (round(q[k.pci]["doppler_hz"] - k.f - k.a * (q[k.pci]["utc_of_doppler"] - M.EPOCH - 5.4)), round(q[k.pci]["drift_hz_s"] - k.a)) for k in busy if k.pci in q}
    check("busy sky: four satellites within 10.4 kHz, each within 20 Hz and 10 Hz/s, and none for the one beyond %s" % err, sorted(q) == [87, 154, 211, 301] == sorted(err) and all(abs(f) <= 20 and abs(a) <= 10 for f, a in err.values()))
    for name, f in (("wrong RNTI", "-DSI_RNTI=0xFFFEu"), ("cell ID + 1", "-DSIB_ID=1"), ("odd frames", "-DSIB_FRAME=1")):
        x = build(t, "x", src, f); check("control, " + name + ": no SIB1", not any(q["sib1_hex"] for q in js(x, sat, 2.5)["cells"])); check("control, " + name + ", not as over the US: cell found, no SIB1", other(x) == [(150, None)])
        if name == "wrong RNTI": check("control, PHICH Ng=1 with wrong RNTI: cell found, no SIB1", other(x, t / "p1.bin") == [(150, None)])
    b = sat.read_bytes(); L = 16444 + 5; r = random.Random(1); F = [bytearray(b[i:i + L]) for i in range(0, len(b), L)]
    for q in F: q[21:29] = struct.pack("<Q", struct.unpack("<Q", q[21:29])[0] + r.randrange(1600000)); q[-4:] = struct.pack("<I", zlib.crc32(q[13:-4]))
    (t / "s.bin").write_bytes(b"".join(F)); check("control, start times shuffled: no cell", js(D / "c6_live_det", t / "s.bin", 2.5)["cells"] == [])
    ev = lambda exe, f=sat: [json.loads(l) for l in run(exe, f, 2.5).splitlines()]; E = {n: ev(D / "onchip" / n) for n in ("rx_host", "rx_host_ring")}; sib = {n: {e["pci"]: e["hex"] for e in L if e["ev"] == "sib1"} for n, L in E.items()}
    check("on-chip receiver, integers only: MIB of all 3 cells", all({e["pci"] for e in L if e["ev"] == "mib"} == set(want) for L in E.values())); check("on-chip receiver: SIB1 identical to the floating-point decoder (%d and %d of 3)" % (len(sib["rx_host"]), len(sib["rx_host_ring"])), sib["rx_host_ring"] == want and sib["rx_host"] and sib["rx_host"].items() <= want.items())
    check("control, on-chip receiver with shuffled times: nothing decoded", not any(e["ev"] in ("mib", "sib1") for n in E for e in ev(D / "onchip" / n, t / "s.bin")))
    M.write(t / "tone.bin", 1997, [0.036 * i for i in range(60)], lambda u: 12.0 * np.exp(-2j * np.pi * 4.5e6 * u), 8)
    check("control, on-chip receiver on full-scale CW tone: clean exit, no false decode", not any(e["ev"] in ("mib", "sib1") for e in ev(D / "onchip" / "rx_host", t / "tone.bin")))
    # 144-bit SIB1 (e.g. NTT docomo 440-26): blind PDSCH without DCI 1A (tests TB[] directly), with DCI 1A (MCS 5), on-chip integer receiver, and wrong-RNTI control
    d_bits = M.sib1_bits("440", "26", 1234, 4242 << 8 | 1, 1)
    d_blind = M.LTE(1992.5, 25, 150, 512, d_bits, start_rb=0, nprb=6, cfi=3, tau=0.0011, doppler=900.0, drift=-45.0, t_ref=5.0, amp=1.5, tbs=144, send_pdcch=False)
    d_dci = M.LTE(1992.5, 25, 150, 512, d_bits, start_rb=0, nprb=6, cfi=3, tau=0.0011, doppler=900.0, drift=-45.0, t_ref=1.3, amp=1.5, tbs=144, send_pdcch=True)
    M.write(t / "s144_blind.bin", 1997, [0.01 + 0.03624 * i for i in range(300)], lambda u: d_blind(u, 1997), 11)
    M.write(t / "s144_dci.bin", 1997, [0.01109 + 0.045 * i for i in range(60)], lambda u: d_dci(u, 1997), 12)
    c144b = js(D / "c6_live_det", t / "s144_blind.bin", 2.5, 1992.5)["cells"]
    c144d = js(D / "c6_live_det", t / "s144_dci.bin", 2.5, 1992.5)["cells"]
    r144 = rrc.message(d_blind.sib1_hex)
    check("144-bit SIB1 (docomo size): blind PDSCH without DCI 1A decodes exact bytes and 440-26",
          [(q["pci"], q["sib1_tbs"], q["sib1_hex"], q["dci_1a_confirmed"]) for q in c144b] == [(150, 144, d_blind.sib1_hex, False)]
          and len(d_blind.sib1_hex) == 36 and (r144["plmn_IdentityList"][0]["mcc"], r144["plmn_IdentityList"][0]["mnc"]) == ("440", "26"))
    check("144-bit SIB1 (docomo size): with DCI 1A (MCS 5) confirms DCI and exact bytes",
          [(q["pci"], q["sib1_tbs"], q["sib1_hex"], q["dci_1a_confirmed"]) for q in c144d] == [(150, 144, d_dci.sib1_hex, True)])
    e144 = {n: {e["pci"]: (e["tbs"], e["hex"]) for e in ev(D / "onchip" / n, t / "s144_blind.bin") if e["ev"] == "sib1"} for n in ("rx_host", "rx_host_ring")}
    check("144-bit SIB1 (docomo size): on-chip integer receiver decodes exact bytes",
          e144["rx_host_ring"] == {150: (144, d_blind.sib1_hex)} and e144["rx_host"] == {150: (144, d_blind.sib1_hex)})
    x_rnti = build(t, "x144", src, "-DSI_RNTI=0xFFFEu")
    check("control, 144-bit SIB1 with wrong RNTI: no SIB1", not any(q["sib1_hex"] for q in js(x_rnti, t / "s144_blind.bin", 2.5, 1992.5)["cells"]))
low = S / "lte_2140.bin"; C = js(D / "c6_band_det", "lte", low, 2140, 2.5)["cells"]; check("LTE tower: MIB, 10 MHz, 1 port", [(c["fc_mhz"], c["pci"], c["bw_mhz"], c["ports"], c["tier"]) for c in C] == [(2142.0, 150, 10, 1, "MIB")])
W = js(D / "tower_sib1", low, 2140, 2.5)["cells"]; check("LTE tower: SIB1 bytes exact, every field and padding bit checked", [w.get("raw_hex") for w in W] == [M.TOWER.sib1_hex] and sib1_check.check(W[0]["raw_hex"])["complete_with_zero_padding"]); check("control, wrong RNTI and shuffled snapshots: no SIB1", not any(c.get("raw_hex") for e in ({"RNTI": "0xFFFE"}, {"SHUFFLE": "3"}) for c in js(D / "tower_sib1", low, 2140, 2.5, **e)["cells"]))
with tempfile.TemporaryDirectory() as t:      # 0.2 ms of silence in one of 110 snapshots made "inf" on 64-bit ARM, which is not JSON, and hid every tower. A recording from a real board failed in the same way
    gap = pathlib.Path(t) / "gap.bin"; b = bytearray(low.read_bytes()); f = len(b) // 110; iq = 5 + 8 + M.HDR.size; o = 40 * f + iq + 6000;      # iq: where the samples begin in a record
    b[o:o + 3200] = bytes(3200); struct.pack_into("<I", b, (40 + 1) * f - 4, zlib.crc32(b[40 * f + 13:(40 + 1) * f - 4])); gap.write_bytes(b)
    check("LTE tower with a short silence in one snapshot: same tower, same SIB1", [(c["fc_mhz"], c["pci"], c["tier"]) for c in js(D / "c6_band_det", "lte", gap, 2140, 2.5)["cells"]] == [(2142.0, 150, "MIB")] and [w.get("raw_hex") for w in js(D / "tower_sib1", gap, 2140, 2.5)["cells"]] == [M.TOWER.sib1_hex])
    for i in range(110): b[i * f + iq:i * f + iq + M.NS] = bytes(M.NS); struct.pack_into("<I", b, (i + 1) * f - 4, zlib.crc32(b[i * f + 13:(i + 1) * f - 4]))
    gap.write_bytes(b); check("control, nothing but silence: valid JSON, no tower", not js(D / "c6_band_det", "lte", gap, 2140, 2.5)["cells"] and not js(D / "tower_sib1", gap, 2140, 2.5)["cells"])
tdd_ok = sib1_check.check("58400403000101092078268010813d02640000")
fdd_tdd_bad = False
try: sib1_check.check("484004030001010920782030108281320000")
except ValueError: fdd_tdd_bad = True
check("sib1_check accepts TDD Band 41 v1130 extension and rejects TDD extension in FDD cell",
      tdd_ok["complete_with_zero_padding"] and tdd_ok["freqBandIndicator"] == 41 and tdd_ok["release_11_to_13"].get("specialSubframePatterns_v1130") in ("ssp7", "ssp9") and fdd_tdd_bad)
with tempfile.TemporaryDirectory() as t:
    ltm = pathlib.Path(t) / "lte_m.bin"; tm = M.LTE(2142.0, 50, 150, 512, list(M.TOWER.block), start_rb=12, cfi=2, tau=0.0011, amp=3.2, mib_br=(13 << 1) | 1); M.write(ltm, 2140, [0.003 * i for i in range(120)], lambda u: tm(u, 2140), 7)
    cm = js(D / "c6_band_det", "lte", ltm, 2140, 2.5)["cells"]; wm = js(D / "tower_sib1", ltm, 2140, 2.5)["cells"]
    check("LTE-M tower (Rel-13/15 MIB bits set): 10 MHz MIB and exact SIB1", [(c["fc_mhz"], c["pci"], c["bw_mhz"], c["ports"], c["tier"]) for c in cm] == [(2142.0, 150, 10, 1, "MIB")] and [w.get("raw_hex") for w in wm] == [tm.sib1_hex] and sib1_check.check(wm[0]["raw_hex"])["complete_with_zero_padding"])
    check("control, LTE-M tower with wrong RNTI/ID/odd/shuffled: no SIB1", not any(c.get("raw_hex") for e in ({"RNTI": "0xFFFE"}, {"IDOFF": "1"}, {"ODD": "1"}, {"SHUFFLE": "3"}) for c in js(D / "tower_sib1", ltm, 2140, 2.5, **e)["cells"]))
with tempfile.TemporaryDirectory() as t:                                   # a weak tower, 60 snapshots in 6.6 s, and 7 MHz away a strong signal that is there for 0.37 ms every 10 ms, like a cordless phone
    t = pathlib.Path(t); weak = copy.copy(M.TOWER); weak.amp, weak.cache = .42, {}; code = np.random.default_rng(3).uniform(0, 2 * np.pi, 1000003); phone = lambda u: 2.5 * (u % .01 < 3.7e-4) * np.exp(1j * (code[(u * 1152e3).astype(int) % len(code)] - 2 * np.pi * 5e6 * u))
    M.write(t / "both.bin", 2140, [.01 + .1103 * i for i in range(60)], lambda u: weak(u, 2140) + phone(u), 13); M.write(t / "phone.bin", 2140, [.01 + .1103 * i for i in range(60)], phone, 13); cells = lambda f, *a: [(c["fc_mhz"], c["pci"], c["tier"], abs(c["clock_ppm"] - 2.5) < .1) for c in js(D / "c6_band_det", "lte", t / f, 2140, *a)["cells"]]; one = [(2142.0, 150, "MIB", True)]
    check("weak LTE tower next to a strong pulsed signal: MIB and the right clock error, from a value that is 0.5 ppm off, and 1.5 ppm off if 2 are allowed; control, the pulsed signal alone: nothing", cells("both.bin", 3) == one and cells("both.bin", 4, 2) == one and cells("phone.bin", 4, 2) == [])
nr = S / "nr_2140.bin"; N = js(D / "nr_sync", nr, 2140, 2.5, 15)["cells"]; check("5G: PSS and SSS give cell 123 at 2141.05 MHz", [(c["fc_mhz"], c["pci"]) for c in N] == [(2141.05, 123)]); check("control, a sequence no cell uses: nothing", js(D / "nr_sync", nr, 2140, 2.5, 15, NR_CTL="20")["cells"] == [])
Q = js("python3", "-B", D / "nr/nr_decode.py", nr, 2141.05, 15, 123, 124, "--ppm", 2.5)["cells"]; X = M.NR(); check("5G: MIB, control message, SIB1 bytes exact", Q[0]["mib_blocks"] == 20 and Q[0]["sib1"]["hex"] == X.sib1_hex and Q[0]["sib1"]["cells"][0]["plmn"] == ["001-01"]); check("control, wrong cell ID: no MIB", Q[1]["mib_blocks"] == 0)
B = js(D / "c6_band_det", "ble", S / "ble_2404.bin", 2404, 37); check("Bluetooth LE: 24 of 24 packets, no address in the output", B["crc_ok"] == 24 and B["companies"] == [["FFFF", 24]] and "address" not in json.dumps(B))
Z = {c["mhz"]: c["found"] for c in js("python3", "-B", D / "siriusxm/sdars.py", S / "sdars_2333.bin", "--ppm", 2.5)["carriers"]}; check("satellite radio format: 2 carriers found, the empty place stays empty", Z == {2330.207: True, 2333.465: False, 2335.305: True}); check("control, random phases: no carrier", not any(c["found"] for c in js("python3", "-B", D / "siriusxm/sdars.py", S / "sdars_2333.bin", "--ppm", 2.5, "--control")["carriers"]))


def elements():
    """orbital elements and places at the edges of their formats"""
    e = demo_constellation.elements("DEMOSAT-99999 [DTC]", 99999, 1893456000, 53.0, 0.0, 0.0002, 90.0, 0.0, 15.6, -0.999999e-3)
    with tempfile.TemporaryDirectory() as t: p = pathlib.Path(t) / "t.tle"; p.write_text(e + "\n"); o = orbit.Sats(p); x, _ = o.ecef(np.array([0]), np.array([1893456000.0]))
    check("elements: a negative B* that rounds up to the next power of ten", "-10000-2" in e.splitlines()[1] and abs(o.bs[0] + 1e-3) < 1e-6 and np.isfinite(x).all())
    s = sgp4_passes.Sat("OLD", "1 25544U 98067A   99001.00000000  .00000000  00000-0 -10000 0 0  9990", "2 25544  51.6400 100.0000 0002000  90.0000 270.0000 15.50000000    10"); check("elements: an epoch before 2000, and a B* exponent with a space for its sign", s.epoch < 946684800 and abs(s.bs + 0.1) < 1e-9)
    check("positioning: no spread at all, and a single bootstrap draw", blind_geo.cov2ell(np.array([[-1e-12, 0.0], [0.0, -1e-12]]))["semi_major_95_km"] == 0.0 and blind_geo.ellipse([[0.0, 0.0]], 0.0, 0.0)["draws"] == 1)


def transmit():
    """the two checks behind the transmit audit: calls in a disassembly, and the counter at the end of a panorama"""
    n = sorted(firmware_tx_audit.NEVER)[0]; L = (" 4000:\t000080e7 \tjalr\tra # 4200 <%s+0x4>" % n, " 4004:\t000085 \tcall8\t4200 <%s>" % n); check("transmit audit: an indirect jalr (RISC-V) and a call8 (Xtensa) are seen", [m and m[1] for m in map(firmware_tx_audit.CALL_RX.search, L)] == [n, n])

    class Port:
        in_waiting = 64
        def reset_input_buffer(s): pass
        def write(s, b): pass
        def read(s, n): return b"\nPNEND sent=1 bad=0 tones_after=1\n"

    class Board: p, buf = Port(), bytearray()
    try: bands.pn(Board(), [2402000, 2000, 1, 512, 16, 1, 300, 0]); ok = False
    except bands.AuditError: ok = True
    check("panorama: a transmit attempt in its end line is an audit error", ok)


def nr_parts():
    """parts of the 5G decoder that the recording does not reach"""
    q = lambda v: v.ctypes.data_as(ctypes.c_void_p); a = [q(np.zeros(512, np.float32)), q(np.ones(512, np.uint8))], [q(np.zeros((8, 512), np.uint8)), q(np.zeros(8, np.float32))]
    check("5G: the polar decoder refuses sizes it has no room for", all(nrmib._C.scl(*a[0], n, l, *a[1]) == 0 for n, l in ((0, 8), (3, 8), (2048, 8), (512, 0), (512, 64))))
    # a control region of two symbols: the transmitter restarts its carrier at each of them (TS 38.211 5.4)
    y = dict(rb=24, symbols=2, offset=0, below_hz=120 * 15000, width_hz=24 * 12 * 15000, slot=5, odd_frame=0, first=0); pci = 77; dci = M.bits(24 * 5 + 2, type0.dci_size(24) - 28) + M.bits(0, 4) + [0] + M.bits(0, 5) + [0, 0] + [0] + [0] * 15
    e = type0.encode_any(np.array(dci + type0.crc_dci(dci, 0xFFFF)), 108 * 4) ^ nrmib.gold(pci, 108 * 4); C = type0.cce(24, 2, pci)[:4]; G = np.zeros((2, 24 * 12), complex)
    for (s, k), v in zip(sorted((s, 12 * r + k) for c in C for r, s in c for k in range(12) if k % 4 != 1), M.qpsk(e)): G[s, k] = v
    for s in (0, 1):
        w = M.qpsk(nrmib.gold(((14 * 5 + s + 1) * (2 * pci + 1) * 2 ** 17 + 2 * pci) % 2 ** 31, 6 * 24).astype(int))
        for r in (r for c in C for r, z in c if z == s): G[s, 12 * r + np.array([1, 5, 9])] = w[3 * r:3 * r + 3]

    class Band:
        scs, fc = 15000, 2141.10e6
        def symbol(b, i, t, k): l = int(abs(t - type0.useful(0, b.scs)) > 1e-6); return G[l] * np.exp(-2j * np.pi * (b.fc * type0.useful(l, b.scs) % 1))
    hit, wrong = (type0.control(Band(), 0, 0.0, y, p, 5) for p in (pci, pci + 1)); check("5G: control message across two symbols; control, wrong cell ID: none", [list(h) for h in hit] == [dci] and wrong == [])
    try: sib1head.parse("4000082002010000"); ok = False
    except ValueError: ok = True
    b = M.NR().head("001", "01", 1, 4242 << 12 | 3); b[19] = 1; check("5G: a SIB1 that ends too early is refused, an extension behind the last cell is reported", ok and sib1head.parse(np.packbits(np.array(b + [0] * (-len(b) % 8), np.uint8)).tobytes().hex())["cells"][0].get("extension_present") is True)


def fsb1_mutations():
    """seeded container mutations: every FSB1 reader skips records with bad magic, length, or CRC-32 without losing or aborting the rest"""
    rng = random.Random(20260401)
    def split(p):
        b = p.read_bytes(); i = 0; out = []
        while i + 5 <= len(b): n = struct.unpack_from("<I", b, i + 1)[0]; out.append([b[i], bytearray(b[i + 5:i + 5 + n])]); i += 5 + n
        return out
    def pack(R_): return b"".join(bytes([t]) + struct.pack("<I", len(q)) + bytes(q) for t, q in R_)
    def recrc(q): q[-4:] = struct.pack("<I", zlib.crc32(q[8:-4]))
    def flip(q, off, bit=None): q[off] ^= 1 << (rng.randrange(8) if bit is None else bit)
    def all_bad(src, td, prefix):
        out = []
        for tag, fn in (("mag", lambda q: (flip(q, 8 + rng.randrange(4)), recrc(q))), ("crc", lambda q: flip(q, len(q) - 1 - rng.randrange(4))), ("trunc", lambda q: q.__delitem__(slice(-4, None)))):
            R_ = split(src)
            for _, q in R_: fn(q)
            fp = td / f"{prefix}_{tag}.bin"; fp.write_bytes(pack(R_)); out.append(fp)
        return out
    def fails(*a): return subprocess.run([str(x) for x in a], capture_output=True, text=True).returncode != 0

    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        # 1. c6_live_det, onchip/rx_host, rx_host_ring, sched_sib1.read_cycles on d2c_1997.bin (300 frames)
        R_ = split(sat); cyc1 = M.HDR.unpack_from(R_[1][1], 8)[2]
        flip(R_[0][1], 8 + 8 + 5, 0)                                     # frame 0 t0 poisoned (+6872 s), bad CRC
        i1, i2, i3, i4 = rng.sample(range(2, len(R_)), 4)
        flip(R_[i1][1], 8 + rng.randrange(4)); recrc(R_[i1][1])          # bad magic with recomputed valid CRC
        flip(R_[i2][1], 8 + M.HDR.size + rng.randrange(M.NS))            # payload bit flip
        flip(R_[i3][1], len(R_[i3][1]) - 1 - rng.randrange(4))           # CRC trailer bit flip
        flip(R_[i4][1], 8 + 38, 3)                                       # shift 0 -> 8, bad CRC
        R_.insert(10, [ord("X"), bytearray(32)]); R_.insert(5, [70, bytearray(40)])
        f_sat = t / "sat_mut.bin"; f_sat.write_bytes(pack(R_))
        j_sat = js(D / "c6_live_det", f_sat, 2.5); bad_sat = all_bad(sat, t, "sat")
        check("FSB1 mutations, c6_live_det: skips 5 bad + 2 extra records and decodes all 3 satellites; all-bad controls fail",
              j_sat["snapshots"] == 295 and j_sat["span_s"] > 0 and {c["pci"]: c["sib1_hex"] for c in j_sat["cells"]} == want
              and all(fails(D / "c6_live_det", f, 2.5) for f in bad_sat))
        ev = lambda exe, f: [json.loads(l) for l in run(exe, f, 2.5).splitlines()]
        check("FSB1 mutations, onchip rx_host/rx_host_ring: skips bad records, decodes all 3 cells; all-bad controls emit nothing",
              all({e["pci"] for e in ev(D / "onchip" / n, f_sat) if e["ev"] == "mib"} == set(want) for n in ("rx_host", "rx_host_ring"))
              and all(ev(D / "onchip" / n, f) == [] for n in ("rx_host", "rx_host_ring") for f in bad_sat))
        cyc_mut = sched_sib1.read_cycles(f_sat)
        check("FSB1 mutations, sched_sib1.read_cycles: skips bad records and frame-0 t0 poison; all-bad controls empty",
              len(cyc_mut) == 295 and cyc_mut[0] == cyc1 and all(sched_sib1.read_cycles(f) == [] for f in bad_sat))

        # 2. c6_band_det lte & tower_sib1 on lte_2140.bin (110 frames)
        R_ = split(low)
        flip(R_[0][1], 8 + 8 + 5, 0)                                     # frame 0 t0 poison
        i1, i2, i3, i4 = rng.sample(range(2, len(R_)), 4)
        flip(R_[i1][1], 8 + rng.randrange(4)); recrc(R_[i1][1])          # bad magic + valid CRC
        flip(R_[i2][1], 8 + 34, 0)                                       # mhz bit flip (used to die)
        flip(R_[i3][1], 8 + 37, 0)                                       # fmt bit flip (used to die)
        flip(R_[i4][1], 8 + M.HDR.size + rng.randrange(M.NS))            # payload bit flip
        R_.insert(10, [ord("X"), bytearray(32)]); R_.insert(5, [70, bytearray(60)])
        f_lte = t / "lte_mut.bin"; f_lte.write_bytes(pack(R_))
        j_bd = js(D / "c6_band_det", "lte", f_lte, 2140, 2.5); j_ts = js(D / "tower_sib1", f_lte, 2140, 2.5); bad_lte = all_bad(low, t, "lte")
        check("FSB1 mutations, c6_band_det lte & tower_sib1: skips 5 bad + 2 extra records and decodes MIB + SIB1; all-bad controls fail",
              j_bd["snapshots"] == 105 and [(c["fc_mhz"], c["pci"], c["tier"]) for c in j_bd["cells"]] == [(2142.0, 150, "MIB")]
              and j_ts["snapshots"] == 105 and [c.get("raw_hex") for c in j_ts["cells"]] == [M.TOWER.sib1_hex]
              and all(fails(D / "c6_band_det", "lte", f, 2140, 2.5) and fails(D / "tower_sib1", f, 2140, 2.5) for f in bad_lte))

        # 3. c6_band_det ble on ble_2404.bin (24 frames)
        ble_p = S / "ble_2404.bin"; R_ = split(ble_p); i1, i2 = rng.sample(range(len(R_)), 2)
        flip(R_[i1][1], 8 + rng.randrange(4)); recrc(R_[i1][1]); flip(R_[i2][1], 8 + 34, 0)
        f_ble = t / "ble_mut.bin"; f_ble.write_bytes(pack(R_))
        j_ble = js(D / "c6_band_det", "ble", f_ble, 2404, 37); bad_ble = all_bad(ble_p, t, "ble")
        check("FSB1 mutations, c6_band_det ble: skips bad magic and corrupted mhz; all-bad controls fail",
              j_ble["snapshots"] == 22 and j_ble["crc_ok"] == 22 and all(fails(D / "c6_band_det", "ble", f, 2404, 37) for f in bad_ble))

        # 4. nr_sync & nr/nr_decode.py on nr_2140.bin (40 frames)
        R_ = split(nr)
        flip(R_[0][1], 8 + 8 + 5, 0)
        i1, i2, i3 = rng.sample(range(2, len(R_)), 3)
        flip(R_[i1][1], 8 + rng.randrange(4)); recrc(R_[i1][1])
        flip(R_[i2][1], 8 + 36, 0)                                       # rate bit flip
        flip(R_[i3][1], 8 + 37, 0)                                       # fmt bit flip
        R_.insert(10, [ord("X"), bytearray(32)]); R_.insert(5, [70, bytearray(60)])
        f_nr = t / "nr_mut.bin"; f_nr.write_bytes(pack(R_))
        j_ns = js(D / "nr_sync", f_nr, 2140, 2.5, 15); j_nd = js(sys.executable, "-B", D / "nr/nr_decode.py", f_nr, 2141.05, 15, 123, "--ppm", 2.5); bad_nr = all_bad(nr, t, "nr")
        check("FSB1 mutations, nr_sync & nr_decode.py: skips 4 bad + 2 extra records and decodes PCI 123 + SIB1; all-bad controls fail",
              j_ns["snapshots"] == 36 and [(c["fc_mhz"], c["pci"]) for c in j_ns["cells"]] == [(2141.05, 123)]
              and j_nd["snapshots"] == 36 and j_nd["cells"][0]["sib1"]["hex"] == X.sib1_hex
              and all(fails(D / "nr_sync", f, 2140, 2.5, 15) and fails(sys.executable, "-B", D / "nr/nr_decode.py", f, 2141.05, 15, 123, "--ppm", 2.5) for f in bad_nr))

        # 5. siriusxm/sdars.py on sdars_2333.bin (80 frames)
        sd_p = S / "sdars_2333.bin"; R_ = split(sd_p); i1, i2, i3, i4 = rng.sample(range(len(R_)), 4)
        flip(R_[i1][1], 8 + rng.randrange(4)); recrc(R_[i1][1])
        flip(R_[i2][1], 8 + 36, 0)                                       # rate bit flip
        flip(R_[i3][1], 8 + 37, 0)                                       # fmt bit flip
        flip(R_[i4][1], 8 + 38, 3)                                       # shift 0 -> 8 (256x scale)
        R_.insert(10, [ord("X"), bytearray(32)]); R_.insert(5, [70, bytearray(60)])
        f_sd = t / "sdars_mut.bin"; f_sd.write_bytes(pack(R_))
        j_sd = js(sys.executable, "-B", D / "siriusxm/sdars.py", f_sd, "--ppm", 2.5); bad_sd = all_bad(sd_p, t, "sdars")
        z_sd = {c["mhz"]: (c["found"], c["z_symbol"]) for c in j_sd["carriers"]}
        check("FSB1 mutations, sdars.py: skips 4 bad + 2 extra records without shift distortion; all-bad controls fail",
              j_sd["snapshots"] == 76 and z_sd[2330.207][0] and not z_sd[2333.465][0] and z_sd[2335.305][0] and z_sd[2335.305][1] < 130
              and all(fails(sys.executable, "-B", D / "siriusxm/sdars.py", f, "--ppm", 2.5) for f in bad_sd))

        # 6. receiver.clipped() with known 0.10 clip on valid frames + corrupted clip fields (bad CRC) + bad magic (valid CRC) + short 'F'
        R_ = []
        for idx in range(20):
            h = M.HDR.pack(0x31425346, idx, idx * 1000, idx * 10, 163840, idx, M.NS, 2140, 6, 4, 0, 75, 0, 0, 1638, 0)
            R_.append([70, bytearray(struct.pack("<d", M.EPOCH + idx) + h + struct.pack("<I", zlib.crc32(h)))])
        for idx in rng.sample(range(20), 12): flip(R_[idx][1], 8 + 44 + 2, 0)      # corrupt clip field (bad CRC)
        R_bad_mag = bytearray(R_[0][1]); struct.pack_into("<I", R_bad_mag, 8 + 44, 16380); flip(R_bad_mag, 8, 0); recrc(R_bad_mag)
        R_.insert(10, [70, R_bad_mag]); R_.insert(5, [70, bytearray(60)])         # bad magic (valid CRC) + h[6] == 0 (used to raise ZeroDivisionError)
        f_clip = t / "clip_mut.bin"; f_clip.write_bytes(pack(R_))
        check("FSB1 mutations, receiver.clipped: keeps valid 0.10 median, skips bad CRC/magic/short F without ZeroDivisionError",
              abs(receiver.clipped(f_clip) - 0.10) < 1e-4 and all(receiver.clipped(f) == 0.0 for f in bad_lte))


elements(); transmit(); nr_parts(); fsb1_mutations()
print("PASS" if not bad else "%d FAILED: %s" % (len(bad), bad)); sys.exit(bool(bad))
