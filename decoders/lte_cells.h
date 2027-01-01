/* lte_cells.h: the LTE cells of a recording, on every 100 kHz raster position within 6.9 MHz of the tuning: PSS, SSS, cell ID, reference signals of ports 0 to 3 and
 * MIB with 1, 2 or 4 antenna ports (TS 36.211, 36.212). c6_band_det.c prints them, tower_sib1.c goes on to SIB1. DBG=1 (environment): detail on stderr.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "ltedec.h"
#include "snapshots.h"
#define NF 16000                 /* 1 kHz bins */
#define M 1920                   /* 1.92 MS/s, 1 ms */
#define ML (M - 128)
#define MAXS 400
#define FOLD 9600                /* samples in 5 ms */
#define NEAR 64                  /* 33 us */
static int S, gain; static double board0; static uint8_t *raw; static double us[MAXS];      /* board0: board clock at the first snapshot, in s; us: the others after it */
static void load(const char *p, int lo) {
    FILE *f = fopen(p, "rb"); if (!f) die("open"); uint8_t h[5]; static uint8_t b[1 << 17]; uint32_t n; raw = xa((size_t)MAXS * NS);
    while (S < MAXS && fread(h, 1, 5, f) == 5) { memcpy(&n, h + 1, 4); if (n > sizeof b || fread(b, 1, n, f) != n) break; if (h[0] != 'F') continue; if (n < 8 + sizeof(hdr) + NS) break; hdr g; memcpy(&g, b + 8, sizeof g); if (g.mhz != lo || g.n != NS || g.fmt != 4 || g.rate != 6) die("not a 16 MS/s capture at this LO"); us[S] = g.t0 / 160.0; gain = g.gain; memcpy(raw + (size_t)S++ * NS, b + 8 + sizeof g, NS); }
    board0 = us[0] * 1e-6; fclose(f); if (S < 20) die("fewer than 20 snapshots"); for (int i = S - 1; i >= 0; i--) us[i] -= us[0];
}
static void samples(int i, cf *z) { const uint8_t *q = raw + (size_t)i * NS; cf m = 0; for (int k = 0; k < NS; k++) { z[k] = CMPLXF((float)((q[k] & 15) ^ 8) - 8, 8 - (float)((q[k] >> 4) ^ 8)); m += z[k]; } m /= NS; for (int k = 0; k < NS; k++) z[k] -= m; }

/* the FFT of snapshots.h for eight inputs at once: v8 becomes whatever vectors the processor has, so eight take little longer than one */
typedef float v8 __attribute__((vector_size(32), aligned(4))); typedef struct { v8 re, im; } cf8;
static void rec8(const plan *p, const cf8 *x, cf8 *y, int s, int k) {
    if (k == p->nf) { *y = *x; return; }
    const int r = p->f[k], n = p->n / s, m = n / r, N = p->n; for (int q = 0; q < r; q++) rec8(p, x + q * s, y + q * m, s * r, k + 1);
#define TURN(o, z, e) cf8 o; { const cf8 a_ = z; const float c_ = crealf(p->w[e]), s_ = cimagf(p->w[e]); o.re = a_.re * c_ - a_.im * s_; o.im = a_.re * s_ + a_.im * c_; }
    if (r == 4) for (int i = 0; i < m; i++) { const cf8 a = y[i]; TURN(b, y[i + m], i * s) TURN(c, y[i + 2 * m], 2 * i * s) TURN(d, y[i + 3 * m], 3 * i * s)
        const cf8 e = {a.re + c.re, a.im + c.im}, f = {a.re - c.re, a.im - c.im}, g = {b.re + d.re, b.im + d.im}, h = {(d.im - b.im) * p->sg, (b.re - d.re) * p->sg}; y[i] = (cf8){e.re + g.re, e.im + g.im}; y[i + m] = (cf8){f.re + h.re, f.im + h.im}; y[i + 2 * m] = (cf8){e.re - g.re, e.im - g.im}; y[i + 3 * m] = (cf8){f.re - h.re, f.im - h.im}; }
    else for (int i = 0; i < m; i++) { cf8 t[13]; for (int q = 0; q < r; q++) { TURN(o, y[i + q * m], (long)q * i * s % N) t[q] = o; } for (int o = 0; o < r; o++) { cf8 a = t[0]; for (int q = 1; q < r; q++) { TURN(z, t[q], (o * q % r) * (N / r)) a.re += z.re; a.im += z.im; } y[i + o * m] = a; } }
#undef TURN
}
static cf8 (*X)[NF]; static cf ZC[3][62]; static float SS[2][168][3][62]; static plan *PF, *PB, *P1; static cf W[3][M];
static int K62(int i) { return i < 31 ? i - 31 : i - 30; }
static int K72(int i) { return i < 36 ? i - 36 : i - 35; }
static double OFF(int l) { return (l == 0 ? 160 : 2352 + 2192 * (l - 1)) / 30.72; }                        /* us from the slot start to the useful part of symbol l */
static void seqs(void) {
    syncseq(ZC, SS); for (int r = 0; r < 3; r++) { cf a[M] = {0}, b[M]; for (int j = 0; j < 128; j++) { double complex s = 0; for (int i = 0; i < 62; i++) s += ZC[r][i] * cexp(2 * M_PI * I * K62(i) * j / 128.0); a[j] = s / 128; } fft(P1, a, b); for (int k = 0; k < M; k++) W[r][k] = conjf(b[k]); }
}
static void prep(void) {                                                                                  /* spectra, level flattened every 20 kHz, steady lines removed */
    static cf z[NS]; static cf8 y[NF]; static double P[NF]; static float sm[NF]; X = xa((size_t)(S + 7) / 8 * sizeof *X);
    for (int i = 0; i < S; i++) { samples(i, z); for (int k = 0; k < NF; k++) y[k].re[i % 8] = crealf(z[k]), y[k].im[i % 8] = cimagf(z[k]); if (i % 8 == 7 || i == S - 1) rec8(PF, y, X[i / 8], 1, 0); }
    for (int i = 0; i < S; i++) for (int k = 0; k < NF; k++) { const float a = X[i / 8][k].re[i % 8], b = X[i / 8][k].im[i % 8]; P[k] += (a * a + b * b) / S; }
    for (int k = 0; k < NF; k += 20) { float t[121]; for (int j = -60; j <= 60; j++) t[j + 60] = P[(k + j + NF) % NF]; qsort(t, 121, 4, cmpf); for (int j = 0; j < 20; j++) sm[k + j] = t[60]; }
    for (int k = 0; k < NF; k++) { const float h = sm[k] <= 0 || P[k] / sm[k] > 4 ? 0 : 1 / sqrtf(sm[k]); for (int i = 0; i < S; i += 8) X[i / 8][k].re *= h, X[i / 8][k].im *= h; }
}
static int bin(int fb, int k) { return ((fb + (k < M / 2 ? k : k - M)) % NF + NF) % NF; }                    /* carrier k of a band fb kHz from the tuning */
static float E[MAXS][ML];
static void power(int fb, int r) {                                                                        /* E: the power of PSS r at every moment, divided by the mean within 33 us. A pulsed signal next door raises both, so it counts no more than noise */
    static float num[ML]; if (!num[0]) for (int j = 0; j < ML; j++) num[j] = (j + NEAR + 1 < ML ? j + NEAR + 1 : ML) - (j > NEAR ? j - NEAR : 0);
    static cf8 t[M], y[M]; for (int g = 0; g < S; g += 8) { for (int k = 0; k < M; k++) { const cf8 *x = &X[g / 8][bin(fb, k)]; const float a = crealf(W[r][k]), b = cimagf(W[r][k]); t[k].re = x->re * a - x->im * b; t[k].im = x->re * b + x->im * a; } rec8(PB, t, y, 1, 0);
        for (int j = 0; j < ML; j++) y[j].re = y[j].re * y[j].re + y[j].im * y[j].im;
        for (int i = g; i < g + 8 && i < S; i++) { float e[ML], c[ML + 2 * NEAR + 1] = {0}; for (int j = 0; j < ML; j++) e[j] = y[j].re[i - g], c[j + NEAR + 1] = c[j + NEAR] + e[j]; for (int j = ML + NEAR + 1; j < ML + 2 * NEAR + 1; j++) c[j] = c[ML + NEAR]; const float quiet = 1e-5f * c[ML + NEAR];      /* below this, 38 dB under the mean of the snapshot (35 dB at its ends), a stretch is silence: what is left of the differences can be rounding. It counts as noise, 1 */
            for (int j = 0; j < ML; j++) { const float d = c[j + 2 * NEAR + 1] - c[j]; E[i][j] = d > quiet ? e[j] * num[j] / d : 1; } } }
}
static int nq, (*at)[MAXS]; static double *qp; static float (*cn)[FOLD], (*cr)[FOLD];                         /* clock errors to try; the place of each snapshot in 5 ms with them, how often each place was heard, and 1 / sqrt of that */
static void steps(double ppm, double wide) {                                                              /* so fine that from one to the next the last snapshot moves by 1 us, the width of the PSS */
    const int n = (int)fmax(0, fmin(ceil(wide * us[S - 1] * 1e-6 - 1e-9), 400)); nq = 2 * n + 1; at = xa(nq * sizeof *at); qp = xa(nq * sizeof *qp); cn = xa(nq * sizeof *cn); cr = xa(nq * sizeof *cr);
    for (int q = 0; q < nq; q++) { qp[q] = ppm + (n ? wide * (q - n) / n : 0); float c[FOLD + ML] = {0}; for (int i = 0; i < S; i++) { double u = fmod(us[i] / (1 + qp[q] * 1e-6), 5e3); if (u < 0) u += 5e3; const int o = at[q][i] = (int)lrint(u * 1.92) % FOLD; for (int j = 0; j < ML; j++) c[o + j]++; }
        for (int j = 0; j < FOLD; j++) { cn[q][j] = c[j] + (j < ML ? c[FOLD + j] : 0); cr[q][j] = cn[q][j] > 0 ? 1 / sqrtf(cn[q][j]) : 0; } }
}
typedef struct { double z, fc, ppm, ph; int r; } cand; static int cc(const void *a, const void *b) { const double x = ((const cand *)a)->z, y = ((const cand *)b)->z; return (x < y) - (x > y); }
static void fold(cand *b) {                                                                               /* E folded over 5 ms with each of these clock errors: the highest value in standard deviations (of noise the mean is 1, and so is the deviation), where, and with which */
    b->z = -9; for (int q = 0; q < nq; q++) { static float a[FOLD + ML], z[FOLD]; memset(a, 0, sizeof a); for (int i = 0; i < S; i++) { const float *restrict e = E[i]; float *restrict o = a + at[q][i]; for (int j = 0; j < ML; j++) o[j] += e[j]; } for (int j = 0; j < ML; j++) a[j] += a[FOLD + j];
        float m = -9; for (int j = 0; j < FOLD; j++) z[j] = (a[j] - cn[q][j]) * cr[q][j], m = m > z[j] ? m : z[j]; if (m > b->z) { int j = 0; while (z[j] != m) j++; b->z = m; b->ppm = qp[q]; b->ph = j / 1.92; } }
}
static cf zb[MAXS][M]; static double t0[MAXS], fo;
static int sym(int i, double u, cf *g) {                                                                  /* the 72 carriers around the centre of the symbol whose useful part starts u us into snapshot i */
    const int j = (int)ceil(u * 1.92 - 1e-6); if (j < 0 || j + 128 > M) return 0; cf b[128], o[128]; for (int k = 0; k < 128; k++) b[k] = zb[i][j + k] * cexpf(-2 * (float)M_PI * I * (float)(fo * (j + k) / 1.92e6)); fft(P1 + 1, b, o);
    for (int c = 0; c < 72; c++) g[c] = o[(K72(c) + 128) % 128] * cexpf(-2 * (float)M_PI * I * (float)(K72(c) * 0.015 * (j / 1.92 - u))) / sqrtf(128); return 1;
}
#define EACH(i, a, per, off) for (int i = 0; i < S; i++) for (double a = fmod(fmod((off) - t0[i], per) + (per), per); a < 1000; a += (per))
#define COUNT(i, a, per, off) ((long)lrint((t0[i] + (a) - (off)) / (per)))
static int crs(int p, int ns, int l, int id, cf *r) { const int v = p == 0 ? (l ? 3 : 0) : p == 1 ? (l ? 0 : 3) : p == 2 ? 3 * (ns % 2) : 3 + 3 * (ns % 2); uint8_t c[440]; gold(1024u * (7 * (ns + 1) + l + 1) * (2 * id + 1) + 2 * id + 1, 440, c); for (int m = 0; m < 12; m++) r[m] = CMPLXF(1 - 2 * c[2 * (m + 104)], 1 - 2 * c[2 * (m + 104) + 1]) * (float)M_SQRT1_2; return (v + id) % 6; }
static double crsz(int id, double fr, int p, double *snr) { double e = 0, n0 = 0; int c = 0; for (int s = 0; s < 20; s++) for (int l = p < 2 ? 0 : 1; l < (p < 2 ? 5 : 2); l += 4) { cf r[12], g[72]; const int o = crs(p, s, l, id, r); EACH(i, a, 1e4, fr + 500 * s + OFF(l)) if (sym(i, a, g)) { cf h = 0; float q = 0; for (int m = 0; m < 12; m++) { h += g[6 * m + o] * conjf(r[m]); q += n2(g[6 * m + o]); } e += n2(h) / 12; n0 += q / 12; c++; } }
    if (!c || n0 <= 0) { if (snr) *snr = -99; return 0; } const double A = (e - n0) / 11 / c, N = n0 / c - A; if (snr) *snr = A > 0 && N > 0 ? 10 * log10(A / N) : -99; return (e / n0 - 1) * sqrt(c); }
static int RM[1920]; static float CH[3][48][120], CS[256][120]; static uint8_t BX[120];      /* BX: the 6 bits after the frame number, spare before Release 13: schedulingInfoSIB1-BR-r13 (5), systemInfoUnchanged-BR-r15 (1) */
static void enc(uint32_t mib, uint16_t mask, float *o) { uint8_t b[40]; uint32_t c = 0; for (int i = 0; i < 24; i++) { b[i] = mib >> (23 - i) & 1; c ^= b[i] << 15; c = c & 0x8000 ? (c << 1 ^ 0x1021) & 0xffff : c << 1 & 0xffff; } c ^= mask; for (int i = 0; i < 16; i++) b[24 + i] = c >> (15 - i) & 1; static const int G[3] = {0133, 0171, 0165};
    for (int i = 0; i < 40; i++) for (int j = 0; j < 3; j++) { int v = 0; for (int q = 0; q < 7; q++) v ^= G[j] >> (6 - q) & 1 & b[(i - q + 40) % 40]; o[3 * i + j] = 1 - 2 * v; } }
static void mibtab(void) { static const uint16_t MK[3] = {0, 0xffff, 0x5555}; int w[120], n = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int r = 0; r < 2; r++) { const int i = 32 * r + PC[c] - 24; if (i >= 0) w[n++] = 3 * i + j; } for (int i = 0; i < 1920; i++) RM[i] = w[i % 120];
    for (int p = 0; p < 3; p++) for (int h = 0; h < 48; h++) enc((uint32_t)h << 18, MK[p], CH[p][h]); for (int s = 0; s < 256; s++) enc((uint32_t)s << 10, 0, CS[s]);
    memset(BX, 0, sizeof BX); for (int j = 0; j < 6; j++) { float e[120]; enc(1u << (4 + j), 0, e); for (int k = 0; k < 120; k++) BX[k] |= (uint8_t)((e[k] < 0) << j); } }      /* the code is linear: which of the 6 LTE-M bits turn code bit k */
typedef struct { double s, next; int h, sfn, looks; long n0; int br; } mres;                              /* best and second sigma; bandwidth and PHICH bits; frame number in the first look, which is frame n0 after fr; 6 LTE-M bits */
static mres mib(int id, double fr, int pi) {                                                              /* pi 0, 1, 2: 1, 2, 4 ports. All 48 x 1024 x 64 messages by correlation and a 64-point Walsh-Hadamard transform (the code is linear) */
    static float sg[1920]; { uint8_t c[1920]; gold(id, 1920, c); for (int i = 0; i < 1920; i++) sg[i] = 1 - 2 * c[i]; } const int np = 1 << pi; static float w[4 * MAXS][120]; static long nn[4 * MAXS]; int n = 0, looks = 0; double E = 0; long n0 = 0;
    EACH(i, a, 1e4, fr + 500) { cf q[7][72]; int ok = 1; for (int l = 0; l < 5; l++) ok &= sym(i, a + OFF(l), q[l]); if (!ok || n + 4 > 4 * MAXS) continue; cf H[4][72];
        for (int p = 0; p < np; p++) { double A[3] = {0}; double complex b[2] = {0}; for (int l = p < 2 ? 0 : 1; l < (p < 2 ? 5 : 2); l += 4) { cf r[12]; const int o = crs(p, 1, l, id, r); for (int m = 0; m < 12; m++) { const double x = (6 * m + o - 35.5) / 36; const cf h = q[l][6 * m + o] * conjf(r[m]); A[0]++; A[1] += x; A[2] += x * x; b[0] += h; b[1] += x * h; } }
            const double d = A[0] * A[2] - A[1] * A[1]; const double complex c0 = (A[2] * b[0] - A[1] * b[1]) / d, c1 = (A[0] * b[1] - A[1] * b[0]) / d; for (int k = 0; k < 72; k++) H[p][k] = c0 + c1 * ((k - 35.5) / 36); }
        cf y[240], h[4][240]; int e = 0; for (int l = 0; l < 4; l++) for (int k = 0; k < 72; k++) { if (l < 2 && k % 3 == id % 3) continue; for (int p = 0; p < np; p++) h[p][e] = H[p][k]; y[e++] = q[l][k]; }
        float v[480]; for (int k = 0; k < 240; k += 2) { cf x0, x1; if (np == 1) x0 = y[k] * conjf(h[0][k]), x1 = y[k + 1] * conjf(h[0][k + 1]); else { const int t = np == 4 && k / 2 % 2; const cf ha = h[t][k], hb = np == 2 ? h[1][k] : h[2 + t][k]; x0 = conjf(ha) * y[k] + hb * conjf(y[k + 1]); x1 = conjf(ha) * y[k + 1] - hb * conjf(y[k]); } v[2 * k] = crealf(x0); v[2 * k + 1] = cimagf(x0); v[2 * k + 2] = crealf(x1); v[2 * k + 3] = cimagf(x1); }
        const long m = COUNT(i, a, 1e4, fr + 500); if (!looks++) n0 = m; for (int k = 0; k < 480; k++) E += v[k] * v[k]; for (int j = 0; j < 4; j++) { memset(w[n], 0, sizeof w[n]); for (int k = 0; k < 480; k++) w[n][RM[480 * j + k]] += v[k] * sg[480 * j + k]; nn[n++] = 4 * (m - n0) + j; } }
    mres R = {-9, -9, 0, 0, looks, n0, 0}; if (!looks || E <= 0) return R; const float en = 1 / sqrt(E);
    for (int s = 0; s < 1024; s++) { float a[120] = {0}; for (int e = 0; e < n; e++) { const int j = nn[e] & 3, f = (int)(((s + (nn[e] >> 2)) % 1024 + 1024) % 1024); if (f % 4 != j) continue; const float *c = CS[f >> 2]; for (int k = 0; k < 120; k++) a[k] += w[e][k] * c[k]; } for (int h = 0; h < 48; h++) { float t[64] = {0}; for (int k = 0; k < 120; k++) t[BX[k]] += a[k] * CH[pi][h][k]; for (int g = 1; g < 64; g *= 2) for (int i = 0; i < 64; i += 2 * g) for (int j = i; j < i + g; j++) { const float u = t[j], v = t[j + g]; t[j] = u + v; t[j + g] = u - v; }
      for (int x = 0; x < 64; x++) { const float z = t[x] * en; if (z > R.s) R.next = R.s, R.s = z, R.h = h, R.sfn = s, R.br = x; else if (z > R.next) R.next = z; } } }
    return R;
}
static const int RB[6] = {6, 15, 25, 50, 75, 100}; static const float BW[6] = {1.4, 3, 5, 10, 15, 20};      /* resource blocks and MHz by the bandwidth field of the MIB */
/* one cell: fc MHz; ppm clock error; fr frame start in us; pss, sss, sss_next sigma; crs of every port and for wrong cell IDs; m its MIB, mib_wrong that of a wrong cell ID */
typedef struct { double fc, ppm, fr, pss, sss, sss_next, crs[4], crs_wrong, snr, mib_wrong; mres m; int id, ports, mibok, syncok; } found;
static int line(int r, double fc, double *ppm, double *ph) {                                              /* the fold knows time and clock error to about 1 us. The straight line through all looks at the PSS that has most of its power tells them to 0.05 us at both ends of the recording. 0: there is none */
    enum { D = 81 }; static cf R[D][62]; static float P[4 * MAXS][D]; static double x[4 * MAXS]; const double half = us[S - 1] / 2; int w = 20; if (half <= 0) return 0; if (R[0][0] == 0) for (int d = 0; d < D; d++) for (int k = 0; k < 62; k++) R[d][k] = cexp(2 * M_PI * I * K62(k) * 0.015 * 0.05 * (d - D / 2));
    for (int turn = 0; turn < 8 && abs(w) == 20; turn++) {                                                /* on from there, as long as it is the steepest that was tried */
        fo = -*ppm * fc; for (int i = 0; i < S; i++) t0[i] = us[i] / (1 + *ppm * 1e-6); int n = 0; EACH(i, a, 5e3, *ph) { cf g[72], h[62]; if (n == 4 * MAXS || !sym(i, a, g)) continue; for (int k = 0; k < 62; k++) h[k] = g[k + 5] * conjf(ZC[r][k]); for (int d = 0; d < D; d++) { cf e = 0; for (int k = 0; k < 62; k++) e += h[k] * R[d][k]; P[n][d] = n2(e); } x[n++] = fmax(-1, fmin(1, (t0[i] + a) / half - 1)); }
        double be = -1; int bd = 0; w = 0; for (int v = -20; v <= 20; v++) for (int d = -20; d <= 20; d++) { double e = 0; for (int l = 0; l < n; l++) e += P[l][D / 2 + d + (int)lrint(v * x[l])]; if (e > be) be = e, bd = d, w = v; } *ppm += 0.05e6 * w / half; *ph += 0.05 * (bd - w); }
    fo = -*ppm * fc; for (int i = 0; i < S; i++) t0[i] = us[i] / (1 + *ppm * 1e-6); return abs(w) < 20;
}
static int identify(int lo, const cand *in, found *o) {
    const double fc = in->fc; const int r = in->r, fb = (int)lrint((fc - lo) * 1e3); for (int i = 0; i < S; i++) { cf t[M]; for (int k = 0; k < M; k++) { const cf8 *x = &X[i / 8][bin(fb, k)]; t[k] = CMPLXF(x->re[i % 8], x->im[i % 8]); } fft(PB, t, zb[i]); for (int k = 0; k < M; k++) zb[i][k] /= sqrtf(NF); }
    double ppm = in->ppm, ph = in->ph; if (!line(r, fc, &ppm, &ph)) return 0;
    static double Q[2][168]; memset(Q, 0, sizeof Q); double v = 0; EACH(i, a, 5e3, ph) { cf g[72], s[72]; if (!sym(i, a, g) || !sym(i, a - OFF(6) + OFF(5), s)) continue; cf h = 0; for (int k = 0; k < 62; k++) h += g[k + 5] * conjf(ZC[r][k]); h /= 62; float w[62]; for (int k = 0; k < 62; k++) w[k] = crealf(conjf(h) * s[k + 5]), v += w[k] * w[k]; const int hh = COUNT(i, a, 5e3, ph) & 1; for (int hf = 0; hf < 2; hf++) for (int n = 0; n < 168; n++) { const float *c = SS[hh ^ hf][n][r]; float e = 0; for (int k = 0; k < 62; k++) e += c[k] * w[k]; Q[hf][n] += e; } }
    if (v <= 0) return 0; double s1 = -99, s2 = -99; int hf = 0, n1 = 0; for (int a = 0; a < 2; a++) for (int n = 0; n < 168; n++) { const double q = Q[a][n] / sqrt(v); if (q > s1) s2 = s1, s1 = q, hf = a, n1 = n; else if (q > s2) s2 = q; } const int id = 3 * n1 + r; const double fr = ph - OFF(6) + (hf ? 5e3 : 0);
    if (s1 < 1.3 * s2 && !getenv("FORCE") && !getenv("DBG")) return 0;      /* neither mibok nor syncok can pass: save the time */
    double snr, c[4], ctl = 0; for (int p = 0; p < 4; p++) c[p] = crsz(id, fr, p, p ? NULL : &snr); for (int k = 1; k <= 3; k++) ctl = fmax(ctl, crsz((id + 7 * k) % 504, fr, 0, NULL)); mres b = {-9, -9, 0, 0, 0, 0, 0}; int bp = 0; for (int p = 0; p < 3; p++) { const mres m = mib(id, fr, p); if (m.s > b.s) b = m, bp = p; }
    const mres wrong = mib((id + 3) % 504, fr, bp); const int mibok = b.s >= 8 && b.s >= 1.4 * fmax(b.next, wrong.s) && s1 >= 1.3 * s2, syncok = s1 >= 6 && s1 >= 1.35 * s2 && c[0] >= 6 && c[0] >= 3 * fmax(1, ctl); if (getenv("DBG")) fprintf(stderr, "%.1f r%d pss %.1f ppm %.1f pci %d sss %.1f/%.1f crs %.1f %.1f %.1f %.1f ctl %.1f mib %.1f/%.1f/%.1f p%d\n", fc, r, in->z, ppm, id, s1, s2, c[0], c[1], c[2], c[3], ctl, b.s, b.next, wrong.s, 1 << bp);
    *o = (found){fc, ppm, fr, in->z, s1, s2, {c[0], c[1], c[2], c[3]}, ctl, snr, wrong.s, b, id, 1 << bp, mibok, syncok}; return 1;
}
/* clock errors up to wide ppm from ppm are looked for. More than 2 are too many: the carrier is then 4 kHz away. Prints the first part of the JSON object, up to the list of cells, and calls report for each, strongest first. Returns the number of candidates */
static int lte(const char *mode, int lo, double ppm, double wide, double least, void (*report)(const found *o)) {
    PF = mk(NF, -1); PB = mk(M, 1); P1 = xa(2 * sizeof(plan)); { plan *a = mk(M, -1), *b = mk(128, -1); P1[0] = *a; P1[1] = *b; free(a); free(b); } seqs(); mibtab(); prep(); steps(ppm, wide); static cand C[139 * 3]; int n = 0;
    for (int q = -69; q <= 69; q++) { const double fc = lo + 0.1 * q; const int fb = (int)lrint(100 * q - ppm * fc * 1e-3); for (int r = 0; r < 3; r++) { power(fb, r); fold(&C[n]); C[n].fc = fc; C[n++].r = r; } }
    qsort(C, n, sizeof(cand), cc); printf("{\"mode\":\"%s\",\"lo_mhz\":%d,\"gain\":%d,\"snapshots\":%d,\"span_s\":%.2f,\"pss_median\":%.1f,\"pss_top\":[", mode, lo, gain, S, us[S - 1] * 1e-6, C[n / 2].z); for (int i = 0; i < 5; i++) printf("%s[%.1f,%.1f]", i ? "," : "", C[i].fc, C[i].z); printf("],\"cells\":[");
    cand D[8]; int nd = 0; for (int i = 0; i < n && nd < 8 && C[i].z >= least; i++) { int dup = 0; for (int j = 0; j < nd; j++) dup |= D[j].r == C[i].r && fabs(D[j].fc - C[i].fc) < 0.55; if (!dup) { D[nd++] = C[i]; found o; if (identify(lo, &C[i], &o)) report(&o); } } return nd;
}
