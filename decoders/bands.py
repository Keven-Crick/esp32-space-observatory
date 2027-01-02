"""bands.py: panoramas (PN command) -> one stitched spectrum per band, with the antenna and with the antenna switch released (control). Pure standard library.
A board without an antenna switch, such as any ESP32-S3, has no control, and nothing here pretends otherwise: ctl_db is None, no line is called external, no excess is given.
It spends the time of the control on a second sweep, tuned 0.5 MHz higher. A strong Wi-Fi access point puts false lines on whole MHz from every tuning: the code of its 1 Mb/s beacons
repeats every microsecond, and the mixer rectifies it. With tunings on whole MHz only they pile up, with the second sweep they do not (measured on an ESP32-S3, firmware/README.md).
Gain 40 at 2.4 GHz: at 55 strong Wi-Fi clips 3 percent of the samples and smears over every channel.
Levels are dB of the receiver's own scale at a fixed gain; they are not calibrated to dBm. A signal counts as external only where the antenna trace stands out and the control does not.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import statistics as st, struct, time, zlib
from math import ceil, floor, isfinite, log10
PH = struct.Struct("<IIIHHHHhhBBBB"); STEP = 40 / 512                     # panorama header; MHz per bin at 40 MS/s
LIN = [10 ** (c / 20) for c in range(256)]                               # code (half decibels) -> power
# key: name, baseband MHz, tuning to set the gain at, gain, first LO kHz, step kHz, count, averages, repeats, first output MHz, output step MHz, points, harmonic
BANDS = {
    "2400-2484": ("Wi-Fi, Bluetooth, Zigbee", 40, 2440, 40, 2402000, 2000, 41, 16, 2, 2400.0, 0.5, 169, 1),
    "1805-1880": ("Band 3 cellular downlink", 40, 1842, 75, 1800000, 4000, 22, 16, 1, 1805.0, 0.25, 301, 1),
    "1930-1990": ("PCS cellular downlink", 40, 1960, 75, 1924000, 4000, 19, 16, 1, 1930.0, 0.25, 241, 1),
    "2110-2170": ("Band 1 cellular downlink", 40, 2140, 75, 2106000, 4000, 18, 16, 1, 2110.0, 0.25, 241, 1),
    "2110-2180": ("AWS cellular downlink", 40, 2145, 75, 2106000, 4000, 20, 16, 1, 2110.0, 0.25, 281, 1),
    "2200-2290": ("S-band space telemetry", 40, 2240, 65, 2204000, 4000, 22, 16, 1, 2200.0, 0.5, 181, 1),
    "2300-2400": ("Band 40 (2.3 GHz 5G and LTE)", 40, 2350, 65, 2296000, 4000, 28, 16, 1, 2300.0, 0.5, 201, 1),
    "2320-2345": ("SiriusXM satellite radio", 40, 2332, 75, 2316000, 2000, 17, 24, 1, 2318.0, 0.125, 233, 1),
    "2496-2690": ("Band 41 (2.5 GHz 5G and LTE)", 40, 2590, 70, 2496000, 4000, 49, 16, 1, 2496.0, 1.0, 195, 1),
    "2620-2690": ("Band 7 cellular downlink", 40, 2655, 70, 2616000, 4000, 20, 16, 1, 2620.0, 0.25, 281, 1),
    "5745-5825": ("5.8 GHz Wi-Fi, 3rd harmonic", 54, 1927, 75, 1915000, 2000, 14, 16, 1, 5745.0, 0.5, 161, 3)}
# which of them are worth a look where. The four bands that the US does not have are laid out like their neighbours; their gains were not tuned on the air
REGIONS = dict(US=("2400-2484", "1930-1990", "2110-2180", "2200-2290", "2320-2345", "2496-2690", "5745-5825"),
               EU=("2400-2484", "1805-1880", "2110-2170", "2200-2290", "2620-2690"),           # ITU Region 1
               APAC=("2400-2484", "1805-1880", "2110-2170", "2300-2400", "2496-2690"),          # ITU Region 3
               AU=("2400-2484", "1805-1880", "2110-2170", "2200-2290", "2620-2690"),           # Australia: in Region 3, too, but with Band 7. Who is where: carriers.py
               BR=("2400-2484", "1805-1880", "2110-2170", "2200-2290", "2300-2400", "2620-2690", "5745-5825"))      # Brazil: Bands 3, 1, 40 (5G n40 TDD), 7 and 5.8 GHz Wi-Fi (C6 only)
RANGE = dict(esp32c6=(1777, 2929), esp32s3=(1830, 2799), esp32=(1784, 2910))                   # MHz that the synthesiser reaches, measured (firmware/README.md)
def reach(chip): return RANGE.get(chip, (1850, 2750))                                          # any other: what ESP-SDR lists for the C3
def heard_by(chip, region="US"): return [k for k in REGIONS[region] if BANDS[k][-1] == 1 or chip == "esp32c6"]      # the third harmonic was received by the C6 only


def fit(key, chip):
    """the row of a band, cut to what this chip can tune to: an ESP32-S3 gets Band 3 from 1830 MHz on"""
    name, bw, mid, gain, lo, st_, cnt, avg, rep, f0, step, n, h = BANDS[key]; a, z = reach(chip)
    if h > 1: return BANDS[key]
    i, j = max(0, ceil((a * 1000 - lo) / st_)), min(cnt, (z * 1000 - 500 - lo) // st_ + 1); k, m = max(0, ceil((a - f0) / step)), min(n, floor((z - f0) / step) + 1)      # 500 kHz: the second sweep of a board without a switch
    if k or m < n: name += ", %g to %g MHz on this chip" % (f0 + k * step, f0 + (m - 1) * step)
    return name, bw, min(max(mid, a), z), gain, lo + i * st_, st_, j - i, avg, rep, f0 + k * step, step, m - k, h


SDARS = ((2328.4, 2332.0, "Sirius satellite TDM, 2330.207 MHz"), (2334.6, 2336.0, "XM satellite TDM, 2335.305 MHz"), (2341.5, 2342.9, "XM satellite TDM, 2342.205 MHz"))      # siriusxm/sdars.py proves such a carrier by its symbol rate and QPSK
REPEATER = ((2324.4, 2327.6, "Sirius ground repeaters, COFDM"), (2336.6, 2341.0, "XM ground repeaters, COFDM")); QUIET = ((2318.0, 2319.5), (2345.4, 2347.0))      # QUIET lies outside the service


class AuditError(RuntimeError): "panorama ended without tones_after=0"


def pn(board, args, wait=12):
    """one panorama -> [(LO MHz, clipped samples, codes)]. wait: s until it counts as lost"""
    p = board.p; p.reset_input_buffer(); board.buf.clear(); p.write(("PN " + " ".join(map(str, args)) + "\n").encode()); b = b""; e = time.time() + wait; i = -1
    while i < 0 or b.find(b"\n", i + 1) < 0:
        b += p.read(max(1, p.in_waiting)); i = b.rfind(b"\nPNEND ")
        if b[:3] == b"ERR": raise RuntimeError("PN: " + b[:80].decode("latin1"))
        if time.time() > e: raise TimeoutError("panorama")
    end = b[i + 1:b.find(b"\n", i + 1)].decode("latin1").strip()
    if not end.endswith("tones_after=0"): raise AuditError("PN end line: " + end[:160])
    out, j, n = [], b.find(b"P3N1"), args[3]
    while 0 <= j and j + PH.size + n + 4 <= len(b):
        h = PH.unpack_from(b, j); k = j + PH.size + n
        if h[4] == n and zlib.crc32(b[j:k]) == struct.unpack_from("<I", b, k)[0]: out.append((h[1] / 1000, h[6], b[j + PH.size:k])); k += 4
        else: k = j + 4
        j = b.find(b"P3N1", k)
    if len(out) != args[2]: raise RuntimeError("panorama: %d of %d tunings arrived" % (len(out), args[2]))
    return out


USE = [(i, -(i if i < 256 else i - 512) * STEP) for i in range(512)]; USE = [(i, d) for i, d in USE if 0.45 < abs(d) < 17]      # words are LO - RF, so bin i is at LO - i


def shape(R):
    """filter response of the receiver, from the control if there is one: median over all tunings of each bin's distance to that tuning's median"""
    M = [st.median(c[i] for i, _ in USE) for _, _, c in R]; return {i: st.median(c[i] - m for (_, _, c), m in zip(R, M)) for i, _ in USE}


def stitch(R, sh, f0, step, n, h):
    """fine grid (78 kHz) of the mean and the highest look, and the output grid: highest fine mean in each step, so that a narrow line keeps its height"""
    o = int((f0 - step / 2) / STEP); m = int((n * step) / STEP) + 1; A = [0.0] * m; C = [0] * m; P = [None] * m
    for lo, _, c in R:
        b = h * lo / STEP - o
        for i, d in USE:
            k = round(b + d / STEP)
            if 0 <= k < m:
                v = c[i] - sh[i]; A[k] += v; C[k] += 1
                if P[k] is None or v > P[k]: P[k] = v
    A = [a / c / 2 if c else None for a, c in zip(A, C)]; last = next((a for a in A if a is not None), None)
    if last is None: raise RuntimeError("panorama: empty band")
    for k in range(m): A[k] = last = last if A[k] is None else A[k]
    X = [[] for _ in range(n)]; Y = [None] * n
    for k in range(m):
        q = round(((k + o) * STEP - f0) / step)
        if 0 <= q < n:
            X[q].append(A[k])
            if P[k] is not None: Y[q] = P[k] / 2 if Y[q] is None else max(Y[q], P[k] / 2)
    lx = next((x for x in X if x), [last]); ly = next((y for y in Y if y is not None), last)
    for q in range(n):
        if X[q]: lx = X[q]
        else: X[q] = lx
        if Y[q] is not None: ly = Y[q]
        else: Y[q] = ly
    return A, o * STEP, [round(st.mean(x) if step < 0.2 else max(x), 1) for x in X], [round(y, 1) for y in Y]


def lines(f0, step, avg, ctl):
    """narrow lines 4 dB over their surroundings; internal when the control has them too. Without a control: internal for multiples of 8 MHz, otherwise None, not known"""
    n = len(avg); w = round(2 / step); out = []; loc = lambda a, k: st.median(a[max(0, k - w):k + w + 1])
    for k in range(n):
        x = avg[k] - loc(avg, k)
        if x < 4 or avg[k] < max(avg[max(0, k - 4):k + 5]): continue
        f = round(f0 + k * step, 2)
        if not ctl:
            if not out or f - out[-1]["freq_mhz"] >= 0.8: clock = abs(f - round(f / 8) * 8) <= 0.12; out.append(dict(freq_mhz=f, prominence_db=round(x, 1), internal=clock or None, label="multiple of 8 MHz, taken for a clock harmonic of the board" if clock else "source unknown: this board has no control that could tell"))
            continue
        y = max(ctl[max(0, k - 2):k + 3]) - loc(ctl, k); inside = y >= 3 or y > x - 3
        if out and f - out[-1]["freq_mhz"] < 0.8: continue
        out.append(dict(freq_mhz=f, prominence_db=round(x, 1), internal=inside, label=("Bluetooth advertising channel, strong enough to pass the open switch" if inside and any(abs(f - q) <= 0.5 for q in (2402, 2426)) else "Bluetooth channel 39 and a crystal harmonic" if inside and abs(f - 2480) <= 0.5 else "crystal harmonic, also with the antenna off" if inside and abs(f - round(f / 8) * 8) <= 0.12 else "also there with the antenna off" if inside else "steady line, source unknown")))
    return sorted(out, key=lambda q: -q["prominence_db"])[:12]


def channels(R, sh):
    """2.4 GHz: per channel the share of looks with energy 6 dB over the quiet level, and the level exceeded in a tenth of the looks. One look is 16 x 12.8 us within about 13 ms."""
    vals = sorted(c[i] - sh[i] for _, _, c in R for i, _ in USE[::7]); q = vals[len(vals) // 10] / 2 if vals else 0.0; out = {}
    for kind, chans in (("wifi", [(c, 2407 + 5 * c, 8.0) for c in range(1, 14)]), ("ble", [(37, 2402, 0.9), (38, 2426, 0.9), (39, 2480, 0.9)]), ("zigbee", [(c, 2405 + 5 * (c - 11), 1.0) for c in range(11, 27)])):
        L = out[kind] = []
        for ch, fc, w in chans:
            v = []
            for lo, _, c in R:
                if abs(fc - lo) + w > 17.1: continue
                g = [LIN[max(0, min(255, round(c[i] - sh[i])))] for i, d in USE if abs(lo + d - fc) <= w]
                if g: v.append(10 * log10(sum(g) / len(g)) - q)
            if not v: L.append([ch, fc, 0.0, 0.0, 0]); continue
            v.sort(); L.append([ch, fc, round(100 * sum(x >= 6 for x in v) / len(v), 1), round(v[min(len(v) - 1, int(0.9 * len(v)))], 1), len(v)])
    return out, round(q, 1)


def sdars(A, C, f0, step):
    """SiriusXM sweep -> excess (dB) of the satellite carriers and of the empty repeater parts over the quiet edges, antenna minus control if there is one"""
    d = [p - q for p, q in zip(A, C)] if C else A; g = lambda s: [x for k, x in enumerate(d) if any(a <= f0 + k * step <= b for a, b in s)]; qv = g(QUIET); q = st.median(qv) if qv else 0.0
    part = lambda L: [dict(from_mhz=a, to_mhz=b, excess_db=round((st.median(gv) - q) if (gv := g(((a, b),))) else 0.0, 2), service=n) for a, b, n in L]
    return dict(carriers=part(SDARS), repeater_bands=part(REPEATER), scatter_db=round(st.pstdev(qv) if qv else 0.0, 2))


def measure(board, key, ant=1):
    """both antenna switch positions of one band (antenna, switch released) -> record fields. Ends with the antenna selected. Without a switch: two sweeps with the only antenna, see above"""
    name, bw, mid, gain, lo, st_, cnt, avg, rep, f0, step, n, h = fit(key, board.chip)
    for c in ("BANDWIDTH %d" % bw, "FREQ %d" % mid, "GAIN MANUAL %d" % gain): board.cmd(c)
    a = [lo, st_, cnt, 512, avg, 1, 300, 0]
    if not board.switch:
        A = [r for q in range(rep + 1) for r in pn(board, [lo + 500 * (q % 2)] + a[1:])]; sh = shape(A); FA, g0, A1, A2 = stitch(A, sh, f0, step, n, h); L = lines(g0, STEP, FA, None)
        r = dict(type="band", band=key, name=name, antenna="fixed", control=None, gain=gain, f0_mhz=f0, step_mhz=step, avg_db=A1, peak_db=A2, ctl_db=None, floor_db=round(st.median(A1), 1), ctl_floor_db=None, external_excess_db=None, external_peak_mhz=None, clipped=sum(c for _, c, _ in A), lines=L, external_lines=None)
        if key == "2400-2484": r["channels"], r["quiet_db"] = channels(A, sh)
        if key == "2320-2345": r.update(sdars(A1, None, f0, step))
        return r
    board.cmd("ANT 2"); C = pn(board, a); board.cmd("ANT %d" % ant); A = [r for _ in range(rep) for r in pn(board, a)]; sh = shape(C); FA, g0, A1, A2 = stitch(A, sh, f0, step, n, h); FC, _, C1, _ = stitch(C, sh, f0, step, n, h)
    L = lines(g0, STEP, FA, FC)
    fl, fc = st.median(A1), st.median(C1); d = [p - q for p, q in zip(A1, C1)]; ext = [q for q in L if not q["internal"]]
    r = dict(type="band", band=key, name=name, antenna="ANT %d" % ant, control="antenna switch released", gain=gain, f0_mhz=f0, step_mhz=step, avg_db=A1, peak_db=A2, ctl_db=C1, floor_db=round(fl, 1), ctl_floor_db=round(fc, 1), external_excess_db=round(max(d) - st.median(d), 1), external_peak_mhz=round(f0 + step * d.index(max(d)), 3), clipped=sum(c for _, c, _ in A), lines=L)
    if key == "2400-2484": r["channels"], r["quiet_db"] = channels(A, sh)
    if key == "2320-2345": r.update(sdars(A1, C1, f0, step))
    r["external_lines"] = len(ext); return r


# LTE Band 3 by channel number, the EARFCN that phones and cell maps show: 1200 to 1949, one every 100 kHz from 1805 MHz on (3GPP TS 36.101, table 5.7.3-1)
def band3_mhz(earfcn):
    if earfcn not in range(1200, 1950): raise ValueError("EARFCN %s: Band 3 has 1200 to 1949" % earfcn)
    return (16850 + int(earfcn)) / 10


def band3_earfcn(mhz):
    if isinstance(mhz, bool) or not isinstance(mhz, (int, float)) or not isfinite(mhz): raise ValueError("%s MHz: Band 3 has 1805.0 to 1879.9, every 100 kHz" % mhz)
    n = round(10 * mhz) - 16850
    if n not in range(1200, 1950) or abs(band3_mhz(n) - mhz) > 1e-6: raise ValueError("%s MHz: Band 3 has 1805.0 to 1879.9, every 100 kHz" % mhz)
    return n


if __name__ == "__main__":
    import sys
    for q in sys.argv[1:] or sys.exit("usage: bands.py 1226 or bands.py 1807.6      EARFCN or, with a point, MHz in LTE Band 3"):
        try: n = band3_earfcn(float(q)) if "." in q else int(q); f = band3_mhz(n)
        except ValueError as e: sys.exit(str(e))
        print("EARFCN %d = %.1f MHz, as SAT_FREQ_MHZ in reach of: %s" % (n, f, ", ".join(c for c, (a, z) in RANGE.items() if a <= floor(f + 4.5) <= z)))
