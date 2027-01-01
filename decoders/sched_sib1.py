"""sched_sib1.py: schedule-aware 40 ms SIB1 snapshot timing for observatory/receiver.py.
Pure standard library, receive only. SIB1 is on the air for 1 ms in every 20 ms. A receiver that records 1 ms
blindly every 36 ms mostly misses it. After a short blind look finds a cell, the timed-burst command of the
firmware (TB) can place every later snapshot exactly on subframe 5 of an even frame.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import math, struct, zlib

F_CPU, FMHZ = 160e6, 1992.5
HDR = struct.Struct("<IIQQIIHHBBBBhhII")
SNAP = 7862 / 7.68e6
TS = 1 / 30.72e6
FFT = 2048 * TS
OFF = [(160 if l == 0 else 2352 + 2192 * (l - 1)) * TS + h * 5e-4 for h in (0, 1) for l in range(7)]
DATA = range(3, 14)
LEAD_DEFAULT = (SNAP - (OFF[13] + FFT - OFF[0])) / 2 - OFF[0]


class Cell:
    def __init__(self, pci, sfn, n, delay_us, doppler_hz, drift_hz_s, ref, mhz=FMHZ):
        self.pci = pci
        self.sfn = sfn
        self.n = n
        self.tau = delay_us * 1e-6
        self.f = doppler_hz
        self.a = drift_hz_s
        self.ref = ref
        self.mhz = mhz

    def shift(self, t):
        d = t - self.ref
        return self.tau - (self.f * d + 0.5 * self.a * d * d) / self.mhz * 1e-6

    def start(self, n):
        return n * 0.01 + self.shift(n * 0.01)

    def frame(self, t):
        return math.floor((t - self.shift(t)) / 0.01)

    def number(self, n):
        return (self.sfn + n - self.n) % 1024


def read_cycles(path):
    """CPU cycle count at the start of every snapshot of a recording."""
    with open(path, "rb") as f:
        b = f.read()
    o, out = 0, []
    while o + 5 <= len(b):
        n = struct.unpack_from("<I", b, o + 1)[0]
        if o + 5 + n > len(b):
            break
        if b[o] == 70 and n >= 12 + HDR.size:  # b"F"
            h = HDR.unpack_from(b, o + 13)
            end = o + 13 + HDR.size + h[15]
            if h[0] == 0x31425346 and 8 + HDR.size + h[15] + 4 == n and (zlib.crc32(memoryview(b)[o + 13:end]) & 0xFFFFFFFF) == struct.unpack_from("<I", b, end)[0]:
                out.append(h[2])
        o += 5 + n
    return out


def sib1_symbols(cell, t):
    """Count how many of the 11 SIB1 data symbols lie completely inside the snapshot at t."""
    k, n0 = 0, cell.frame(t)
    for n in (n0, n0 + 1):
        if cell.number(n) % 2 != 0:
            continue
        b = cell.start(n)
        k += sum(0 <= b + 5e-3 + OFF[l] - t <= SNAP - FFT for l in DATA)
    return k


def tb_40ms(cell, ppm, after, period_ms=40):
    """Compute TB (T_int, T_frac, phi0, 0) for 40 ms locked SIB1 snapshots."""
    n = cell.frame(after)
    while cell.number(n) % 2 != 0 or cell.start(n) + 5e-3 - LEAD_DEFAULT < after:
        n += 1
    g = F_CPU * (1 + ppm * 1e-6)
    c = round((cell.start(n) + 5e-3 - LEAD_DEFAULT) * g)
    rate = 1 - (cell.f + cell.a * (n * 0.01 - cell.ref)) / cell.mhz * 1e-6
    T = round(period_ms * 1e-3 * rate * g * 65536)
    k = (c << 16) // T
    T_int, T_frac, phi0 = T >> 16, T & 65535, c - (k * T >> 16)
    if phi0 >= T_int:
        phi0 -= T_int
    nom = period_ms * 160000
    if not (nom * 0.998 <= T_int <= nom * 1.002 and 0 <= phi0 < T_int):
        return None
    return (T_int, T_frac, phi0, 0)


def pick_target(cells):
    """The strongest cell still on the air (off is None) without SIB1, else the strongest on the air.
    Only cells whose SIB1 c6_live_det can read: 5 MHz wide, one antenna port. Aiming at any other, such as a wider one of a mast on the satellite frequency, gains nothing."""
    valid = [c for c in cells if c.get("rb") == 25 and c.get("ports") == 1 and c.get("frame_number") is not None and c.get("delay_us") is not None and c.get("utc_of_frame") is not None]
    if not valid:
        return None
    live = [c for c in valid if c.get("off") is None] or valid
    need = [c for c in live if not c.get("sib1_hex")]
    return max(need or live, key=lambda c: c.get("mib_sigma", 0))


def plan(cycs, det_json, ppm, lead_s=1.2, mhz=FMHZ):
    """From the starts of the snapshots of a recording, as read_cycles() gives them, and what c6_live_det found in it: (cell ID, Cell, TB timing, snapshots recorded), or None. lead_s: from the last snapshot to the start of the aimed ones."""
    if len(cycs) < 60:
        return None
    target = pick_target(det_json.get("cells") or [])
    if target is None or det_json.get("utc0") is None:
        return None
    g = F_CPU * (1 + ppm * 1e-6)
    t0, t_last = cycs[0] / g, cycs[-1] / g
    ref = t0 + target["utc_of_doppler"] - det_json["utc0"]      # delay and Doppler hold for the middle of the part of the recording in which the cell was found
    n_cell = round((target["utc_of_frame"] - det_json["utc0"] + t0) * 100)
    cell = Cell(
        target["pci"],
        int(target["frame_number"]),
        n_cell,
        float(target["delay_us"]),
        float(target["doppler_hz"]),
        float(target["drift_hz_s"]),
        ref,
        mhz,
    )
    cfg = tb_40ms(cell, ppm, t_last + lead_s)
    if cfg is None:
        return None
    return target["pci"], cell, cfg, len(cycs)


def verify_hits(cell, ppm, locked_cycles):
    """Check recorded locked-burst hardware timestamps against predicted SIB1 windows."""
    g = F_CPU * (1 + ppm * 1e-6)
    whole = partial = 0
    for cyc in locked_cycles:
        s = sib1_symbols(cell, cyc / g)
        if s == 11:
            whole += 1
        elif s > 0:
            partial += 1
    return whole, partial, len(locked_cycles)
