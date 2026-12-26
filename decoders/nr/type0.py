"""type0.py: Type0-PDCCH of CORESET#0 (TS 38.211 7.3.2, 7.4.1.3; TS 38.212 7.3; TS 38.213 13). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
from nrmib import *
from nrmib import _C
T134 = [(24, 2, 0), (24, 2, 1), (24, 2, 2), (24, 2, 3), (24, 2, 4), (24, 3, 0), (24, 3, 1), (24, 3, 2), (24, 3, 3), (24, 3, 4), (48, 1, 12), (48, 1, 14), (48, 1, 16), (48, 2, 12), (48, 2, 14), (48, 2, 16)]      # 30/30 kHz, minimum channel 5 or 10 MHz
T131 = [(24, 2, 0), (24, 2, 2), (24, 2, 4), (24, 3, 0), (24, 3, 2), (24, 3, 4), (48, 1, 12), (48, 1, 16), (48, 2, 12), (48, 2, 16), (48, 3, 12), (48, 3, 16), (96, 1, 38), (96, 2, 38), (96, 3, 38)]                       # 15/15 kHz
T1311 = [(0, 1, 1, 0), (0, 2, .5, -1), (2, 1, 1, 0), (2, 2, .5, -1), (5, 1, 1, 0), (5, 2, .5, -1), (7, 1, 1, 0), (7, 2, .5, -1), (0, 1, 2, 0), (5, 1, 2, 0), (0, 1, 1, 1), (0, 1, 1, 2), (2, 1, 1, 1), (2, 1, 1, 2), (5, 1, 1, 1), (5, 1, 1, 2)]     # O, sets per slot, M, first symbol (-1: 0 if i even, else after the control region)
def layout(m, scs, i):
    """control region and its slots for block index i"""
    if m.get("subCarrierSpacingCommon_khz", scs // 1000) * 1000 != scs: raise ValueError("mixed common/SSB subcarrier spacing not supported")
    rb, ns, off = (T134 if scs == 30000 else T131)[m["controlResourceSetZero"]]; O, sets, Mm, first = T1311[m["searchSpaceZero"]]; mu = scs // 15000 - 1; n0 = int(O * 2 ** mu + int(i * Mm)); per = 10 << mu
    return dict(rb=rb, symbols=ns, offset=off, below_hz=120 * scs + m["k_ssb"] * 15000 + off * 12 * scs, width_hz=rb * 12 * scs, slot=n0 % per, odd_frame=n0 // per % 2, first=(i % 2) * ns if first < 0 else first)
def useful(l, scs):
    """start of the useful part of symbol l after the start of its slot, s"""
    x = 16 / 30.72e6; return x * (1 + (l >= 7 and scs == 15000)) + 144 / 30.72e6 * 15000 / scs + l * SYM / 512 / scs
def ssb_time(i, scs):
    l = [2, 8, 16, 22, 30, 36, 44, 50][i]; return l // 14 * 1e-3 * 15000 / scs + useful(l % 14, scs)
class Band:
    """a recording around one carrier frequency, 1024 samples per symbol; carrier 0 = centre"""
    def __init__(s, X, T, lo, fs, fc_mhz, scs):
        N = 16000; r = fs / N; M = int(round(1024 * scs / r)); f0 = fc_mhz * 1e6 * (1 - PPM * 1e-6) - lo * 1e6; c = int(round(f0 / r)); k = np.arange(-M // 2, M // 2); ok = (c + k >= -N // 2 * .95) & (c + k < N // 2 * .95); Z = spectra(X, fs); G = np.zeros((len(Z), M), np.complex64); G[:, k[ok] % M] = Z[:, (c + k[ok]) % N]
        s.y = np.fft.ifft(G, axis=1) * np.sqrt(M) * np.exp(-2j * np.pi * (f0 - c * r) * np.arange(M) / (1024 * scs)); s.T = T; s.scs = scs; s.fc = fc_mhz * 1e6; s.rate = 1024 * scs; s.fs = fs; s.f0 = f0; s.edge = .95 * fs / 2; s.M = M
    def symbol(s, i, t, k, back=2e-6):
        """carriers k (counted from the centre) of the symbol whose useful part starts at t seconds into snapshot i; None if not inside"""
        x = (t - back) * s.rate; a = int(np.ceil(x))
        if a < 0 or a + 1024 > s.M: return None
        F = np.fft.fft(s.y[i, a:a + 1024]) / 32; d = t * s.rate - a; o = F[k % 1024] * np.exp(2j * np.pi * k * d / 1024); o[(np.abs(k) >= 512) | (np.abs(k * s.scs + s.f0) > s.edge)] = 0; return o
# ---------- polar for any K, E <= 1024 with N = 512
@functools.lru_cache(16)
def code(K, E, N=512):
    q = set(); sb = [SUBBLOCK[32 * n // N] * (N // 32) + n % (N // 32) for n in range(N)]
    if E < N:
        if 16 * K > 7 * E: raise ValueError("unsupported polar code rate")
        q |= set(sb[:N - E]) | set(range(int(np.ceil(3 * N / 4 - E / 2)) if 4 * E >= 3 * N else int(np.ceil(9 * N / 16 - E / 4))))
    info = np.sort([x for x in RELIABILITY if x < N and x not in q][-K:]); fro = np.ones(N, np.uint8); fro[info] = 0; il = np.array([x - (164 - K) for x in INTERLEAVER if x >= 164 - K]); return np.array(sb), info, fro, il
def polar_any(llr, K, L=8, N=512):
    E = len(llr); sb, info, fro, il = code(K, E, N); y = np.zeros(N, np.float32)
    if E < N: y[N - E:] = llr
    else:
        for a in range(0, E, N): y[:len(llr[a:a + N])] += llr[a:a + N]
    x = np.empty(N, np.float32); x[sb] = y; out = np.empty((L, N), np.uint8); m = np.empty(L, np.float32); p = lambda v: v.ctypes.data_as(ctypes.c_void_p); n = _C.scl(p(x), p(fro), N, L, p(out), p(m)); c = np.empty((n, K), np.uint8); c[:, il] = out[:n][:, info]; return c
def encode_any(c, E, N=512):
    sb, info, _, il = code(len(c), E, N); u = np.zeros(N, np.uint8); u[info] = np.asarray(c, np.uint8)[il]; h = 1
    while h < N: u = u.reshape(-1, 2, h); u[:, 0] ^= u[:, 1]; u = u.reshape(-1); h *= 2
    return u[sb][N - E:] if E < N else np.resize(u[sb], E)
def crc_dci(a, rnti): r = crc24c([1] * 24 + list(a)); return [x ^ ((rnti >> (15 - (i - 8))) & 1 if i >= 8 else 0) for i, x in enumerate(r)]
# ---------- control region
def cce(rb, ns, pci):
    """REG numbers (rb, symbol) of every control channel element, interleaved, R = 2, L = 6"""
    n = rb * ns // 6; C_ = n // 2; b = [((x % 2) * C_ + x // 2 + pci) % n for x in range(n)]; return [[(r // ns, r % ns) for r in range(6 * q, 6 * q + 6)] for q in b]
def dci_size(rb): return int(np.ceil(np.log2(rb * (rb + 1) / 2))) + 28
def control(B, i, t0, lay, pci, slot, rnti=0xFFFF, L=8, us=1., scr=None):
    """all candidates of the control region at t0 (start of the slot, s into snapshot i) -> list of dict"""
    scs = B.scs; rb, ns = lay["rb"], lay["symbols"]
    if lay["below_hz"] % scs != 0: raise ValueError("control region not aligned to subcarrier spacing")
    out = []; G = []; H = []
    for s in range(ns):
        l = lay["first"] + s; k = np.arange(12 * rb) - lay["below_hz"] // scs; u = useful(l, scs); g = B.symbol(i, t0 + u, k)
        if g is None: return None
        g = g * np.exp(2j * np.pi * ((B.fc * u) % 1))
        r = gold(((14 * slot + l + 1) * (2 * pci + 1) * 2 ** 17 + 2 * pci) % 2 ** 31, 6 * rb).astype(int); w = ((1 - 2 * r[::2]) + 1j * (1 - 2 * r[1::2])) / np.sqrt(2); p = np.arange(3 * rb) * 4 + 1; ls = g[p] * w.conj()
        G.append(g); H.append(ls)
    G = np.array(G); H = np.array(H); C = cce(rb, ns, pci); a = dci_size(rb); K = a + 24; sq = gold(pci if scr is None else scr, 6 * 18 * 16)
    kd = np.array([k for k in range(12) if k % 4 != 1]); kp = np.array([1, 5, 9]); X = []; Z = []; score = []
    for q in C:                                                           # one element = one bundle of 6 REG
        pil = np.concatenate([H[s, 3 * r:3 * r + 3] for r, s in q]); fp = np.concatenate([12 * r + kp for r, s in q]); dat = np.concatenate([G[s, 12 * r + kd] for r, s in q]); fd = np.concatenate([12 * r + kd for r, s in q]); on = np.abs(pil) > 0; Z.append(np.concatenate([12 * rb * s + 12 * r + kd for r, s in q]))
        if on.sum() < 6: X.append(np.zeros(108)); score.append(0); continue
        R = lambda x, y: np.sinc(2 * us * 1e-6 * scs * (x[:, None] - y[None])); W = np.linalg.inv(R(fp[on], fp[on]) + np.eye(on.sum()) / 1.); hh = R(fd, fp[on]) @ W @ pil[on]; hp = R(fp[on], fp[on]) @ W @ pil[on]; P = (np.abs(pil[on]) ** 2).mean(); nv = max((np.abs(pil[on] - hp) ** 2).mean(), .1 * P); x = dat * hh.conj() * 2 * np.sqrt(2) / nv; x[np.abs(dat) == 0] = 0; X.append(np.c_[x.real, x.imag].ravel()); score.append(float(np.abs(pil[on].sum()) ** 2 / (on.sum() * (np.abs(pil[on]) ** 2).sum())))
    X = np.array(X); n = len(C)
    for al in (4, 8, 16):
        for s in range(0, n - al + 1, al):
            o = np.argsort(np.concatenate(Z[s:s + al])); llr = np.concatenate(X[s:s + al]).reshape(-1, 2)[o].ravel() * (1 - 2. * sq[:108 * al])      # first carrier, then symbol, over the whole candidate
            if np.count_nonzero(llr) < 54 * al: continue
            for c in polar_any(llr, K, L):
                if list(c[a:]) == crc_dci(c[:a], rnti): out.append(dict(i=i, slot=slot, al=al, cce=s, bits=c[:a], ber=float(np.mean((llr < 0)[llr != 0] != encode_any(c, 108 * al)[llr != 0])), seen=float(np.mean(llr != 0)))); break
    return out, score
def fields(b, rb):
    n = len(b) - 28; r = val(b[:n]); L = r // rb + 1; s = r % rb
    if L + s > rb: L = rb - L + 2; s = rb - 1 - s
    return dict(riv=r, first_rb=s, rbs=L, time=val(b[n:n + 4]), interleaved=int(b[n + 4]), mcs=val(b[n + 5:n + 10]), rv=val(b[n + 10:n + 12]), si=int(b[n + 12]), reserved=val(b[n + 13:]))
