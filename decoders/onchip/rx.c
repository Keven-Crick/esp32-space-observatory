/* rx.c: see rx.h. Every stage works in the 64 KB that the chip needs for the capture itself; only sums and tracks stay between snapshots. */
/* Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include "rx.h"
#ifndef RX_IDOFF
#define RX_IDOFF 0                      /* control: descramble MIB, the reference signals and SIB1 with a cell ID that is wrong by this much */
#endif
#ifndef RXCONST
#define RXCONST static const
#endif
#include "rx_tab.h"
typedef int64_t i64; typedef uint64_t u64; typedef int32_t i32; typedef uint32_t u32; typedef int16_t i16; typedef uint16_t u16; typedef int8_t i8; typedef uint8_t u8;
#define INL static inline __attribute__((always_inline))
#define UNROLL _Pragma("GCC unroll 32")
enum { QT = 256, SLOT = 15360 * QT, WLEN = NW * 4 * QT };
#define FR (307200ll * QT)
#define HF (FR / 2)
#define OFFS(l) ((l) == 0 ? 160 * QT : (2352 + 2192 * ((l) - 1)) * QT)
#define SCR (R->buf + 7900)              /* 34 KB of the capture buffer behind the 7.68 MS/s copy: transforms, grids, decoders */
#ifdef RX_DBG
int printf(const char *, ...);
#define DBG(...) printf(__VA_ARGS__)
#else
#define DBG(...) (void)0
#endif
void *memset(void *, int, size_t); void *memcpy(void *, const void *, size_t);
INL i32 mx(i32 a, i32 b) { return a > b ? a : b; }
INL i32 clip(i32 v, i32 m) { return v > m ? m : v < -m ? -m : v; }
INL i32 iabs(i32 v) { return v < 0 ? -v : v; }
INL int par(u32 v) { v ^= v >> 16; v ^= v >> 8; v ^= v >> 4; return 0x6996 >> (v & 15) & 1; }
INL i64 mod(i64 a, i64 m) { a %= m; return a < 0 ? a + m : a; }
INL i64 cent(i64 a, i64 m) { a = mod(a, m); return a >= m / 2 ? a - m : a; }
INL i64 divr(i64 a, i64 m) { return a >= 0 ? (a + m / 2) / m : -((-a + m / 2) / m); }
static u32 isq(u64 v) { u64 r = 0, b = 1ull << 62; while (b > v) b >>= 2; while (b) { if (v >= r + b) { v -= r + b; r = (r >> 1) + b; } else r >>= 1; b >>= 2; } return (u32)r; }
INL c32 rot(c32 a, u32 ph) { const i16 *w = TW + 2 * ((ph + (1u << 20)) >> 21); return (c32){(i32)(((i64)a.r * w[0] - (i64)a.i * w[1] + 8192) >> 14), (i32)(((i64)a.r * w[1] + (i64)a.i * w[0] + 8192) >> 14)}; }      /* a e^(+i ph), 2^32 = one turn */
static u32 ang(i64 x, i64 y) { /* angle of x + iy, 2^32 = one turn */
    if (!x && !y) return 0;
    static const u32 A[16] = {536870912, 316933406, 167458907, 85004756, 42667331, 21354465, 10679838, 5340245, 2670163, 1335087, 667544, 333772, 166886, 83443, 41722, 20861}; u32 a = 0;
    while (x > 1 << 28 || x < -(1 << 28) || y > 1 << 28 || y < -(1 << 28)) x /= 2, y /= 2; i32 u = (i32)x, v = (i32)y; if (u < 0) { u = -u; v = -v; a = 1u << 31; } for (int i = 0; i < 16; i++) { const i32 p = u >> i, q = v >> i; if (v > 0) u += q, v -= p, a += A[i]; else u -= q, v += p, a -= A[i]; } return a; }

/* ---- transforms: radix 4 with outputs in bit-reversed order, inverse with inputs in that order, no reordering ---- */
INL c32 cm(c32 a, const i16 *w, i32 s) { const i64 c = w[0], d = s * w[1]; return (c32){(i32)(((i64)a.r * c - (i64)a.i * d + 8192) >> 14), (i32)(((i64)a.r * d + (i64)a.i * c + 8192) >> 14)}; }
static void fft(c32 *x, int n) { /* e^(-i) */
    int m = n; for (; m >= 4; m >>= 2) { const int q = m >> 2, st = 2 * (2048 / m); for (int i = 0; i < q; i++) { const i16 *w1 = TW + i * st, *w2 = TW + 2 * i * st, *w3 = TW + 3 * i * st; for (c32 *p = x + i; p < x + n; p += m) {
        const c32 a = p[0], b = p[q], c = p[2 * q], d = p[3 * q]; const c32 s = {a.r + c.r, a.i + c.i}, t = {b.r + d.r, b.i + d.i}, u = {a.r - c.r, a.i - c.i}, v = {b.i - d.i, d.r - b.r};
        p[0] = (c32){s.r + t.r, s.i + t.i}; p[q] = cm((c32){s.r - t.r, s.i - t.i}, w2, -1); p[2 * q] = cm((c32){u.r + v.r, u.i + v.i}, w1, -1); p[3 * q] = cm((c32){u.r - v.r, u.i - v.i}, w3, -1); } } }
    if (m == 2) for (c32 *p = x; p < x + n; p += 2) { const c32 a = p[0], b = p[1]; p[0] = (c32){a.r + b.r, a.i + b.i}; p[1] = (c32){a.r - b.r, a.i - b.i}; }
}
static void ifft2048(c32 *x) { /* e^(+i) */
    const int n = 2048; for (c32 *p = x; p < x + n; p += 2) { const c32 a = p[0], b = p[1]; p[0] = (c32){a.r + b.r, a.i + b.i}; p[1] = (c32){a.r - b.r, a.i - b.i}; }
    for (int m = 8; m <= n; m <<= 2) { const int q = m >> 2, st = 2 * (2048 / m); for (int i = 0; i < q; i++) { const i16 *w1 = TW + i * st, *w2 = TW + 2 * i * st, *w3 = TW + 3 * i * st; for (c32 *p = x + i; p < x + n; p += m) {
        const c32 a = p[0], b = cm(p[q], w2, 1), c = cm(p[2 * q], w1, 1), d = cm(p[3 * q], w3, 1); const c32 s = {a.r + b.r, a.i + b.i}, t = {a.r - b.r, a.i - b.i}, u = {c.r + d.r, c.i + d.i}, v = {d.i - c.i, c.r - d.r};
        p[0] = (c32){s.r + u.r, s.i + u.i}; p[q] = (c32){t.r + v.r, t.i + v.i}; p[2 * q] = (c32){s.r - u.r, s.i - u.i}; p[3 * q] = (c32){t.r - v.r, t.i - v.i}; } } }
}

/* ---- sequences ---- */
static void gold(u32 b, int n, u32 *o) { /* bits 0..n-1 of the TS 36.211 7.2 sequence, 28 at a time */
    u32 a = 1; for (int i = 0; i < 57; i++) { const u32 x = (a >> 3 ^ a) & 0xfffffff, y = (b >> 3 ^ b >> 2 ^ b >> 1 ^ b) & 0xfffffff; a = a >> 28 | x << 3; b = b >> 28 | y << 3; }
    for (int i = 0; i < 4; i++) { const u32 x = (a >> 3 ^ a) & 1, y = (b >> 3 ^ b >> 2 ^ b >> 1 ^ b) & 1; a = a >> 1 | x << 30; b = b >> 1 | y << 30; }
    memset(o, 0, (size_t)(n + 31) / 32 * 4); for (int i = 0; i < n; i += 28) { u32 w = (a ^ b) & 0xfffffff; if (n - i < 28) w &= (1u << (n - i)) - 1; o[i >> 5] |= w << (i & 31); if ((i & 31) > 4 && w >> (32 - (i & 31))) o[(i >> 5) + 1] |= w >> (32 - (i & 31)); const u32 x = (a >> 3 ^ a) & 0xfffffff, y = (b >> 3 ^ b >> 2 ^ b >> 1 ^ b) & 0xfffffff; a = a >> 28 | x << 3; b = b >> 28 | y << 3; } }
#define BIT(c, i) ((c)[(i) >> 5] >> ((i) & 31) & 1)
static u32 crcb(const u8 *b, int n, u32 poly, int len) { u32 r = 0; const u32 m = (1u << len) - 1; for (int i = 0; i < n; i++) { const u32 f = (r >> (len - 1) ^ b[i]) & 1; r = r << 1 & m; if (f) r ^= poly & m; } return r; }
static void encode(u32 mib, u32 mask, u32 *o) { u8 b[40]; for (int i = 0; i < 24; i++) b[i] = mib >> (23 - i) & 1; const u32 c = crcb(b, 24, 0x1021, 16) ^ mask; for (int i = 0; i < 16; i++) b[24 + i] = c >> (15 - i) & 1; static const u8 G[3] = {0133, 0171, 0165}; o[0] = o[1] = o[2] = o[3] = 0;
    for (int k = 0; k < 40; k++) { u32 r = 0; for (int q = 0; q < 7; q++) r |= (u32)b[(k - q + 40) % 40] << (6 - q); for (int j = 0; j < 3; j++) if (par(r & G[j])) o[(40 * j + k) >> 5] |= 1u << ((40 * j + k) & 31); } }
static const u16 KS[3] = {96, 200, 280}; static const u8 F1[3] = {11, 13, 103}, F2[3] = {24, 50, 210}; static const u16 DO[3] = {0, 300, 912};
i64 rx_time(u64 c, i32 ppb) { const u64 k = 652835029ull - (u64)(211106232533ll * ppb / 1000000000); return (i64)(c * 49 + (c >> 32) * k + ((c & 0xffffffffu) * k >> 32)); }      /* 49.152 less ppb, the fraction in 2^-32 */
void rx_init(rx *R, i32 res) {
    memset(R, 0, offsetof(rx, fetch)); R->res = res; R->cur = -1; for (int b = 0; b < 256; b++) { const int i = ((b & 15) ^ 8) - 8, q = (b >> 4 ^ 8) - 8; R->pw[b] = (u8)(i * i + q * q); }
    for (int a = 0; a < 168; a++) { const int qp = a / 30, q = (a + qp * (qp + 1) / 2) / 30, mp = a + q * (q + 1) / 2; R->m0[a] = (u8)(mp % 31); R->m1[a] = (u8)((R->m0[a] + mp / 31 + 1) % 31); }
    for (u32 i = 0; i < 2048; i++) { u32 r = 0; for (int b = 0; b < 11; b++) r |= (i >> b & 1) << (10 - b); R->rev11[i] = (u16)r; if (i < 512) R->rev9[i] = (u16)(r >> 2); }
    int n = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int r = 0; r < 2; r++) { const int i = 32 * r + PMC[c] - 24; if (i >= 0) R->rm[n++] = (u8)(40 * j + i); }
    for (u32 s = 0; s < 256; s++) encode(s << 10, 0, R->csb[s]); static const u16 MK[3] = {0, 0xffff, 0x5555}; for (int m = 0; m < 3; m++) encode(0, MK[m], R->mk[m]); for (int h = 0; h < 6; h++) { u32 o[4]; encode(1u << (18 + h), 0, o); for (int k = 0; k < 120; k++) R->hp[k] |= (u8)(BIT(o, k) << h); }
    for (int z = 0; z < 3; z++) { const int D = KS[z] + 4, r = (D + 31) / 32, N = 32 * r, nd = N - D; u16 *o = R->ord + DO[z]; int e = 0; static const u8 RV[4] = {0, 2, 3, 1}; for (int k = 0; k < 3 * N; k++) { for (int v = 0; v < 4; v++) if (k == r * (24 * RV[v] + 2)) R->rvo[z][v] = (u16)e;
        const int kk = k < N ? k : (k - N) >> 1, i = PMT[kk / r] + 32 * (kk % r), j = (i + 1) % N; const int x = k < N ? i - nd : (k - N) & 1 ? j - nd : i - nd; if (x >= 0) o[e++] = (u16)((k < N ? 0 : (k - N) & 1 ? 2 * D : D) + x); } }
}

/* ---- front end: blank bursts, mix, filter to 7.68 MS/s in place, then to 1.92 MS/s ---- */
static int front(rx *R, const u8 *raw) {
    u32 *M = R->buf + 24; u16 pb[NRAW / 64 + 1]; u32 h[128] = {0}; const int nb = NRAW / 64; const u32 *w = MIXW;
    for (int k = 0; k < NRAW; k += 32, raw += 32, M += 32) { u32 p = 0; const int e = k + 32 <= NRAW ? 32 : NRAW - k; for (int j = 0; j < e; j++) { const u32 b = raw[j]; const i32 i = (i32)((b & 15) ^ 8) - 8, q = (i32)(b >> 4 ^ 8) - 8; p += R->pw[b]; M[j] = (u32)i * w[2 * j] + (u32)q * w[2 * j + 1]; } if (k & 32) pb[k >> 6] = (u16)(pb[k >> 6] + p); else pb[k >> 6] = (u16)p; }
    M = R->buf + 24; for (int k = 0; k < nb; k++) { const u32 b = pb[k] >> 5; h[b > 127 ? 127 : b]++; } u32 lev = 0, c = 0; while ((c += h[lev]) * 5 < (u32)nb) lev++; lev = (lev << 5) + 16; if (!R->q25) R->q25 = lev << 8; const u32 st = R->q25 >> (R->idx < 64 ? 6 : 9); if (lev << 8 < R->q25) R->q25 -= 3 * st; else R->q25 += st;
    const u32 lim = R->q25 / 102 + 1; int good = nb; for (int k = 0; k < nb; k++) if (pb[k] > lim || (k && pb[k - 1] > lim) || (k + 1 < nb && pb[k + 1] > lim)) { good--; memset(M + 64 * k, 0, 256); if (k == nb - 1) memset(M + 64 * nb, 0, 4 * (NRAW - 64 * nb)); }
    for (int k = 0; k < 8; k++) M[-1 - k] = M[NRAW + k] = 0;
    const u32 *x = M - 6; c16 *o = (c16 *)(void *)R->buf; int f = 0;
    for (int n = 0; n < NW; n++) { const i8 *t = FIRW[f]; u32 a = 1u << 19 | 8; UNROLL for (int m = 0; m < 14; m++) a += x[m] * (u32)(i32)t[m]; const i32 re = (i16)a; o[n] = (c16){(i16)(re >> 4), (i16)((i32)(a - (u32)re) >> 20)}; f += 1; x += 2; if (f >= 12) f = 0, x++; }
    return 2 * good >= nb;
}
static void narrow(rx *R) { const c16 *x = (const c16 *)(const void *)R->buf; for (int n = 2; n < NN; n++) { i32 r = 1024, i = 1024; const c16 *a = x + 4 * n - 8, *b = a + 19; UNROLL for (int m = 0; m < 10; m++) { const i32 t = FIRN[m]; r += (a[m].r + b[-m].r) * t; i += (a[m].i + b[-m].i) * t; } R->nar[n] = (c16){(i16)clip(r >> 11, 32767), (i16)clip(i >> 11, 32767)}; } R->nar[0] = R->nar[1] = (c16){0, 0}; }      /* sample n lies at 16 n + 6 Ts */
static u32 inc32(i32 f_q4, u32 perhz_q20) { return (u32)((i64)f_q4 * perhz_q20 >> 24); }                   /* phase step for a frequency in 1/16 Hz */
static const u8 *load(rx *R, i32 idx, i64 *t) { const u8 *raw = R->fetch(R, idx, t); if (R->cur != idx) { u32 c = RX_CC(); R->cur_ok = (u8)front(R, raw); narrow(R); R->cur = idx; R->cyc[0] += RX_CC() - c; } return raw; }

/* ---- stage A: PSS power folded over 5 ms in pieces of about one second, joined along straight drifts ---- */
static cand *slot(rx *R, u32 score) { cand *w = NULL; for (int i = 0; i < NCAND; i++) { if (!R->c[i].on) return &R->c[i]; if (R->c[i].hits < 2 || R->c[i].age > 60) if (!w || R->c[i].score < w->score) w = &R->c[i]; } return w && w->score < score ? w : NULL; }
#define WIN(p) ((p) == 0 ? 0 : (p) == 1 ? 1 : (p) == 3 ? 2 : (p) == have - 1 && (p) > 3 ? 3 : -1)
static void join(rx *R) {
    enum { ND_ = 12, TOP = 8 }; typedef struct { u32 s; i16 b, d; u8 w; } pk; i16 *a = (i16 *)(void *)SCR; static const u16 THR[4] = {110 * 110 / 100, 85 * 85 / 100, 70 * 70 / 100, 58 * 58 / 100};                 /* squares of the thresholds in sigma, for 1, 2, 4 and all pieces */
    const int have = R->np < NPIECE ? R->np : NPIECE;
    pk KA[3][TOP]; int na[3];
    for (int r = 0; r < 3; r++) { pk *K = KA[r]; int nk = 0; u32 vs[NBIN / 64] = {0}; u16 lm[4][NBIN / 64]; for (int p = 0; p < have; p++) { const int w = WIN(p); for (int c = 0; c < NBIN / 64; c++) { vs[c] += (u32)R->cc[(R->np - 1 - p) % NPIECE][c] * R->v[(R->np - 1 - p) % NPIECE][r]; if (w >= 0) lm[w][c] = (u16)isq((u64)vs[c] * THR[w] >> 4); } }
        for (int d = -ND_; d <= ND_; d++) { memset(a, 0, NBIN * 2);
            for (int p = 0; p < have; p++) { const int q = (R->np - 1 - p) % NPIECE; const i8 *m = R->map[q][r]; int sh = (d * p * 197 + 512) >> 10; sh = sh < 0 ? sh + NBIN : sh; const int n1 = NBIN - sh; UNROLL for (int b = 0; b < n1; b++) a[b] = (i16)(a[b] + m[b + sh]); for (int b = n1; b < NBIN; b++) a[b] = (i16)(a[b] + m[b - n1]);
                const int w = WIN(p); if (w < 0 || (w == 0 && d)) continue;
                for (int c = 0; c < NBIN / 64; c++) { const i32 lim = lm[w][c]; for (int b = 64 * c; b < 64 * c + 64; b++) if (a[b] > lim && lim) { const u32 s = (u32)a[b] * 64 / (u32)lim; int k = 0; for (; k < nk; k++) { const int e = iabs(K[k].b - b); if (e < 4 || e > NBIN - 4) break; } if (k < nk) { if (s > K[k].s) K[k] = (pk){s, (i16)b, (i16)d, (u8)w}; continue; } if (nk < TOP) K[nk++] = (pk){s, (i16)b, (i16)d, (u8)w}; else { k = 0; for (int j = 1; j < TOP; j++) if (K[j].s < K[k].s) k = j; if (s > K[k].s) K[k] = (pk){s, (i16)b, (i16)d, (u8)w}; } } } } }
        na[r] = nk; }
    for (int r = 0; r < 3; r++) { const pk *K = KA[r];
        for (int k = 0; k < na[r]; k++) { int side = 0; for (int x = 0; x < 3; x++) for (int y = 0; y < na[x]; y++) { const int e = iabs(KA[x][y].b - K[k].b); side |= (e < 60 || e > NBIN - 60) && KA[x][y].s > 3 * K[k].s; } if (side) continue; const i64 tau = mod((i64)(2 * K[k].b + 1) * 16 * QT - OFFS(6), HF); int dup = 0; for (int i = 0; i < NCAND; i++) if (R->c[i].on && R->c[i].root == r) { const i64 e = cent(R->c[i].p.tau - tau, HF); dup |= e < 80 * QT && e > -80 * QT; } for (int i = 0; i < NTRK; i++) if (R->k[i].on) { const i64 e = cent(R->k[i].p.tau - tau, HF); dup |= e < 60 * QT && e > -60 * QT && (R->k[i].id % 3 == r || R->k[i].z16 > 25 * 16); }
            DBG("piece %d root %d bin %d drift %d win %d score %.1f dup %d\n", (int)R->np, r, K[k].b, K[k].d, K[k].w, K[k].s / 64.0, dup); if (dup) continue; cand *c = slot(R, K[k].s); if (!c) continue; memset(c, 0, sizeof *c); const int back = (NPS << (K[k].w > 2 ? 3 : K[k].w)); c->on = 1; c->root = (u8)r; c->score = (u16)(K[k].s > 65535 ? 65535 : K[k].s); c->win = K[k].w; c->p = (path){tau, R->tp, K[k].w > 1 ? K[k].d * 400 * 16 : 0, 0, 0}; c->t0 = c->p.tr + cent(tau - c->p.tr, HF);
            c->next = RING ? R->idx + 1 - NPS : R->idx + 1; c->first = mx(mx(R->idx + 1 - back - 4 * NPS, R->idx - RING + 1), 0); } }
}
static void search(rx *R, i64 ts) {
    c32 *X = (c32 *)(void *)SCR, *Y = X + 2048; for (int k = 0; k < NN; k++) X[k] = (c32){R->nar[k].r, R->nar[k].i}; memset(X + NN, 0, (2048 - NN) * sizeof *X); fft(X, 2048);
    const int s0 = (R->res + (R->res < 0 ? -7500 : 7500)) / 15000; u32 lim = R->pbm * 4, sum = 0, n = 0; if (!lim) lim = ~0u;       /* steady lines: bins far above the mean are left out */
    for (int b = 0; b < 1089; b++) { c32 *x = &X[R->rev11[(b - 544 + s0) & 2047]]; const i32 re = clip(x->r >> 4, 8191), im = clip(x->i >> 4, 8191); const u32 p = (u32)(re * re + im * im) >> 4; R->pb[b] = R->pb[b] ? R->pb[b] + (u32)((i32)(p - R->pb[b]) >> 5) : p; if (R->pb[b] > lim) x->r = x->i = 0; else x->r = re, x->i = im, sum += R->pb[b] >> 6, n++; }
    R->pbm = n ? sum / n * 64 : 0; const int h0 = (int)(mod(ts + 6 * QT, HF) / (16 * QT)); R->h0[R->ns] = (u16)h0;
    for (int r = 0; r < 3; r++) { memset(Y, 0, 2048 * sizeof *Y); for (int b = 0; b < 1089; b++) { const int q = R->rev11[(b - 544) & 2047]; const c32 x = X[R->rev11[(b - 544 + s0) & 2047]]; const i32 c = PSSF[r][b][0], d = PSSF[r][b][1]; Y[q] = (c32){(x.r * c - x.i * d) >> 14, (x.r * d + x.i * c) >> 14}; } ifft2048(Y);
        enum { NL = NN - 128 }; u32 *P = (u32 *)(void *)Y; u32 m = 0; for (int j = 0; j < NL; j++) { const i32 re = clip(Y[j].r >> 2, 32767), im = clip(Y[j].i >> 2, 32767); P[j] = ((u32)(re * re) + (u32)(im * im)) >> 7; m += P[j] >> 4; } m = m / (NL >> 4) + 1; int sh = 0; while (m >> sh >= 4096) sh++; m >>= sh; m += !m; const u32 q = (8u << 20) / m, top = 31 * m;
        u16 *a = R->acc[r]; int h = h0; for (int j = 0; j < NL; j++) { u32 p = P[j] >> sh; if (p > top) p = top; a[h >> 1] = (u16)(a[h >> 1] + (p * q >> 20)); if (++h == 2 * NBIN) h = 0; } }
}
static void piece(rx *R) { /* one second is full: store its deviation from the mean, one byte per bin */
    enum { NL = NN - 128 }; u8 *n = (u8 *)SCR; memset(n, 0, NBIN); for (int s = 0; s < R->ns; s++) { int b = R->h0[s] >> 1; for (int j = 0; j < NL / 2; j++) { n[b]++; if (++b == NBIN) b = 0; } } const int q = R->np % NPIECE;
    for (int c = 0; c < NBIN / 64; c++) R->cc[q][c] = n[64 * c + 32]; for (int r = 0; r < 3; r++) { u32 s = 0, k = 0, v = 0; for (int b = 0; b < NBIN; b++) s += R->acc[r][b], k += n[b]; const u32 m = k ? (s << 6) / k : 0; for (int b = 0; b < NBIN; b++) { const i32 d = clip(((i32)R->acc[r][b] * 64 - (i32)(m * n[b])) >> 7, 127); R->map[q][r][b] = (i8)d; v += (u32)(iabs(d) < 64 ? d * d : 4096); } R->v[q][r] = (u16)(k ? v * 16 / k : 0); }
    memset(R->acc, 0, sizeof R->acc); R->np++; R->ns = 0;
}

/* ---- stage B: cell ID from the SSS with the channel taken from the PSS, summed over the snapshots that contain both ---- */
static i32 f_at(const path *p, i64 t) { return p->f + (i32)(((i64)p->a * (t - p->tr) >> 20) * 8948 >> 26); }
static i64 tau_at(const path *p, i64 t) { const i64 d = t - p->tr; return p->tau - (((i64)((p->f + f_at(p, t)) / 2) * d >> 14) * 35317 >> 36); }
static void sym128(const rx *R, i64 u, i32 f, c32 *o) { /* 62 carriers of the symbol whose useful part starts at u */
    const int j = (int)((u - 6 * QT) / (16 * QT)) - 2; c32 x[128]; const u32 st = inc32(R->res + f, 2345624805u / 1u); u32 ph = 0; for (int k = 0; k < 128; k++, ph -= st) x[k] = rot((c32){R->nar[j + k].r, R->nar[j + k].i}, ph); fft(x, 128);
    const u32 e = (u32)((i32)((j * 16 + 6) * QT - (i32)u) * 8192); const u32 w0 = (u32)j * st; for (int k = 0; k < 62; k++) { const int c = k < 31 ? k - 31 : k - 30; c32 v = x[R->rev11[c & 127] >> 4]; v.r >>= 2; v.i >>= 2; o[k] = rot(v, -(u32)c * e - w0); }
}
static trk *track(rx *R, int id, i64 tau, int root) { trk *f = NULL; for (int i = 0; i < NTRK; i++) if (R->k[i].on) { const i64 e = cent(R->k[i].p.tau - tau, FR); if (R->k[i].id == id && e < 200 * QT && e > -200 * QT) return NULL; if (R->k[i].id % 3 != root && e < 40 * QT && e > -40 * QT && R->k[i].z16 > 25 * 16) return NULL; } else if (!f) f = &R->k[i];
    if (!f) for (int i = 0; i < NTRK; i++) if (R->k[i].sib && (!f || R->k[i].z16 < f->z16)) f = &R->k[i]; return f; }
static void say(rx *R, int type, const trk *T, i64 t) { const i64 A = t + cent(tau_at(&T->p, t) - t, FR); const rx_event e = {type, T->id, (int)((u64)(T->sfn0 + divr(A - T->fref, FR)) & 1023), T->bw, T->ports, T->phich, T->start, T->tbs, T->z16, T->p.f, type == 2 ? T->npb : T->nsf, T->ml, t, mod(tau_at(&T->p, t), FR), T->msg}; R->event(R, &e); }
static void open_track(rx *R, cand *c, i64 tau, int n1) {
    const int id = (3 * n1 + c->root + RX_IDOFF) % 504; trk *T = track(R, id, tau, c->root); if (!T) { c->on = 0; return; } if (T->d) for (int i = 0; i < NSIB; i++) if (T->d == R->sd[i]) R->su[i] = 0;
    memset(T, 0, sizeof *T); T->on = 1; T->id = (i16)id; T->p = c->p; T->p.tau = tau; T->next = c->next + 1; T->first = c->first; T->fref = T->p.tr + cent(tau - T->p.tr, FR); for (int ns = 0; ns < 20; ns++) for (int q = 0; q < 2; q++) { u32 g[10]; gold(1024u * (u32)(7 * (ns + 1) + (q ? 4 : 0) + 1) * (u32)(2 * id + 1) + 2 * (u32)id + 1, 270, g); for (int k = 0; k < 4; k++) T->crs[ns][q][k] = g[5 + k] >> 10 | g[6 + k] << 22; } c->on = 0;
}
static void sss(rx *R, cand *c, i64 ts) {
    c->age++; const i64 tau = tau_at(&c->p, ts), x0 = mod(tau - ts, HF) - HF;
    for (int q = 0; q < 2; q++) { const i64 x = x0 + q * HF, u5 = x + OFFS(5), u6 = x + OFFS(6); if (u5 < 60 * QT || u6 > (NN - 130) * 16 * QT) continue; const int hh = (int)((u64)divr(ts + x - c->t0, HF) & 1); c32 a[62], s[62]; sym128(R, u6, c->p.f, a); sym128(R, u5, c->p.f, s); u32 e5 = 0;
        for (int k = 0; k < 62; k++) { const i32 zr = ZC[c->root][k][0], zi = ZC[c->root][k][1]; a[k] = (c32){(a[k].r * zr + a[k].i * zi) >> 14, (a[k].i * zr - a[k].r * zi) >> 14}; e5 += (u32)(s[k].r * s[k].r + s[k].i * s[k].i) >> 6; }
        c32 H[13]; int bd = 0; for (int d = 0; d < 13; d++) { i32 r = 0, i = 0; for (int k = 0; k < 62; k++) { const int cc = k < 31 ? k - 31 : k - 30; const c32 v = rot(a[k], (u32)(cc * (d - 6)) << 24); r += v.r; i += v.i; } r >>= 4; i >>= 4; H[d] = (c32){r, i}; if (c->win < 2) c->P[d] -= c->P[d] >> 2; c->P[d] += (u32)(r * r + i * i) >> 6; if (c->P[d] > c->P[bd]) bd = d; }
        const c32 h = H[bd]; c32 E[31], O[8][31]; memset(O, 0, sizeof O); for (int k = 0; k < 62; k++) { const int cc = k < 31 ? k - 31 : k - 30; const c32 v = rot(s[k], (u32)(cc * (bd - 6)) << 24); s[k] = (c32){(v.r * h.r + v.i * h.i) >> 8, (v.i * h.r - v.r * h.i) >> 8}; }
        const int b = c->root; for (int m = 0; m < 31; m++) { i32 r = 0, i = 0; for (int n = 0; n < 31; n++) { const int g = MS[(n + m) % 31] * MC[(n + b) % 31]; r += g * s[2 * n].r; i += g * s[2 * n].i; } E[m] = (c32){r, i}; } for (int z = 0; z < 8; z++) { c32 y[31]; for (int n = 0; n < 31; n++) { const int g = MZ[(n + z) % 31] * MC[(n + b + 3) % 31]; y[n] = (c32){g * s[2 * n + 1].r, g * s[2 * n + 1].i}; } for (int m = 0; m < 31; m++) { i32 r = 0, i = 0; for (int n = 0; n < 31; n++) if (MS[n + m >= 31 ? n + m - 31 : n + m] > 0) r += y[n].r, i += y[n].i; else r -= y[n].r, i -= y[n].i; O[z][m] = (c32){r, i}; } }
        c->V += ((u64)(u32)(h.r * h.r + h.i * h.i) * e5) >> 14; c->hits++; u64 b1 = 0, b2 = 0; int bh = 0, bn = 0;
        for (int hf = 0; hf < 2; hf++) for (int n = 0; n < 168; n++) { const int m0 = R->m0[n], m1 = R->m1[n]; const c32 e = hh ^ hf ? E[m1] : E[m0], o = hh ^ hf ? O[m1 & 7][m0] : O[m0 & 7][m1]; c32 *Q = &c->Q[hf][n]; Q->r += (e.r + o.r) >> 2; Q->i += (e.i + o.i) >> 2; const u64 p = (u64)((i64)Q->r * Q->r + (i64)Q->i * Q->i); if (p > b1) b2 = b1, b1 = p, bh = hf, bn = n; else if (p > b2) b2 = p; }
        DBG("  idx %d cand root %d hits %d best pci %d stat %.1f next %.1f bd %d f %d\n", (int)R->idx, c->root, c->hits, 3 * bn + c->root, (double)b1 / (double)c->V, (double)b2 / (double)c->V, bd, (int)c->p.f / 16); if (c->hits > 250) { c->on = 0; return; } if (c->hits < 2 || !c->V || b1 / 13 < c->V || 2 * b1 < 3 * b2) continue;
        const c32 Q = c->Q[bh][bn]; c->p.f = c->p.f - (i32)((i64)(i32)ang(Q.r, Q.i) * 224237 >> 32); c->p.tau = mod(tau + (bd - 6) * 8 * QT, HF); c->p.tr = ts; open_track(R, c, mod(c->t0 + cent(c->p.tau - c->t0, HF) + bh * HF, FR), bn);
        return; }
    if (c->age > 28 * NPIECE) c->on = 0;
}

/* ---- stages C and D ---- */
typedef struct { i32 u; i16 n; u8 ns, l; c16 *g; } sym;
static void sym512(rx *R, trk *T, i32 u, c16 *g) { /* the 300 carriers, steady lines set to zero */
    const int j = u / (4 * QT) - 5; const c16 *y = (const c16 *)(const void *)R->buf + j; c32 *x = (c32 *)(void *)SCR; const u32 st = inc32(R->res + T->fs, 586406201u); u32 ph = -(u32)j * st; for (int k = 0; k < 512; k++, ph -= st) x[k] = rot((c32){y[k].r, y[k].i}, ph); fft(x, 512);
    const u32 e = (u32)((j * 4 * QT - u) * 8192); ph = 150u * e; for (int c = 0; c < 300; c++, ph -= e) { if (c == 150) ph -= e; c32 v = x[R->rev9[(c < 150 ? c - 150 : c - 149) & 511]]; v = rot((c32){v.r >> 4, v.i >> 4}, ph); g[c] = T->pn[c] > 6 * T->N && T->blocks ? (c16){0, 0} : (c16){(i16)clip(v.r, 8191), (i16)clip(v.i, 8191)}; if (T->N == 0 || !T->blocks || (c & 7) == (j & 7)) { const u32 p = (u32)(v.r * v.r + v.i * v.i); T->pn[c] = T->pn[c] ? T->pn[c] + (u32)((i32)(p - T->pn[c]) >> 4) : p; } }
}
/* tail-biting Viterbi, three turns, the middle one is read out: constraint length 7, polynomials 133, 171, 165 (octal), 40 bits */
static void viterbi(rx *R, const i16 *L, u8 *out) {
    i32 M[64] = {0}, N[64]; u32 (*T)[2] = (u32 (*)[2])(void *)SCR; u8 br[32]; for (u32 s = 0; s < 32; s++) br[s] = (u8)(par(2 * s & 0133) | par(2 * s & 0171) << 1 | par(2 * s & 0165) << 2);
    for (int t = 0; t < 120; t++) { const int k = t % 40; i32 m[8]; for (int b = 0; b < 8; b++) m[b] = (b & 1 ? -L[k] : L[k]) + (b & 2 ? -L[40 + k] : L[40 + k]) + (b & 4 ? -L[80 + k] : L[80 + k]); u32 d0 = 0, d1 = 0;
        for (int s = 0; s < 32; s++) { const i32 g = m[br[s]], a = M[2 * s], b = M[2 * s + 1]; const i32 p = a + g, q = b - g, v = a - g, w = b + g; if (p >= q) N[s] = p; else N[s] = q, d0 |= 1u << s; if (v >= w) N[s + 32] = v; else N[s + 32] = w, d1 |= 1u << s; } T[t][0] = d0; T[t][1] = d1; const i32 z = N[0]; for (int s = 0; s < 64; s++) M[s] = N[s] - z; }
    int s = 0; for (int i = 1; i < 64; i++) if (M[i] > M[s]) s = i; for (int t = 119; t >= 0; t--) { if (t >= 40 && t < 80) out[t - 40] = (u8)(s >> 5); s = (s << 1 & 63) | (int)(T[t][s >> 5] >> (s & 31) & 1); }
}
static int mib(rx *R, trk *T) { /* all 1024 frame numbers by summation, bandwidth, PHICH and ports by a Hadamard transform; the best one must then pass the Viterbi decoder and CRC-16 */
    i16 (*W)[4][120] = (i16 (*)[4][120])(void *)SCR; u32 g[60]; gold((u32)T->id, 1920, g); const int n0 = T->B[0].n; memset(W, 0, (size_t)T->npb * sizeof *W); for (int e = 0; e < T->npb; e++) for (int j = 0; j < 4; j++) for (int k = 0, m = 0; k < 480; k++) { const int v = T->B[e].q[k]; W[e][j][R->rm[m]] = (i16)(W[e][j][R->rm[m]] + (BIT(g, 480 * j + k) ? -v : v)); if (++m == 120) m = 0; }
    i32 best = 0, next = 0; int bs = 0, bh = 0, bm = 0; i16 a[120]; u32 en = 0; for (int e = 0; e < T->npb; e++) for (int k = 0; k < 480; k++) en += (u32)(T->B[e].q[k] * T->B[e].q[k]);
#define SUM(s) do { memset(a, 0, sizeof a); for (int e = 0; e < T->npb; e++) { const int f = ((s) + T->B[e].n - n0) & 1023; const i16 *w = W[e][f & 3]; const u32 *c = R->csb[f >> 2]; for (int q = 0; q < 4; q++) { u32 b = c[q]; const int k1 = q < 3 ? 32 : 24; for (int k = 0; k < k1; k++, b >>= 1) { const i32 m = -(i32)(b & 1); a[32 * q + k] = (i16)(a[32 * q + k] + ((w[32 * q + k] ^ m) - m)); } } } } while (0)
    for (int s = 0; s < 1024; s++) { SUM(s); for (int m = 0; m < 3; m++) { i32 h[64] = {0}; for (int k = 0; k < 120; k++) h[R->hp[k]] += BIT(R->mk[m], k) ? -a[k] : a[k]; for (int q = 32; q; q >>= 1) for (int i = 0; i < 64; i += 2 * q) for (int j = i; j < i + q; j++) { const i32 x = h[j], y = h[j + q]; h[j] = x + y; h[j + q] = x - y; } for (int i = 0; i < 64; i++) if (h[i] > best) next = best, best = h[i], bs = s, bh = i, bm = m; else if (h[i] > next) next = h[i]; } }
    SUM(bs); u8 b[40]; viterbi(R, a, b); u32 v = 0, c = 0; for (int i = 0; i < 24; i++) v = v << 1 | b[i]; for (int i = 24; i < 40; i++) c = c << 1 | b[i]; c ^= crcb(b, 24, 0x1021, 16); int po = c == 0 ? 1 : c == 0xffff ? 2 : c == 0x5555 ? 4 : 0;
    DBG("      mib pci %d n %d sigma %.1f next %.1f sfn0 %d viterbi %06x crc %04x ports %d\n", T->id, T->npb, (double)best / (double)(isq(en) + 1), (double)next / (double)(isq(en) + 1), (bs - n0) & 1023, (unsigned)v, (unsigned)c, po);
    if ((u64)((i64)best * best) < 36ull * en || !en) return 0;           /* below 6 sigma nothing counts: zeros and noise can imitate the all-zero block */
    /* the frame number was taken out before decoding, so its 8 bits and the 10 spare bits must come out as zero */
    if (!po || (v & 0x3ffff) || v >> 21 > 5) { if (best < 9 * (i32)isq(en) || 5 * best < 7 * next || bh >> 3 > 5) return 0; po = 1 << bm; v = (u32)bh << 18; T->ml = 1; } else T->ml = 0;
    T->ports = (u8)po; T->bw = (u8)(v >> 21); T->phich = v >> 18 & 7; T->sfn0 = (i16)((bs - n0) & 1023); return 1;
}
/* turbo decoder: max-log-MAP, extrinsic values times 3/4, stops when CRC-24A passes */
static void bcjr(const i16 *restrict Ls, const i16 *restrict Lp, int K, i16 *restrict Lo, i16 *restrict A) {
    enum { LOW = -8000 }; for (int s = 0; s < 8; s++) A[s] = s ? LOW : 0; i32 a0 = 0, a1 = LOW, a2 = LOW, a3 = LOW, a4 = LOW, a5 = LOW, a6 = LOW, a7 = LOW; i16 *a = A + 8;
#define GAM(t) const i32 g0 = Ls[t] + Lp[t], g1 = Ls[t] - Lp[t], g2 = -g1, g3 = -g0
#define MX mx
    for (int t = 0; t < K; t++, a += 8) { GAM(t); i32 b0, b1, b2, b3, b4, b5, b6, b7; TB_FWD const i32 m = b0; a[0] = 0; a0 = 0; a[1] = (i16)(a1 = b1 - m); a[2] = (i16)(a2 = b2 - m); a[3] = (i16)(a3 = b3 - m); a[4] = (i16)(a4 = b4 - m); a[5] = (i16)(a5 = b5 - m); a[6] = (i16)(a6 = b6 - m); a[7] = (i16)(a7 = b7 - m); }
    i32 B[8] = {0, LOW, LOW, LOW, LOW, LOW, LOW, LOW}; for (int t = K + 2; t >= K; t--) { i32 C[8]; for (int s = 0; s < 8; s++) { const int d1 = s >> 2 & 1, d2 = s >> 1 & 1, d3 = s & 1, u = d2 ^ d3, p = d1 ^ d3; C[s] = B[d1 << 1 | d2] + (u ? -Ls[t] : Ls[t]) + (p ? -Lp[t] : Lp[t]); } for (int s = 0; s < 8; s++) B[s] = C[s] - C[0]; }
    i32 b0 = B[0], b1 = B[1], b2 = B[2], b3 = B[3], b4 = B[4], b5 = B[5], b6 = B[6], b7 = B[7]; a = A + 8 * K;
    for (int t = K - 1; t >= 0; t--) { a -= 8; GAM(t); i32 z0, z1, c0, c1, c2, c3, c4, c5, c6, c7; TB_LLR Lo[t] = (i16)((z0 - z1) >> 1); TB_BWD b0 = 0; b1 = c1 - c0; b2 = c2 - c0; b3 = c3 - c0; b4 = c4 - c0; b5 = c5 - c0; b6 = c6 - c0; b7 = c7 - c0; }
}
static int turbo(rx *R, const i16 *d, int z, u8 *out) {
    const int K = KS[z], D = K + 4; i16 *s1 = (i16 *)(void *)SCR, *p1 = s1 + 288, *s2 = p1 + 288, *p2 = s2 + 288, *e = p2 + 288, *L = e + 288, *A = L + 288; u16 p[280]; u32 m = 0; for (int i = 0; i < 3 * D; i++) m += (u32)iabs(d[i]); m = m / (u32)(3 * D) + 1; const i32 g = (i32)((12u << 12) / m);
#define V(j, i) (i16)clip(d[(j) * D + (i)] * g >> 12, 60)
    for (int i = 0, q = 0, st = F1[z] + F2[z]; i < K; i++) { p[i] = (u16)q; q = (q + st) % K; st = (st + 2 * F2[z]) % K; } for (int i = 0; i < K; i++) p1[i] = V(1, i), p2[i] = V(2, i), e[i] = 0;
    s1[K] = V(0, K); s1[K + 1] = V(2, K); s1[K + 2] = V(1, K + 1); p1[K] = V(1, K); p1[K + 1] = V(0, K + 1); p1[K + 2] = V(2, K + 1); s2[K] = V(0, K + 2); s2[K + 1] = V(2, K + 2); s2[K + 2] = V(1, K + 3); p2[K] = V(1, K + 2); p2[K + 1] = V(0, K + 3); p2[K + 2] = V(2, K + 3);
    for (int it = 1; it <= 10; it++) { for (int i = 0; i < K; i++) s1[i] = (i16)(V(0, i) + e[i]); bcjr(s1, p1, K, L, A); for (int i = 0; i < K; i++) e[i] = (i16)clip((L[i] - s1[i]) * 3 >> 2, 1000); for (int i = 0; i < K; i++) s2[i] = (i16)(V(0, p[i]) + e[p[i]]); bcjr(s2, p2, K, L, A); u32 any = 0; for (int i = 0; i < K; i++) { e[p[i]] = (i16)clip((L[i] - s2[i]) * 3 >> 2, 1000); out[p[i]] = L[i] < 0; any |= L[i] < 0; } if (any && crcb(out, K, 0x864CFB, 24) == 0) return it; }
    return 0;
}
#ifdef RX_DBG
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "dbgturbo.h"
static double SS1[4][14], SS2[4][14]; static signed char TD[900]; static int TZ = -1, TR;
static void truth(const trk *T) { const char *e = getenv("RX_TRUE"); char k[16]; sprintf(k, "%d:", T->id); e = e ? strstr(e, k) : NULL; if (!e) return; const int rb = atoi(e + strlen(k)); e = strchr(e + strlen(k), ':') + 1; u8 u[280]; int n = 0; for (; e[0] && e[0] != ','; e += 2) { unsigned v; sscanf(e, "%2x", &v); for (int b = 7; b >= 0; b--) u[n++] = v >> b & 1; }
    const u32 c = crcb(u, n, 0x864CFB, 24); for (int b = 23; b >= 0; b--) u[n++] = c >> b & 1; const int z = n == 96 ? 0 : n == 200 ? 1 : 2; static signed char dd[900]; const int me = getenv("RX_SYM") && atoi(getenv("RX_SYM")) == T->id; signed char *d = me ? TD : dd; if (me) TZ = z, TR = rb / 6; tb_encode(u, n, F1[z], F2[z], d); double a = 0, b = 0; const i16 *w = T->d[rb / 6] + DO[z]; for (int i = 0; i < 3 * (n + 4); i++) a += w[i] * d[i], b += (double)w[i] * w[i]; printf("      sib1 pci %d n %d sigma %.2f\n", T->id, T->nsf, a / sqrt(b + 1)); }
#else
#define truth(T) (void)0
#endif
static void sib_add(rx *R, trk *T, const sym *S, int ns, const c16 *h, u32 th, int um, u32 rc, int rv) { /* soft bits of one subframe 5 go straight into the three circular buffers (72, 176, 256 bits) of the four possible positions */
    int e[4] = {0}, id = T->id; truth(T); for (int s = 3; s < 14; s++) { const int l = s % 7; const sym *y = NULL; for (int q = 0; q < ns; q++) if (S[q].ns == 10 + s / 7 && S[q].l == l) y = &S[q]; const u32 ph = y ? (u32)((i32)th * ((y->u >> 8) - um)) : 0;
        for (int st = 0; st < 4; st++) { const int hole = (st == 1 || st == 2) && (s == 5 || s == 6); for (int k = 72 * st; k < 72 * st + 72; k++) { if ((l == 0 && k % 6 == id % 6) || (l == 4 && k % 6 == (id + 3) % 6) || (hole && k >= 114 && k < 186)) continue; const int q = e[st]; e[st] += 2; if (!y) continue;
            const c32 g = rot((c32){y->g[k].r, y->g[k].i}, -ph); i32 a = clip((i32)(((i64)(g.r * h[k].r + g.i * h[k].i) >> 4) * (i32)rc >> 18), 127), b = clip((i32)(((i64)(g.i * h[k].r - g.r * h[k].i) >> 4) * (i32)rc >> 18), 127); if (BIT(T->sc, q)) a = -a; if (BIT(T->sc, q + 1)) b = -b;
#ifdef RX_DBG
            if (getenv("RX_SYM") && atoi(getenv("RX_SYM")) == T->id && TZ >= 0 && st == TR) { const int n = 3 * (KS[TZ] + 4), w = (R->rvo[TZ][rv] + q) % n; const u16 *o = R->ord + DO[TZ]; SS1[rv][s] += a * TD[o[w]] + b * TD[o[(w + 1) % n]]; SS2[rv][s] += a * a + b * b; }
#endif

            for (int z = 0; z < 3; z++) { const int n = 3 * (KS[z] + 4); int w = (R->rvo[z][rv] + q) % n; i16 *d = T->d[st] + DO[z]; const u16 *o = R->ord + DO[z]; d[o[w]] = (i16)clip(d[o[w]] + a, 32000); if (++w == n) w = 0; d[o[w]] = (i16)clip(d[o[w]] + b, 32000); } } } }
}
static void sib_try(rx *R, trk *T, i64 ts) { u8 o[280]; truth(T);
#ifdef RX_DBG
    if (getenv("RX_SYM") && atoi(getenv("RX_SYM")) == T->id) return;
#endif
    static const u8 ORDER[3] = {1, 0, 2}; for (int x = 0; x < 3; x++) for (int st = 0; st < 4; st++) { const int z = ORDER[x]; if (!turbo(R, T->d[st] + DO[z], z, o)) continue; T->sib = 1; T->start = (u8)(6 * st); T->tbs = (u8)((KS[z] - 24) / 8); for (int i = 0; i < T->tbs; i++) { int v = 0; for (int k = 0; k < 8; k++) v = v << 1 | o[8 * i + k]; T->msg[i] = (u8)v; } for (int i = 0; i < NSIB; i++) if (T->d == R->sd[i]) R->su[i] = 0; T->d = NULL; say(R, 3, T, ts); return; } }
static void rewind_(const rx *R, trk *T) { const i32 lo = RING ? mx(R->idx - RING + 1, 0) : 0; if (T->first < lo) T->first = lo; T->p = T->p0; T->next = T->first - 1; T->nl = 0; T->tsum = 0; T->bad = 1; }      /* bad = 1: search widely in the first block */
static void fit(rx *R, trk *T, i64 ts) { /* delay and Doppler of the last block: the grid point with the most coherent power per snapshot */
    const int first = !T->blocks, wide = first || T->bad, nf = wide ? 8 : 4, nt = wide ? 12 : 5, sf = wide ? 80 * 16 : 40 * 16, sd = wide ? 768 : 384; u64 E = 0, bm = 0, M[17] = {0}, M0[3] = {0}; int bf = 0, bt = 0; static const i16 KG[10] = {-135, -105, -75, -45, -15, 16, 46, 76, 106, 136};
    for (int q = 0; q < T->nl; q++) for (int s = 0; s < T->L[q].n; s++) for (int g = 0; g < 10; g++) { const c16 v = T->L[q].g[s][g]; E += (u32)(v.r * v.r + v.i * v.i); }
    for (int t = -nt; t <= nt; t++) { memset(M, 0, sizeof M); for (int q = 0; q < T->nl; q++) { const look *L = &T->L[q]; c32 c[NCRS]; for (int s = 0; s < L->n; s++) { i32 r = 0, i = 0; for (int g = 0; g < 10; g++) { const c32 v = rot((c32){L->g[s][g].r, L->g[s][g].i}, (u32)(KG[g] * t * sd) * 8192u); r += v.r; i += v.i; } c[s] = (c32){r >> 2, i >> 2}; }
            for (int f = -nf; f <= nf; f++) { i32 r = 0, i = 0; for (int s = 0; s < L->n; s++) { const c32 v = rot(c[s], -(u32)(f * sf * L->us[s]) * 268u); r += v.r; i += v.i; } M[f + nf] += (u64)((i64)r * r + (i64)i * i); } } for (int f = 0; f <= 2 * nf; f++) if (M[f] > bm) bm = M[f], bf = f - nf, bt = t, M0[0] = f ? M[f - 1] : 0, M0[2] = f < 2 * nf ? M[f + 1] : 0; }
    i32 n16 = (i32)isq((u64)T->nl << 8); const i32 df = wide ? bf * sf : bf * sf + (M0[0] && M0[2] ? (i32)((i64)(M0[2] - M0[0]) * sf / (i64)(2 * (2 * bm - M0[0] - M0[2]) + 1)) : 0); const i32 dt = bt * sd; bm *= 16; const i32 z = E ? (i32)(((i64)(bm >> 8) - (i64)(E >> 8)) * n16 / (i64)((E >> 8) + 1)) : 0; T->z16 = z; const i64 tm = T->tsum / T->nl; const int good = z > (first ? 5 * 16 : wide ? 6 * 16 : 7 * 8);
    if (good) {       T->p.f = f_at(&T->p, tm); T->p.tau = tau_at(&T->p, tm) + dt; T->p.tr = tm; if (wide) T->p.f += df; else { const int q = T->blocks < 5 ? 3 : 2; T->p.f += df * (q + 1) / 5; T->p.a = clip(T->p.a + df * (q - 1) / 5, 140 * 16); } T->bad = 0; if (T->p.f > 9000 * 16 || T->p.f < -9000 * 16) T->on = 0; } else T->bad++;
    DBG("    fit pci %d z %.1f df %d dt %d f %d a %d v %d N %u\n", T->id, z / 16.0, df / 16, (int)dt, (int)T->p.f / 16, (int)T->p.a / 16, (int)(T->p.v >> 13), (unsigned)T->N); if (first && good && (iabs(bt) > nt - 3 || iabs(bf) > nf - 2) && T->nsf++ < 3) { T->nl = 0; T->tsum = 0; return; }      /* the peak may lie outside: once more around the new centre */
    if (first) { T->nsf = 0; if (!good) { if (T->bad > 2) T->on = 0; } else { T->blocks = 1; T->back = 0; T->nsf = 0; say(R, 1, T, ts); } } else { if (T->blocks < 255) T->blocks++; if (good && T->okb < 255) T->okb++; if (T->next >= T->back && T->bad > 6) { T->on = 0; say(R, 4, T, ts); } }
    if (RING && T->on && !T->back && good && (z > 40 * 16 || T->blocks > 2)) { T->back = T->next; T->p0 = T->p; rewind_(R, T); return; }
    T->nl = 0; T->tsum = 0; if (!T->on && T->d) { for (int i = 0; i < NSIB; i++) if (T->d == R->sd[i]) R->su[i] = 0; T->d = NULL; }
}
static void follow(rx *R, trk *T, i64 ts) {
    const i64 x0 = -mod(ts - tau_at(&T->p, ts), FR); sym S[16]; int n = 0; T->fs = f_at(&T->p, ts); look *L = &T->L[T->nl]; L->n = 0; c16 *gr = (c16 *)(void *)(SCR + 1024); int pb = 0, sf = 0; i32 fn = 0; const int ck[2] = {T->id % 6, (3 + T->id % 6) % 6}; u32 E = 0; c32 C[NCRS];
    if (T->mib && !T->sib && !T->d) for (int i = 0; i < NSIB; i++) if (!R->su[i]) { R->su[i] = 1; T->d = R->sd[i]; memset(T->d, 0, sizeof R->sd[0]); gold(0xffffu << 14 | 5u << 9 | (u32)T->id, 1584, T->sc); break; }
    for (int q = 0; q < 40; q++) { const i64 b = x0 + (i64)q * SLOT; if (b > WLEN) break; if (b + SLOT < 0) continue; const int ns = q % 20; const i32 N = (i32)divr(ts + b - (i64)ns * SLOT - T->fref, FR);
        for (int l = 0; l < 7; l++) { const i64 u = b + OFFS(l); if (u < 24 * QT || u > (NW - 514) * 4 * QT) continue; const int cr = l == 0 || l == 4, p = ns == 1 && l < 4 && T->blocks && !T->mib, d = (ns == 10 || ns == 11) && T->d && (ns == 11 || l > 2) && !((T->sfn0 + N) & 1); if (!(cr || p || d) || n == 15) continue;
            sym *s = &S[n]; *s = (sym){(i32)u, (i16)0, (u8)ns, (u8)l, gr + 300 * n}; n++; sym512(R, T, (i32)u, s->g); if (p) pb++, fn = N; if (d) sf++, fn = N;
            if (cr && L->n < NCRS) { const int z = l == 4; const u32 *w = T->crs[ns][z]; i32 tr = 0, ti = 0; for (int g = 0; g < 10; g++) { i32 r = 0, i = 0; for (int m = 5 * g; m < 5 * g + 5; m++) { const c16 v = s->g[6 * m + ck[z]]; const int B0 = BIT(w, 2 * m), B1 = BIT(w, 2 * m + 1); const i32 a = B0 ? -v.r : v.r, bb = B1 ? -v.i : v.i, c = B0 ? -v.i : v.i, dd = B1 ? -v.r : v.r; r += a + bb; i += c - dd; E += (u32)(v.r * v.r + v.i * v.i) >> 4; } L->g[L->n][g] = (c16){(i16)clip(r >> 2, 32767), (i16)clip(i >> 2, 32767)}; tr += r; ti += i; } C[L->n] = (c32){tr >> 2, ti >> 2}; L->us[L->n++] = (u16)(u / 7864); } } }
#ifdef RX_DBG
    if (getenv("RX_SYM") && atoi(getenv("RX_SYM")) == T->id) { printf("sym %d:", (int)T->next); for (int q = 0; q < L->n; q++) { double e = 0, gg = 0; int w = 0, k = -1; for (int z = 0; z < n; z++) if (S[z].l == 0 || S[z].l == 4) { if (++k == q) w = z; } for (int m = 0; m < 50; m++) { const c16 v = S[w].g[6 * m + ck[S[w].l == 4]]; e += v.r * v.r + v.i * v.i; } for (int g = 0; g < 10; g++) gg += (double)L->g[q][g].r * L->g[q][g].r + (double)L->g[q][g].i * L->g[q][g].i; printf(" ns%d l%d us%d coh %.2f grp %.2f arg %.2f;", S[w].ns, S[w].l, L->us[q], ((double)C[q].r * C[q].r + (double)C[q].i * C[q].i) * 16 / (100 * e), gg * 16 / (10 * e), atan2(C[q].i, C[q].r)); } printf("\n"); }
#endif
    const int nc = L->n; if (nc < 2) return; E = E / (u32)(50 * nc) * 16 + 1; T->N = T->N ? T->N + (u32)((i32)(E - T->N) >> 4) : E; T->tsum += ts;
    if ((pb == 4 || sf > 2) && T->bad == 0) { /* channel from this snapshot's own reference signals: the more signal, the finer */
        i32 r = 0, i = 0; for (int s = 0; s < nc; s++) r += C[s].r, i += C[s].i; const u32 np = (u32)(50 * nc); const u32 rho = (u32)(((u64)((i64)r * r + (i64)i * i) * 128 / np) / E);        /* power of the coherent sum over its noise */
        u32 tg = 0, th = 0; int um = 0; for (int s = 0; s < nc; s++) um += (int)(L->us[s]); um = um * 3932 / 128 / nc; if (rho > 16 * 16) { i64 a = 0, b = 0; for (int s = 0; s < nc; s++) for (int g = 0; g < 9; g++) { const c16 p = L->g[s][g], q = L->g[s][g + 1]; a += q.r * p.r + q.i * p.i; b += q.i * p.r - q.r * p.i; } tg = (u32)((i32)ang(a, b) / 30); a = b = 0; for (int s = 0; s < nc; s++) { c32 t = {0, 0}; for (int g = 0; g < 10; g++) { const c32 v = rot((c32){L->g[s][g].r, L->g[s][g].i}, -(u32)(30 * g - 135) * tg); t.r += v.r; t.i += v.i; } C[s] = t; if (s) a += (i64)C[s].r * C[s - 1].r + (i64)C[s].i * C[s - 1].i, b += (i64)C[s].i * C[s - 1].r - (i64)C[s].r * C[s - 1].i; } th = (u32)((i32)ang(a, b) / 7680); }
        c32 G[10], t = {0, 0}; for (int g = 0; g < 10; g++) { c32 a = {0, 0}; for (int s = 0; s < nc; s++) { const c32 v = rot((c32){L->g[s][g].r, L->g[s][g].i}, -(u32)(30 * g - 135) * tg - (u32)((i32)th * (L->us[s] * 3932 / 128 - um))); a.r += v.r; a.i += v.i; } G[g] = a; t.r += a.r; t.i += a.i; }
        c16 *h = (c16 *)(void *)SCR; const i32 dv = 5 * nc, sk = rho > 16 ? (i32)(32 - 32 * 16 / rho) : 0;           /* gain times (1 - noise share) */ for (int c = 0; c < 300; c++) { c32 a; if (rho > 90 * 16) { const int x = c - 15, g = x < 0 ? 0 : x / 30 > 8 ? 8 : x / 30; const i32 f = clip(x - 30 * g - 15, 15) + 15; a = (c32){(G[g].r * (30 - f) + G[g + 1].r * f) / 30 * 10, (G[g].i * (30 - f) + G[g + 1].i * f) / 30 * 10}; if (rho < 600 * 16) a = (c32){(a.r + t.r) / 2, (a.i + t.i) / 2}; } else a = t; a = (c32){a.r * sk / (dv * 10), a.i * sk / (dv * 10)}; a = rot(a, (u32)(c - 150) * tg); { const u32 w = T->pn[c] > E / 4 ? (E << 5) / T->pn[c] : 128; a.r = a.r * (i32)w / 32; a.i = a.i * (i32)w / 32; } h[c] = (c16){(i16)clip(a.r, 32767), (i16)clip(a.i, 32767)}; }
        const u32 rc = (113u << 18) / E;
        if (pb == 4) { int x = T->npb; if (x == NPB) { u32 w = ~0u; for (int e = 0; e < NPB; e++) { u32 v = 0; for (int k = 0; k < 480; k += 3) v += (u32)iabs(T->B[e].q[k]); if (v < w) w = v, x = e; } } else T->npb++; pbch *B = &T->B[x]; B->n = fn; int e = 0; for (int l = 0; l < 4; l++) for (int s = 0; s < n; s++) if (S[s].ns == 1 && S[s].l == l) { const u32 ph = (u32)((i32)th * ((S[s].u >> 8) - um)); for (int c = 0; c < 72; c++) { if (l < 2 && c % 3 == T->id % 3) continue; const c32 g = rot((c32){S[s].g[114 + c].r, S[s].g[114 + c].i}, -ph); const c16 k = h[114 + c]; B->q[e++] = (i8)clip((i32)((i64)((g.r * k.r + g.i * k.i) >> 4) * (i32)rc >> 18), 127); B->q[e++] = (i8)clip((i32)((i64)((g.i * k.r - g.r * k.i) >> 4) * (i32)rc >> 18), 127); } }
            T->tries++; const int m = T->tries; if (m < 5 || !(m & (m < 16 ? 1 : 3))) { const u32 c0 = RX_CC(); if (mib(R, T)) { T->mib = 1; say(R, 2, T, ts); if (RING) { if (!T->back) T->back = T->next, T->p0 = T->p; rewind_(R, T); return; } } R->cyc[4] += RX_CC() - c0; } }
        else if (sf > 2 && T->d) { sib_add(R, T, S, n, h, th, um, rc, (T->sfn0 + fn) >> 1 & 3); T->nsf++; const u32 c0 = RX_CC(); sib_try(R, T, ts); R->cyc[5] += RX_CC() - c0; if (T->nsf > 250) T->nsf = 200; } }
    if (++T->nl == NPS) fit(R, T, ts);
}
void rx_step(rx *R, i32 idx) {
    i64 ts; R->idx = idx; load(R, idx, &ts); u32 c = RX_CC(); if (R->cur_ok) search(R, ts); else R->h0[R->ns] = 0; if (R->cur_ok) R->ns++; if (R->ns == NPS / 2) R->tp = ts; R->cyc[1] += RX_CC() - c; if (R->ns == NPS) { c = RX_CC(); piece(R); join(R); R->cyc[2] += RX_CC() - c; }
    for (int i = 0; i < NCAND; i++) while (R->c[i].on && R->c[i].next <= idx) { load(R, R->c[i].next, &ts); c = RX_CC(); if (R->cur_ok) sss(R, &R->c[i], ts); R->c[i].next++; R->cyc[3] += RX_CC() - c; }
    for (int i = 0; i < NTRK; i++) while (R->k[i].on && R->k[i].next <= idx) { load(R, R->k[i].next, &ts); c = RX_CC(); if (R->cur_ok) follow(R, &R->k[i], ts); R->k[i].next++; R->cyc[6] += RX_CC() - c; }
}
#ifdef RX_DBG
void rx_dbgend(void); void rx_dbgend(void) { for (int v = 0; v < 4; v++) { printf("rv %d by symbol:", v); for (int k = 3; k < 14; k++) printf(" %d:%.1f", k, SS1[v][k] / sqrt(SS2[v][k] + 1)); printf("\n"); } }
#endif

#ifdef RX_BENCH                                          /* stage by stage, for the cycle count */
int rx_bench(rx *R, int what, i32 idx);
int rx_bench(rx *R, int what, i32 idx) {
    i64 ts = 0; const u8 *raw;
    switch (what) {
    case 0: raw = R->fetch(R, idx, &ts); return front(R, raw);
    case 1: narrow(R); return 1;
    case 2: R->idx = idx; R->fetch(R, idx, &ts); search(R, ts); return R->ns;
    case 3: piece(R); return R->np;
    case 4: join(R); return 1;
    case 5: for (int i = 0; i < NCAND; i++) if (R->c[i].on) { R->fetch(R, idx, &ts); sss(R, &R->c[i], ts); return 1; } return 0;
    case 6: for (int i = 0; i < NTRK; i++) if (R->k[i].on) { R->fetch(R, idx, &ts); follow(R, &R->k[i], ts); return 1; } return 0;
    case 7: for (int i = 0; i < NTRK; i++) if (R->k[i].on && R->k[i].npb) return mib(R, &R->k[i]); return 0;
    case 8: { u8 o[280]; for (int i = 0; i < ND; i++) R->sd[0][0][i] = (i16)((i * 37 % 61 - 30) * 40); return turbo(R, R->sd[0][0] + 300, 1, o); }          /* worst case: 10 iterations, never passes the check */
    case 12: { for (int i = 0; i < NTRK; i++) if (R->k[i].on) { trk *T = &R->k[i]; i16 (*d)[ND] = T->d; T->d = R->sd[0]; for (int j = 0; j < ND; j++) for (int st = 0; st < 4; st++) T->d[st][j] = (i16)((j * 37 % 61 - 30) * 40); const int b = T->sib; sib_try(R, T, 0); T->sib = (u8)b; T->d = d; return 1; } return 0; }       /* all 12 positions and sizes, worst case */
    case 9: { static c16 g[300]; for (int i = 0; i < NTRK; i++) if (R->k[i].on) { sym512(R, &R->k[i], 240000, g); return 1; } return 0; }
    case 10: { static i16 L[120]; u8 b[40]; for (int i = 0; i < 120; i++) L[i] = (i16)(i * 37 % 61 - 30); viterbi(R, L, b); return b[0]; }
    case 11: { u32 g[60]; gold(1234u, 1920, g); return (int)g[0]; }
    }
    return -1;
}
#endif
