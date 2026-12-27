/* c6_live_det.c: LTE cells 5 MHz wide on one satellite frequency in one ESP32-C6 dwell (1992.5 MHz with LO 1997 MHz, 16 MS/s, 16380-sample snapshots). Receive only; public broadcast signals only (PSS, SSS, CRS, MIB, and SIB1, SIB2, SIB3 with SI-RNTI).
 * usage: c6_live_det CAPTURE [clock ppm [MHz]]      one JSON object on stdout. Single thread, about 30 MB. MHz: default 1992.5, the only frequency on which real satellites were decoded.
 * The recording must have been made with the LO at the whole MHz floor(MHz + 4.5), as observatory/receiver.py does; snapshots with another LO are left out.
 * Works on a 7.68 MS/s baseband copy. SIB1 to SIB3: soft values summed over the whole dwell, decoded with ltedec.c, only for cells with mib_sigma >= SIB_MIN.
 * build: gcc -O3 -std=gnu11 -march=native -ffast-math -o c6_live_det c6_live_det.c ltedec.c -lm      (scripts/test_repo.sh builds negative controls with -D)
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <complex.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef float complex cf;
#ifndef FMHZ
#define FMHZ 1992.5
#endif
static double fmhz = FMHZ; static int lo_mhz;
#define FC (fmhz * 1e6)
#define LO (lo_mhz * 1e6)
#ifndef SIB_MIN
#define SIB_MIN 15.0             /* MIB sigma from which SIB1 is tried */
#endif
#ifndef SI_RNTI
#define SI_RNTI 0xFFFFu
#endif
#ifndef SIB_FRAME
#define SIB_FRAME 0              /* SIB1 is in even frames; 1 = odd frames, control */
#endif
#ifndef SIB_ID
#define SIB_ID 0                 /* added to the cell ID for descrambling, control */
#endif
#ifndef REJECT
#define REJECT return            /* control: empty, so that every candidate reaches the SIB decoder */
#endif
#ifndef SSS_MIN
#define SSS_MIN 4.5
#endif
#ifndef PIECE_MIN
#define PIECE_MIN 5              /* CRS z from which a 2 s piece is used */
#endif
#define NS 16380
#define NF 20000                 /* 800 Hz bins */
#define NB 9600                  /* 7.68 MS/s baseband */
#define FB 7.68e6
#define LB 7862                  /* baseband samples per snapshot */
#define NP 2560                  /* 2.048 MS/s correlator output */
#define LP 1956
#define BP 10240                 /* bins in 5 ms */
#define TS (1 / 30.72e6)
#define MAXF 1000
static void die(const char *s) { fprintf(stderr, "c6_live_det: %s\n", s); exit(1); }
static void *xa(size_t n) { void *p = calloc(1, n); if (!p) die("memory"); return p; }

/* mixed radix 2,3,4,5 FFT, out of place */
typedef struct { int n, nf, f[16]; cf *w; } plan;
static plan *mk(int n, int sg) { plan *p = xa(sizeof *p); p->n = n; int m = n; while (m % 4 == 0) { p->f[p->nf++] = 4; m /= 4; } for (int r = 2; r <= 5; r++) while (m % r == 0) { p->f[p->nf++] = r; m /= r; } if (m != 1) die("size"); p->w = xa(n * sizeof(cf)); for (int i = 0; i < n; i++) p->w[i] = cexp(sg * 2 * M_PI * I * i / n); return p; }
static void rec(const plan *p, const cf *x, cf *y, int s, int k) {
    if (k == p->nf) { *y = *x; return; }
    const int r = p->f[k], n = p->n / s, m = n / r; for (int q = 0; q < r; q++) rec(p, x + q * s, y + q * m, s * r, k + 1);
    const cf *w = p->w; const int N = p->n; const float sg = cimagf(w[N / (N % 4 ? N : 4)]) >= 0 ? 1 : -1;
    if (r == 4) for (int i = 0; i < m; i++) { const cf a = y[i], b = y[i + m] * w[i * s], c = y[i + 2 * m] * w[2 * i * s], d = y[i + 3 * m] * w[3 * i * s], e = a + c, f = a - c, g = b + d, h0 = b - d, h = sg * CMPLXF(-cimagf(h0), crealf(h0)); y[i] = e + g; y[i + m] = f + h; y[i + 2 * m] = e - g; y[i + 3 * m] = f - h; }
    else if (r == 2) for (int i = 0; i < m; i++) { const cf a = y[i], b = y[i + m] * w[i * s]; y[i] = a + b; y[i + m] = a - b; }
    else for (int i = 0; i < m; i++) { cf t[5]; for (int q = 0; q < r; q++) t[q] = y[i + q * m] * w[(long)q * i * s % N]; for (int o = 0; o < r; o++) { cf a = t[0]; for (int q = 1; q < r; q++) a += t[q] * w[(o * q % r) * (N / r)]; y[i + o * m] = a; } }
}
static void fft(const plan *p, const cf *x, cf *y) { rec(p, x, y, 1, 0); }
static int cmpf(const void *a, const void *b) { const float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }
static float pct(const float *v, int n, double q) { static float t[NF]; if (n > NF) die("pct"); memcpy(t, v, 4 * n); qsort(t, n, 4, cmpf); return t[(int)(q * (n - 1) + 0.5)]; }

/* LTE sequences, 3GPP TS 36.211 */
void gold(uint32_t cinit, int n, uint8_t *c); uint32_t crc(const uint8_t *b, int n, uint32_t poly, int len); float viterbi_tb(const float *L, int K, uint8_t *out); int turbo(const float *d, int K, int f1, int f2, int iters, uint8_t *out);      /* ltedec.c */
static cf CR[20][2][50]; static int CK[2]; static int cr_id = -1;                    /* port 0, 25 resource blocks; index into the 300 carriers = 6 m + CK */
static void crs(int id) { if (cr_id == id) return; cr_id = id; for (int ns = 0; ns < 20; ns++) for (int q = 0; q < 2; q++) { uint8_t c[280]; const int l = q ? 4 : 0; gold(1024u * (7 * (ns + 1) + l + 1) * (2 * id + 1) + 2 * id + 1, 270, c); for (int m = 0; m < 50; m++) CR[ns][q][m] = CMPLXF(1 - 2 * c[2 * (m + 85)], 1 - 2 * c[2 * (m + 85) + 1]) * (float)M_SQRT1_2; } CK[0] = id % 6; CK[1] = (3 + id % 6) % 6; }
static const int ROOT[3] = {25, 29, 34}; static cf ZC[3][62]; static float SS[2][168][3][62]; static int KC(int i) { return i < 150 ? i - 150 : i - 149; }
static void seqs(void) {
    for (int r = 0; r < 3; r++) for (int i = 0; i < 62; i++) { const int n = i < 31 ? i : i + 1; ZC[r][i] = cexp(-I * M_PI * ROOT[r] * n * (n + 1) / 63.0); }
    int s[31] = {0, 0, 0, 0, 1}, c[31] = {0, 0, 0, 0, 1}, z[31] = {0, 0, 0, 0, 1}; for (int i = 0; i < 26; i++) { s[i + 5] = (s[i + 2] + s[i]) & 1; c[i + 5] = (c[i + 3] + c[i]) & 1; z[i + 5] = (z[i + 4] + z[i + 2] + z[i + 1] + z[i]) & 1; }
#define V(x, i) (1 - 2 * x[(i) % 31])
    for (int a = 0; a < 168; a++) { const int qp = a / 30, q = (a + qp * (qp + 1) / 2) / 30, mp = a + q * (q + 1) / 2, m0 = mp % 31, m1 = (m0 + mp / 31 + 1) % 31;
        for (int b = 0; b < 3; b++) for (int n = 0; n < 31; n++) { const int c0 = V(c, n + b), c1 = V(c, n + b + 3), z0 = V(z, n + m0 % 8), z1 = V(z, n + m1 % 8), s0 = V(s, n + m0), s1 = V(s, n + m1); SS[0][a][b][2 * n] = s0 * c0; SS[0][a][b][2 * n + 1] = s1 * c1 * z0; SS[1][a][b][2 * n] = s1 * c0; SS[1][a][b][2 * n + 1] = s0 * c1 * z1; } }
}
static double OFF(int l) { return (l == 0 ? 160 : 2352 + 2192 * (l - 1)) * TS; }

/* the dwell */
static int S; static uint8_t *raw; static float *shf; static double *t, *x, *host, *us; static float *ok; static int16_t (*Z)[LB][2]; static uint16_t *PW[3]; static double ppm = 0, foff, res; static int k0; static float zs = 256;
typedef struct __attribute__((packed)) { uint32_t magic, seq; uint64_t t0, us; uint32_t dur, slot; uint16_t n, mhz; uint8_t rate, fmt, shift, gain; int16_t dci, dcq; uint32_t clip, bytes; } hdr;
static void load(const char *p) {
    FILE *f = fopen(p, "rb"); if (!f) die("open"); uint8_t h[5]; static uint8_t b[1 << 17]; uint32_t n; raw = xa((size_t)MAXF * NS); shf = xa(4 * MAXF); t = xa(8 * MAXF); x = xa(8 * MAXF); host = xa(8 * MAXF); us = xa(8 * MAXF); ok = xa(4 * MAXF);
    while (S < MAXF && fread(h, 1, 5, f) == 5) { memcpy(&n, h + 1, 4); if (n > sizeof b || fread(b, 1, n, f) != n) break; hdr g; if (h[0] != 'F' || n < 8 + sizeof(hdr) + NS) continue; memcpy(&g, b + 8, sizeof g); if (g.mhz != lo_mhz || g.n != NS || g.fmt != 4 || g.rate != 6 || g.shift >= 16) continue; const uint8_t *q = b + 8 + sizeof g; int mn = 255, mx = 0; for (int i = 0; i < 2048; i++) { if (q[i] < mn) mn = q[i]; if (q[i] > mx) mx = q[i]; } if (mn == mx) continue; memcpy(raw + (size_t)S * NS, q, NS); shf[S] = (float)(1u << g.shift); memcpy(&host[S], b, 8); us[S] = g.us * 1e-6; t[S++] = g.t0 / 160e6 / (1 + ppm * 1e-6); }
    fclose(f); if (S < 60) die("fewer than 60 snapshots"); for (int i = 0; i < S; i++) x[i] = t[i] - t[0];
}
static uint8_t gate[NS]; static cf zz[NF], X[NF]; static plan *P2;
static void samples(int i) { const uint8_t *q = raw + (size_t)i * NS; const float s = shf[i]; int hi[16] = {0}, hq[16] = {0}; for (int k = 0; k < NS; k++) { hi[(q[k] & 15) ^ 8]++; hq[(q[k] >> 4) ^ 8]++; } int a = 0, b = 0, c = 0; while ((c += hi[a]) * 2 < NS) a++; c = 0; while ((c += hq[b]) * 2 < NS) b++; for (int k = 0; k < NS; k++) zz[k] = CMPLXF(s * (((q[k] & 15) ^ 8) - a), -s * (((q[k] >> 4) ^ 8) - b)); }
static float blockp(int i, float *p) { samples(i); const int nb = NS / 64; for (int k = 0; k < nb; k++) { float a = 0; for (int j = 0; j < 64; j++) { const cf v = zz[64 * k + j]; a += crealf(v) * crealf(v) + cimagf(v) * cimagf(v); } p[k] = a / 64; } return pct(p, nb, 0.2); }
static float whiten(int i, float lim, float *pw) { /* blank bursts, transform, level every 80 kHz, clip; pw: raw power per bin */
    float p[NS / 64]; blockp(i, p); const int nb = NS / 64; int ng = 0; for (int k = 0; k < nb; k++) { const int bad = p[k] > lim || (k && p[k - 1] > lim) || (k + 1 < nb && p[k + 1] > lim); memset(gate + 64 * k, !bad, 64); } memset(gate + 64 * nb, gate[64 * nb - 1], NS - 64 * nb); cf m = 0; for (int k = 0; k < NS; k++) if (gate[k]) { ng++; m += zz[k]; }
    if (!ng) return 0; m /= ng; for (int k = 0; k < NS; k++) zz[k] = gate[k] ? zz[k] - m : 0; memset(zz + NS, 0, (NF - NS) * sizeof(cf)); fft(P2, zz, X);
    for (int k = 0; k < NF; k += 100) { float v[100]; for (int j = 0; j < 100; j++) { v[j] = crealf(X[k + j]) * crealf(X[k + j]) + cimagf(X[k + j]) * cimagf(X[k + j]); if (pw) pw[k + j] = v[j] / ng; } const float h = 1 / sqrtf(pct(v, 100, 0.5) / (float)M_LN2 + 1e-9f); for (int j = k; j < k + 100; j++) { cf a = X[j] * h; const float r = cabsf(a); X[j] = r > 3.5f ? a * (3.5f / r) : a; } }
    return (float)ng / NS;
}
static double carrier; static int blanked;
static void prep(void) {
    P2 = mk(NF, -1); plan *pb = mk(NB, 1), *pp = mk(NP, 1); foff = FC / (1 + ppm * 1e-6) - LO; k0 = lrint(foff / 800); res = foff - 800.0 * k0; float *lev = xa(4 * S), p[NS / 64]; for (int i = 0; i < S; i++) lev[i] = blockp(i, p); const float L = 2.5f * pct(lev, S, 0.25);
    float *m = xa(4 * NF), *pw = xa(4 * NF); double *pm = xa(8 * NF); int nu = 0; for (int i = 0; i < S; i++) { ok[i] = whiten(i, L, pw); if (ok[i] < 0.5f) continue; nu++; for (int k = 0; k < NF; k++) { m[k] += crealf(X[k]) * crealf(X[k]) + cimagf(X[k]) * cimagf(X[k]); pm[k] += pw[k]; } }
    if (nu < 40) die("too few clean snapshots"); for (int k = 0; k < NF; k++) m[k] /= nu; const float md = pct(m, NF, 0.5); float *d = xa(4 * NF); for (int k = 0; k < NF; k++) d[k] = fabsf(m[k] - md); const float th = md + 6 * 1.4826f * pct(d, NF, 0.5); uint8_t *bad = xa(NF); for (int k = 0; k < NF; k++) if (m[k] > th) for (int j = -2; j <= 2; j++) bad[(k + j + NF) % NF] = 1;
    double a = 0, c = 0; int na = 0, nc = 0; for (int k = 0; k < NF; k++) { blanked += bad[k]; const double fr = lo_mhz + (k < NF / 2 ? k : k - NF) * 8e-4; if (bad[k]) continue; if (fr >= fmhz - 2.25 && fr <= fmhz + 2.25) { a += pm[k]; na++; } if (fr >= lo_mhz + 2 && fr <= lo_mhz + 6) { c += pm[k]; nc++; } } carrier = (na > 0 && nc > 0 && a > 0 && c > 0) ? 10 * log10(a / na / (c / nc)) : 0.0;
    cf T[3][1251]; for (int r = 0; r < 3; r++) { double e = 0; for (int b = -625; b <= 625; b++) { double complex s = 0; for (int k = 0; k < 62; k++) { const double f = (k < 31 ? k - 31 : k - 30) * 15e3 - b * 800.0, w = M_PI * f / 15e3; s += ZC[r][k] * (fabs(w) < 1e-9 ? 1.0 : sin(w) / w * cexp(I * w)); } T[r][b + 625] = conj(s); e += creal(s * conj(s)); } for (int b = 0; b < 1251; b++) T[r][b] *= 1 / sqrt(e); }
    Z = xa((size_t)S * sizeof *Z); for (int r = 0; r < 3; r++) PW[r] = xa((size_t)S * LP * 2); static cf B[NB], y[NB], C[NP], v[NP]; const float g = 1 / sqrtf(NF);
    for (int i = 0; i < S; i++) { if (ok[i] < 0.5f) continue; whiten(i, L, NULL); for (int k = 0; k < NF; k++) if (bad[k]) X[k] = 0;
        for (int k = -NB / 2; k < NB / 2; k++) B[(k + NB) % NB] = X[((k0 + k) % NF + NF) % NF]; fft(pb, B, y); for (int j = 0; j < LB; j++) { const float q = g * zs; float a1 = crealf(y[j]) * q, b1 = cimagf(y[j]) * q; Z[i][j][0] = a1 > 32000 ? 32000 : a1 < -32000 ? -32000 : a1; Z[i][j][1] = b1 > 32000 ? 32000 : b1 < -32000 ? -32000 : b1; }
        for (int r = 0; r < 3; r++) { memset(C, 0, sizeof C); for (int b = -625; b <= 625; b++) C[(b + NP) % NP] = X[((k0 + b) % NF + NF) % NF] * T[r][b + 625]; fft(pp, C, v); for (int j = 0; j < LP; j++) { const float q = (crealf(v[j]) * crealf(v[j]) + cimagf(v[j]) * cimagf(v[j])) * 256; PW[r][(size_t)i * LP + j] = q > 65535 ? 65535 : q; } } }
    free(raw); raw = NULL; free(m); free(pw); free(pm); free(d); free(bad); free(lev); free(pb->w); free(pb); free(pp->w); free(pp);
}

/* one OFDM symbol at time u after the start of snapshot i, Doppler fi: the 300 carriers */
typedef struct { int i, ns, l; float xx, u; cf g[300]; } sym;
static plan *P5; static sym *Y; static int ny, cy;
static double tau_at(double tau, double f, double a, double d) { return tau - (f * d + 0.5 * a * d * d) / fmhz; }
static void demod(int i, double u, double fi, cf *g) { static cf b[512], o[512]; const int j = ceil(u * FB - 1e-6); const double w = -2 * M_PI * (res + fi) / FB; cf r = cexp(I * w * j), s = cexp(I * w); for (int k = 0; k < 512; k++) { b[k] = CMPLXF(Z[i][j + k][0], Z[i][j + k][1]) * r; r *= s; } fft(P5, b, o); const double e = -2 * M_PI * 15e3 * (j / FB - u); const float q = 1 / (zs * sqrtf(512)); for (int c = 0; c < 300; c++) { const int k = KC(c); g[c] = o[(k + 512) % 512] * (cf)cexp(I * e * k) * q; } }
/* symbols wanted: bit 0 CRS, bit 1 PSS+SSS, bit 2 PBCH, bit 3 all of subframes 1, 5 and 6 */
static void track(const int *sel, int n, double f, double a, double tau, double tr, int want) {
    ny = 0; for (int e = 0; e < n; e++) { const int i = sel[e]; const double d = x[i] - tr, fi = f + a * d; double s0 = fmod(tau_at(tau, f, a, d) * 1e-6 - t[i], 10e-3); if (s0 > 0) s0 -= 10e-3; if (s0 <= -10e-3) s0 += 10e-3;
        for (int q = 0; q < 60; q++) { const int ns = q % 20; const double b = s0 + q * 5e-4; if (b > 1.1e-3 || b < -6e-4) continue; for (int l = 0; l < 14; l++) { const int ll = l < 7 ? l : l - 7 + 10; /* 10.. = PBCH symbols 0..3 */ if (l < 7 ? !((want & 1 && (l == 0 || l == 4)) || (want & 2 && ns % 10 == 0 && l >= 5) || (want & 8 && (ns / 2 % 5 == 1 || ns / 2 == 5))) : !(want & 4 && ns == 1 && l < 11)) continue; const double u = b + OFF(l < 7 ? l : l - 7); if (u < 0 || (int)ceil(u * FB - 1e-6) + 512 > LB) continue;
            if (ny == cy) { cy = cy ? 2 * cy : 1024; Y = realloc(Y, cy * sizeof(sym)); if (!Y) die("memory"); } sym *y = &Y[ny++]; y->i = i; y->ns = ns; y->l = ll; y->xx = d; y->u = u; demod(i, u, fi, y->g); } } }
}
/* CRS amplitude per snapshot, normalised so that noise gives a constant mean; returns number of snapshots */
static cf (*R)[50]; static int cR; static int *ro, nr;                                                             /* carrier products with the conjugate reference */
static void ref(int id) { crs(id); if (cR < ny) { cR = cy; void *tR = realloc(R, (size_t)cR * sizeof *R); void *to = realloc(ro, (size_t)cR * sizeof(int)); if (!tR || !to) { free(tR ? tR : (void *)R); free(to ? to : (void *)ro); die("memory"); } R = tR; ro = to; } nr = 0; for (int s = 0; s < ny; s++) if (Y[s].l == 0 || Y[s].l == 4) { const int q = Y[s].l == 4; for (int m = 0; m < 50; m++) R[nr][m] = Y[s].g[6 * m + CK[q]] * conjf(CR[Y[s].ns][q][m]); ro[nr++] = s; } }
static int amps(double df, double da, double dt, cf *A, int *who) { int n = -1, cnt = 0, last = -1; for (int s = 0; s < nr; s++) { const sym *y = &Y[ro[s]]; const double d = dt - (df * y->xx + 0.5 * da * y->xx * y->xx) / fmhz, f = df + da * y->xx; const int c0 = CK[y->l == 4]; const float st = 2 * M_PI * 15e3 * 1e-6 * d; cf w = cexpf(I * st * KC(c0)), v = cexpf(I * st * 6), a = 0;
        for (int m = 0; m < 50; m++) { if (m == 25) w = cexpf(I * st * KC(c0 + 150)); a += R[s][m] * w; w *= v; } a *= cexpf(-2 * (float)M_PI * I * (float)(f * (y->u + 33.3e-6)));
        if (y->i != last) { if (n >= 0) A[n] /= sqrtf(50 * cnt); n++; A[n] = 0; cnt = 0; last = y->i; if (who) who[n] = last; } A[n] += a; cnt++; } if (n >= 0) A[n] /= sqrtf(50 * cnt); return n + 1; }
static double pwr(const cf *A, int n) { double s = 0; for (int i = 0; i < n; i++) s += crealf(A[i]) * crealf(A[i]) + cimagf(A[i]) * cimagf(A[i]); return s; }
static cf AA[MAXF]; static double S0;
static double zcrs(double df, double da, double dt) { const int n = amps(df, da, dt, AA, NULL); return n && S0 > 0 ? (pwr(AA, n) / S0 - n) / sqrt(n) : -9; }
static uint32_t rs = 1; static int rid(int not) { int v; do { rs = rs * 1664525u + 1013904223u; v = (rs >> 8) % 504; } while (v == not); return v; }

/* SSS with the channel taken from the PSS: cell ID, half frame, delay of the frame start */
static double sss_id(const int *sel, int n, int r, double f, double ph, double tc, int *id, double *tau) {
    double be = -1, bd = 0; for (int k = -4; k <= 4; k++) { double e = 0; track(sel, n, f, 0, ph + 0.125 * k - OFF(6) * 1e6, tc, 2); for (int s = 0; s < ny; s++) if (Y[s].l == 6) { cf h = 0; for (int c = 0; c < 62; c++) h += Y[s].g[119 + c] * conjf(ZC[r][c]); e += crealf(h) * crealf(h) + cimagf(h) * cimagf(h); } if (e > be) be = e, bd = 0.125 * k; }
    track(sel, n, f, 0, ph + bd - OFF(6) * 1e6, tc, 2); static double Q[2][168]; memset(Q, 0, sizeof Q); double v = 0; for (int s = 0; s + 1 < ny; s++) { if (Y[s].l != 5 || Y[s + 1].l != 6 || Y[s].i != Y[s + 1].i) continue; cf h = 0; for (int c = 0; c < 62; c++) h += Y[s + 1].g[119 + c] * conjf(ZC[r][c]); h /= 62; float w[62]; for (int c = 0; c < 62; c++) w[c] = crealf(conjf(h) * Y[s].g[119 + c]); for (int hf = 0; hf < 2; hf++) for (int a = 0; a < 168; a++) { const float *q = SS[(Y[s].ns == 10) ^ hf][a][r]; float z = 0; for (int c = 0; c < 62; c++) z += q[c] * w[c]; Q[hf][a] += z; } v += (crealf(h) * crealf(h) + cimagf(h) * cimagf(h)) * 31; }
    int bh = 0, ba = 0; for (int hf = 0; hf < 2; hf++) for (int a = 0; a < 168; a++) if (Q[hf][a] > Q[bh][ba]) bh = hf, ba = a; *id = 3 * ba + r; *tau = fmod(ph + bd - OFF(6) * 1e6 + bh * 5e3 + 1e4, 1e4); return v > 0 ? Q[bh][ba] / sqrt(v) : 0;
}

/* MIB: all 144 x 1024 messages by correlation. The code is linear, so a codeword's signs are (bandwidth, PHICH, ports) x (frame number). */
static float CH[144][120], CS[256][120]; static int RM[1920];
static void enc(uint32_t mib, uint16_t mask, float *o) { uint8_t b[40]; uint32_t c = 0; for (int i = 0; i < 24; i++) { b[i] = mib >> (23 - i) & 1; c ^= b[i] << 15; c = c & 0x8000 ? (c << 1 ^ 0x1021) & 0xffff : c << 1 & 0xffff; } c ^= mask; for (int i = 0; i < 16; i++) b[24 + i] = c >> (15 - i) & 1; int s = 0; for (int i = 34; i < 40; i++) s = s >> 1 | b[i] << 5; static const int G[3] = {0133, 0171, 0165}; for (int k = 0; k < 40; k++) { const int r = b[k] << 6 | s; for (int j = 0; j < 3; j++) o[40 * j + k] = 1 - 2 * __builtin_parity(r & G[j]); s = r >> 1; } }
static void mibtab(void) {
    static const int PM[32] = {1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31, 0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30}; static const uint16_t MK[3] = {0, 0xffff, 0x5555}; int w[120], n = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int r = 0; r < 2; r++) { const int i = 32 * r + PM[c] - 24; if (i >= 0) w[n++] = 40 * j + i; } for (int i = 0; i < 1920; i++) RM[i] = w[i % 120];
    for (int h = 0; h < 144; h++) enc((uint32_t)(h / 24) << 21 | (uint32_t)(h / 3 % 8) << 18, MK[h % 3], CH[h]); for (int s = 0; s < 256; s++) enc((uint32_t)s << 10, 0, CS[s]);
}
typedef struct { long n; float q[480]; } pb; static pb *PB; static int npb, cpb; static float *SC;
static void mib(int id, double *best, double *runner, int *hb, int *sb) { uint8_t g[1920]; gold(id, 1920, g); memset(SC, 0, 4 * 144 * 1024); double e = 0; long n0 = PB[0].n; for (int i = 1; i < npb; i++) if (PB[i].n < n0) n0 = PB[i].n;
    for (int i = 0; i < npb; i++) { for (int k = 0; k < 480; k++) e += PB[i].q[k] * PB[i].q[k]; const int d = (int)((PB[i].n - n0) % 1024); for (int j = 0; j < 4; j++) { float w[120] = {0}; for (int k = 0; k < 480; k++) w[RM[480 * j + k]] += g[480 * j + k] ? -PB[i].q[k] : PB[i].q[k]; static float W[256][120]; for (int s = 0; s < 256; s++) for (int k = 0; k < 120; k++) W[s][k] = w[k] * CS[s][k]; for (int h = 0; h < 144; h++) for (int s = 0; s < 256; s++) { float a = 0; for (int k = 0; k < 120; k++) a += CH[h][k] * W[s][k]; SC[h * 1024 + ((4 * s + j - d) % 1024 + 1024) % 1024] += a; } } }
    int b = 0; for (int i = 1; i < 144 * 1024; i++) if (SC[i] > SC[b]) b = i; float r = -9; for (int i = 0; i < 144 * 1024; i++) if (i != b && SC[i] > r) r = SC[i]; const double se = e > 0 ? sqrt(e) : 1.0; *best = e > 0 ? SC[b] / se : -9; *runner = e > 0 ? r / se : -9; *hb = b / 1024; *sb = b % 1024; }

/* SIB1, SIB2, SIB3 on the PDSCH: 25 resource blocks, one port, control region of 3 symbols, 6 blocks from sib1_rb_start on. TS 36.211 6.3 to 6.8, TS 36.212 5.1 and 5.3 */
typedef struct { cf g[14][300]; } grid; enum { RV0, RV2, RV3, RV1, SI2A, SI2B, SI3, NSW }; static grid SW[NSW];      /* summed soft values: subframe 5 by frame / 2 mod 4; frame mod 32 = 0 subframes 1 and 6; frame mod 32 = 2 subframe 1 */
typedef struct { int g, rv, sf; } part; typedef struct { char s1[65], s2[65], s3[65]; int start, tbs, dci; } sibs;
static int slotof(int sfn, int sf) { return sf == 5 ? (sfn % 2 == SIB_FRAME ? RV0 + sfn / 2 % 4 : -1) : sfn % 32 == 0 ? (sf == 1 ? SI2A : SI2B) : sfn % 32 == 2 && sf == 1 ? SI3 : -1; }
static void solve(double *A, double complex *b, int n) { for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) { const double q = A[n * j + i] / A[n * i + i]; for (int k = i; k < n; k++) A[n * j + k] -= q * A[n * i + k]; b[j] -= q * b[i]; } for (int i = n - 1; i >= 0; i--) { for (int k = i + 1; k < n; k++) b[i] -= A[n * i + k] * b[k]; b[i] /= A[n * i + i]; } }
/* one 2 s piece: channel of every snapshot from its own CRS (common delay and Doppler first, then its own, then a polynomial over the carriers), soft values added into SW */
static void soft(const int *sel, int n, int id, double f, double a, double tau, double tm, long n0, int f0) {
    enum { NG = 61, NW = 41 }; static cf E[2][NG][50]; static float M[NW][NG]; static cf (*Q)[NG]; static int cQ; track(sel, n, f, a, tau, tm, 9); ref(id); if (!nr) return; if (cQ < nr) { cQ = nr; Q = realloc(Q, cQ * sizeof *Q); if (!Q) die("memory"); }
#define KK(q, m) (KC(6 * (m) + CK[q]) / 150.0)
#define TT(r) ((Y[ro[r]].u - 5e-4) * 1e3)
    for (int q = 0; q < 2; q++) for (int g = 0; g < NG; g++) for (int m = 0; m < 50; m++) E[q][g][m] = cexp(-I * (g * 0.1 - 3) * KK(q, m)); memset(M, 0, sizeof M);
    for (int r = 0; r < nr;) { int e = r; float p = 0; while (e < nr && Y[ro[e]].i == Y[ro[r]].i) { for (int m = 0; m < 50; m++) p += crealf(R[e][m]) * crealf(R[e][m]) + cimagf(R[e][m]) * cimagf(R[e][m]); for (int g = 0; g < NG; g++) { const cf *w = E[Y[ro[e]].l == 4][g]; cf v = 0; for (int m = 0; m < 50; m++) v += R[e][m] * w[m]; Q[e][g] = v; } e++; }
        if (e - r > 1 && p > 0) for (int w = 0; w < NW; w++) { cf v[NG] = {0}; for (int k = r; k < e; k++) { const cf h = cexp(-I * (w * 0.02 - 0.4) * 2 * M_PI * TT(k)); for (int g = 0; g < NG; g++) v[g] += Q[k][g] * h; } for (int g = 0; g < NG; g++) M[w][g] += (crealf(v[g]) * crealf(v[g]) + cimagf(v[g]) * cimagf(v[g])) / p; } r = e; }
    int bw = 0, bg = 0; for (int w = 0; w < NW; w++) for (int g = 0; g < NG; g++) if (M[w][g] > M[bw][bg]) bw = w, bg = g;
    for (int r = 0, s = 0; r < nr;) { int e = r; const int i = Y[ro[r]].i; while (e < nr && Y[ro[e]].i == i) e++; while (Y[s].i != i) s++; int z = s, any = 0, to[64]; const double dx = x[i] - tm;
        for (; z < ny && Y[z].i == i; z++) { const sym *y = &Y[z]; const long N = lrint((t[i] + y->u - y->ns * 5e-4 - OFF(y->l) - tau_at(tau, f, a, dx) * 1e-6) / 0.01); const int sf = y->ns / 2; to[z - s] = sf == 1 || sf == 5 || sf == 6 ? slotof((int)(((f0 + N - n0) % 1024 + 1024) % 1024), sf) : -1; any |= to[z - s] >= 0; }
        if (any && e - r > 1) { static double complex v[64 * 50]; static double kk[64 * 50], tt[64 * 50]; const int nn = 50 * (e - r); double g0 = bg * 0.1 - 3, w0 = (bw * 0.02 - 0.4) * 2 * M_PI, s0 = 0, nv = 0; double complex co[4] = {0}; int o = 1; for (int k = r; k < e; k++) for (int m = 0; m < 50; m++) kk[50 * (k - r) + m] = KK(Y[ro[k]].l == 4, m), tt[50 * (k - r) + m] = TT(k);
#define TURN double complex m1 = 0; for (int k = 0; k < nn; k++) m1 += v[k] = R[r + k / 50][k % 50] * cexp(-I * (g0 * kk[k] + w0 * tt[k])); m1 /= nn;
            { TURN double va = 0; for (int k = 0; k < nn; k++) va += creal((v[k] - m1) * conj(v[k] - m1)); s0 = creal(m1 * conj(m1)) * nn * nn / fmax(va, 1e-12); }
            if (s0 > 40) for (int it = 0; it < 5; it++) { TURN double A[9] = {0}; double complex b[3] = {0}; const double m2 = creal(m1 * conj(m1)); if (m2 <= 0) break; for (int k = 0; k < nn; k++) { const double c[3] = {1, kk[k], tt[k]}, im = cimag(v[k] * conj(m1)) / m2; for (int p = 0; p < 3; p++) { for (int q = 0; q < 3; q++) A[3 * p + q] += c[p] * c[q]; b[p] += c[p] * im; } } solve(A, b, 3); g0 += fmax(-0.3, fmin(0.3, creal(b[1]))); w0 += fmax(-0.3, fmin(0.3, creal(b[2]))); }
            { TURN (void)m1; o = s0 > 200 ? 4 : s0 > 60 ? 2 : 1; double A[16] = {0}; for (int k = 0; k < nn; k++) { double c[4] = {1, kk[k], kk[k] * kk[k], kk[k] * kk[k] * kk[k]}; for (int p = 0; p < o; p++) { for (int q = 0; q < o; q++) A[o * p + q] += c[p] * c[q]; co[p] += c[p] * v[k]; } } solve(A, co, o); for (int k = 0; k < nn; k++) { const double complex d = v[k] - (co[0] + kk[k] * (co[1] + kk[k] * (co[2] + kk[k] * co[3]))); nv += creal(d * conj(d)); } nv = fmax(nv / (nn - o), 1e-12); }
            for (int j = s; j < z; j++) if (to[j - s] >= 0) { cf *d = SW[to[j - s]].g[Y[j].ns % 2 * 7 + Y[j].l]; const double p = w0 * (Y[j].u - 5e-4) * 1e3; for (int c = 0; c < 300; c++) { const double k = KC(c) / 150.0; const double complex h = (co[0] + k * (co[1] + k * (co[2] + k * co[3]))) * cexp(I * (g0 * k + p)); d[c] += Y[j].g[c] * conj(h) * (2 * M_SQRT2 / nv); } } }
        r = e; s = z; }
}
/* one transport block with CRC-24A; hex string of the message, or 0 */
static int block(const part *P, int np, int id, int start, int tbs, char *hex) {
    static const uint8_t PT[32] = {0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30, 1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31}; const int K = tbs + 24, D = K + 4, r = (D + 31) / 32, n = 32 * r, nd = n - D, f1 = tbs == 72 ? 11 : tbs == 176 ? 13 : 103, f2 = tbs == 72 ? 24 : tbs == 176 ? 50 : 210;      /* K = 96, 200, 280 of TS 36.212 table 5.1.3-3 */
    float d[3 * 284] = {0}; int w[3 * 288], any = 0; uint8_t c[2 * 792], o[280]; for (int k = 0; k < n; k++) { const int i = PT[k / r] + 32 * (k % r), j = (i + 1) % n; w[k] = i >= nd ? i - nd : -1; w[n + 2 * k] = i >= nd ? D + i - nd : -1; w[n + 2 * k + 1] = j >= nd ? 2 * D + j - nd : -1; }
    for (int p = 0; p < np; p++) { int e = 0, at = r * (24 * P[p].rv + 2); gold(SI_RNTI << 14 | P[p].sf << 9 | id, 2 * 792, c); for (int s = 3; s < 14; s++) for (int k = 12 * start; k < 12 * start + 72; k++) { const int l = s % 7; if ((l == 0 && k % 6 == id % 6) || (l == 4 && k % 6 == (id + 3) % 6) || (P[p].sf == 5 && (s == 5 || s == 6) && k >= 114 && k < 186)) continue; const cf v = SW[P[p].g].g[s][k]; for (int q = 0; q < 2; q++, e++) { while (w[at % (3 * n)] < 0) at++; const float b = q ? cimagf(v) : crealf(v); d[w[at++ % (3 * n)]] += 0.8f * (c[e] ? -b : b); any |= b != 0; } } }
    if (!any || !turbo(d, K, f1, f2, 12, o)) return 0;
    for (int i = 0; i < tbs / 8; i++) { int v = 0; for (int k = 0; k < 8; k++) v = v << 1 | o[8 * i + k]; sprintf(hex + 2 * i, "%02x", v); } return 1;
}
/* PDCCH, common search space: is there a DCI 1A with SI-RNTI that grants exactly this block in subframe 5? The redundancy version differs between the four sums; its coded difference is known, because code and CRC are linear. */
static int dci1a(int id, int start, int tbs) {
    enum { N = 193, K = 41, R2 = 2, ND = 64 - K }; static const uint8_t PC[32] = {1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31, 0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30}, G[3] = {0133, 0171, 0165}; static const int RV[4] = {0, 2, 3, 1}, T[2][9] = {{32, 56, 72, 104, 120, 144, 176, 224, 256}, {56, 88, 144, 176, 208, 224, 256, 328, 392}};
    uint8_t used[50] = {0}; int fr[50], nf = 0, ord[N], of[N], no = 0, m = 0; for (int i = 0; i < 4; i++) used[(id % 50 + i * 25 / 2) % 50] = 1; for (int k = 0; k < 50; k++) if (!used[k]) fr[nf++] = k; for (int i = 0; i < 3; i++) used[fr[(id + i * nf / 3) % nf]] = 1;      /* PCFICH, PHICH with Ng = 1/6 */
    for (int k = 0; k < 300; k++) for (int l = 0; l < 3; l++) if (l ? k % 4 == 0 : k % 6 == 0 && !used[k / 6]) ord[no++] = 300 * l + k; if (no != N) die("REG count");
    int z[N]; for (int c = 0; c < 32; c++) for (int q = 0; q < 7; q++) { const int i = 32 * q + PC[c] - (224 - N); if (i >= 0) z[m++] = i; } for (int i = 0; i < N; i++) of[z[(i + id) % N]] = ord[i]; int ci[3 * K]; m = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int q = 0; q < R2; q++) { const int i = 32 * q + PC[c] - ND; if (i >= 0) ci[m++] = 3 * i + j; }
    static float a[4][8 * N]; uint8_t sc[8 * N]; gold(5 << 9 | id, 8 * N, sc); for (int v = 0; v < 4; v++) for (int q = 0, e = 0; q < N; q++) { const int l = of[q] / 300, k0 = of[q] % 300; for (int k = k0; k < k0 + (l ? 4 : 6); k++) { if (!l && k % 3 == id % 3) continue; const cf y = SW[RV0 + v].g[l][k]; a[v][e] = sc[e] ? -crealf(y) : crealf(y); e++; a[v][e] = sc[e] ? -cimagf(y) : cimagf(y); e++; } }
    float sg[4][3 * K]; for (int v = 0; v < 4; v++) { uint8_t b[K] = {0}; b[20] = RV[v] >> 1; b[21] = RV[v] & 1; const uint32_t c = crc(b, 25, 0x1021, 16); for (int i = 0; i < 16; i++) b[25 + i] = c >> (15 - i) & 1; for (int i = 0; i < K; i++) { int g = 0; for (int q = 0; q < 7; q++) g |= b[(i - q + K) % K] << (6 - q); for (int j = 0; j < 3; j++) sg[v][3 * i + j] = 1 - 2 * __builtin_parity(g & G[j]); } }
    for (int L = 4; L <= 8; L += 4) for (int c = 0; c + L <= 16; c += L) { float d[3 * K] = {0}; uint8_t b[K]; for (int v = 0; v < 4; v++) for (int i = 0; i < 72 * L; i++) { const int j = ci[i % (3 * K)]; d[j] += a[v][72 * c + i] * sg[v][j]; } viterbi_tb(d, K, b); int r = 0, riv = 0, mcs = 0; for (int i = 25; i < K; i++) r = r << 1 | b[i]; if ((crc(b, 25, 0x1021, 16) ^ SI_RNTI) != (uint32_t)r) continue; for (int i = 2; i < 11; i++) riv = riv << 1 | b[i]; for (int i = 11; i < 16; i++) mcs = mcs << 1 | b[i]; if (b[0] == 1 && b[1] == 0 && riv == 125 + start && mcs < 9 && T[b[23]][mcs] == tbs) return 1; }
    return 0;
}
static sibs sib(int cell) { sibs B = {0}; const int id = (cell + SIB_ID) % 504; static const int TB[3] = {176, 72, 256}; static const part P1[4] = {{RV0, 0, 5}, {RV2, 2, 5}, {RV3, 3, 5}, {RV1, 1, 5}}, P2[2] = {{SI2A, 0, 1}, {SI2B, 0, 6}}, P3 = {SI3, 0, 1};
    for (int k = 0; k < 3 && !B.tbs; k++) for (int s = 0; s < 24 && !B.tbs; s += 6) if (block(P1, 4, id, s, TB[k], B.s1)) B.tbs = TB[k], B.start = s; if (getenv("DBG")) fprintf(stderr, "sib1 attempts, cell %d%s\n", cell, B.tbs ? " pass" : "");
    if (B.tbs) { B.dci = dci1a(id, B.start, B.tbs); if (!block(P2, 1, id, B.start, 256, B.s2) && !block(P2 + 1, 1, id, B.start, 256, B.s2)) block(P2, 2, id, B.start, 256, B.s2); block(&P3, 1, id, B.start, 72, B.s3); } return B; }
static void hexout(const char *k, const char *v) { if (*v) printf(",\"%s\":\"%s\"", k, v); else printf(",\"%s\":null", k); }

typedef struct { double z, f, ph; int r; } cand; static int cc(const void *a, const void *b) { const double x = ((const cand *)a)->z, y = ((const cand *)b)->z; return (x < y) - (x > y); }
static double wrap(double d, double p) { d = fmod(d, p); return d > p / 2 ? d - p : d < -p / 2 ? d + p : d; }
static int nout; static struct { int id; double tau, x; } done[64]; static double h0;
static void confirm(const int *sel, int n, int id, double f, double tau, double tc, double sss0) {
    track(sel, n, f, 0, tau, tc, 1); if (ny < 40) return; float v[8]; for (int k = 0; k < 8; k++) { ref(rid(id)); const int m = amps(0, 0, 0, AA, NULL); v[k] = pwr(AA, m) / m; } S0 = pct(v, 8, 0.5); ref(id); double b = -9, g[3] = {0, 0, 0};
    for (int i = -3; i <= 3; i++) for (int k = -8; k <= 8; k++) { const double z = zcrs(80 * i, 0, 0.08 * k); if (z > b) b = z, g[0] = 80 * i, g[2] = 0.08 * k; } if (b < 6) REJECT; { const double q0 = g[0], q2 = g[2]; for (int i = -3; i <= 3; i++) for (int k = -4; k <= 4; k++) { const double z = zcrs(q0, 20 * i, q2 + 0.08 * k); if (z > b) b = z, g[0] = q0, g[1] = 20 * i, g[2] = q2 + 0.08 * k; } }
    static const double ST[3][3] = {{40, 20, 0.08}, {20, 10, 0.04}, {10, 5, 0.02}}; for (int L = 0; L < 3; L++) for (int it = 0; it < 8; it++) { int bi = -1; for (int k = 0; k < 6; k++) { double h[3] = {g[0], g[1], g[2]}; h[k / 2] += k & 1 ? -ST[L][k / 2] : ST[L][k / 2]; const double z = zcrs(h[0], h[1], h[2]); if (z > b) b = z, bi = k; } if (bi < 0) break; g[bi / 2] += bi & 1 ? -ST[L][bi / 2] : ST[L][bi / 2]; }
    double null = -9; { for (int k = 0; k < 4; k++) { ref(rid(id)); const double z = zcrs(g[0], g[1], g[2]); if (z > null) null = z; } } if (b < 8 || b < 2 * null) REJECT; f += g[0]; const double a = g[1]; tau += g[2]; const double zfit = b;
    /* follow it through the dwell in 2 s pieces */
    static struct { double z, f, tau; } pc[64]; memset(pc, 0, sizeof pc); const int np = (int)((x[S - 1] + 1) / 2); static int s2[MAXF]; const int c0 = (int)(tc / 2);
    for (int dir = 1; dir >= -1; dir -= 2) { double ff = f, tt = tau, tr = tc; for (int k = dir > 0 ? c0 : c0 - 1; k >= 0 && k < np && k < 64; k += dir) { const double tm = 2 * k + 1, d = tm - tr; if (fabs(d) > 9) break; int m = 0; for (int i = 0; i < S; i++) if (ok[i] >= 0.5f && x[i] >= tm - 1 && x[i] < tm + 1) s2[m++] = i; if (m < 15) continue; const double fp = ff + a * (tm - tc) - a * (tr - tc), tp = tau_at(tt, ff, a, d); track(s2, m, fp, a, tp, tm, 1); ref(id); double bz = -9, hf = 0, ht = 0; for (int i = -2; i <= 2; i++) for (int j = -6; j <= 6; j++) { const double z = zcrs(60 * i, 0, 0.08 * j); if (z > bz) bz = z, hf = 60 * i, ht = 0.08 * j; } pc[k].z = bz; pc[k].f = fp + hf; pc[k].tau = tp + ht; if (bz > 5) ff = fp + 0.5 * hf, tt = tp + ht, tr = tm; } }
    /* PSS, SSS and MIB with the channel taken from the CRS */
    static double Q[336]; memset(Q, 0, sizeof Q); double pn[3] = {0}, pd = 0, sd = 0; npb = 0; static double amp[MAXF]; for (int i = 0; i < S; i++) amp[i] = -1; int nid2 = id % 3, nid1 = id / 3;
    double lf = f, ltau = tau, ltm = tc; int seen = 0; { double bz = 0; for (int k = 0; k < np && k < 64; k++) if (pc[k].z > bz) bz = pc[k].z, lf = pc[k].f, ltau = pc[k].tau, ltm = 2 * k + 1; }
    for (int k = 0; k < np && k < 64; k++) { const double tm = 2 * k + 1; int m = 0; for (int i = 0; i < S; i++) if (ok[i] >= 0.5f && x[i] >= tm - 1 && x[i] < tm + 1) s2[m++] = i; if (!m) continue; const int good = pc[k].z > PIECE_MIN; double pf, pt; if (good) { pf = pc[k].f; pt = pc[k].tau; lf = pf; ltau = pt; ltm = tm; seen = 1; } else { pf = lf + a * (tm - ltm); pt = tau_at(ltau, lf, a, tm - ltm); }
        track(s2, m, pf, a, pt, tm, good ? 7 : 1); ref(id); static int who[MAXF]; const int na = amps(0, 0, 0, AA, who); for (int i = 0; i < na; i++) amp[who[i]] = (crealf(AA[i]) * crealf(AA[i]) + cimagf(AA[i]) * cimagf(AA[i])) / S0 - 1; if (!good) continue;
        for (int s = 0; s < ny;) { int e = s; while (e < ny && Y[e].i == Y[s].i) e++; cf hs = 0; int c = 0; for (int j = s; j < e; j++) if (Y[j].l == 0 || Y[j].l == 4) { const int q = Y[j].l == 4; for (int i = 0; i < 50; i++) hs += Y[j].g[6 * i + CK[q]] * conjf(CR[Y[j].ns][q][i]); c++; }
            if (c) { hs /= 50 * c; const float h2 = crealf(hs) * crealf(hs) + cimagf(hs) * cimagf(hs); float q480[480]; memset(q480, 0, sizeof q480); int any = 0; long N = 0; static const int pos[4] = {0, 96, 192, 336};
                for (int j = s; j < e; j++) { const sym *y = &Y[j]; if (y->l == 6) { for (int r = 0; r < 3; r++) { cf z = 0; for (int i = 0; i < 62; i++) z += y->g[119 + i] * conjf(ZC[r][i]); pn[r] += crealf(conjf(hs) * z); } pd += h2 * 31 * S0; }
                    if (y->l == 5) { float w[62]; for (int i = 0; i < 62; i++) w[i] = crealf(conjf(hs) * y->g[119 + i]); for (int hf = 0; hf < 2; hf++) for (int n1 = 0; n1 < 168; n1++) { const float *q = SS[(y->ns == 10) ^ hf][n1][nid2]; float z = 0; for (int i = 0; i < 62; i++) z += q[i] * w[i]; Q[hf * 168 + n1] += z; } sd += h2 * 31 * S0; }
                    if (y->l >= 10) { const int l = y->l - 10; int o = pos[l]; for (int i = 0; i < 72; i++) { if (l < 2 && i % 3 == id % 3) continue; const cf d = y->g[114 + i] * conjf(hs) / (float)S0; q480[o++] = crealf(d); q480[o++] = cimagf(d); } any = 1; const double dx = x[y->i] - tm; N = lrint((t[y->i] + y->u - 5e-4 - OFF(l) - tau_at(pt, pf, a, dx) * 1e-6) / 0.01); } }
                if (any) { if (npb == cpb) { cpb = cpb ? 2 * cpb : 64; PB = realloc(PB, cpb * sizeof *PB); if (!PB) die("memory"); } PB[npb].n = N; memcpy(PB[npb++].q, q480, sizeof q480); } }
            s = e; } }
    if (!seen || !npb || pd <= 0 || sd <= 0) return; const double sg = Q[nid1] / sqrt(sd); int rank = 1; for (int i = 0; i < 336; i++) rank += Q[i] > Q[nid1]; double best, run, ctl = -9; int hb, sb; mib(id, &best, &run, &hb, &sb); for (int k = 0; k < 3; k++) { double p, q; int u, w; mib(rid(id), &p, &q, &u, &w); if (p > ctl) ctl = p; }
    if (!(best >= 8 && best > 1.4 * fmax(run, ctl) && rank == 1)) REJECT;
    /* on and off times: the interval with the largest summed excess */
    static double cs[MAXF + 1]; static int id2[MAXF]; int m = 0; cs[0] = 0; for (int i = 0; i < S; i++) if (amp[i] > -1) { id2[m] = i; cs[m + 1] = cs[m] + amp[i]; m++; } double bg = -9; int bi = 0, bj = m; for (int i = 0; i < m; i += 2) for (int j = i + 12; j <= m; j += 2) { const double q = (cs[j] - cs[i]) / sqrt(j - i); if (q > bg) bg = q, bi = i, bj = j; } if (m - bj < 2) bj = m;
    if (bj > bi) { const double lev = (cs[bj] - cs[bi]) / (bj - bi); double bq = -1e9; int ni = bi, nj = bj; for (int i = bi > 20 ? bi - 20 : 0; i <= bi + 20 && i < bj; i++) { const double q = -cs[i] + 0.5 * lev * i; if (q > bq) bq = q, ni = i; } bq = -1e9; for (int j = bj > ni + 20 ? bj - 20 : ni + 1; j <= bj + 20 && j <= m; j++) { const double q = cs[j] - 0.5 * lev * j; if (q > bq) bq = q, nj = j; } bi = ni; bj = nj; }
    char on[40] = "null", off[40] = "null"; if (bi > 8 && bi < m) snprintf(on, 40, "%.3f", h0 + x[id2[bi]]); if (bj > 0 && bj < m - 8) snprintf(off, 40, "%.3f", h0 + x[id2[bj - 1]]); double tn = 1e18; long nmin = PB[0].n; for (int i = 1; i < npb; i++) if (PB[i].n < nmin) nmin = PB[i].n; tn = h0 + nmin * 0.01 - t[0];
    sibs B = {0}; const double smin = getenv("SIB_MIN") ? atof(getenv("SIB_MIN")) : SIB_MIN; if (best >= smin) { memset(SW, 0, sizeof SW); for (int k = 0; k < np && k < 64; k++) if (pc[k].z > PIECE_MIN) { const double tm = 2 * k + 1; int q = 0; for (int i = 0; i < S; i++) if (ok[i] >= 0.5f && x[i] >= tm - 1 && x[i] < tm + 1) s2[q++] = i; if (q) soft(s2, q, id, pc[k].f, a, pc[k].tau, tm, nmin, sb); } B = sib(id); }
    static const int RB[6] = {6, 15, 25, 50, 75, 100}, PT[3] = {1, 2, 4}; const double dop = f; if (nout < 64) { done[nout].id = id; done[nout].tau = tau; done[nout].x = tc; }
    printf("%s{\"pci\":%d,\"crs_z\":%.1f,\"crs_other_ids\":%.1f,\"pss_sigma\":%.1f,\"sss_sigma\":%.1f,\"sss_rank\":%d,\"mib_sigma\":%.1f,\"mib_runner\":%.1f,\"mib_wrong_id\":%.1f,\"rb\":%d,\"ports\":%d,\"frame_number\":%d,\"doppler_hz\":%.0f,\"drift_hz_s\":%.0f,\"delay_us\":%.2f,\"utc_of_frame\":%.3f,\"utc_of_doppler\":%.3f,\"on\":%s,\"off\":%s,\"pbch\":%d", nout ? "," : "", id, zfit, null, pn[nid2] / sqrt(pd), sg, rank, best, run, ctl, RB[hb / 24], PT[hb % 3], sb, dop, a, tau, tn, h0 + tc, on, off, npb); if (B.tbs) printf(",\"sib1_hex\":\"%s\",\"sib1_rb_start\":%d,\"sib1_tbs\":%d,\"dci_1a_confirmed\":%s", B.s1, B.start, B.tbs, B.dci ? "true" : "false"); else printf(",\"sib1_hex\":null,\"sib1_rb_start\":null,\"sib1_tbs\":null,\"dci_1a_confirmed\":false"); hexout("sib2_hex", B.s2); hexout("sib3_hex", B.s3); printf("}"); nout++; (void)sss0;
}
int main(int c, char **v) {
    if (c < 2) die("usage: c6_live_det CAPTURE [ppm [MHz]]"); if (c > 2) ppm = atof(v[2]); if (c > 3) fmhz = atof(v[3]); if (!(fmhz > 1700 && fmhz < 3000)) die("MHz: 1700 to 3000"); lo_mhz = (int)floor(fmhz + 4.5); seqs(); mibtab(); SC = xa(4 * 144 * 1024); P5 = mk(512, -1); load(v[1]); prep(); { float *d = xa(4 * S); for (int i = 0; i < S; i++) d[i] = host[i] - host[0] - x[i]; h0 = host[0] + pct(d, S, 0.02) - 0.045; free(d); } /* 45 ms: typical USB delay between the snapshot and the host clock */
    int nu = 0; for (int i = 0; i < S; i++) nu += ok[i] >= 0.5f; const double span = x[S - 1]; const int nw = span < 11 ? 1 : (int)lrint(span / 8.1); printf("{\"snapshots\":%d,\"usable\":%d,\"span_s\":%.2f,\"carrier_db\":%.3f,\"blanked_bins\":%d,\"ppm\":%.3f,\"esp_us0\":%.6f,\"utc0\":%.3f,\"cells\":[", S, nu, span, carrier, blanked, ppm, us[0], h0);
    static float s[BP], q[BP]; static int cnt[BP]; int *sel = xa(4 * S);
    for (int w = 0; w < nw; w++) { const double W = span / nw + 1e-6, tc = (w + 0.5) * W; int n = 0; for (int i = 0; i < S; i++) if (ok[i] >= 0.5f && x[i] >= w * W && x[i] < (w + 1) * W) sel[n++] = i; if (n < 40) continue; cand C[64]; int nc = 0;
        for (int r = 0; r < 3; r++) { double m = 0, vv = 0; for (int e = 0; e < n; e++) { const uint16_t *p = PW[r] + (size_t)sel[e] * LP; for (int j = 0; j < LP; j++) m += p[j], vv += (double)p[j] * p[j]; } m /= (double)n * LP; const double var = vv / ((double)n * LP) - m * m; if (var <= 0) continue; const float sd = sqrt(var); cand L[31 * 8]; int nl = 0;
            for (int fi = -15; fi <= 15; fi++) { const double f = 400 * fi; memset(s, 0, sizeof s); memset(cnt, 0, sizeof cnt); for (int e = 0; e < n; e++) { const int i = sel[e]; const uint16_t *p = PW[r] + (size_t)i * LP; double ph = fmod(t[i] + f / FC * (x[i] - tc), 5e-3); if (ph < 0) ph += 5e-3; int j0 = (int)llround(ph / 5e-3 * BP) % BP; if (j0 < 0) j0 += BP; const int a = BP - j0 < LP ? BP - j0 : LP; for (int j = 0; j < a; j++) { s[j0 + j] += p[j]; cnt[j0 + j]++; } for (int j = a; j < LP; j++) { s[j - a] += p[j]; cnt[j - a]++; } }
                for (int j = 0; j < BP; j++) q[j] = cnt[j] ? (s[j] - (float)m * cnt[j]) / (sd * sqrtf(cnt[j])) : -9; for (int k = 0; k < 8; k++) { int b = 0; for (int j = 1; j < BP; j++) if (q[j] > q[b]) b = j; if (q[b] < 5.5f) break; L[nl++] = (cand){q[b], f, b * 5e3 / BP, r}; for (int j = -9; j <= 9; j++) q[(b + j + BP) % BP] = -9; } }
            qsort(L, nl, sizeof(cand), cc); int k0c = nc; for (int i = 0; i < nl && nc - k0c < 6; i++) { int dup = 0; for (int j = k0c; j < nc; j++) dup |= fabs(wrap(L[i].ph - C[j].ph, 5e3)) < 4; if (!dup) C[nc++] = L[i]; } }
        qsort(C, nc, sizeof(cand), cc);
        for (int k = 0; k < nc; k++) { int id; double tau; const double sg = sss_id(sel, n, C[k].r, C[k].f, C[k].ph, tc, &id, &tau); int skip = sg < SSS_MIN; for (int j = 0; j < nout && j < 64; j++) skip |= done[j].id == id || (done[j].x == tc && fabs(wrap(done[j].tau - tau, 5e3)) < 3); if (getenv("DBG")) fprintf(stderr, "w%d root %d z %.1f f %.0f ph %.1f -> id %d sss %.1f%s\n", w, C[k].r, C[k].z, C[k].f, C[k].ph, id, sg, skip ? " skip" : ""); if (!skip) confirm(sel, n, id, C[k].f, tau, tc, sg); } }
    printf("]}\n"); free(sel); return 0;
}
