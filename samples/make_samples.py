#!/usr/bin/env python3
"""make_samples.py [NAME ...]: writes the synthetic recordings of this folder. Nothing here was received from the air.

Every signal is built from the public standards (3GPP TS 36.211/36.212/36.331, TS 38.211/38.212/38.331, Bluetooth Core) with test identities:
network 001-01, area code 1, invented cell numbers, dates in 2030. A real recording would give away where it was made (area codes, cell
numbers, Doppler and time together), so this repository contains none.

The generators work at any instant, so tests/synthetic_board.py can also answer timed-burst commands with them.
Needs NumPy. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import os
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"): os.environ.setdefault(_k, "1")
import struct, sys, zlib
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE + "/../decoders/nr"]
HDR = struct.Struct("<IIQQIIHHBBBBhhII"); NS = 16380; FS = 16e6; EPOCH = 1893456000.0          # 2030-01-01 00:00 UTC
PPM = 2.5                                                                                       # clock error of the imaginary board


# ---------- the recording format: what the timed-burst command (TB) of the firmware sends
def times(t, ppm=PPM):
    """true times of the samples of a snapshot that starts at board cycle round(t * 160 MHz)"""
    cyc = round(t * 160e6 * (1 + ppm * 1e-6)); return cyc, cyc / (160e6 * (1 + ppm * 1e-6)) + np.arange(NS) / (FS * (1 + ppm * 1e-6))


def frame(z, cyc, seq, lo, gain=75, rms=2.4, clip=0):
    """one FSB1 frame: 4-bit I and Q, the receiver delivers I - jQ. rms: noise per component in steps. clip: what the board says about clipped values"""
    z = z * rms; I = np.clip(np.round(z.real), -8, 7).astype(int); Q = np.clip(np.round(-z.imag), -8, 7).astype(int); pay = ((I & 15) | (Q & 15) << 4).astype(np.uint8).tobytes()
    h = HDR.pack(0x31425346, seq, cyc, cyc // 160, 163840, seq, NS, lo, 6, 4, 0, gain, 0, 0, clip, NS); return h + pay + struct.pack("<I", zlib.crc32(h + pay))


def record(b, host): return b"F" + struct.pack("<Id", len(b) + 8, host) + b


def write(name, lo, starts, signal, seed):
    """signal(t) -> complex samples in units of the noise per component"""
    g = np.random.default_rng(seed)
    with open(os.path.join(HERE, name), "wb") as f:
        for i, t in enumerate(starts): cyc, T = times(t); f.write(record(frame(signal(T) + g.normal(size=NS) + 1j * g.normal(size=NS), cyc, i, lo), EPOCH + t + 0.045))
    print(name, len(starts), "snapshots,", os.path.getsize(os.path.join(HERE, name)), "bytes")


# ---------- LTE
def gold(cinit, n):
    a = np.zeros(n + 1631, np.uint8); b = a.copy(); a[0] = 1; b[:31] = [cinit >> i & 1 for i in range(31)]
    for i in range(0, n + 1600, 28): k = slice(i + 31, i + 59); m = len(a[k]); a[k] = (a[i + 3:i + 31] ^ a[i:i + 28])[:m]; b[k] = (b[i + 3:i + 31] ^ b[i + 2:i + 30] ^ b[i + 1:i + 29] ^ b[i:i + 28])[:m]
    return (a ^ b)[1600:1600 + n]


def crc(bits, poly, n):
    r = 0
    for b in bits: r = (r << 1 ^ (poly if (r >> (n - 1) ^ int(b)) & 1 else 0)) & (1 << n) - 1
    return [r >> (n - 1 - i) & 1 for i in range(n)]


def tail_biting(b): return np.array([[bin(sum(b[(i - q) % len(b)] << (6 - q) for q in range(7)) & g).count("1") & 1 for i in range(len(b))] for g in (0o133, 0o171, 0o165)])      # [3][K]
bits = lambda v, n: [v >> (n - 1 - i) & 1 for i in range(n)]
qpsk = lambda b: ((1 - 2. * np.asarray(b)[0::2]) + 1j * (1 - 2. * np.asarray(b)[1::2])) / np.sqrt(2)
PC = [1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31, 0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30]
PT = [int("{:05b}".format(i)[::-1], 2) for i in range(32)]; QPP = {96: (11, 24), 168: (101, 84), 200: (13, 50), 280: (103, 210)}


def conv_order(n): R = (n + 31) // 32; return [(j, 32 * q + PC[c] - (32 * R - n)) for j in range(3) for c in range(32) for q in range(R) if 32 * q + PC[c] >= 32 * R - n]


def turbo(b):
    """TS 36.212 5.1.3: -> three streams of K + 4"""
    K = len(b); f1, f2 = QPP[K]; d = np.zeros((3, K + 4), int); p = [(f1 * i + f2 * i * i) % K for i in range(K)]

    def rsc(u):
        s1 = s2 = s3 = 0; par = []; tail = []
        for x in u: f = x ^ s2 ^ s3; par.append(f ^ s1 ^ s3); s1, s2, s3 = f, s1, s2
        for _ in range(3): x = s2 ^ s3; tail.append((x, s1 ^ s3)); s1, s2, s3 = 0, s1, s2
        return par, tail
    b = [int(x) for x in b]; d[0, :K] = b; p1, t1 = rsc(b); p2, t2 = rsc([b[i] for i in p]); d[1, :K] = p1; d[2, :K] = p2
    for (x, y), a in zip(((q, K) if q < 3 else (q - 3, K + 2) for q in range(6)), t1 + t2):
        i = x * 2; d[i % 3, y + i // 3] = a[0]; i += 1; d[i % 3, y + i // 3] = a[1]
    return d


def sib1_bits(mcc, mnc, tac, cell, band, q_rx=-62, tag=0):
    """a minimal SystemInformationBlockType1, unaligned PER"""
    b = [0, 1] + [0, 0, 0] + [0] + bits(0, 3) + [1] + sum((bits(int(c), 4) for c in mcc), []) + [len(mnc) - 2] + sum((bits(int(c), 4) for c in mnc), []) + [1]
    return b + bits(tac, 16) + bits(cell, 28) + [1, 0, 0] + [0] + bits(q_rx + 70, 6) + bits(band - 1, 6) + bits(0, 5) + bits(1, 3) + bits(1, 5) + [0] + bits(0, 4) + bits(5, 3) + bits(tag, 5)


class LTE:
    """one cell, one antenna port, FDD: PSS, SSS, reference signals, MIB, and SIB1 with its control message"""
    def __init__(s, mhz, nrb, pci, sfn0, sib1, start_rb=0, nprb=6, cfi=3, cce=0, L=4, tau=0.0, doppler=0.0, drift=0.0, t_ref=0.0, amp=1.0, mib_br=0, tbs=176, send_pdcch=True, process=(0,)):
        s.mhz, s.nrb, s.pci, s.sfn0, s.tau, s.f, s.a, s.tr, s.amp, s.mib_br, s.tbs, s.send_pdcch, s.process = mhz, nrb, pci, sfn0, tau, doppler, drift, t_ref, amp, mib_br, tbs, send_pdcch, process
        s.n = 12 * nrb; s.k = np.r_[np.arange(-s.n // 2, 0), np.arange(1, s.n // 2 + 1)]; s.start, s.nprb, s.cfi, s.cce, s.L = start_rb, nprb, cfi, cce, L; s.cache = {}; s.block = np.array(sib1 + [0] * (tbs - len(sib1))); assert len(s.block) == tbs
        s.coded = turbo(np.r_[s.block, crc(s.block, 0x864CFB, 24)])
    sib1_hex = property(lambda s: np.packbits(s.block.astype(np.uint8)).tobytes().hex())

    def sync(s):
        r = {0: 25, 1: 29, 2: 34}[s.pci % 3]; i = np.arange(62); m = np.where(i < 31, i, i + 1); pss = np.exp(-1j * np.pi * r * m * (m + 1) / 63)

        def ms(t):
            x = [0, 0, 0, 0, 1]
            for j in range(26): x.append(sum(x[j + q] for q in t) & 1)
            return 1 - 2 * np.array(x)
        S, C, Z = ms((2, 0)), ms((3, 0)), ms((4, 2, 1, 0)); a, b = s.pci // 3, s.pci % 3; qp = a // 30; q = (a + qp * (qp + 1) // 2) // 30; mp = a + q * (q + 1) // 2; m0 = mp % 31; m1 = (m0 + mp // 31 + 1) % 31; n = np.arange(31); o = []
        c0, c1, z0, z1, s0, s1 = C[(n + b) % 31], C[(n + b + 3) % 31], Z[(n + m0 % 8) % 31], Z[(n + m1 % 8) % 31], S[(n + m0) % 31], S[(n + m1) % 31]
        for e, d in ((s0 * c0, s1 * c1 * z0), (s1 * c0, s0 * c1 * z1)): v = np.empty(62); v[0::2] = e; v[1::2] = d; o.append(v)
        return pss, o

    def pdcch(s, rv, process=0):
        """DCI format 1A with SI-RNTI that grants the SIB1 block. process: 3 bits that mean nothing here, so a network can fill them as it likes"""
        rb, id_, N2 = s.nrb, s.pci, 2 * s.nrb; used = {(id_ % N2 + i * rb // 2) % N2 for i in range(4)}; fr = [k for k in range(N2) if k not in used]; g = (rb + 47) // 48
        for a in range(g): used |= {fr[(id_ + a + i * len(fr) // 3) % len(fr)] for i in range(3)}
        od = [(l, k) for k in range(s.n) for l in range(s.cfi) if (k % 4 == 0 if l else k % 6 == 0 and k // 6 not in used)]; N = len(od); R = (N + 31) // 32; z = [32 * q + PC[c] - (32 * R - N) for c in range(32) for q in range(R) if 32 * q + PC[c] >= 32 * R - N]; of = [None] * N
        for i in range(N): of[z[(i + id_) % N]] = od[i]
        r = int(np.ceil(np.log2(rb * (rb + 1) / 2))); n = 15 + r; n += n in (12, 14, 16, 20, 24, 26, 32, 40, 44, 56); b = [0] * n; b[0] = 1; b[2:2 + r] = bits(rb * (s.nprb - 1) + s.start, r); b[2 + r:7 + r] = bits({72: 2, 144: 5, 176: 6, 256: 8}[s.tbs], 5); b[7 + r:10 + r] = bits(process, 3); b[11 + r:13 + r] = bits(rv, 2)      # MCS 2/5/6/8: 72/144/176/256 bits
        c = b + [x ^ 1 for x in crc(b, 0x1021, 16)]; w = tail_biting(c); o = conv_order(len(c)); e = np.array([w[o[i % len(o)]] for i in range(72 * s.L)]) ^ gold(5 << 9 | id_, 72 * (s.cce + s.L))[72 * s.cce:]; x = qpsk(e); out = []
        for i in range(9 * s.L): l, k0 = of[9 * s.cce + i]; ks = [k for k in range(k0, k0 + 6) if k % 3 != id_ % 3] if l == 0 else range(k0, k0 + 4); out += [(l, k, v) for k, v in zip(ks, x[4 * i:4 * i + 4])]
        return out

    def pdsch(s, rv):
        d = s.coded; D = d.shape[1]; r = (D + 31) // 32; n = 32 * r; nd = n - D; w = [-1] * (3 * n)
        for k in range(n): i = PT[k // r] + 32 * (k % r); j = (i + 1) % n; w[k] = d[0, i - nd] if i >= nd else -1; w[n + 2 * k] = d[1, i - nd] if i >= nd else -1; w[n + 2 * k + 1] = d[2, j - nd] if j >= nd else -1
        at = r * (24 * rv + 2); re = [(l, k) for l in range(s.cfi, 14) for k in range(12 * s.start, 12 * (s.start + s.nprb)) if not ((l % 7 == 0 and k % 6 == s.pci % 6) or (l % 7 == 4 and k % 6 == (s.pci + 3) % 6) or (l in (5, 6) and s.n // 2 - 36 <= k < s.n // 2 + 36))]; e = []
        while len(e) < 2 * len(re):
            if w[at % (3 * n)] >= 0: e.append(w[at % (3 * n)])
            at += 1
        return [(l, k, v) for (l, k), v in zip(re, qpsk(np.array(e) ^ gold(0xFFFF << 14 | 5 << 9 | s.pci, len(e))))]

    def pbch(s, sfn):
        b = bits({6: 0, 15: 1, 25: 2, 50: 3, 75: 4, 100: 5}[s.nrb], 3) + [0, 0, 0] + bits(sfn >> 2, 8) + bits(s.mib_br, 6) + [0] * 4; w = tail_biting(b + crc(b, 0x1021, 16)); o = conv_order(40); e = np.array([w[o[i % 120]] for i in range(1920)]) ^ gold(s.pci, 1920); x = qpsk(e[480 * (sfn % 4):480 * (sfn % 4) + 480]); re = [(l, s.n // 2 - 36 + k) for l in range(4) for k in range(72) if l > 1 or k % 3 != s.pci % 3]
        return [(7 + l, k, v) for (l, k), v in zip(re, x)]

    def grid(s, sfn, sf):
        """14 x n elements of one subframe"""
        key = (sf, sfn % (8 * len(s.process)) if sf else sfn) if sf in (0, 5) else (sf, 0)
        if key in s.cache: return s.cache[key]
        if len(s.cache) > 400: s.cache.clear()
        G = np.zeros((14, s.n), complex); rv = (0, 2, 3, 1)[sfn // 2 % 4]
        for h in (0, 1):
            for l in (0, 4): c = gold(1024 * (7 * (2 * sf + h + 1) + l + 1) * (2 * s.pci + 1) + 2 * s.pci + 1, 440); m = np.arange(2 * s.nrb); q = 2 * (m + 110 - s.nrb); G[7 * h + l, 6 * m + ((3 if l else 0) + s.pci) % 6] = ((1 - 2. * c[q]) + 1j * (1 - 2. * c[q + 1])) / np.sqrt(2)
        if sf in (0, 5): p, z = s.sync(); m = slice(s.n // 2 - 31, s.n // 2 + 31); G[6, m] = p; G[5, m] = z[sf == 5]
        for l, k, v in (s.pbch(sfn) if sf == 0 else []) + ((s.pdcch(rv, s.process[sfn // 2 % len(s.process)]) if s.send_pdcch else []) + s.pdsch(rv) if sf == 5 and sfn % 2 == 0 else []): G[l, k] = v
        s.cache[key] = G; return G

    def __call__(s, t, lo_mhz, ppm=PPM):
        """contribution to the baseband of a receiver at lo_mhz, at the true times t"""
        d = t - s.tr; u = t - (s.tau - (s.f * d + 0.5 * s.a * d * d) / s.mhz * 1e-6); z = np.zeros(len(t), complex)
        for sub in range(int(np.floor(u[0] * 1e3)), int(np.floor(u[-1] * 1e3)) + 1):
            G = s.grid((s.sfn0 + sub // 10) % 1024, sub % 10)
            for l in range(14):
                q = l % 7; b = sub * 1e-3 + (l // 7) * 5e-4 + (160 if q == 0 else 2352 + 2192 * (q - 1)) / 30.72e6; cp = (160 if q == 0 else 144) / 30.72e6; i0, i1 = np.searchsorted(u, [b - cp, b + 1 / 15e3]); c = np.nonzero(G[l])[0]
                if i0 == i1 or not len(c): continue
                p = np.exp(2j * np.pi * 15e3 * (u[i0:i1] - b)); w = np.zeros(i1 - i0, complex); K = s.k[c]                       # Horner in the carrier number
                for a in range(K.max(), K.min() - 1, -1): w *= p; j = np.searchsorted(K, a); w += G[l, c[j]] if j < len(K) and K[j] == a else 0
                z[i0:i1] = w * p ** K.min()
        return z * s.amp / np.sqrt(s.n) * np.exp(2j * np.pi * (((s.mhz - lo_mhz * (1 + ppm * 1e-6)) * 1e6 * t + s.f * d + 0.5 * s.a * d * d) % 1))


# the sky of the demo: two satellites, three cells
SKY = [LTE(1992.5, 25, 211, 100, sib1_bits("001", "01", 1, 90007 << 8 | 1, 25), start_rb=6, tau=0.00321, doppler=640.0, drift=-9.0, t_ref=5.0, amp=1.5),
       LTE(1992.5, 25, 87, 100, sib1_bits("001", "01", 2, 90007 << 8 | 2, 25), start_rb=12, tau=0.00684, doppler=-820.0, drift=6.0, t_ref=5.0, amp=1.1),
       LTE(1992.5, 25, 340, 100, sib1_bits("001", "01", 1, 90031 << 8 | 1, 25), start_rb=0, tau=0.00917, doppler=1210.0, drift=12.0, t_ref=5.0, amp=0.95)]
sky = lambda t, lo=1997, ppm=PPM: sum(c(t, lo, ppm) for c in SKY)
TOWER = LTE(2142.0, 50, 150, 512, sib1_bits("001", "01", 1, 4242 << 8 | 7, 4), start_rb=12, cfi=2, tau=0.0011, amp=3.2)


# ---------- 5G NR: synchronisation block, MIB, control message and SIB1
class NR:
    """one cell, 15 kHz, one beam; block every 20 ms, SIB1 in slot 5 of even frames"""
    MHZ, PCI, SCS = 2141.05, 123, 15000

    def __init__(s, sfn0=256, amp=3.0):
        import nrmib as M, type0 as Z, pdsch as D
        s.M, s.Z, s.D, s.sfn0, s.amp = M, Z, D, sfn0, amp; s.k_ssb = 0; s.lay = None; s.sib = np.array(s.head("001", "01", 1, 4242 << 12 | 3)); s.slot5 = s.make_slot5()

    def head(s, mcc, mnc, tac, cell): return [0, 1] + [0] * 11 + [0, 0] + bits(0, 4) + [0, 1, 0] + bits(0, 4) + [1] + sum((bits(int(c), 4) for c in mcc), []) + [len(mnc) - 2] + sum((bits(int(c), 4) for c in mnc), []) + bits(tac, 24) + bits(cell, 36) + [1]
    def mib(s, sfn): return np.array([0] + bits(sfn >> 4, 6) + [0] + bits(s.k_ssb, 4) + [1] + bits(6, 4) + bits(4, 4) + [1, 0, 0] + bits(sfn & 15, 4) + [0, 0, 0, 0])
    phase = lambda s, u: np.exp(-2j * np.pi * (s.MHZ * 1e6 * u % 1))

    def block(s, sfn):
        """symbol of the slot -> (carriers from the centre, values)"""
        M = s.M; g = np.zeros((4, 240), complex); r, d = M.places(s.PCI % 4); g[0, 56:183] = M.PSS[s.PCI % 3]; g[2, 56:183] = M.sss(s.PCI); g[r] = M.dmrs(s.PCI, 0); g[d] = qpsk(M.encode(M.word(s.mib(sfn), s.PCI)) ^ M.scramble(s.PCI, 0)); return {2 + l: (np.arange(-120, 120), g[l]) for l in range(4)}

    def make_slot5(s):
        M, Z, D, p, slot = s.M, s.Z, s.D, s.PCI, 5; m = M.mib(M.word(s.mib(s.sfn0), p), p); s.lay = y = Z.layout(m, s.SCS, 0); rb = y["rb"]; assert (y["slot"], y["odd_frame"], y["first"], y["symbols"]) == (5, 0, 0, 1); k0 = -y["below_hz"] // s.SCS
        ref = lambda l, n: qpsk(M.gold(((14 * slot + l + 1) * (2 * p + 1) * 2 ** 17 + 2 * p) % 2 ** 31, 2 * n)); n = Z.dci_size(rb) - 28; first, L = 4, 24; dci = bits(rb * (L - 1) + first, n) + bits(0, 4) + [0] + bits(0, 5) + [0, 0] + [0] + [0] * 15; o = {}
        c = dci + Z.crc_dci(dci, 0xFFFF); e = Z.encode_any(np.array(c), 108 * 4) ^ M.gold(p, 108 * 4); v = np.zeros(12 * rb, complex); C = Z.cce(rb, 1, p)[:4]; R = sorted(r for q in C for r, _ in q); kd = np.array([k for k in range(12) if k % 4 != 1]); v[np.concatenate([12 * r + kd for r in R])] = qpsk(e); w = ref(0, 3 * rb)
        for r in R: v[12 * r + np.array([1, 5, 9])] = w[3 * r:3 * r + 3]
        o[0] = (np.arange(12 * rb) + k0, v); a = D.alloc(D.fields(dci, rb), 3); tb = np.r_[s.sib, np.zeros(a["tbs"] - len(s.sib), int)]; s.sib1_hex = np.packbits(tb.astype(np.uint8)).tobytes().hex(); f = s.ldpc(tb, a["E"]) ^ M.gold((0xFFFF << 15) + p, a["E"]); x = qpsk(f).reshape(len(a["data"]), -1); k = np.arange(12 * first, 12 * (first + L))
        for l, q in zip(a["data"], x): o[l] = (k + k0, q)
        for l in a["dmrs"]: o[l] = (k[::2] + k0, np.sqrt(2) * ref(l, 6 * rb).reshape(-1, 6)[first:first + L].ravel())
        return o

    def ldpc(s, tb, E):
        """base graph 2, redundancy version 0"""
        D = s.D; T = len(tb); b = np.r_[tb, D.crc16(tb)]; z, j = D.lift(T); x = np.zeros(52 * z, np.uint8); x[:len(b)] = b; rows = {}
        for r, c, v in D.bg2(): rows.setdefault(r, []).append((c, v[j] % z))
        n = np.arange(z); A = np.zeros((4 * z, 4 * z), np.uint8); y = np.zeros(4 * z, np.uint8)
        for r in range(4):
            for c, v in rows[r]:
                i = c * z + (n + v) % z
                if c < 10: y[r * z:(r + 1) * z] ^= x[i]
                else: A[r * z + n, i - 10 * z] ^= 1
        for i in range(4 * z):                                               # Gauss over two elements
            q = i + int(A[i:, i].argmax()); A[[i, q]] = A[[q, i]]; y[[i, q]] = y[[q, i]]; m = A[:, i].astype(bool); m[i] = False; A[m] ^= A[i]; y[m] ^= y[i]
        x[10 * z:14 * z] = y
        for r in range(4, 42):
            for c, v in rows[r]:
                if c != 10 + r: x[(10 + r) * z:(11 + r) * z] ^= x[c * z + (n + v) % z]
        fill = np.zeros(50 * z, bool); fill[T + 16 - 2 * z:8 * z] = 1; return np.resize(x[2 * z:][~fill], E).reshape(2, -1).T.ravel()

    def __call__(s, t, lo_mhz, ppm=PPM):
        z = np.zeros(len(t), complex)
        for sub in range(int(np.floor(t[0] * 1e3)), int(np.floor(t[-1] * 1e3)) + 1):
            sfn = (s.sfn0 + sub // 10) % 1024; S = {} if sfn % 2 else s.block(sfn) if sub % 10 == 0 else s.slot5 if sub % 10 == 5 else {}
            for l, (K, X) in S.items():
                b = s.Z.useful(l, s.SCS); cp = ((16 if l == 0 or (s.SCS == 15000 and l == 7) else 0) + 144 * 15000 / s.SCS) / 30.72e6; i0, i1 = np.searchsorted(t, [sub * 1e-3 + b - cp, sub * 1e-3 + b + 1 / s.SCS])
                if i0 < i1: z[i0:i1] = np.exp(2j * np.pi * s.SCS * (t[i0:i1] - sub * 1e-3 - b)[:, None] * K[None]) @ X * s.phase(b)
        return z * s.amp / np.sqrt(300) * np.exp(2j * np.pi * ((s.MHZ - lo_mhz * (1 + ppm * 1e-6)) * 1e6 * t % 1))


# ---------- Bluetooth LE advertising and the two single-carrier formats of satellite radio
def ble(t, lo_mhz, seed, ch=37):
    """one test packet (company number 0xFFFF, reserved for tests) somewhere in the snapshot"""
    g = np.random.default_rng(seed); adv = bytes([0x01, 0, 0, 0, 0, 0xC0]) + bytes([2, 1, 6, 3, 3, 0x1A, 0x18, 5, 0xFF, 0xFF, 0xFF, 0, 0]); pdu = bytes([2, len(adv)]) + adv; le = lambda b: [x >> i & 1 for x in b for i in range(8)]; b = le(pdu); c = 0x555555
    for x in b: f = c >> 23 & 1 ^ x; c = c << 1 & 0xFFFFFF ^ (0x65B if f else 0)
    b += bits(c, 24); r = [1] + [ch >> (5 - i) & 1 for i in range(6)]; w = []
    for _ in b: x = r[6]; w.append(x); r = [x] + r[:6]; r[4] ^= x
    d = np.repeat(1 - 2. * (1 - np.array(le(bytes([0xAA])) + le(struct.pack("<I", 0x8E89BED6)) + [x ^ y for x, y in zip(b, w)])), 16); h = np.exp(-0.5 * (np.arange(-24, 25) / (16 * 0.2650)) ** 2); d = np.convolve(d, h / h.sum(), "same"); z = np.zeros(len(t), complex); a = int(g.integers(200, len(t) - len(d) - 200)); z[a:a + len(d)] = np.exp(2j * np.pi * 0.25 / 16 * np.cumsum(d))
    return 4.0 * z * np.exp(2j * np.pi * (({37: 2402, 38: 2426, 39: 2480}[ch] - lo_mhz) * 1e6 * t % 1))


def tdm(t, lo_mhz, mhz, rate, roll, amp, g, ppm=PPM):
    """random QPSK symbols behind a root raised cosine filter"""
    n0 = int(t[0] * rate) - 14; m = int((t[-1] - t[0]) * rate) + 30; s = qpsk(g.integers(0, 2, 2 * m)); x = t * rate - n0; k = np.floor(x).astype(int); z = np.zeros(len(t), complex)

    def h(u):
        b = roll; u = np.where(np.abs(u) < 1e-9, 1e-9, u); u = np.where(np.abs(np.abs(4 * b * u) - 1) < 1e-7, u + 1e-6, u); return (np.sin(np.pi * u * (1 - b)) + 4 * b * u * np.cos(np.pi * u * (1 + b))) / (np.pi * u * (1 - (4 * b * u) ** 2))
    for j in range(-12, 13): i = k + j; ok = (i >= 0) & (i < m); z[ok] += s[i[ok]] * h(x[ok] - i[ok])
    return amp * z * np.exp(2j * np.pi * ((mhz - lo_mhz * (1 + ppm * 1e-6)) * 1e6 * t % 1))


def main(want):
    go = lambda n: not want or n in want
    if go("d2c_1997"): write("d2c_1997.bin", 1997, [0.01 + 0.03624 * i for i in range(300)], sky, 1)
    if go("lte_2140"): write("lte_2140.bin", 2140, [0.01 + 0.03624 * i for i in range(110)], lambda t: TOWER(t, 2140), 2)
    if go("nr_2140"): c = NR(); g = np.random.default_rng(3); write("nr_2140.bin", 2140, [0.1 + 0.04 * (i // 2) + 5e-3 * (i % 2) - (12e-6 if i % 2 else g.uniform(5e-6, 5e-4)) for i in range(40)], lambda t: c(t, 2140), 4)
    if go("ble_2404"): n = iter(range(100, 200)); write("ble_2404.bin", 2404, [0.01 + 0.03624 * i for i in range(24)], lambda t: ble(t, 2404, next(n)), 5)
    if go("sdars_2333"): g = np.random.default_rng(6); write("sdars_2333.bin", 2333, [0.01 + 0.03624 * i for i in range(80)], lambda t: tdm(t, 2333, 2330.207, 3.7584e6, .1, 1.0, g) + tdm(t, 2333, 2335.305, 1.64e6, .15, .62, g), 7)


if __name__ == "__main__": main(sys.argv[1:])
