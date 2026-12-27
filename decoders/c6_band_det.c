/* c6_band_det.c: what else the ESP32-C6 hears besides the 1992.5 MHz satellites. Receive only, public broadcast signals only. Pure C, one thread.
 *   c6_band_det lte CAPTURE LO_MHZ PPM    terrestrial LTE cells on every 100 kHz raster position within 6.9 MHz of the tuning: PSS, SSS, cell ID, reference signals of
 *                                         ports 0 to 3, MIB with 1, 2 or 4 antenna ports (TS 36.211, 36.212). No SIB1, so no network name.
 *   c6_band_det ble CAPTURE LO_MHZ CH     Bluetooth LE advertising packets that pass CRC-24, counted by type. Maker and service numbers are counted; addresses and other contents are never stored or printed.
 * CAPTURE: FSB1 snapshots of observatory/receiver.py (16 MS/s, 16380 samples of 4 bits). One JSON object on stdout.
 * build: gcc -O3 -std=gnu11 -march=native -ffast-math -o c6_band_det c6_band_det.c ltedec.c -lm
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
static void die(const char *s) { fprintf(stderr, "c6_band_det: %s\n", s); exit(1); }
static void *xa(size_t n) { void *p = calloc(1, n); if (!p) die("memory"); return p; }
typedef struct { int n, nf, f[16]; cf *w; float sg; } plan;
static plan *mk(int n, int sg) { plan *p = xa(sizeof *p); p->n = n; p->sg = sg; int m = n; while (m % 4 == 0) { p->f[p->nf++] = 4; m /= 4; } for (int r = 2; r <= 5; r++) while (m % r == 0) { p->f[p->nf++] = r; m /= r; } if (m != 1) die("size"); p->w = xa(n * sizeof(cf)); for (int i = 0; i < n; i++) p->w[i] = cexp(sg * 2 * M_PI * I * i / n); return p; }
static void rec(const plan *p, const cf *x, cf *y, int s, int k) {
    if (k == p->nf) { *y = *x; return; }
    const int r = p->f[k], n = p->n / s, m = n / r; for (int q = 0; q < r; q++) rec(p, x + q * s, y + q * m, s * r, k + 1);
    const cf *w = p->w; const int N = p->n;
    if (r == 4) for (int i = 0; i < m; i++) { const cf a = y[i], b = y[i + m] * w[i * s], c = y[i + 2 * m] * w[2 * i * s], d = y[i + 3 * m] * w[3 * i * s], e = a + c, f = a - c, g = b + d, h0 = b - d, h = p->sg * CMPLXF(-cimagf(h0), crealf(h0)); y[i] = e + g; y[i + m] = f + h; y[i + 2 * m] = e - g; y[i + 3 * m] = f - h; }
    else if (r == 2) for (int i = 0; i < m; i++) { const cf a = y[i], b = y[i + m] * w[i * s]; y[i] = a + b; y[i + m] = a - b; }
    else for (int i = 0; i < m; i++) { cf t[5]; for (int q = 0; q < r; q++) t[q] = y[i + q * m] * w[(long)q * i * s % N]; for (int o = 0; o < r; o++) { cf a = t[0]; for (int q = 1; q < r; q++) a += t[q] * w[(o * q % r) * (N / r)]; y[i + o * m] = a; } }
}
static void fft(const plan *p, const cf *x, cf *y) { rec(p, x, y, 1, 0); }
static int cmpf(const void *a, const void *b) { const float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }
static float n2(cf a) { return crealf(a) * crealf(a) + cimagf(a) * cimagf(a); }

typedef struct __attribute__((packed)) { uint32_t magic, seq; uint64_t t0, us; uint32_t dur, slot; uint16_t n, mhz; uint8_t rate, fmt, shift, gain; int16_t dci, dcq; uint32_t clip, bytes; } hdr;
static int S, gain; static uint8_t *raw; static double us[MAXS];
static void load(const char *p, int lo) {
    FILE *f = fopen(p, "rb"); if (!f) die("open"); uint8_t h[5]; static uint8_t b[1 << 17]; uint32_t n; raw = xa((size_t)MAXS * NS);
    while (S < MAXS && fread(h, 1, 5, f) == 5) { memcpy(&n, h + 1, 4); if (n > sizeof b || fread(b, 1, n, f) != n) break; if (h[0] != 'F') continue; if (n < 8 + sizeof(hdr) + NS) break; hdr g; memcpy(&g, b + 8, sizeof g); if (g.mhz != lo || g.n != NS || g.fmt != 4 || g.rate != 6) die("not a 16 MS/s capture at this LO"); us[S] = g.t0 / 160.0; gain = g.gain; memcpy(raw + (size_t)S++ * NS, b + 8 + sizeof g, NS); }
    fclose(f); if (S < 20) die("fewer than 20 snapshots"); for (int i = S - 1; i >= 0; i--) us[i] -= us[0];
}
static void samples(int i, cf *z) { const uint8_t *q = raw + (size_t)i * NS; cf m = 0; for (int k = 0; k < NS; k++) { z[k] = CMPLXF((float)((q[k] & 15) ^ 8) - 8, 8 - (float)((q[k] >> 4) ^ 8)); m += z[k]; } m /= NS; for (int k = 0; k < NS; k++) z[k] -= m; }

/* ---- LTE ---- */
void gold(uint32_t cinit, int n, uint8_t *c);                                                             /* ltedec.c */
static cf (*X)[NF], ZC[3][62]; static float SS[2][168][3][62]; static plan *PF, *PB, *P1; static const int ROOT[3] = {25, 29, 34}; static cf W[3][M];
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
        const long m = COUNT(i, a, 1e4, fr + 500); if (!looks++) n0 = m; for (int k = 0; k < 480; k++) E += v[k] * v[k]; for (int j = 0; j < 4; j++) { memset(w[n], 0, sizeof w[n]); for (int k = 0; k < 480; k++) w[n][RM[480 * j + k]] += v[k] * sg[480 * j + k]; nn[n++] = 4 * (m - n0) + j; } }
    mres R = {-9, -9, 0, 0, looks}; if (!looks || E <= 0) return R; const float en = 1 / sqrt(E);
    for (int s = 0; s < 1024; s++) { float a[120] = {0}; for (int e = 0; e < n; e++) { const int j = nn[e] & 3, f = (int)(((s + (nn[e] >> 2)) % 1024 + 1024) % 1024); if (f % 4 != j) continue; const float *c = CS[f >> 2]; for (int k = 0; k < 120; k++) a[k] += w[e][k] * c[k]; } for (int h = 0; h < 48; h++) { float z = 0; for (int k = 0; k < 120; k++) z += a[k] * CH[pi][h][k]; z *= en; if (z > R.s) R.next = R.s, R.s = z, R.h = h, R.sfn = s; else if (z > R.next) R.next = z; } }
    return R;
}
static int nout;
static int decode(int lo, double fc, int r, double ppm0) {
    const int fb = (int)lrint((fc - lo) * 1e3); static cf Y[MAXS][M]; for (int i = 0; i < S; i++) { cf t[M]; for (int k = 0; k < M; k++) t[k] = X[i][((fb + (k < M / 2 ? k : k - M)) % NF + NF) % NF]; fft(PB, t, zb[i]); for (int k = 0; k < M; k++) zb[i][k] /= sqrtf(NF); }
    double z = -9, ppm = ppm0, ph = 0; for (int q = -6; q <= 6; q++) { const double p = ppm0 + 0.1 * q, f = -p * fc; for (int i = 0; i < S; i++) { cf t[M]; for (int k = 0; k < M; k++) t[k] = zb[i][k] * cexpf(-2 * (float)M_PI * I * (float)(f * k / 1.92e6)); fft(P1, t, Y[i]); } double h; const double e = foldmax((const cf (*)[M])Y, r, p, &h); if (e > z) z = e, ppm = p, ph = h; }
    fo = -ppm * fc; for (int i = 0; i < S; i++) t0[i] = us[i] / (1 + ppm * 1e-6); double be = -1, bd = 0; for (int d = -15; d <= 15; d++) { double e = 0; EACH(i, a, 5e3, ph + 0.1 * d) { cf g[72]; if (!sym(i, a, g)) continue; cf h = 0; for (int k = 0; k < 62; k++) h += g[k + 5] * conjf(ZC[r][k]); e += n2(h); } if (e > be) be = e, bd = 0.1 * d; } ph += bd;
    static double Q[2][168]; memset(Q, 0, sizeof Q); double v = 0; EACH(i, a, 5e3, ph) { cf g[72], s[72]; if (!sym(i, a, g) || !sym(i, a - OFF(6) + OFF(5), s)) continue; cf h = 0; for (int k = 0; k < 62; k++) h += g[k + 5] * conjf(ZC[r][k]); h /= 62; float w[62]; for (int k = 0; k < 62; k++) w[k] = crealf(conjf(h) * s[k + 5]), v += w[k] * w[k]; const int hh = COUNT(i, a, 5e3, ph) & 1; for (int hf = 0; hf < 2; hf++) for (int n = 0; n < 168; n++) { const float *c = SS[hh ^ hf][n][r]; float e = 0; for (int k = 0; k < 62; k++) e += c[k] * w[k]; Q[hf][n] += e; } }
    if (v <= 0) return 0; double s1 = -99, s2 = -99; int hf = 0, n1 = 0; for (int a = 0; a < 2; a++) for (int n = 0; n < 168; n++) { const double q = Q[a][n] / sqrt(v); if (q > s1) s2 = s1, s1 = q, hf = a, n1 = n; else if (q > s2) s2 = q; } const int id = 3 * n1 + r; const double fr = ph - OFF(6) + (hf ? 5e3 : 0);
    double snr, c[4], ctl = 0; for (int p = 0; p < 4; p++) c[p] = crsz(id, fr, p, p ? NULL : &snr); for (int k = 1; k <= 3; k++) ctl = fmax(ctl, crsz((id + 7 * k) % 504, fr, 0, NULL)); mres b = {-9, -9, 0, 0, 0}; int bp = 0; for (int p = 0; p < 3; p++) { const mres m = mib(id, fr, p); if (m.s > b.s) b = m, bp = p; }
    const mres wrong = mib((id + 3) % 504, fr, bp); const int mibok = b.s >= 8 && b.s >= 1.4 * fmax(b.next, wrong.s) && s1 >= 1.3 * s2, syncok = s1 >= 6 && s1 >= 1.35 * s2 && c[0] >= 6 && c[0] >= 3 * fmax(1, ctl); if (getenv("DBG")) fprintf(stderr, "%.1f r%d pss %.1f ppm %.1f pci %d sss %.1f/%.1f crs %.1f %.1f %.1f %.1f ctl %.1f mib %.1f/%.1f/%.1f p%d\n", fc, r, z, ppm, id, s1, s2, c[0], c[1], c[2], c[3], ctl, b.s, b.next, wrong.s, 1 << bp); if (!mibok && !syncok) return 0;
    static const int RB[8] = {6, 15, 25, 50, 75, 100, 0, 0}; static const float BW[8] = {1.4, 3, 5, 10, 15, 20, 0, 0}; if (mibok && b.h >> 3 > 5) return 0;
    printf("%s{\"fc_mhz\":%.1f,\"pci\":%d,\"tier\":\"%s\",\"pss_sigma\":%.1f,\"sss_sigma\":%.1f,\"sss_next\":%.1f,\"crs_z\":[%.1f,%.1f,%.1f,%.1f],\"crs_wrong_id\":%.1f,\"snr_db\":%.1f,\"mib_sigma\":%.1f,\"mib_next\":%.1f,\"mib_wrong_id\":%.1f,\"looks\":%d,\"clock_ppm\":%.1f", nout++ ? "," : "", fc, id, mibok ? "MIB" : "SYNC", z, s1, s2, c[0], c[1], c[2], c[3], ctl, snr, b.s, b.next, wrong.s, b.looks, ppm);
    if (mibok) printf(",\"ports\":%d,\"rb\":%d,\"bw_mhz\":%g,\"frame_number\":%d}", 1 << bp, RB[b.h >> 3], BW[b.h >> 3], b.sfn); else printf(",\"ports\":null,\"rb\":null,\"bw_mhz\":null,\"frame_number\":null}"); return 1;
}
typedef struct { double z, fc; int r; } cand; static int cc(const void *a, const void *b) { const double x = ((const cand *)a)->z, y = ((const cand *)b)->z; return (x < y) - (x > y); }
static void lte(int lo, double ppm) {
    PF = mk(NF, -1); PB = mk(M, 1); P1 = xa(2 * sizeof(plan)); { plan *a = mk(M, -1), *b = mk(128, -1); P1[0] = *a; P1[1] = *b; free(a); free(b); } seqs(); mibtab(); prep(); static cand C[139 * 3]; int n = 0; static cf Y[MAXS][M];
    for (int q = -69; q <= 69; q++) { const double fc = lo + 0.1 * q; const int fb = (int)lrint(100 * q - ppm * fc * 1e-3); for (int i = 0; i < S; i++) for (int k = 0; k < M; k++) Y[i][k] = X[i][((fb + (k < M / 2 ? k : k - M)) % NF + NF) % NF]; for (int r = 0; r < 3; r++) { double h; C[n].z = foldmax((const cf (*)[M])Y, r, ppm, &h); C[n].fc = fc; C[n++].r = r; } }
    qsort(C, n, sizeof(cand), cc); printf("{\"mode\":\"lte\",\"lo_mhz\":%d,\"gain\":%d,\"snapshots\":%d,\"span_s\":%.2f,\"pss_median\":%.1f,\"pss_top\":[", lo, gain, S, us[S - 1] * 1e-6, C[n / 2].z); for (int i = 0; i < 5; i++) printf("%s[%.1f,%.1f]", i ? "," : "", C[i].fc, C[i].z); printf("],\"cells\":[");
    cand D[8]; int nd = 0; for (int i = 0; i < n && nd < 8 && C[i].z >= 9; i++) { int dup = 0; for (int j = 0; j < nd; j++) dup |= D[j].r == C[i].r && fabs(D[j].fc - C[i].fc) < 0.55; if (!dup) { D[nd++] = C[i]; decode(lo, C[i].fc, C[i].r, ppm); } } printf("],\"candidates\":%d}\n", nd);
}

/* ---- Bluetooth LE advertising: 1 Mbit/s GFSK, access address 0x8E89BED6 ---- */
typedef struct { int id, n; } tally; static tally CO[64], SV[64]; static void add(tally *t, int id) { for (int i = 0; i < 64; i++) if (!t[i].n || t[i].id == id) { t[i].id = id; t[i].n++; return; } }
static void show(const char *name, const tally *t) { printf(",\"%s\":[", name); for (int i = 0; i < 64 && t[i].n; i++) printf("%s[\"%04X\",%d]", i ? "," : "", t[i].id, t[i].n); printf("]"); }
/* maker numbers (type 0xFF) and 16-bit service numbers (2, 3, 0x16) in the data behind the 6 address bytes; nothing else is looked at or kept */
static void makers(const uint8_t *p, int n) { for (int j = 0; j + 1 < n && p[j] && j + p[j] < n; j += 1 + p[j]) { const int k = p[j] - 1, t = p[j + 1]; const uint8_t *x = p + j + 2; if (t == 0xFF && k >= 2) add(CO, x[0] | x[1] << 8); else if (t == 0x16 && k >= 2) add(SV, x[0] | x[1] << 8); else if (t == 2 || t == 3) for (int i = 0; i + 1 < k; i += 2) add(SV, x[i] | x[i + 1] << 8); } }
static void ble(int lo, int ch) {
    static const int F[3] = {2402, 2426, 2480}; if (ch < 37 || ch > 39) die("channel 37 to 39"); const double w = -2 * M_PI * (F[ch - 37] - lo) / 16.0; int T[40], sync = 0, good = 0, ty[16] = {0}; for (int i = 0; i < 40; i++) T[i] = i < 8 ? (i & 1 ? 1 : -1) : (0x8E89BED6u >> (i - 8) & 1 ? 1 : -1); int st = 0; for (int i = 0; i < 40; i++) st += T[i];
    uint8_t wh[2100]; { int r[7] = {1}; for (int i = 0; i < 6; i++) r[i + 1] = ch >> (5 - i) & 1; for (int n = 0; n < 2100; n++) { const int x = r[6]; wh[n] = x; for (int i = 6; i; i--) r[i] = r[i - 1]; r[0] = x; r[4] ^= x; } }
    enum { NT = 33 }; float tap[NT]; { float s = 0; for (int i = 0; i < NT; i++) { const double x = (i - NT / 2) * 2 * M_PI * 0.7 / 16; tap[i] = (i == NT / 2 ? 1 : sin(x) / x) * (0.54 + 0.46 * cos(M_PI * (i - NT / 2) / (NT / 2 + 1))); s += tap[i]; } for (int i = 0; i < NT; i++) tap[i] /= s; }
    static cf z[NS], y[NS]; static float d[NS], e[NS]; for (int i = 0; i < S; i++) { samples(i, z); cf r = 1, s = cexp(I * w); for (int k = 0; k < NS; k++) { z[k] *= r; r *= s; if (!(k & 255)) r /= cabsf(r); } memset(y, 0, sizeof y); for (int k = NT / 2; k < NS - NT / 2; k++) { cf a = 0; for (int j = 0; j < NT; j++) a += z[k + j - NT / 2] * tap[j]; y[k] = a; }
        const int L = NS - 8; for (int k = 0; k < L; k++) d[k] = cargf(y[k + 8] * conjf(y[k])); for (int k = 4; k < L - 4; k++) { float a = 0; for (int j = -4; j < 4; j++) a += d[k + j]; e[k] = a / 8; }
        for (int k = 0; k + 56 * 16 < L; k++) { float c = 0, m = 0, q = 0; for (int j = 0; j < 40; j++) { const float v = e[k + 16 * j]; c += v * T[j]; m += v; q += v * v; } m /= 40; const float sd = sqrtf(fmaxf(q / 40 - m * m, 0.f) + 1e-9f); if ((c - m * st) / (40 * sd) < 0.8f) continue;
            int bi = k; float bc = -9; for (int g = k; g < k + 16 && g + 56 * 16 < L; g++) { float c1 = 0, m1 = 0, q1 = 0; for (int j = 0; j < 40; j++) { const float v = e[g + 16 * j]; c1 += v * T[j]; m1 += v; q1 += v * v; } m1 /= 40; const float x = (c1 - m1 * st) / (40 * sqrtf(fmaxf(q1 / 40 - m1 * m1, 0.f) + 1e-9f)); if (x > bc) bc = x, bi = g, m = m1; }
            sync++; int len = 0, tp = 0, ok = 0; for (int o = -3; o <= 3 && !ok; o++) { const int b0 = bi + o + 640; if (b0 < 0) continue;
#define BIT(n) ((e[b0 + 16 * (n)] > m) ^ wh[n])
                if (b0 + 16 * 16 >= L) break; len = 0; tp = 0; for (int j = 0; j < 8; j++) len |= BIT(8 + j) << j; for (int j = 0; j < 4; j++) tp |= BIT(j) << j; const int n = 16 + 8 * len; if (len < 6 || b0 + 16 * (n + 24) >= L) continue; uint32_t c2 = 0x555555, rx = 0; for (int j = 0; j < n; j++) { const int f = (c2 >> 23 & 1) ^ BIT(j); c2 = (c2 << 1 & 0xffffff) ^ (f ? 0x65B : 0); } for (int j = 0; j < 24; j++) rx = rx << 1 | BIT(n + j); ok = rx == c2; if (ok && len > 6 && (tp == 0 || tp == 2 || tp == 4 || tp == 6)) { uint8_t a[256]; for (int i = 6; i < len; i++) { a[i - 6] = 0; for (int j = 0; j < 8; j++) a[i - 6] |= BIT(16 + 8 * i + j) << j; } makers(a, len - 6); } }
            if (ok) { good++; ty[tp]++; k = bi + 16 * (64 + 8 * len); } else k = bi + 640; } }
    static const char *NM[8] = {"ADV_IND", "ADV_DIRECT_IND", "ADV_NONCONN_IND", "SCAN_REQ", "SCAN_RSP", "CONNECT_IND", "ADV_SCAN_IND", "ADV_EXT_IND"}; printf("{\"mode\":\"ble\",\"channel\":%d,\"rf_mhz\":%d,\"gain\":%d,\"snapshots\":%d,\"listen_ms\":%.1f,\"span_s\":%.2f,\"sync\":%d,\"crc_ok\":%d,\"types\":{", ch, F[ch - 37], gain, S, S * NS / 16e3, us[S - 1] * 1e-6, sync, good); for (int i = 0, c = 0; i < 8; i++) if (ty[i]) printf("%s\"%s\":%d", c++ ? "," : "", NM[i], ty[i]); printf("}"); show("companies", CO); show("services", SV); printf("}\n");
}
int main(int c, char **v) { if (c != 5) die("usage: c6_band_det lte CAPTURE LO_MHZ PPM | ble CAPTURE LO_MHZ CHANNEL"); const int lo = atoi(v[3]); load(v[2], lo); if (!strcmp(v[1], "lte")) lte(lo, atof(v[4])); else if (!strcmp(v[1], "ble")) ble(lo, atoi(v[4])); else die("mode"); return 0; }
