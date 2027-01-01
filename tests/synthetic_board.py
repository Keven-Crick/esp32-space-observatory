#!/usr/bin/env python3
"""synthetic_board.py: an ESP32-C6 or ESP32-S3 that does not exist, behind a pseudo terminal. It speaks the text protocol of the firmware and computes its samples with samples/make_samples.py,
also for timed bursts, so the complete live path can run without hardware. Used by the tests; samples/demo_feed.jsonl was recorded from it (tests/test_live_path.py --save).
Needs NumPy, and pyserial on macOS. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import copy, math, os, pathlib, pty, select, struct, sys, threading, tty, zlib
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "samples"))
import make_samples as M
PH = struct.Struct("<IIIHHHHhhBBBB")


PTYS = set()                                                            # the pseudo terminals made here
if sys.platform == "darwin":                                            # macOS refuses the fast rates of pyserial (IOSSIOSPEED) on a pseudo terminal. Only those made here go without; every other port still gets the call
    from serial import serialposix; speed = serialposix.PlatformSpecific._set_special_baudrate
    serialposix.PlatformSpecific._set_special_baudrate = lambda s, baud: None if s.port in PTYS else speed(s, baud)


class SyntheticBoard:
    OSC = dict(esp32c6=(2132.4, 2929.0), esp32s3=(2196.0, 2799.0))         # MHz that the oscillator reaches. With the 5/6 divider the lower ends make 1777 and 1830 MHz

    def __init__(s, seed=1, sabotage=False, chip="esp32c6", sat=1992.5, tower=2142.0, nr=1947.85, loud=False, gps=None):
        def at(c, mhz): c = copy.copy(c); c.mhz = mhz; return c
        s.lo, s.sky, s.tower = math.floor(sat + 4.5), [at(c, sat) for c in M.SKY], at(M.TOWER, tower); s.LINES = [(tower, w, db) if f == 2142.0 else (f, w, db) for f, w, db in s.LINES]
        s.chip, s.clk = chip, 160 if chip == "esp32c6" else 240; s.master, slave = pty.openpty(); tty.setraw(slave); s.port = os.ttyname(slave); PTYS.add(s.port); s.slave = slave; s.g = np.random.default_rng(seed); s.fofs = 0; s.mhz, s.rx, s.ant, s.t, s.seq, s.commands = 2437, 2437.0, 0, 5.0, 0, []; s.nr = M.NR(); s.nr.MHZ = nr; s.gain, s.loud, s.gps, s.low = 75, loud, gps, 0.0; s.sabotage, s.tones, s.buf = sabotage, 57, b""; s.thread = threading.Thread(target=s.serve, daemon=True); s.thread.start()

    def close(s):
        PTYS.discard(s.port)
        try: os.close(s.slave)
        except OSError: pass
        s.thread.join(30)

    def out(s, b):
        while b:
            try: n = os.write(s.master, b[:4096])
            except OSError: return
            if n <= 0: return
            b = b[n:]

    def tune(s, khz, divided):
        """rx: the LO in MHz. What the oscillator does not reach leaves it at its end, as measured on an ESP32-S3: FREQ 1835 put it on 2195 MHz. low: Hz that are missing on an ESP32-S3, measured as well:
        its synthesiser takes 4/3 of the oscillator as a multiple of 40 MHz with 16 bits behind the point, and cuts off the rest"""
        a, z = s.OSC[s.chip]; f = min(max(khz / 1000, a), z); s.rx = round(f * 5 / 6 if divided else f, 6); s.low = khz * 4 * 65536 % 120000 / 120000 * 40e6 / 65536 * 3 / 4 * (5 / 6 if divided else 1) if s.chip == "esp32s3" else 0.0

    def freq(s): d = 1842 <= s.mhz < 2210; s.tune(s.mhz * (1200 if d else 1000) + s.fofs, d)      # rx_lo.h of ESP-SDR: below 1842 MHz without the divider, and so out of reach. fofs: kHz of the oscillator beside that, as FOFS leaves it on an ESP32-S3

    def signal(s, t):
        if s.ant == 2: return 0
        z, lo = 0, s.rx - s.low * 1e-6
        if s.rx == s.lo: return sum(c(t, lo) for c in s.sky)
        if abs(s.rx - s.tower.mhz) < 7: z = z + s.tower(t, lo)
        if abs(s.rx - s.nr.MHZ) < 1: z = z + s.nr(t, lo)
        if 2400 < s.rx < 2484: ch = {2404: 37, 2428: 38, 2478: 39}.get(s.rx); z = M.ble(t, s.rx, int(t[0] * 1e6) % 2 ** 32, ch) if ch and s.g.random() < .5 else 0
        if s.rx == 2333: z = z + M.tdm(t, lo, 2330.207, 3.7584e6, .1, 1.0, s.g) + M.tdm(t, lo, 2335.305, 1.64e6, .15, .62, s.g)      # as in samples/sdars_2333.bin
        return z

    def overload(s, z):
        """a tower next door: the receiver is full at 1.5 times the noise at gain 60, where noise alone gives 0.27 clipped values per sample, and at half of that 6 steps higher (invented, 1 dB per step). What it gives back is scaled to 4 bit again"""
        if not s.loud or abs(s.rx - s.tower.mhz) >= 7: return z, 0
        m = 1.5 * 10 ** ((60 - s.gain) / 20); n = int((np.abs(z.real) > m).sum() + (np.abs(z.imag) > m).sum()); z = np.clip(z.real, -m, m) + 1j * np.clip(z.imag, -m, m); return z / z.real.std(), n

    def told(s):
        """any line from the computer ends a recording, as in the firmware"""
        if not s.buf and select.select([s.master], [], [], 0)[0]:
            try: s.buf = os.read(s.master, 4096)
            except OSError: pass
        said = bool(s.buf); s.buf = s.buf.partition(b"\n")[2]; return said

    def burst(s, count, n, rate, fmt, shift, T, frac, phi0, W):
        """the snapshot number i starts at the first cycle k * T + (phi0 + i * W) mod T that can still be met, as in the firmware"""
        f = s.clk * 1e6 * (1 + M.PPM * 1e-6); P = T + frac / 65536; why = "done"
        for i in range(count):
            if s.told(): count, why = i, "host"; break
            now = s.t * f; o = (phi0 + i * W) % P; k = int(np.ceil((now - o) / P)); c = int(np.floor(k * P)) + int(o); _, t = M.times(c / f); z, clip = s.overload(s.signal(t) + s.g.normal(size=M.NS) + 1j * s.g.normal(size=M.NS)); b = M.frame(z, c, s.seq, s.mhz, gain=s.gain, clip=clip); s.out(b); s.seq += 1; s.t = c / f + 0.0355
        s.out(b"\nTBEND %s sent=%d bad=0 temp=41.5 tones_after=0\n" % (why.encode(), count))

    def pps(s, n):
        """a GPS module on an ESP32-S3: a pulse at every full second, stamped by a counter of 80 MHz that runs as wrong as everything on the board, and a second of text 0.4 s later. gps: its satellites and what it says every second, as fs_nmea.h puts it"""
        e = 1 + M.PPM * 1e-6; P = range(1, int(s.t) + 1)
        s.out(("PPS hz=80000000 edges=%d now_us=%d %s\n" % (len(P), s.t * 1e6 * e, s.gps[0]) + "".join("E %d %d\n" % (int(k * 80e6 * e) % 2 ** 32, k * 1e6 * e + 2) for k in P[-n:]) + "".join("S %d %s\n" % ((k + .4) * 1e6 * e, s.gps[1]) for k in P[-n:] if k + .4 < s.t) + "PPSEND\n").encode())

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
            if s.chip == "esp32s3" and i % 3 == 0: q[np.abs(d - np.round(d)) < .06] += 15      # rectified Wi-Fi beacons: a comb on whole MHz from the tuning, in every third look. 5 dB on average, 2.5 with tunings half a MHz apart; 4 make a line
            h = PH.pack(0x314e3350, int(round(lo * 1000)), i * 900, i, nf, 76, 0, 0, 0, navg, 60, 5, 1); b = h + np.clip(np.round(2 * q), 0, 255).astype(np.uint8).tobytes(); s.out(b + struct.pack("<I", zlib.crc32(b)))
        s.freq(); s.out(b"\nPNEND sent=%d bad=0 pass1_us=1 total_us=1 temp=41.5 tones_after=%d\n" % (count, int(s.sabotage == "pn")))
        if s.sabotage == "restart": s.tones = 58                      # after its first panorama it starts again, without a word: another number of calibration tones, and still nothing blocked

    def serve(s):
        while True:
            try: chunk = os.read(s.master, 4096)
            except OSError: chunk = b""
            if not chunk:
                try: os.close(s.master)
                except OSError: pass
                return
            s.buf += chunk
            while b"\n" in s.buf:
                l, s.buf = s.buf.split(b"\n", 1); w = l.decode("latin1").split()
                if not w: continue
                s.commands.append(" ".join(w)); a = w[1:]
                if w[0] == "SYNC": s.out(l + b"\n")
                elif w[0] == "TEMP": s.out(b"TEMP 41.5\n")
                elif w[0] == "TXAUDIT": s.out(b"TXAUDIT rx_only=1 boot_cal_tones=%d after_boot_blocked=%d slots=1\n" % (s.tones, int(s.sabotage is True)))
                elif w[0] == "FSID": s.out(b"FSID chip=esp32c6 cpu_mhz=160 gain_max=79 synthetic=1\n" if s.chip == "esp32c6" else b"FSID chip=esp32s3 cpu_mhz=240 gain_max=82 has_rf_switch=0 iq_invert=1 synthetic=1\n")
                elif w[0] == "TB": s.burst(*map(int, a))
                elif w[0] == "CN0" and s.gps: s.out(("CN0 us=0 %s\n" % s.gps[2]).encode())
                elif w[0] == "PPS" and s.gps: s.pps(int(a[0]))                # without a module this is an old firmware, which does not know the question
                elif w[0] == "PN": s.panorama(*map(int, a))
                elif w[0] == "SY": s.tune(int(a[0]), a[1] != "0"); s.out(b"OK SY us=90 vwin=0 regs=00 ck=00\n")      # holds until the next FREQ or PN, and the header of a snapshot goes on saying the last FREQ
                elif w[0] == "ANT" and s.chip != "esp32c6": s.out(b"ERR no_rf_switch\n")
                elif w[0] == "VERSION?" and s.chip == "esp32s3": s.out(b'VERSION {"revision":"3ab3b65b-dirty","build_timestamp":"2027-01-01T05:42:10Z"}\n')      # the synthetic C6 does not know it: then there is no time
                elif w[0] == "FOFS" and s.chip == "esp32s3": s.fofs = int(a[0]); s.freq(); s.out(b"OK\n")
                elif w[0] in ("ANT", "FREQ", "GAIN", "BANDWIDTH", "BAUD"):
                    if w[0] == "ANT": s.ant = int(a[0])
                    if w[0] == "GAIN" and a[0] == "MANUAL": s.gain = int(a[1])
                    if w[0] == "FREQ": s.mhz = int(a[0]); s.freq()
                    s.out(b"OK " + l + b"\n")
                else: s.out(b"ERR command\n")
