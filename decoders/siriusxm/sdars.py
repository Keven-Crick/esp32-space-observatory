#!/usr/bin/env python3
"""sdars.py CAPTURE [--ppm P] [--carrier MHZ:RATE_MSPS:ROLLOFF ...] [--control]: is there a QPSK time-division carrier, and is it the one the band plan expects?
For satellite digital radio in North America (2320 to 2345 MHz). It proves that a carrier is there and measures it. It does not recover programmes, which are encrypted, and it makes no attempt to.

  z_symbol  the envelope of a filtered QPSK signal carries a line at exactly the symbol rate; height in standard deviations over nearby rates
  z_fourth  the fourth power removes QPSK and leaves a line at four times the carrier offset
  mer_db    modulation error ratio with hard decisions. Hard decisions alone give +2.44 dB on pure noise (10 log10(2 / (pi - 2))), so this number is not a signal to noise ratio
  --control random phases per frequency bin: same spectrum, no signal. Everything must vanish
A carrier counts only when both lines stand out: z_symbol over 20 and z_fourth over 10. With the antenna switched off, z_fourth stayed below 4 in every real recording. Needs NumPy. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import os
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"): os.environ.setdefault(_k, "1")
import argparse, json, struct, zlib
import numpy as np
H = struct.Struct("<IIQQIIHHBBBBhhII"); RATE = {0: 80e6, 1: 40e6, 6: 16e6}
CARRIERS = ((2322.293, 3.7584e6, .10, "Sirius TDM 1"), (2330.207, 3.7584e6, .10, "Sirius TDM 2"), (2333.465, 1.64e6, .15, "XM 1A"), (2335.305, 1.64e6, .15, "XM 2A"), (2342.205, 1.64e6, .15, "XM 2B"), (2344.045, 1.64e6, .15, "XM 1B"))


def load(p):
    """-> samples [snapshots, n] (positive frequency = above the tuning), LO in MHz, sample rate"""
    b = np.fromfile(p, np.uint8); i = 0; X = []; g = None
    while i + 5 <= len(b):
        tag = b[i]; n = struct.unpack_from("<I", b, i + 1)[0]
        if i + 5 + n > len(b): break
        if tag != 70 or n < 8 + H.size + 4: i += 5 + n; continue
        h = H.unpack_from(b, i + 13); end = i + 13 + H.size + h[15]
        if h[0] != 0x31425346 or 8 + H.size + h[15] + 4 != n or (zlib.crc32(memoryview(b)[i + 13:end]) & 0xFFFFFFFF) != struct.unpack_from("<I", b, end)[0]: i += 5 + n; continue
        if h[6] != 16380 or h[15] != 16380 or h[9] != 4 or h[8] not in RATE or h[10] > 15: raise ValueError("unsupported frame format")
        g = h; q = b[i + 13 + H.size:end]; I = ((q & 15) ^ 8).astype(np.int8) - 8; Q = ((q >> 4) ^ 8).astype(np.int8) - 8; X.append((I - 1j * Q).astype(np.complex64) * (1 << g[10])); i += 5 + n
    if not X: raise ValueError("no valid snapshots in recording")
    X = np.array(X); return X - X.mean(1, keepdims=True), g[7], RATE[g[8]]


def steady(P, w=150, k=5):
    """bins of narrow lines: k times over the median of their surroundings"""
    m = np.array([np.median(np.take(P, range(i - w, i + w + 1), mode="wrap")) for i in range(0, len(P), 30)]); return P > k * np.repeat(m, 30)[:len(P)]


def rrc(f, R, b):
    a = np.abs(f) / R; h = (a <= (1 - b) / 2) * 1.0; m = (a > (1 - b) / 2) & (a <= (1 + b) / 2); h[m] = np.cos(np.pi / 2 * (a[m] - (1 - b) / 2) / b); return h


def carrier(F, lo, fs, fc, R, b):
    """F: spectra of all snapshots"""
    n = F.shape[1]; f = np.fft.fftfreq(n, 1 / fs); off = (fc - lo) * 1e6; t = np.arange(n) / fs; y = np.abs(np.fft.ifft(np.where(np.abs(f - off) <= R * (1 + b) * .55, F, 0), axis=1)) ** 2; y -= y.mean(1, keepdims=True)
    p = lambda a: float((np.abs(y @ np.exp(-2j * np.pi * a * t)) ** 2).mean()); w = 1 / t[-1]; side = np.median([p(R + k * w) for k in [*range(-24, -3), *range(4, 25)]]) / np.log(2); zs = (p(R) / side - 1) * np.sqrt(len(F)) if side > 0 else 0.0
    sh = int(round(off * n / fs)); G = np.roll(F, -sh, axis=1) * rrc(f, R, b); m = int(np.ceil(2 * R * n / fs)) * 2; Z = np.zeros((len(F), m), complex); Z[:, :m // 2] = G[:, :m // 2]; Z[:, -m // 2:] = G[:, -m // 2:]; fz = fs * m / n; u = np.arange(m) / fz; z = np.fft.ifft(Z, axis=1) * np.exp(-2j * np.pi * (off - sh * fs / n) * u)
    e = np.abs(z) ** 2; e -= e.mean(1, keepdims=True); c = e @ np.exp(-2j * np.pi * R * u); k = int(u[-1] * R) - 4
    if k <= 0: return dict(z_symbol=round(zs, 1), z_fourth=0.0, mer_db=None, offset_hz=None, found=False)
    S = np.empty((len(F), k), complex)
    for i in range(len(F)): ts = (np.arange(k) + 2 + (-np.angle(c[i]) / 2 / np.pi) % 1) / R; S[i] = np.interp(ts, u, z[i].real) + 1j * np.interp(ts, u, z[i].imag)
    aS = np.abs(S); medS = float(np.median(aS))
    if medS <= 0: return dict(z_symbol=round(zs, 1), z_fourth=0.0, mer_db=None, offset_hz=None, found=False)
    Q = (S / np.where(aS > 0, aS, 1.0) * np.minimum(aS / medS, 1.5)) ** 4; N = 1 << 15; P = (np.abs(np.fft.fft(Q, N, axis=1)) ** 2).mean(0); g = np.fft.fftfreq(N, 1 / R); medP = float(np.median(P))
    if medP <= 0: return dict(z_symbol=round(zs, 1), z_fourth=0.0, mer_db=None, offset_hz=None, found=False)
    q = (P / medP * np.log(2) - 1) * np.sqrt(len(S)); o = int(q.argmax()); o4 = g[o] / 4; z4 = float(q[o]); mer = None
    if z4 > 10:
        j = np.arange(k) - k / 2; E = A = 0.0; r = np.arange(-300, 301, 25.) / R
        for s in S * np.exp(-2j * np.pi * o4 * j / R):
            ms = float(np.abs(s).mean())
            if ms <= 0: continue
            v = (s / ms) ** 4; x = np.exp(-8j * np.pi * r[:, None] * j) @ v; d = np.abs(x).argmax(); s = s * np.exp(-1j * (np.angle(x[d]) + np.pi) / 4 - 2j * np.pi * r[d] * j); rms = float(np.sqrt((np.abs(s) ** 2).mean()))
            if rms <= 0: continue
            s /= rms; h = (np.sign(s.real) + 1j * np.sign(s.imag)) / np.sqrt(2); a = (s * h.conj()).real.mean(); A += a * a; E += (np.abs(s - a * h) ** 2).mean()
        if E > 0 and A > 0: mer = round(10 * np.log10(A / E), 2)
    return dict(z_symbol=round(zs, 1), z_fourth=round(z4, 1), mer_db=mer, offset_hz=round(float(o4)) if z4 > 10 else None, found=bool(zs > 20 and z4 > 10))


def main():
    a = argparse.ArgumentParser(); a.add_argument("capture"); a.add_argument("--ppm", type=float, default=0.0); a.add_argument("--carrier", action="append"); a.add_argument("--control", action="store_true"); A = a.parse_args(); X, lo, fs = load(A.capture); F = np.fft.fft(X, axis=1); F[:, steady((np.abs(F) ** 2).mean(0))] = 0
    if A.control: F = np.abs(F) * np.exp(2j * np.pi * np.random.default_rng(1).random(F.shape))
    L = [(*(float(v) for v in c.split(":")), "given") for c in A.carrier] if A.carrier else CARRIERS; L = [(q[0], q[1] * 1e6 if q[1] < 1e3 else q[1], q[2], q[3]) for q in L]; k = 1 - A.ppm * 1e-6
    print(json.dumps(dict(mode="sdars", lo_mhz=int(lo), snapshots=len(X), control=A.control, carriers=[dict(mhz=fc, rate=R, name=n, **carrier(F, lo, fs, fc * k, R * k, b)) for fc, R, b, n in L if abs(fc - lo) * 1e6 + R * (1 + b) / 2 < fs * .4625])))


if __name__ == "__main__": main()
