#!/usr/bin/env python3
"""synthetic_board.py: an ESP32-C6 that does not exist, behind a pseudo terminal. It speaks the text protocol of the firmware and computes its samples with samples/make_samples.py,
also for timed bursts, so the complete live path can run without hardware. Used by tests/test_live_path.py and samples/make_demo_feed.py.
Needs NumPy. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import os, pathlib, pty, struct, sys, threading, tty, zlib
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "samples"))
import make_samples as M
PH = struct.Struct("<IIIHHHHhhBBBB")


class SyntheticBoard:
    def __init__(s, seed=1, sabotage=False):
        s.master, slave = pty.openpty(); tty.setraw(slave); s.port = os.ttyname(slave); s.slave = slave; s.g = np.random.default_rng(seed); s.mhz, s.ant, s.t, s.seq, s.commands = 2437, 0, 5.0, 0, []; s.nr = M.NR(); s.nr.MHZ = 1947.85; s.sabotage = sabotage; threading.Thread(target=s.serve, daemon=True).start()

    def close(s):
        for fd in (s.master, s.slave):
            try: os.close(fd)
            except OSError: pass

    def out(s, b):
        while b:
            try: n = os.write(s.master, b[:4096])
            except OSError: return
            if n <= 0: return
            b = b[n:]

    def signal(s, t):
        if s.ant == 2: return 0
        if s.mhz == 1997: return M.sky(t)
        z = 0
        if abs(s.mhz - 2142) < 7: z = z + M.TOWER(t, s.mhz)
        if s.mhz == 1948: z = z + s.nr(t, s.mhz)
        if 2400 < s.mhz < 2484: ch = {2404: 37, 2428: 38, 2478: 39}.get(s.mhz); z = M.ble(t, s.mhz, int(t[0] * 1e6) % 2 ** 32, ch) if ch and s.g.random() < .5 else 0
        return z

    def burst(s, count, n, rate, fmt, shift, T, frac, phi0, W):
        """the snapshot number i starts at the first cycle k * T + (phi0 + i * W) mod T that can still be met, as in the firmware"""
        f = 160e6 * (1 + M.PPM * 1e-6); P = T + frac / 65536
        for i in range(count):
            now = s.t * f; o = (phi0 + i * W) % P; k = int(np.ceil((now - o) / P)); c = int(np.floor(k * P)) + int(o); cyc, t = M.times(c / f); s.out(M.frame(s.signal(t) + s.g.normal(size=M.NS) + 1j * s.g.normal(size=M.NS), cyc, s.seq, s.mhz)); s.seq += 1; s.t = c / f + 0.0355
        s.out(b"\nTBEND done sent=%d bad=0 temp=41.5 tones_after=0\n" % count)

    LINES = ((2330.207, 1.9, 6.0), (2335.305, .85, 4.0), (2342.205, .85, 3.2), (2142.0, 4.5, 9.0), (1968.0, 7.0, 5.0), (2595.0, 9.0, 7.0), (2412.0, 9.0, 16.0), (2437.0, 9.0, 11.0), (2462.0, 9.0, 13.0))

    def panorama(s, lo0, step, count, nf, navg, rate, settle, mode):
        s.out(b"PNGO synthetic\n"); bins = np.arange(nf); d = -(np.where(bins < nf // 2, bins, bins - nf)) * 40.0 / nf; shape = -14 * (np.abs(d) / 20) ** 4
        for i in range(count):
            lo = lo0 / 1000 + i * step / 1000; f = lo + d; q = 40 + shape + s.g.normal(0, .35, nf)
            if s.ant != 2:
                for fc, w, db in s.LINES:
                    if 2400 < fc < 2480 and s.g.random() < .55: continue
                    q = 10 * np.log10(10 ** (q / 10) + 10 ** ((40 + shape + db) / 10) * (np.abs(f - fc) < w))
            q[np.abs(f - round(lo / 40) * 40) < .05] += 11             # a crystal harmonic, there with and without the antenna
            h = PH.pack(0x314e3350, int(round(lo * 1000)), i * 900, i, nf, 76, 0, 0, 0, navg, 60, 5, 1); b = h + np.clip(np.round(2 * q), 0, 255).astype(np.uint8).tobytes(); s.out(b + struct.pack("<I", zlib.crc32(b)))
        s.out(b"\nPNEND sent=%d bad=0 pass1_us=1 total_us=1 temp=41.5 tones_after=%d\n" % (count, int(s.sabotage == "pn")))

    def serve(s):
        buf = b""
        while True:
            try: buf += os.read(s.master, 4096)
            except OSError: return
            while b"\n" in buf:
                l, buf = buf.split(b"\n", 1); w = l.decode("latin1").split()
                if not w: continue
                s.commands.append(" ".join(w)); a = w[1:]
                if w[0] == "SYNC": s.out(l + b"\n")
                elif w[0] == "TEMP": s.out(b"TEMP 41.5\n")
                elif w[0] == "TXAUDIT": s.out(b"TXAUDIT rx_only=1 boot_cal_tones=57 after_boot_blocked=%d slots=1\n" % int(s.sabotage is True))
                elif w[0] == "FSID": s.out(b"FSID chip=esp32c6 cpu_mhz=160 gain_max=79 synthetic=1\n")
                elif w[0] == "TB": s.burst(*map(int, a))
                elif w[0] == "PN": s.panorama(*map(int, a))
                elif w[0] in ("ANT", "FREQ", "GAIN", "BANDWIDTH"):
                    if w[0] == "ANT": s.ant = int(a[0])
                    if w[0] == "FREQ": s.mhz = int(a[0])
                    s.out(b"OK " + l + b"\n")
                else: s.out(b"ERR command\n")
