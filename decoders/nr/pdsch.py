"""pdsch.py: SIB1 on PDSCH: TS 38.214 5.1 (default table A, MCS table 1), TS 38.211 7.3.1, 7.4.1.1, TS 38.212 7.2 (base graph 2). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
from type0 import *
MCS = [120, 157, 193, 251, 308, 379, 449, 526, 602, 679]                   # QPSK rows, rate x 1024
TBS = [24, 32, 40, 48, 56, 64, 72, 80, 88, 96, 104, 112, 120, 128, 136, 144, 152, 160, 168, 176, 184, 192, 208, 224, 240, 256, 272, 288, 304, 320, 336, 352, 368, 384, 408, 432, 456, 480, 504, 528, 552, 576, 608, 640, 672, 704, 736, 768, 808, 848, 888, 928, 984, 1032, 1064, 1128, 1160, 1192, 1224, 1256, 1288, 1320, 1352, 1416, 1480, 1544, 1608, 1672, 1736, 1800, 1864, 1928, 2024, 2088, 2152, 2216, 2280, 2408, 2472, 2536, 2600, 2664, 2728, 2792, 2856, 2976]
TA = {2: [(2, 12), (2, 10), (2, 9), (2, 7), (2, 5), (9, 4), (4, 4), (5, 7), (5, 2), (9, 2), (12, 2), (1, 13), (1, 6), (2, 4), (4, 7), (8, 4)], 3: [(3, 11), (3, 9), (3, 8), (3, 6), (3, 4), (10, 4), (6, 4), (5, 7), (5, 2), (9, 2), (12, 2), (1, 13), (1, 6), (2, 4), (4, 7), (8, 4)]}
def alloc(d, pos):
    """symbols, reference symbols and size of the block of a DCI; mapping type A rows only"""
    if d.get("interleaved"): raise ValueError("interleaved VRB-to-PRB not supported")
    if d["time"] >= 5 or d["mcs"] >= len(MCS): raise ValueError("unsupported PDSCH allocation")
    S, Ln = TA[pos][d["time"]]; end = S + Ln; dm = [pos] + ([7, 11] if end >= 13 else [6, 9] if end >= 10 else [7] if end >= 8 else []); data = [l for l in range(S, end) if l not in dm]; re = min(156, 12 * len(data)) * d["rbs"]
    n = re * MCS[d["mcs"]] / 1024 * 2; q = max(3, int(np.floor(np.log2(n))) - 6); n = max(24, 2 ** q * int(n // 2 ** q)); return dict(data=data, dmrs=dm, tbs=next(t for t in TBS if t >= n), E=24 * len(data) * d["rbs"])
def demod(B, i, t0, lay, pci, slot, d, a, us=1.5):
    """soft bits of all E coded bits of one slot (0 where nothing was recorded) and share of recorded elements"""
    scs = B.scs; k0 = -lay["below_hz"] // scs; rb = np.arange(d["first_rb"], d["first_rb"] + d["rbs"]); k = (rb[:, None] * 12 + np.arange(12)).ravel() + k0; ph = lambda l: np.exp(2j * np.pi * ((B.fc * useful(l, scs)) % 1)); P = []; F = []; Y = []
    for l in a["dmrs"]:
        g = B.symbol(i, t0 + useful(l, scs), k)
        if g is None: continue
        r = gold(((14 * slot + l + 1) * (2 * pci + 1) * 2 ** 17 + 2 * pci) % 2 ** 31, 12 * lay["rb"]).astype(int); w = (((1 - 2 * r[::2]) + 1j * (1 - 2 * r[1::2])) / np.sqrt(2)).reshape(-1, 6)[rb].ravel(); x = g[::2] * w.conj() * ph(l); on = np.abs(x) > 0; P.append(x[on]); F.append(np.arange(0, 12 * len(rb), 2)[on]); Y.append(np.full(on.sum(), l))
    if not P or sum(map(len, P)) < 24: return None
    P, F, Y = map(np.concatenate, (P, F, Y)); R = lambda x, y: np.sinc(2 * us * 1e-6 * scs * (x[:, None] - y[None])); W = np.linalg.inv(R(F, F) + 2 * np.eye(len(F))); best = None; A = np.arange(12 * len(rb))
    for f in np.arange(-6, 7) * .05:                                       # phase per symbol
        q = P * np.exp(-1j * f * (Y - 7)); v = W @ q; e = float((np.abs(R(F, F) @ v) ** 2).mean())
        if best is None or e > best[0]: best = (e, f, v)
    e, f, v = best; h = R(A, F) @ v; res = P * np.exp(-1j * f * (Y - 7)) - h[F]; pw = (np.abs(P) ** 2).mean()
    if pw <= 0: return None
    nv = max((np.abs(res) ** 2).mean(), .1 * pw); o = np.zeros((len(a["data"]), len(A)), complex)
    for j, l in enumerate(a["data"]):
        g = B.symbol(i, t0 + useful(l, scs), k)
        if g is not None: o[j] = g * ph(l) * np.exp(-1j * f * (l - 7)) * h.conj() * 2 * np.sqrt(2) / nv
    o = o.ravel(); x = np.c_[o.real, o.imag].ravel(); return x * (1 - 2. * gold((0xFFFF << 15) + pci, a["E"])), float(np.mean(x != 0)), e / pw
# ---------- base graph 2, table 5.3.2-3 as printed in NVIDIA Sionna (Apache-2.0)
LIFT = [[2, 4, 8, 16, 32, 64, 128, 256], [3, 6, 12, 24, 48, 96, 192, 384], [5, 10, 20, 40, 80, 160, 320], [7, 14, 28, 56, 112, 224], [9, 18, 36, 72, 144, 288], [11, 22, 44, 88, 176, 352], [13, 26, 52, 104, 208], [15, 30, 60, 120, 240]]
@functools.lru_cache(1)
def bg2():
    o = []; row = 0
    with open(HERE + "/5G_bg2.csv") as fh:
        for ln in fh.read().splitlines()[2:]:
            c = ln.split(";")
            if len(c) < 10 or c[1] == "": continue
            if c[0] != "": row = int(c[0])
            o.append((row, int(c[1]), [int(x) for x in c[2:10]]))
    return tuple(o)
def lift(tbs):
    b = tbs + 16; kb = 10 if b > 640 else 9 if b > 560 else 8 if b > 192 else 6; z = min(x for s in LIFT for x in s if kb * x >= b); return z, next(j for j, s in enumerate(LIFT) if z in s)
def recover(llr, tbs, rv):
    """de-interleave (QPSK), undo rate matching; -> 52 Z soft bits, fillers fixed to 0"""
    z, _ = lift(tbs); E_ = len(llr); e = llr.reshape(-1, 2).T.ravel(); N = 50 * z; fill = np.zeros(N, bool); fill[tbs + 16 - 2 * z:8 * z] = 1; c = np.where(~fill)[0]; s = np.searchsorted(c, [0, 13, 25, 43][rv] * z); y = np.zeros(N); np.add.at(y, c[(s + np.arange(E_)) % len(c)], e); return y
def ldpc(y, tbs, it=60):
    """layered normalised min-sum; -> transport block bits when CRC-16 holds"""
    z, s = lift(tbs); G = bg2(); L = np.r_[np.zeros(2 * z), y]; L[tbs + 16:10 * z] = 1e4; rows = [[] for _ in range(42)]
    for r, c, v in G: rows[r].append((c, v[s] % z))
    idx = [np.array([c * z + (np.arange(z) + v) % z for c, v in R]) for R in rows]; M = [np.zeros(x.shape) for x in idx]
    for _ in range(it):
        for x, m in zip(idx, M):
            q = L[x] - m; a = np.abs(q); sg = np.where(q < 0, -1., 1.); o = np.argsort(a, axis=0); n = np.arange(z); m1 = a[o[0], n]; m2 = a[o[1], n]; t = np.tile(m1, (len(x), 1)); t[o[0], n] = m2; m[:] = .8 * t * sg * sg.prod(0); L[x] = q + m
        b = (L < 0).astype(np.uint8)
        if all(not (b[x].sum(0) & 1).any() for x in idx):
            return b[:tbs] if b[:tbs].any() and crc16(b[:tbs]) == list(b[tbs:tbs + 16]) else None
    return None
def crc16(b):
    r = 0
    for x in list(b) + [0] * 16: r = (r << 1) | int(x); r ^= ((r >> 16) & 1) * 0x11021
    return [(r >> (15 - i)) & 1 for i in range(16)]
