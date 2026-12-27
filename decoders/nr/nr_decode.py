#!/usr/bin/env python3
"""nr_decode.py CAPTURE FC_MHZ SCS_KHZ PCI [PCI ...] [--ppm P]: MIB of 5G NR cells and, where the recording holds it, their SIB1. One JSON object.
FC_MHZ and PCI come from nr_sync. PBCH needs 3.6 MHz (15 kHz) or 7.2 MHz (30 kHz) around FC inside the recording, SIB1 the whole control region that the MIB names.
Receive only, public broadcast only. Every message must pass its CRC (24 bits for the MIB, 24 for the control message, 16 for SIB1).
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, json, os, sys
a = argparse.ArgumentParser(); a.add_argument("capture"); a.add_argument("fc", type=float); a.add_argument("scs", type=int, choices=(15, 30)); a.add_argument("pci", type=int, nargs="+"); a.add_argument("--ppm", type=float, default=0.0)
A = a.parse_args(); os.environ["NR_PPM"] = str(A.ppm); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdsch import *                                                      # noqa: E402,F403
from nrmib import PPM                                                    # noqa: E402
from sib1head import parse                                               # noqa: E402


def blocks(X, T, lo, fs, fc, scs, pcis):
    """every PSS place of every snapshot: best of 8 DMRS indices, two channel lengths, list of 8"""
    Y = baseband(spectra(X, fs), fs, fc * 1e6 * (1 - PPM * 1e-6) - lo * 1e6, scs); L = 8 if scs == 30000 else 4; tn = turn(fc, scs); out = []
    for i, y in enumerate(Y):
        for u in sorted({p % 3 for p in pcis}):
            for q, at in pss_peaks(y, u, .05):
                g = grid(y, at, tn)
                if g is None: continue
                for pci in (p for p in pcis if p % 3 == u):
                    b = max(range(8), key=lambda b: equalise(g, pci, b, scs, 1.)[1])
                    for us in (.4, 1.5):
                        llr, e, snr = equalise(g, pci, b, scs, us); c = decode(llr, pci, b % L)
                        if c is not None: out.append(dict(snapshot=i, pci=pci, i_SSB=b if L == 8 else b % 4, pss_share=round(q, 3), snr_db=round(snr, 1), t=float(T[i] + at / 512 / scs), **mib(c, pci, scs))); break
    return out


def frame_start(rows, scs):
    """start of an even frame within 20 ms on the board clock"""
    p = np.array([(r["t"] - ssb_time(r["i_SSB"], scs) - r["sfn"] % 2 * .01) % .02 for r in rows]); return float(p[0] + np.median((p - p[0] + .01) % .02 - .01))


def sib1(X, T, lo, fs, fc, scs, m, f):
    """control message with SI-RNTI, then the block it names; soft bits of all looks are added"""
    lay = layout(m, scs, m["i_SSB"]); B = Band(X, T, lo, fs, fc, scs); s = lay["slot"]; per = 10 * (scs // 15000); looks = seen = 0; tot = None; d = None
    for i in range(len(X)):
        for k in (0, 1):
            slot = (s + k) % per; t0 = (f + lay["odd_frame"] * .01 + (s + k) * 1e-3 * 15000 / scs - T[i] + .002) % .02 - .002; r = control(B, i, t0, lay, m["pci"], slot, L=16)
            if r is None: continue
            looks += 1
            if not r[0]: continue
            seen += 1; d = fields(r[0][0]["bits"], lay["rb"]); a = alloc(d, m["dmrs_TypeA_Position"]); q = demod(B, i, t0, lay, m["pci"], slot, d, a)
            if q is None: continue
            y = recover(q[0], a["tbs"], d["rv"]); tot = y if tot is None or len(tot) != len(y) else tot + y; b = ldpc(tot, a["tbs"])
            if b is not None: h = np.packbits(b).tobytes().hex(); return dict(looks=looks, control_messages=seen, dci=d, tbs=a["tbs"], hex=h, cells=parse(h)["cells"])
    return dict(looks=looks, control_messages=seen, dci=d, hex=None)


if __name__ == "__main__":
    X, T, lo, fs = load(A.capture); scs = A.scs * 1000; R = blocks(X, T, lo, fs, A.fc, scs, A.pci); out = []
    for pci in A.pci:
        r = [q for q in R if q["pci"] == pci]
        if not r: out.append(dict(pci=pci, mib_blocks=0)); continue
        one = max(r, key=lambda q: q["snr_db"]); c = dict(pci=pci, mib_blocks=len(r), snr_db=one["snr_db"], mib={k: one[k] for k in ("sfn", "i_SSB", "subCarrierSpacingCommon_khz", "k_ssb", "dmrs_TypeA_Position", "controlResourceSetZero", "searchSpaceZero", "cellBarred", "mib_hex")})
        try: c["sib1"] = sib1(X, T, lo, fs, A.fc, scs, one, frame_start(r, scs))
        except (AssertionError, IndexError, StopIteration, ValueError) as e: c["sib1"] = dict(hex=None, note="not read: %s" % (e or type(e).__name__))
        out.append(c)
    print(json.dumps(dict(mode="nr_mib", lo_mhz=int(lo), fc_mhz=A.fc, scs_khz=A.scs, snapshots=len(X), cells=out)))
