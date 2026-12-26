/* tower_sib1.c: network name (PLMN) of terrestrial LTE cells from ESP32-C6 I/Q snapshots. Receive only, public broadcast channel only. Pure C, one thread.
 *   tower_sib1 CAPTURE LO_MHZ PPM       one JSON object: every cell whose MIB decodes, with SystemInformationBlockType1 if its CRC-24A passes.
 * Part 1 (finding cells, MIB) is taken from c6_band_det.c. Part 2 is the SIB1 receiver: 50, 75 or 100 resource blocks, 1, 2 or 4 antenna ports, FDD, normal PHICH duration.
 * One snapshot is about 1 ms, so it holds only a piece of a subframe. SIB1 does not change during a capture, therefore the pieces of all even-frame subframes 5 are added.
 * Controls (environment): RNTI=0xFFFE, IDOFF=1 (descrambling only), ODD=1 (odd frames), SHUFFLE=seed (snapshot payloads exchanged after the cell was found), FORCE=1 (skip the MIB test), HALF=0 or 1 (only every second subframe). DBG=1: detail on stderr.
 * build: gcc -O3 -std=gnu11 -march=native -ffast-math -o tower_sib1 tower_sib1.c ltedec.c -lm
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <complex.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef float complex cf;
#define NS 16380
#define NF 16000                 /* 1 kHz bins */
#define M 1920                   /* 1.92 MS/s, 1 ms */
#define ML (M - 128)
#define MAXS 400
#define FOLD 10000               /* 0.5 us steps in 5 ms */
static void die(const char *s) { fprintf(stderr, "tower_sib1: %s\n", s); exit(1); }
static void *xa(size_t n) { void *p = calloc(1, n); if (!p) die("memory"); return p; }
typedef struct { int n, nf, f[16]; cf *w; float sg; } plan;
static plan *mk(int n, int sg) { plan *p = xa(sizeof *p); p->n = n; p->sg = sg; int m = n; while (m % 4 == 0) { p->f[p->nf++] = 4; m /= 4; } for (int r = 2; r <= 13; r++) while (m % r == 0) { p->f[p->nf++] = r; m /= r; } if (m != 1) die("size"); p->w = xa(n * sizeof(cf)); for (int i = 0; i < n; i++) p->w[i] = cexp(sg * 2 * M_PI * I * i / n); return p; }
static void rec(const plan *p, const cf *x, cf *y, int s, int k) {
    if (k == p->nf) { *y = *x; return; }
    const int r = p->f[k], n = p->n / s, m = n / r; for (int q = 0; q < r; q++) rec(p, x + q * s, y + q * m, s * r, k + 1);
    const cf *w = p->w; const int N = p->n;
    if (r == 4) for (int i = 0; i < m; i++) { const cf a = y[i], b = y[i + m] * w[i * s], c = y[i + 2 * m] * w[2 * i * s], d = y[i + 3 * m] * w[3 * i * s], e = a + c, f = a - c, g = b + d, h0 = b - d, h = p->sg * CMPLXF(-cimagf(h0), crealf(h0)); y[i] = e + g; y[i + m] = f + h; y[i + 2 * m] = e - g; y[i + 3 * m] = f - h; }
    else if (r == 2) for (int i = 0; i < m; i++) { const cf a = y[i], b = y[i + m] * w[i * s]; y[i] = a + b; y[i + m] = a - b; }
    else for (int i = 0; i < m; i++) { cf t[13]; for (int q = 0; q < r; q++) t[q] = y[i + q * m] * w[(long)q * i * s % N]; for (int o = 0; o < r; o++) { cf a = t[0]; for (int q = 1; q < r; q++) a += t[q] * w[(o * q % r) * (N / r)]; y[i + o * m] = a; } }
}
static void fft(const plan *p, const cf *x, cf *y) { rec(p, x, y, 1, 0); }
static int cmpf(const void *a, const void *b) { const float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }
static float n2(cf a) { return crealf(a) * crealf(a) + cimagf(a) * cimagf(a); }

typedef struct __attribute__((packed)) { uint32_t magic, seq; uint64_t t0, us; uint32_t dur, slot; uint16_t n, mhz; uint8_t rate, fmt, shift, gain; int16_t dci, dcq; uint32_t clip, bytes; } hdr;
static int S, gain; static double board0; static uint8_t *raw; static double us[MAXS];
static void load(const char *p, int lo) {
    FILE *f = fopen(p, "rb"); if (!f) die("open"); uint8_t h[5]; static uint8_t b[1 << 17]; uint32_t n; raw = xa((size_t)MAXS * NS);
    while (S < MAXS && fread(h, 1, 5, f) == 5) { memcpy(&n, h + 1, 4); if (n > sizeof b || fread(b, 1, n, f) != n) break; if (h[0] != 'F') continue; if (n < 8 + sizeof(hdr) + NS) break; hdr g; memcpy(&g, b + 8, sizeof g); if (g.mhz != lo || g.n != NS || g.fmt != 4 || g.rate != 6) die("not a 16 MS/s capture at this LO"); us[S] = g.t0 / 160.0; gain = g.gain; memcpy(raw + (size_t)S++ * NS, b + 8 + sizeof g, NS); }
    board0 = us[0] * 1e-6; fclose(f); if (S < 20) die("fewer than 20 snapshots"); for (int i = S - 1; i >= 0; i--) us[i] -= us[0];
}
static void samples(int i, cf *z) { const uint8_t *q = raw + (size_t)i * NS; cf m = 0; for (int k = 0; k < NS; k++) { z[k] = CMPLXF((float)((q[k] & 15) ^ 8) - 8, 8 - (float)((q[k] >> 4) ^ 8)); m += z[k]; } m /= NS; for (int k = 0; k < NS; k++) z[k] -= m; }

/* ---- LTE ---- */
void gold(uint32_t cinit, int n, uint8_t *c);                                                             /* ltedec.c */
static int N0G; static cf (*X)[NF], ZC[3][62]; static float SS[2][168][3][62]; static plan *PF, *PB, *P1; static const int ROOT[3] = {25, 29, 34}; static cf W[3][M];
static int K62(int i) { return i < 31 ? i - 31 : i - 30; }
static int K72(int i) { return i < 36 ? i - 36 : i - 35; }
static double OFF(int l) { return (l == 0 ? 160 : 2352 + 2192 * (l - 1)) / 30.72; }                        /* us from the slot start to the useful part of symbol l */
static void seqs(void) {
    for (int r = 0; r < 3; r++) { for (int i = 0; i < 62; i++) { const int n = i < 31 ? i : i + 1; ZC[r][i] = cexp(-I * M_PI * ROOT[r] * n * (n + 1) / 63.0); }
        cf a[M] = {0}, b[M]; for (int j = 0; j < 128; j++) { double complex s = 0; for (int i = 0; i < 62; i++) s += ZC[r][i] * cexp(2 * M_PI * I * K62(i) * j / 128.0); a[j] = s / 128; } fft(P1, a, b); for (int k = 0; k < M; k++) W[r][k] = conjf(b[k]); }
    int s[31] = {0, 0, 0, 0, 1}, c[31] = {0, 0, 0, 0, 1}, z[31] = {0, 0, 0, 0, 1}; for (int i = 0; i < 26; i++) { s[i + 5] = (s[i + 2] + s[i]) & 1; c[i + 5] = (c[i + 3] + c[i]) & 1; z[i + 5] = (z[i + 4] + z[i + 2] + z[i + 1] + z[i]) & 1; }
#define V(x, i) (1 - 2 * x[(i) % 31])
    for (int a = 0; a < 168; a++) { const int qp = a / 30, q = (a + qp * (qp + 1) / 2) / 30, mp = a + q * (q + 1) / 2, m0 = mp % 31, m1 = (m0 + mp / 31 + 1) % 31;
        for (int b = 0; b < 3; b++) for (int n = 0; n < 31; n++) { const int c0 = V(c, n + b), c1 = V(c, n + b + 3), z0 = V(z, n + m0 % 8), z1 = V(z, n + m1 % 8), s0 = V(s, n + m0), s1 = V(s, n + m1); SS[0][a][b][2 * n] = s0 * c0; SS[0][a][b][2 * n + 1] = s1 * c1 * z0; SS[1][a][b][2 * n] = s1 * c0; SS[1][a][b][2 * n + 1] = s0 * c1 * z1; } }
}
static void prep(void) {                                                                                  /* spectra, level flattened every 20 kHz, steady lines removed */
    static cf z[NS]; static double P[NF]; static float sm[NF]; X = xa((size_t)S * sizeof *X); for (int i = 0; i < S; i++) { samples(i, z); fft(PF, z, X[i]); for (int k = 0; k < NF; k++) P[k] += n2(X[i][k]) / S; }
    for (int k = 0; k < NF; k += 20) { float t[121]; for (int j = -60; j <= 60; j++) t[j + 60] = P[(k + j + NF) % NF]; qsort(t, 121, 4, cmpf); for (int j = 0; j < 20; j++) sm[k + j] = t[60]; }
    for (int k = 0; k < NF; k++) { const float h = sm[k] <= 0 || P[k] / sm[k] > 4 ? 0 : 1 / sqrtf(sm[k]); for (int i = 0; i < S; i++) X[i][k] *= h; }
}
static double foldmax(const cf (*Y)[M], int r, double ppm, double *ph) {                                  /* PSS power folded over 5 ms: highest value in standard deviations, its time in us */
    static float a[FOLD]; static int c[FOLD]; memset(a, 0, sizeof a); memset(c, 0, sizeof c); double m = 0, v = 0; cf t[M], y[M]; for (int i = 0; i < S; i++) { for (int k = 0; k < M; k++) t[k] = Y[i][k] * W[r][k]; fft(PB, t, y); double u = fmod(us[i] / (1 + ppm * 1e-6), 5e3); if (u < 0) u += 5e3; for (int j = 0; j < ML; j++) { const float e = n2(y[j]); int q = (int)((u + j / 1.92) * 2) % FOLD; if (q < 0) q += FOLD; a[q] += e; c[q]++; m += e; v += (double)e * e; } }
    const double n = (double)S * ML; m /= n; const double var = v / n - m * m; if (var <= 0) { *ph = 0; return -9; } v = sqrt(var); int b = 0; double z = -9; for (int q = 0; q < FOLD; q++) if (c[q]) { const double s = (a[q] - m * c[q]) / (v * sqrt(c[q])); if (s > z) z = s, b = q; } *ph = b * 0.5 + 0.25; return z;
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
static int RM[1920]; static float CH[3][48][120], CS[256][120];
static void enc(uint32_t mib, uint16_t mask, float *o) { uint8_t b[40]; uint32_t c = 0; for (int i = 0; i < 24; i++) { b[i] = mib >> (23 - i) & 1; c ^= b[i] << 15; c = c & 0x8000 ? (c << 1 ^ 0x1021) & 0xffff : c << 1 & 0xffff; } c ^= mask; for (int i = 0; i < 16; i++) b[24 + i] = c >> (15 - i) & 1; static const int G[3] = {0133, 0171, 0165};
    for (int i = 0; i < 40; i++) for (int j = 0; j < 3; j++) { int v = 0; for (int q = 0; q < 7; q++) v ^= G[j] >> (6 - q) & 1 & b[(i - q + 40) % 40]; o[3 * i + j] = 1 - 2 * v; } }
static void mibtab(void) { static const int PM[32] = {1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31, 0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30}; static const uint16_t MK[3] = {0, 0xffff, 0x5555}; int w[120], n = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int r = 0; r < 2; r++) { const int i = 32 * r + PM[c] - 24; if (i >= 0) w[n++] = 3 * i + j; } for (int i = 0; i < 1920; i++) RM[i] = w[i % 120];
    for (int p = 0; p < 3; p++) for (int h = 0; h < 48; h++) enc((uint32_t)h << 18, MK[p], CH[p][h]); for (int s = 0; s < 256; s++) enc((uint32_t)s << 10, 0, CS[s]); }
typedef struct { double s, next; int h, sfn, looks; } mres;
static mres mib(int id, double fr, int pi) {                                                              /* pi 0, 1, 2: 1, 2, 4 ports. All 48 x 1024 messages by correlation (the code is linear) */
    static float sg[1920]; { uint8_t c[1920]; gold(id, 1920, c); for (int i = 0; i < 1920; i++) sg[i] = 1 - 2 * c[i]; } const int np = 1 << pi; static float w[4 * MAXS][120]; static long nn[4 * MAXS]; int n = 0, looks = 0; double E = 0; long n0 = 0;
    EACH(i, a, 1e4, fr + 500) { cf q[7][72]; int ok = 1; for (int l = 0; l < 5; l++) ok &= sym(i, a + OFF(l), q[l]); if (!ok || n + 4 > 4 * MAXS) continue; cf H[4][72];
        for (int p = 0; p < np; p++) { double A[3] = {0}; double complex b[2] = {0}; for (int l = p < 2 ? 0 : 1; l < (p < 2 ? 5 : 2); l += 4) { cf r[12]; const int o = crs(p, 1, l, id, r); for (int m = 0; m < 12; m++) { const double x = (6 * m + o - 35.5) / 36; const cf h = q[l][6 * m + o] * conjf(r[m]); A[0]++; A[1] += x; A[2] += x * x; b[0] += h; b[1] += x * h; } }
            const double d = A[0] * A[2] - A[1] * A[1]; const double complex c0 = (A[2] * b[0] - A[1] * b[1]) / d, c1 = (A[0] * b[1] - A[1] * b[0]) / d; for (int k = 0; k < 72; k++) H[p][k] = c0 + c1 * ((k - 35.5) / 36); }
        cf y[240], h[4][240]; int e = 0; for (int l = 0; l < 4; l++) for (int k = 0; k < 72; k++) { if (l < 2 && k % 3 == id % 3) continue; for (int p = 0; p < np; p++) h[p][e] = H[p][k]; y[e++] = q[l][k]; }
        float v[480]; for (int k = 0; k < 240; k += 2) { cf x0, x1; if (np == 1) x0 = y[k] * conjf(h[0][k]), x1 = y[k + 1] * conjf(h[0][k + 1]); else { const int t = np == 4 && k / 2 % 2; const cf ha = h[t][k], hb = np == 2 ? h[1][k] : h[2 + t][k]; x0 = conjf(ha) * y[k] + hb * conjf(y[k + 1]); x1 = conjf(ha) * y[k + 1] - hb * conjf(y[k]); } v[2 * k] = crealf(x0); v[2 * k + 1] = cimagf(x0); v[2 * k + 2] = crealf(x1); v[2 * k + 3] = cimagf(x1); }
        const long m = COUNT(i, a, 1e4, fr + 500); if (!looks++) N0G = n0 = m; for (int k = 0; k < 480; k++) E += v[k] * v[k]; for (int j = 0; j < 4; j++) { memset(w[n], 0, sizeof w[n]); for (int k = 0; k < 480; k++) w[n][RM[480 * j + k]] += v[k] * sg[480 * j + k]; nn[n++] = 4 * (m - n0) + j; } }
    mres R = {-9, -9, 0, 0, looks}; if (!looks || E <= 0) return R; const float en = 1 / sqrt(E);
    for (int s = 0; s < 1024; s++) { float a[120] = {0}; for (int e = 0; e < n; e++) { const int j = nn[e] & 3, f = (int)(((s + (nn[e] >> 2)) % 1024 + 1024) % 1024); if (f % 4 != j) continue; const float *c = CS[f >> 2]; for (int k = 0; k < 120; k++) a[k] += w[e][k] * c[k]; } for (int h = 0; h < 48; h++) { float z = 0; for (int k = 0; k < 120; k++) z += a[k] * CH[pi][h][k]; z *= en; if (z > R.s) R.next = R.s, R.s = z, R.h = h, R.sfn = s; else if (z > R.next) R.next = z; } }
    return R;
}
static int nout, attempts; 
static void sib1(int lo, double fc, int id, int np, int h, double fr, double ppm, int sfn, long n0);
static int decode(int lo, double fc, int r, double ppm0) {
    const int fb = (int)lrint((fc - lo) * 1e3); static cf Y[MAXS][M]; for (int i = 0; i < S; i++) { cf t[M]; for (int k = 0; k < M; k++) t[k] = X[i][((fb + (k < M / 2 ? k : k - M)) % NF + NF) % NF]; fft(PB, t, zb[i]); for (int k = 0; k < M; k++) zb[i][k] /= sqrtf(NF); }
    double z = -9, ppm = ppm0, ph = 0; for (int q = -6; q <= 6; q++) { const double p = ppm0 + 0.1 * q, f = -p * fc; for (int i = 0; i < S; i++) { cf t[M]; for (int k = 0; k < M; k++) t[k] = zb[i][k] * cexpf(-2 * (float)M_PI * I * (float)(f * k / 1.92e6)); fft(P1, t, Y[i]); } double h; const double e = foldmax((const cf (*)[M])Y, r, p, &h); if (e > z) z = e, ppm = p, ph = h; }
    fo = -ppm * fc; for (int i = 0; i < S; i++) t0[i] = us[i] / (1 + ppm * 1e-6); double be = -1, bd = 0; for (int d = -15; d <= 15; d++) { double e = 0; EACH(i, a, 5e3, ph + 0.1 * d) { cf g[72]; if (!sym(i, a, g)) continue; cf h = 0; for (int k = 0; k < 62; k++) h += g[k + 5] * conjf(ZC[r][k]); e += n2(h); } if (e > be) be = e, bd = 0.1 * d; } ph += bd;
    static double Q[2][168]; memset(Q, 0, sizeof Q); double v = 0; EACH(i, a, 5e3, ph) { cf g[72], s[72]; if (!sym(i, a, g) || !sym(i, a - OFF(6) + OFF(5), s)) continue; cf h = 0; for (int k = 0; k < 62; k++) h += g[k + 5] * conjf(ZC[r][k]); h /= 62; float w[62]; for (int k = 0; k < 62; k++) w[k] = crealf(conjf(h) * s[k + 5]), v += w[k] * w[k]; const int hh = COUNT(i, a, 5e3, ph) & 1; for (int hf = 0; hf < 2; hf++) for (int n = 0; n < 168; n++) { const float *c = SS[hh ^ hf][n][r]; float e = 0; for (int k = 0; k < 62; k++) e += c[k] * w[k]; Q[hf][n] += e; } }
    if (v <= 0) return 0; double s1 = -99, s2 = -99; int hf = 0, n1 = 0; for (int a = 0; a < 2; a++) for (int n = 0; n < 168; n++) { const double q = Q[a][n] / sqrt(v); if (q > s1) s2 = s1, s1 = q, hf = a, n1 = n; else if (q > s2) s2 = q; } const int id = 3 * n1 + r; const double fr = ph - OFF(6) + (hf ? 5e3 : 0);
    double snr, c[4], ctl = 0; for (int p = 0; p < 4; p++) c[p] = crsz(id, fr, p, p ? NULL : &snr); for (int k = 1; k <= 3; k++) ctl = fmax(ctl, crsz((id + 7 * k) % 504, fr, 0, NULL)); mres b = {-9, -9, 0, 0, 0}; int bp = 0; for (int p = 0; p < 3; p++) { const mres m = mib(id, fr, p); if (m.s > b.s) b = m, bp = p; } const long n0w = N0G;
    const mres wrong = mib((id + 3) % 504, fr, bp); const int mibok = b.s >= 8 && b.s >= 1.4 * fmax(b.next, wrong.s) && s1 >= 1.3 * s2, syncok = s1 >= 6 && s1 >= 1.35 * s2 && c[0] >= 6 && c[0] >= 3 * fmax(1, ctl); if (getenv("DBG")) fprintf(stderr, "%.1f r%d pss %.1f ppm %.1f pci %d sss %.1f/%.1f crs %.1f %.1f %.1f %.1f ctl %.1f mib %.1f/%.1f/%.1f p%d\n", fc, r, z, ppm, id, s1, s2, c[0], c[1], c[2], c[3], ctl, b.s, b.next, wrong.s, 1 << bp); const int force = getenv("FORCE") != NULL; if (!mibok && !force) return 0; (void)syncok;
    static const int RB[8] = {6, 15, 25, 50, 75, 100, 0, 0}; static const float BW[8] = {1.4, 3, 5, 10, 15, 20, 0, 0}; if (force && !mibok) b.h = b.h % 8 + 8 * (3 + b.h / 8 % 3); if (b.h >> 3 > 5) return 0; const long n0 = n0w;
    printf("%s{\"fc_mhz\":%.1f,\"pci\":%d,\"ports\":%d,\"rb\":%d,\"bw_mhz\":%g,\"mib_sigma\":%.1f,\"mib_next\":%.1f", nout++ ? "," : "", fc, id, 1 << bp, RB[b.h >> 3], BW[b.h >> 3], b.s, b.next);
    sib1(lo, fc, id, 1 << bp, b.h, fr, ppm, b.sfn, n0); printf("}"); return 1;
}
typedef struct { double z, fc; int r; } cand; static int cc(const void *a, const void *b) { const double x = ((const cand *)a)->z, y = ((const cand *)b)->z; return (x < y) - (x > y); }
static void lte(int lo, double ppm) {
    PF = mk(NF, -1); PB = mk(M, 1); P1 = xa(2 * sizeof(plan)); { plan *a = mk(M, -1), *b = mk(128, -1); P1[0] = *a; P1[1] = *b; free(a); free(b); } seqs(); mibtab(); prep(); static cand C[139 * 3]; int n = 0; static cf Y[MAXS][M];
    for (int q = -69; q <= 69; q++) { const double fc = lo + 0.1 * q; const int fb = (int)lrint(100 * q - ppm * fc * 1e-3); for (int i = 0; i < S; i++) for (int k = 0; k < M; k++) Y[i][k] = X[i][((fb + (k < M / 2 ? k : k - M)) % NF + NF) % NF]; for (int r = 0; r < 3; r++) { double h; C[n].z = foldmax((const cf (*)[M])Y, r, ppm, &h); C[n].fc = fc; C[n++].r = r; } }
    qsort(C, n, sizeof(cand), cc); printf("{\"mode\":\"tower_sib1\",\"lo_mhz\":%d,\"gain\":%d,\"snapshots\":%d,\"span_s\":%.2f,\"pss_median\":%.1f,\"pss_top\":[", lo, gain, S, us[S - 1] * 1e-6, C[n / 2].z); for (int i = 0; i < 5; i++) printf("%s[%.1f,%.1f]", i ? "," : "", C[i].fc, C[i].z); printf("],\"cells\":[");
    cand D[8]; int nd = 0; for (int i = 0; i < n && nd < 8 && C[i].z >= (getenv("FORCE") ? 0 : 9); i++) { int dup = 0; for (int j = 0; j < nd; j++) dup |= D[j].r == C[i].r && fabs(D[j].fc - C[i].fc) < 0.55; if (!dup) { D[nd++] = C[i]; decode(lo, C[i].fc, C[i].r, ppm); } } printf("],\"candidates\":%d,\"crc_attempts\":%d}\n", nd, attempts);
}

/* ---- SIB1 ---- */
uint32_t crc(const uint8_t *b, int n, uint32_t poly, int len); int turbo(const float *d, int K, int f1, int f2, int iters, uint8_t *out);      /* ltedec.c */
#define WIN 1067                 /* 66.7 us at 16 MS/s */
#define MAXT 64
#define MAXO 300
typedef struct { int i, f, ns, l; } srow;                        /* one demodulated symbol: snapshot, frame, slot, symbol */
typedef struct { int len, start, prb[2][100], n; } alloc;          /* resource blocks of the even and the odd slot */
static int env(const char *k, int d) { const char *v = getenv(k); return v ? (int)strtol(v, NULL, 0) : d; }
static struct { int id, np, rb, n, h, cfi, sfn; long n0; double fc, fr, ppm; } C;
static cf (*Yg)[1200]; static srow *Rw; static int nY, *Ix; static cf (*Hc)[MAXS][1200];                         /* symbols, their index, channel of each port */
#define ROW(i, f, ns, l) Ix[((i) * 4 + ((f) & 3)) * 140 + (ns) * 7 + (l)]
static int KC2(int k) { return k < C.n / 2 ? k - C.n / 2 : k - C.n / 2 + 1; }

/* flatten the spectrum over the whole snapshot, remove steady lines, shift the cell to 0 Hz */
static cf (*Zs)[NS];
static void flatten(void) {
    static plan *f, *b; static double P[NS]; static float s[NS]; cf *z = xa(NS * sizeof *z), (*F)[NS] = xa((size_t)S * sizeof *F); if (!f) f = mk(NS, -1), b = mk(NS, 1); memset(P, 0, sizeof P);
    for (int i = 0; i < S; i++) { samples(i, z); fft(f, z, F[i]); for (int k = 0; k < NS; k++) P[k] += n2(F[i][k]) / S; }
    for (int k = 0; k < NS; k += 20) { float t[121]; for (int j = -60; j <= 60; j++) t[j + 60] = P[(k + j + NS) % NS]; qsort(t, 121, 4, cmpf); for (int j = 0; j < 20 && k + j < NS; j++) s[k + j] = t[60]; }
    if (!Zs) Zs = xa((size_t)S * sizeof *Zs);
    for (int i = 0; i < S; i++) { for (int k = 0; k < NS; k++) F[i][k] *= s[k] <= 0 || P[k] / s[k] > 4 ? 0 : 1 / sqrtf(s[k] * NS); fft(b, F[i], Zs[i]); }
    free(z); free(F);
}
static void demod(int lo, int all) {                               /* all = 0: reference symbols only */
    static cf *E; static int En; if (En != C.n) { free(E); E = xa((size_t)C.n * WIN * sizeof *E); En = C.n; for (int k = 0; k < C.n; k++) for (int j = 0; j < WIN; j++) E[k * WIN + j] = cexp(-2 * M_PI * I * fmod(KC2(k) * 15e3 / 16e6 * j, 1.0)); }
    if (!Yg) Yg = xa((size_t)S * 18 * sizeof *Yg), Rw = xa((size_t)S * 18 * sizeof *Rw), Ix = xa((size_t)S * 560 * sizeof(int)); memset(Ix, -1, (size_t)S * 560 * sizeof(int)); nY = 0;
    const double w = -2 * M_PI * ((C.fc - lo) * 1e6 - C.ppm * C.fc) / 16e6; const int odd = env("ODD", 0);
    for (int i = 0; i < S; i++) { const double t = us[i] / (1 + C.ppm * 1e-6); const long m0 = (long)floor((t - C.fr) / 500);
        for (long m = m0 - 1; m < m0 + 4; m++) for (int l = 0; l < 7; l++) { const double u = C.fr + 500 * m + OFF(l) - t; const int j = (int)ceil(u * 16 - 1e-6); if (j < 0 || j + WIN > NS || nY >= S * 18) continue; const long f = (long)floor(m / 20.0); const int ns = (int)(m - 20 * f);
            const int sib = ns / 2 == 5 && ((C.sfn + f - C.n0) & 1) == odd, pil = l == 0 || l == 4 || (l == 1 && C.np == 4); if (!pil && !(all && sib)) continue;
            float xr[WIN], xi[WIN]; for (int q = 0; q < WIN; q++) { const cf a = Zs[i][j + q] * (cf)cexp(I * fmod(w * (j + q), 2 * M_PI)); xr[q] = crealf(a); xi[q] = cimagf(a); }
            for (int k = 0; k < C.n; k++) { const float *e = (const float *)(E + (size_t)k * WIN); float re = 0, im = 0; for (int q = 0; q < WIN; q++) { re += xr[q] * e[2 * q] - xi[q] * e[2 * q + 1]; im += xr[q] * e[2 * q + 1] + xi[q] * e[2 * q]; } Yg[nY][k] = CMPLXF(re, im) * (cf)cexp(-2 * M_PI * I * KC2(k) * 0.015 * (j / 16.0 - u)) / sqrtf(WIN); }
            ROW(i, f, ns, l) = nY; Rw[nY++] = (srow){i, (int)f, ns, l}; } }
}
/* pilots of port p, comb q (0, 1), snapshot i, summed over the symbols of the snapshot */
static cf (*Hp)[2][MAXS][200]; static float (*Np)[2][MAXS]; static int Kp[4][2];
static void pilots(void) {
    if (!Hp) Hp = xa(4 * sizeof *Hp), Np = xa(4 * sizeof *Np); memset(Hp, 0, 4 * sizeof *Hp); memset(Np, 0, 4 * sizeof *Np); static cf RS[4][20][2][200]; const int P = 2 * C.rb;
    for (int p = 0; p < C.np; p++) for (int ns = 0; ns < 20; ns++) for (int q = 0; q < (p < 2 ? 2 : 1); q++) { const int l = p < 2 ? 4 * q : 1; uint8_t c[440]; gold(1024u * (7 * (ns + 1) + l + 1) * (2 * C.id + 1) + 2 * C.id + 1, 440, c); for (int m = 0; m < P; m++) RS[p][ns][q][m] = CMPLXF(1 - 2 * c[2 * (m + 110 - C.rb)], 1 - 2 * c[2 * (m + 110 - C.rb) + 1]) * (float)M_SQRT1_2; }
    for (int p = 0; p < C.np; p++) for (int q = 0; q < 2; q++) Kp[p][q] = ((p == 0 ? 3 * q : p == 1 ? 3 - 3 * q : p == 2 ? 3 * q : 3 + 3 * q) + C.id) % 6;
    for (int r = 0; r < nY; r++) for (int p = 0; p < C.np; p++) { const srow *s = &Rw[r]; if (p < 2 ? s->l != 0 && s->l != 4 : s->l != 1) continue; const int q = p < 2 ? s->l == 4 : s->ns % 2; const cf *g = RS[p][s->ns][p < 2 ? q : 0]; for (int m = 0; m < P; m++) Hp[p][q][s->i][m] += Yg[r][Kp[p][q] + 6 * m] * conjf(g[m]); Np[p][q][s->i]++; }
}
static double drift(void) {                                        /* the delay of the reference signals moves with the clock error: remaining error in ppm */
    enum { NT = 160 }; static float P[MAXS][NT]; memset(P, 0, sizeof P); double m = 0; for (int p = 0; p < (C.np < 2 ? 1 : 2); p++) for (int q = 0; q < 2; q++) for (int g = 0; g < NT; g++) { cf w[200]; for (int k = 0; k < 2 * C.rb; k++) w[k] = cexp(2 * M_PI * I * fmod(k * 0.09 * (g * 0.05 - 3), 1.0)); for (int i = 0; i < S; i++) { cf a = 0; for (int k = 0; k < 2 * C.rb; k++) a += Hp[p][q][i][k] * w[k]; P[i][g] += n2(a); m += n2(a); } }
    m /= (double)S * NT; double be = -1, bd = 0; for (int d = -40; d <= 40; d++) { double Q[NT] = {0}; for (int i = 0; i < S; i++) { const double s = 0.01 * d * ((us[i] - us[S - 1] / 2) * 1e-6) / 0.05; for (int g = 0; g < NT; g++) { const double x = g + s; const int j = (int)floor(x); Q[g] += j < 0 || j + 1 >= NT ? m : P[i][j] + (x - j) * (P[i][j + 1] - P[i][j]); } } for (int g = 0; g < NT; g++) if (Q[g] > be) be = Q[g], bd = 0.01 * d; } return bd;
}
static void csolve(double complex *A, double complex *b, int n) { for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) { const double complex q = A[n * j + i] / A[n * i + i]; for (int k = i; k < n; k++) A[n * j + k] -= q * A[n * i + k]; b[j] -= q * b[i]; } for (int i = n - 1; i >= 0; i--) { for (int k = i + 1; k < n; k++) b[i] -= A[n * i + k] * b[k]; b[i] /= A[n * i + i]; } }
/* The shape of the channel is stable over many snapshots, only a common phase is new in each one. So: delay taps by least squares, weighted by the measured delay profile, averaged over neighbours (e-fold MEM snapshots) after removing the phase. */
static void channel(double mem) {
    static double complex A[4][MAXS][MAXT], T[4][MAXS][MAXT], G0[4][2][MAXT * MAXT]; static double complex Gm[MAXT * MAXT]; const double st = 0.8e6 / (C.n * 15e3); int nt = (int)ceil(2.2 / st); if (nt > MAXT) nt = MAXT; cf *B = xa((size_t)C.n * nt * sizeof *B); for (int k = 0; k < C.n; k++) for (int t = 0; t < nt; t++) B[k * nt + t] = cexp(-2 * M_PI * I * fmod(KC2(k) * 0.015 * (t * st - 1.0), 1.0));
    memset(A, 0, sizeof A); memset(G0, 0, sizeof G0); for (int p = 0; p < C.np; p++) for (int q = 0; q < 2; q++) for (int m = 0; m < 2 * C.rb; m++) { const cf *b = B + (size_t)(Kp[p][q] + 6 * m) * nt; for (int t = 0; t < nt; t++) { for (int v = 0; v < nt; v++) G0[p][q][t * nt + v] += conjf(b[t]) * b[v]; for (int i = 0; i < S; i++) A[p][i][t] += Hp[p][q][i][m] * conjf(b[t]); } }
    double pw[MAXT]; for (int t = 0; t < nt; t++) pw[t] = 1 / 3.0; static double complex ph[MAXS], v[MAXS], Q[MAXS][MAXS]; const double me = fmax(mem, 6);
    for (int rnd = 0; rnd < 4; rnd++) {
        for (int p = 0; p < C.np; p++) for (int i = 0; i < S; i++) { for (int k = 0; k < nt * nt; k++) Gm[k] = Np[p][0][i] * G0[p][0][k] + Np[p][1][i] * G0[p][1][k]; for (int t = 0; t < nt; t++) Gm[t * nt + t] += 1 / pw[t], T[p][i][t] = A[p][i][t]; csolve(Gm, T[p][i], nt); }
        for (int a = 0; a < S; a++) for (int b = 0; b < S; b++) { double complex s = 0; for (int p = 0; p < C.np; p++) for (int t = 0; t < nt; t++) s += conj(A[p][a][t]) * T[p][b][t]; Q[a][b] = s; }
        for (int a = 0; a < S; a++) for (int b = 0; b <= a; b++) { const double complex s = (Q[a][b] + conj(Q[b][a])) / 2; Q[a][b] = s; Q[b][a] = conj(s); }
        if (!rnd) for (int a = 0; a < S; a++) { double complex s = 0; for (int b = 0; b < a; b++) s += Q[a][b] * ph[b] * exp((b - a) / mem); ph[a] = cabs(s) > 0 ? s / cabs(s) : 1; }
        for (int it = 0; it < 60; it++) { for (int a = 0; a < S; a++) { double complex s = 0; for (int b = 0; b < S; b++) if (b != a) s += Q[a][b] * ph[b] * exp(-abs(a - b) / me); v[a] = cabs(s) > 0 ? s / cabs(s) : 1; } memcpy(ph, v, sizeof ph); }
        double e[MAXT] = {0}; for (int p = 0; p < C.np; p++) for (int i = 0; i < S; i++) { double n0 = 0, n1 = 0; memset(T[p][i], 0, sizeof T[p][i]); for (int j = 0; j < S; j++) { const double w = exp(-abs(i - j) / mem); if (w < 1e-6) continue; n0 += w * Np[p][0][j]; n1 += w * Np[p][1][j]; for (int t = 0; t < nt; t++) T[p][i][t] += w * A[p][j][t] * ph[j]; } for (int k = 0; k < nt * nt; k++) Gm[k] = n0 * G0[p][0][k] + n1 * G0[p][1][k]; for (int t = 0; t < nt; t++) Gm[t * nt + t] += 1 / pw[t]; csolve(Gm, T[p][i], nt); for (int t = 0; t < nt; t++) e[t] += creal(T[p][i][t] * conj(T[p][i][t])) / (S * C.np); }
        for (int t = 0; t < nt; t++) pw[t] = fmax(e[t], 1e-5);
        for (int i = 0; i < S; i++) { double complex s = 0; for (int p = 0; p < C.np; p++) for (int t = 0; t < nt; t++) s += conj(A[p][i][t]) * T[p][i][t]; ph[i] = cabs(s) > 0 ? s / cabs(s) : 1; }
    }
    if (!Hc) Hc = xa(4 * sizeof *Hc); for (int p = 0; p < C.np; p++) for (int i = 0; i < S; i++) { cf t[MAXT]; for (int k = 0; k < nt; k++) t[k] = T[p][i][k] * conj(ph[i]); for (int k = 0; k < C.n; k++) { cf h = 0; for (int q = 0; q < nt; q++) h += B[k * nt + q] * t[q]; Hc[p][i][k] = h; } }
    free(B);
}
static void pair(int r, int i, int k0, int k1, int alt, float *o) {   /* two carriers, transmit diversity of TS 36.211 6.3.4.3; four soft values, positive = 0 */
    const cf y0 = Yg[r][k0], y1 = Yg[r][k1]; cf x0, x1; if (C.np == 1) x0 = y0 * conjf(Hc[0][i][k0]), x1 = y1 * conjf(Hc[0][i][k1]); else { const int a = C.np == 4 && alt, b = C.np == 4 ? 2 + a : 1; const cf ha = (Hc[a][i][k0] + Hc[a][i][k1]) / 2, hb = (Hc[b][i][k0] + Hc[b][i][k1]) / 2; x0 = conjf(ha) * y0 + hb * conjf(y1); x1 = conjf(ha) * y1 - hb * conjf(y0); }
    o[0] = crealf(x0) * 2 * (float)M_SQRT2; o[1] = cimagf(x0) * 2 * (float)M_SQRT2; o[2] = crealf(x1) * 2 * (float)M_SQRT2; o[3] = cimagf(x1) * 2 * (float)M_SQRT2;
}

/* control channel */
static const uint8_t PC[32] = {1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31, 0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30}; static const int RVK[4] = {0, 2, 3, 1};
static int regs(int cfi, int *of) {                                /* REGs of the PDCCH in the order of its quadruplets: 1200 * symbol + first carrier */
    static int ord[1000], z[1100]; uint8_t used[200] = {0}; int fr[200], nf = 0, N = 0, m = 0; for (int i = 0; i < 4; i++) used[(C.id % (2 * C.rb) + i * C.rb / 2) % (2 * C.rb)] = 1; for (int k = 0; k < 2 * C.rb; k++) if (!used[k]) fr[nf++] = k;
    static const int NG[4] = {1, 3, 6, 12}; const int g = (NG[C.h & 3] * C.rb + 47) / 48; for (int a = 0; a < g; a++) for (int i = 0; i < 3; i++) used[fr[(C.id + a + i * nf / 3) % nf]] = 1;
    for (int k = 0; k < C.n; k++) for (int l = 0; l < cfi; l++) if (k % (l == 0 || (l == 1 && C.np == 4) ? 6 : 4) == 0 && (l || !used[k / 6])) ord[N++] = 1200 * l + k;
    const int R = (N + 31) / 32; for (int c = 0; c < 32; c++) for (int q = 0; q < R; q++) { const int i = 32 * q + PC[c] - (32 * R - N); if (i >= 0) z[m++] = i; } for (int i = 0; i < N; i++) of[z[(i + C.id) % N]] = ord[i]; return N;
}
static int pdcch(int i, int f, int cfi, float *a) {                /* first 16 CCEs, 72 soft values each */
    int of[1000]; const int N = regs(cfi, of), nq = N / 9 * 9 < 144 ? N / 9 * 9 : 144; static uint8_t sc[1152]; gold(5 << 9 | (C.id + env("IDOFF", 0)) % 504, 1152, sc); memset(a, 0, 1152 * sizeof *a); int any = 0;
    for (int q = 0; q < nq; q++) { const int l = of[q] / 1200, k0 = of[q] % 1200, r = ROW(i, f, 10, l), six = l == 0 || (l == 1 && C.np == 4); if (r < 0) continue; any = 1; int k[4], n = 0; for (int c = 0; n < 4; c++) if (!six || (k0 + c) % 3 != C.id % 3) k[n++] = k0 + c; pair(r, i, k[0], k[1], 0, a + 8 * q); pair(r, i, k[2], k[3], 1, a + 8 * q + 4); }
    for (int q = 0; q < 1152; q++) if (sc[q]) a[q] = -a[q]; return any;
}
static void encode(const uint8_t *b, int n, uint16_t mask, uint8_t *o) { static const int G[3] = {0133, 0171, 0165}; uint8_t c[64]; memcpy(c, b, n); const uint32_t r = crc(b, n, 0x1021, 16) ^ mask; for (int i = 0; i < 16; i++) c[n + i] = r >> (15 - i) & 1; const int K = n + 16; for (int i = 0; i < K; i++) { int g = 0; for (int q = 0; q < 7; q++) g |= c[(i - q + K) % K] << (6 - q); for (int j = 0; j < 3; j++) o[3 * i + j] = __builtin_parity(g & G[j]); } }
static int bitsfor(int n) { int b = 0; while ((1 << b) < n) b++; return b; }
static int size1a(void) { int a = 15 + bitsfor(C.rb * (C.rb + 1) / 2); static const int A[10] = {12, 14, 16, 20, 24, 26, 32, 40, 44, 56}; for (int i = 0; i < 10; i++) if (a == A[i]) return a + 1; return a; }
static void put(uint8_t *b, int at, int n, int v) { for (int i = 0; i < n; i++) b[at + i] = v >> (n - 1 - i) & 1; }
static int rivof(int L, int s, int N) { return L - 1 <= N / 2 ? N * (L - 1) + s : N * (N - L + 1) + N - 1 - s; }
static const int T2[23] = {32, 56, 72, 104, 120, 144, 176, 224, 256, 296, 328, 376, 440, 488, 552, 600, 632, 696, 776, 840, 904, 1000, 1064}, T3[18] = {56, 88, 144, 176, 208, 224, 256, 328, 392, 456, 504, 584, 680, 744, 840, 904, 968, 1064}, TC[24] = {40, 56, 72, 120, 136, 144, 176, 208, 224, 256, 280, 296, 328, 336, 392, 488, 552, 600, 632, 696, 776, 840, 904, 1000};
static const int QPP[][3] = {{80, 11, 20}, {96, 11, 24}, {128, 15, 32}, {144, 17, 108}, {160, 21, 120}, {168, 101, 84}, {200, 13, 50}, {232, 85, 58}, {248, 33, 62}, {280, 103, 210}, {304, 37, 76}, {320, 21, 120}, {352, 21, 44}, {360, 133, 90}, {400, 151, 40}, {416, 25, 52}, {464, 247, 58}, {480, 89, 180}, {512, 31, 64}, {528, 17, 66}, {576, 65, 96}, {608, 37, 76}, {624, 41, 234}, {656, 185, 82}, {704, 155, 44}, {720, 79, 120}, {768, 217, 48}, {800, 17, 80}, {864, 17, 48}, {928, 15, 58}, {992, 65, 124}, {1024, 31, 64}, {1088, 171, 204}};
static const int *qpp(int K) { for (unsigned i = 0; i < sizeof QPP / sizeof *QPP; i++) if (QPP[i][0] == K) return QPP[i]; return NULL; }
static void dvrb(int gap2, int s, int L, alloc *o) {               /* distributed virtual blocks, TS 36.211 6.2.3.2 */
    const int G = gap2 ? (C.rb == 50 ? 9 : 16) : C.rb == 50 ? 27 : C.rb == 75 ? 32 : 48, P = C.rb == 50 ? 3 : 4, Ni = gap2 ? 2 * G : 2 * (G < C.rb - G ? G : C.rb - G), Rw_ = (Ni + 4 * P - 1) / (4 * P) * P, Z = 4 * Rw_ - Ni; o->n = L;
    for (int v = 0; v < L; v++) { const int n = s + v, t = n % Ni, b = Ni * (n / Ni), p1 = 2 * Rw_ * (t % 2) + t / 2, p2 = Rw_ * (t % 4) + t / 4; int e = Z && t >= Ni - Z ? p1 - Rw_ + (t % 2 ? 0 : Z / 2) : Z && t % 4 >= 2 ? p2 - Z / 2 : p2; for (int q = 0; q < 2; q++) { int w = q ? (e + Ni / 2) % Ni : e; if (w >= Ni / 2) w += G - Ni / 2; o->prb[q][v] = w + b; } }
    for (int q = 0; q < 2; q++) for (int a = 0; a < L; a++) for (int b = a + 1; b < L; b++) if (o->prb[q][b] < o->prb[q][a]) { const int x = o->prb[q][a]; o->prb[q][a] = o->prb[q][b]; o->prb[q][b] = x; }
}
static alloc Al[MAXO]; static uint8_t Pay[MAXO][64]; static int nal;    /* allocations tried for one format, and their DCI payload for MCS 0 */
static int options(int compact) {                                  /* returns the payload size */
    nal = 0; memset(Pay, 0, sizeof Pay); const int P = C.rb == 50 ? 3 : 4, rb = C.rb; if (!compact) { const int nb = size1a(), r = bitsfor(rb * (rb + 1) / 2); for (int s = 0; s < rb; s += P) for (int L = P; L <= 9 && nal < MAXO; L += P) { const int q = s + L > rb ? rb - s : L; if (q < L && q <= L - P) continue; alloc *a = &Al[nal]; a->start = s; a->len = a->n = q; for (int k = 0; k < q; k++) a->prb[0][k] = a->prb[1][k] = s + k; Pay[nal][0] = 1; put(Pay[nal], 2, r, rivof(q, s, rb)); nal++; } return nb; }
    const int G = rb == 50 ? 27 : rb == 75 ? 32 : 48, N1 = 2 * (G < rb - G ? G : rb - G) / 4, r = bitsfor(N1 * (N1 + 1) / 2); for (int g = 0; g < 2; g++) { const int G2 = rb == 50 ? 9 : 16, N = g ? rb / (2 * G2) * 2 * G2 / 4 : N1; for (int s = 0; s < N; s++) for (int L = 1; L <= 4 && s + L <= N && nal < MAXO; L++) { alloc *a = &Al[nal]; a->start = 4 * s + 1000 * g; a->len = 4 * L; dvrb(g, 4 * s, 4 * L, a); Pay[nal][0] = g; put(Pay[nal], 1, r, rivof(L, s, N)); nal++; } } return 1 + r + 5;
}
typedef struct { int i, f, k; } sub; static sub Su[MAXS]; static int nsu;
static int ratem(int n, int *ci) { const int R = (n + 31) / 32, Z = 32 * R - n; int m = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int q = 0; q < R; q++) { const int i = 32 * q + PC[c] - Z; if (i >= 0) ci[m++] = 3 * i + j; } return m; }
typedef struct { double score; int cfi, compact, L, cce, mcs, tp, nb, tbs; } hyp;
/* log likelihood of every allocation for one subframe. The code and its CRC are linear: codeword = allocation + MCS + redundancy version */
static void score(const float *a, int k, const hyp *h, float *V) { int ci[192]; const int K = h->nb + 16, n = ratem(K, ci); float d[192] = {0}; for (int e = 0; e < 72 * h->L; e++) d[ci[e % n]] += a[72 * h->cce + e]; uint8_t b[64], o[192]; const uint16_t RN = (uint16_t)env("RNTI", 0xffff); const int r = bitsfor(C.rb * (C.rb + 1) / 2);
    for (int q = 0; q < nal; q++) { memcpy(b, Pay[q], 64); if (h->compact) put(b, h->nb - 5, 5, h->mcs); else { put(b, 2 + r, 5, h->mcs); put(b, 11 + r, 2, RVK[k]); b[14 + r] = h->tp; } encode(b, h->nb, RN, o); float v = 0; for (int e = 0; e < 3 * K; e++) v += o[e] ? -d[e] : d[e]; V[q] = v / 2; } }
static hyp control(void) {                                         /* control region length, format, position and MCS that explain all subframes best */
    hyp B = {.score = -1}; static float a[MAXS][1152], V[MAXO]; for (int cfi = 1; cfi <= 3; cfi++) { int ok[MAXS] = {0}; for (int s = 0; s < nsu; s++) ok[s] = pdcch(Su[s].i, Su[s].f, cfi, a[s]);
        for (int cp = 0; cp < 2; cp++) { const int nb = options(cp); for (int L = 4; L <= 8; L += 4) for (int c = 0; c + L <= 16; c += L) { double e = 0; for (int s = 0; s < nsu; s++) if (ok[s]) for (int q = 72 * c; q < 72 * (c + L); q++) e += a[s][q] * a[s][q]; if (e <= 0) continue;
            for (int tp = 0; tp < (cp ? 1 : 2); tp++) for (int m = 0; m < (cp ? 24 : tp ? 18 : 23); m++) { hyp h = {0, cfi, cp, L, c, m, tp, nb, cp ? TC[m] : tp ? T3[m] : T2[m]}; if (!qpp(h.tbs + 24)) continue; for (int s = 0; s < nsu; s++) if (ok[s]) { score(a[s], Su[s].k, &h, V); double mx = -1e9, t = 0; for (int q = 0; q < nal; q++) mx = fmax(mx, V[q]); for (int q = 0; q < nal; q++) t += exp(V[q] - mx); h.score += mx + log(t / nal); } h.score /= sqrt(e) / 2; if (h.score > B.score) B = h; } } } }
    return B;
}
/* soft values of one subframe with one allocation, put into the three coded streams */
static void block(const sub *u, const alloc *A, const hyp *h, float *d) {
    static const uint8_t PT[32] = {0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30, 1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31}; const int D = h->tbs + 28, r = (D + 31) / 32, n = 32 * r, nd = n - D; static int w[3 * 1152], wn; static uint8_t sc[8 * 1200]; static int key = -1; const int id = (C.id + env("IDOFF", 0)) % 504; const uint32_t RN = (uint32_t)env("RNTI", 0xffff);
    if (wn != n || w[3 * 1152 - 1] != D) { for (int k = 0; k < n; k++) { const int i = PT[k / r] + 32 * (k % r), j = (i + 1) % n; w[k] = i >= nd ? i - nd : -1; w[n + 2 * k] = i >= nd ? D + i - nd : -1; w[n + 2 * k + 1] = j >= nd ? 2 * D + j - nd : -1; } wn = n; w[3 * 1152 - 1] = D; } if (key != id) gold(RN << 14 | 5 << 9 | id, sizeof sc, sc), key = id;
    memset(d, 0, 3 * D * sizeof *d); int e = 0, at = r * (24 * RVK[u->k] + 2), pr = 0; for (int s = h->cfi; s < 14; s++) { const int l = s % 7, crs = l == 0 || l == 4 || (l == 1 && C.np == 4), rw = ROW(u->i, u->f, 10 + s / 7, l); int hold = -1; for (int b = 0; b < A->n; b++) for (int k = 12 * A->prb[s / 7][b], c = 0; c < 12; c++, k++) { if (crs && (C.np > 1 ? k % 3 == C.id % 3 : k % 6 == (C.id + (l == 4 ? 3 : 0)) % 6)) continue; if ((s == 5 || s == 6) && k >= C.n / 2 - 36 && k < C.n / 2 + 36) continue; if (hold < 0) { hold = k; continue; }
        float x[4] = {0}; if (rw >= 0) pair(rw, u->i, hold, k, pr & 1, x); pr++; hold = -1; for (int q = 0; q < 4; q++, e++) { while (w[at % (3 * n)] < 0) at++; d[w[at++ % (3 * n)]] += sc[e] ? -x[q] : x[q]; } } }
}
static double lcosh(double x) { x = fabs(x); return x + log1p(exp(-2 * x)) - M_LN2; }
static int solve(const hyp *h, uint8_t *msg, double *coh, int *used) {
    if (h->tbs <= 0) return 0;
    const int K = h->tbs + 24, N = 3 * (K + 4), *q = qpp(K); if (!q) return 0; options(h->compact); float *U = xa((size_t)nsu * nal * N * sizeof *U), a[1152]; double *LP = xa((size_t)nsu * nal * sizeof *LP), R[3300], *T = R; int pick[MAXS], on[MAXS], hit = 0; float V[MAXO], d[3300]; uint8_t o[1100];
    for (int s = 0; s < nsu; s++) { on[s] = pdcch(Su[s].i, Su[s].f, h->cfi, a); if (on[s]) score(a, Su[s].k, h, V); for (int p = 0; p < nal; p++) { LP[s * nal + p] = on[s] ? V[p] : 0; block(&Su[s], &Al[p], h, U + ((size_t)s * nal + p) * N); } }
    for (int k = 0; k < 4; k++) { double e[100], b = -1e18; for (int L = 1; L < 100; L++) { e[L] = -1e18; int any = 0; double t = 0; for (int s = 0; s < nsu; s++) if (on[s] && Su[s].k == k) { double m = -1e18, z = 0; for (int p = 0; p < nal; p++) if (Al[p].len == L) m = fmax(m, LP[s * nal + p]); if (m < -1e17) break; for (int p = 0; p < nal; p++) if (Al[p].len == L) z += exp(LP[s * nal + p] - m); t += m + log(z); any = 1; } if (any) e[L] = t, b = fmax(b, t); }
        if (b > -1e17) for (int s = 0; s < nsu; s++) if (Su[s].k == k) for (int p = 0; p < nal; p++) LP[s * nal + p] += fmax(e[Al[p].len] - b, -40); }      /* a redundancy version keeps its number of blocks, only their place changes */
    for (int s = 0; s < nsu; s++) { pick[s] = 0; for (int p = 1; p < nal; p++) if (LP[s * nal + p] > LP[s * nal + pick[s]]) pick[s] = p; }
    for (int it = 0; it < 12 && !hit; it++) { int ch = 0; for (int s = 0; s < nsu; s++) { memset(R, 0, N * sizeof *R); for (int x = 0; x < nsu; x++) if (x != s && on[x]) { const float *u = U + ((size_t)x * nal + pick[x]) * N; for (int k = 0; k < N; k++) R[k] += u[k]; } double b = -1e18; int bp = 0; for (int p = 0; p < nal; p++) { const float *u = U + ((size_t)s * nal + p) * N; double g = LP[s * nal + p]; for (int k = 0; k < N; k++) if (u[k] != 0) g += lcosh((u[k] + R[k]) / 2) - lcosh(u[k] / 2) - lcosh(R[k] / 2); if (g > b) b = g, bp = p; } ch += bp != pick[s] || !on[s]; pick[s] = bp; on[s] = 1; }
        double num = 0, den = 0; for (int k = 0; k < N; k++) { double s1 = 0, s2 = 0, s4 = 0; for (int s = 0; s < nsu; s++) { const double u = U[((size_t)s * nal + pick[s]) * N + k]; s1 += u; s2 += u * u; s4 += u * u * u * u; } T[k] = s1; num += (s1 * s1 - s2) / 2; den += (s2 * s2 - s4) / 2; } *coh = num / sqrt(den + 1e-9);
        for (int g = 0; g < 3 && !hit; g++) { static const float SC[3] = {0.5f, 0.7f, 1}; for (int k = 0; k < N; k++) d[k] = T[k] * SC[g]; attempts++; if (turbo(d, K, q[1], q[2], 12, o)) hit = 1; } if (!ch) break; }
    for (int i = 0; hit && i < h->tbs / 8; i++) { msg[i] = 0; for (int k = 0; k < 8; k++) msg[i] = msg[i] << 1 | o[8 * i + k]; } *used = 0; for (int s = 0; s < nsu; s++) *used += LP[s * nal + pick[s]] > -30; if (getenv("DBG")) { fprintf(stderr, "  cfi %d %s L%d cce%d TBS %d score %.1f coherence %.1f %s:", h->cfi, h->compact ? "1C" : "1A", h->L, h->cce, h->tbs, h->score, *coh, hit ? "PASS" : "none"); for (int s = 0; s < nsu; s++) fprintf(stderr, " %d/%d:%d+%d", Su[s].i, Su[s].k, Al[pick[s]].start, Al[pick[s]].len); fprintf(stderr, "\n"); }
    free(U); free(LP); return hit;
}
static unsigned get(const uint8_t *m, int *p, int n, int nb) { unsigned v = 0; while (n--) { const int idx = *p >> 3; v = v << 1 | (idx < nb ? (m[idx] >> (7 - (*p & 7)) & 1) : 0); ++*p; } return v; }
static void report(const uint8_t *m, int n) {                      /* start of SystemInformationBlockType1, TS 36.331; the full parse is in sib1_check.py */
    int p = 0; if (n < 7 || get(m, &p, 2, n) != 1) { printf(",\"sib1\":\"other message\""); return; } p += 3; const int csg = get(m, &p, 1, n), np = get(m, &p, 3, n) + 1; (void)csg; int mcc = 0; printf(",\"plmns\":["); for (int i = 0; i < np && p < 8 * n; i++) { if (get(m, &p, 1, n)) { mcc = 0; for (int k = 0; k < 3; k++) mcc = 10 * mcc + get(m, &p, 4, n); } const int d = 2 + get(m, &p, 1, n); int mnc = 0; for (int k = 0; k < d; k++) mnc = 10 * mnc + get(m, &p, 4, n); p++; printf("%s\"%03d-%0*d\"", i ? "," : "", mcc, d, mnc); }
    const unsigned tac = get(m, &p, 16, n), ci = get(m, &p, 28, n); printf("],\"tac\":%u,\"cell_id_hex\":\"0x%07x\",\"enb_id\":%u,\"raw_hex\":\"", tac, ci, ci >> 8); for (int i = 0; i < n; i++) printf("%02x", m[i]); printf("\"");
}
static void sib1(int lo, double fc, int id, int np, int h, double fr, double ppm, int sfn, long n0) {
    static const int RB[6] = {6, 15, 25, 50, 75, 100}; C.id = id; C.np = np; C.rb = RB[h >> 3]; C.n = 12 * C.rb; C.h = h; C.fc = fc; C.fr = fr; C.ppm = ppm; C.sfn = sfn; C.n0 = n0; if (C.rb < 50 || h & 4) { printf(",\"sib1\":\"not supported: %s\"", h & 4 ? "extended PHICH" : "bandwidth below 10 MHz"); return; }
    if (getenv("SHUFFLE")) { uint32_t s = env("SHUFFLE", 1); for (int i = S - 1; i > 0; i--) { s = s * 1664525u + 1013904223u; const int j = (s >> 8) % (i + 1); uint8_t t[NS]; memcpy(t, raw + (size_t)i * NS, NS); memcpy(raw + (size_t)i * NS, raw + (size_t)j * NS, NS); memcpy(raw + (size_t)j * NS, t, NS); } }
    flatten(); demod(lo, 0); pilots(); const double d = drift(); C.ppm += d; C.fr -= us[S - 1] * 0.5e-6 * d; demod(lo, 1); pilots();
    nsu = 0; int full = 0, sy = 0, seen = 0; for (int i = 0; i < S; i++) for (int f = 0; f < 4; f++) { int c = 0, fv = 0; for (int s = 0; s < 14; s++) { const int r = Ix[(i * 4 + f) * 140 + 70 + s]; if (r >= 0 && ((C.sfn + Rw[r].f - C.n0) & 1) == env("ODD", 0)) c++, fv = Rw[r].f; } if (c && env("HALF", -1) >= 0 && seen++ % 2 != env("HALF", -1)) c = 0; if (c && nsu < MAXS) { Su[nsu++] = (sub){i, fv, (int)((((C.sfn + fv - C.n0) % 1024 + 1024) % 1024) / 2 % 4)}; full += c == 14; sy += c; } }
    printf(",\"board_s\":%.6f,\"frame_clock_s\":%.6f", board0, (C.sfn - C.n0) * 0.01 - C.fr * 1e-6); printf(",\"clock_ppm\":%.2f,\"sib1_subframes_touched\":%d,\"complete\":%d,\"equivalent\":%.1f", C.ppm, nsu, full, sy / 14.0); if (nsu < 3) { printf(",\"raw_hex\":null"); return; }
    uint8_t m[140] = {0}; int hit = 0, used = 0; double coh = 0; hyp H = {0}; const int a0 = attempts; static const double MEM[4] = {4, 2, 8, 3}; for (int k = 0; k < 4 && !hit; k++) { channel(MEM[k]); H = control(); if (H.tbs > 0) hit = solve(&H, m, &coh, &used); }
    printf(",\"control_symbols\":%d,\"dci\":\"%s\",\"dci_sigma\":%.1f,\"tbs\":%d,\"coherence_sigma\":%.1f,\"crc_attempts\":%d", H.cfi, H.compact ? "1C" : "1A", H.score, H.tbs, coh, attempts - a0); if (hit) report(m, H.tbs / 8); else printf(",\"raw_hex\":null");
}
int main(int c, char **v) { if (c != 4) die("usage: tower_sib1 CAPTURE LO_MHZ PPM"); const int lo = atoi(v[2]); load(v[1], lo); lte(lo, atof(v[3])); return 0; }
