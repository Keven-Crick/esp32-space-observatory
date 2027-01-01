/* c6_live_det.c: LTE cells 5 MHz wide on one satellite frequency in one ESP32-C6 dwell (1992.5 MHz with LO 1997 MHz, 16 MS/s, 16380-sample snapshots). Receive only; public broadcast signals only (PSS, SSS, CRS, MIB, and SIB1, SIB2, SIB3 with SI-RNTI).
 * usage: c6_live_det CAPTURE [clock ppm [MHz]]      one JSON object on stdout. Single thread, 30 MB for a look of 8 s, 80 MB for 1000 snapshots. MHz: default 1992.5. Real satellites were decoded on 1992.5 (US) and 1807.6 (UK).
 * The recording must have been made with the LO at the whole MHz floor(MHz + 4.5), as observatory/receiver.py does; snapshots with another LO are left out.
 * Works on a 7.68 MS/s baseband copy. SIB1 to SIB3: soft values summed over the whole dwell, decoded with ltedec.c, only for cells with mib_sigma >= SIB_MIN.
 * build: gcc -O3 -std=gnu11 -march=native -ffast-math -o c6_live_det c6_live_det.c ltedec.c -lm
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#define PROGRAM "c6_live_det"
#include "ltedec.h"
#include "snapshots.h"
static double fmhz = 1992.5; static int lo_mhz;
#define FC (fmhz * 1e6)
#define LO (lo_mhz * 1e6)
#define SIB_MIN 15.0             /* MIB sigma from which SIB1 is tried; SIB_MIN in the environment changes it */
#define PIECE_MIN 5              /* CRS z from which a piece is used */
#define PAUSE_MAX 36             /* s: a cell is given up after 9 s without it. Time in which nothing was recorded, while a slow computer was decoding, does not count, up to this */
/* negative controls: tests/check_decoders.py builds this file with other values */
#ifndef SI_RNTI
#define SI_RNTI 0xFFFFu
#endif
#ifndef SIB_FRAME
#define SIB_FRAME 0              /* SIB1 is in even frames; 1: odd frames */
#endif
#ifndef SIB_ID
#define SIB_ID 0                 /* added to the cell ID for descrambling */
#endif
#define NF 20000                 /* 800 Hz bins */
#define NB 9600                  /* 7.68 MS/s baseband */
#define FB 7.68e6
#define LB 7862                  /* baseband samples per snapshot */
#define NP 2560                  /* 2.048 MS/s correlator output */
#define LP 1956
#define BP 10240                 /* bins in 5 ms */
#define TS (1 / 30.72e6)
#define MAXF 1000
static float pct(const float *v, int n, double q) { static float t[NF]; if (n > NF) die("pct"); memcpy(t, v, 4 * n); return nth(t, n, (int)(q * (n - 1) + 0.5)); }

/* LTE sequences, 3GPP TS 36.211 */
static cf CR[20][2][50]; static int CK[2]; static int cr_id = -1;                    /* port 0, 25 resource blocks; index into the 300 carriers = 6 m + CK */
static void crs(int id) { if (cr_id == id) return; cr_id = id; for (int ns = 0; ns < 20; ns++) for (int q = 0; q < 2; q++) { uint8_t c[280]; const int l = q ? 4 : 0; gold(1024u * (7 * (ns + 1) + l + 1) * (2 * id + 1) + 2 * id + 1, 270, c); for (int m = 0; m < 50; m++) CR[ns][q][m] = CMPLXF(1 - 2 * c[2 * (m + 85)], 1 - 2 * c[2 * (m + 85) + 1]) * (float)M_SQRT1_2; } CK[0] = id % 6; CK[1] = (3 + id % 6) % 6; }
static cf ZC[3][62]; static float SS[2][168][3][62]; static int KC(int i) { return i < 150 ? i - 150 : i - 149; }
static double OFF(int l) { return (l == 0 ? 160 : 2352 + 2192 * (l - 1)) * TS; }

/* the dwell */
static int S; static uint8_t *raw; static float *shf; static double *t, *x, *host, *us; static float *ok; static int16_t (*Z)[LB][2]; static uint16_t *PW[3][3]; static double ppm = 0, foff, res; static int k0; static float zs = 256;
static void load(const char *p) {
    FILE *f = fopen(p, "rb"); if (!f) die("open"); uint8_t h[5]; static uint8_t b[1 << 17]; uint32_t n; raw = xa((size_t)MAXF * NS); shf = xa(4 * MAXF); t = xa(8 * MAXF); x = xa(8 * MAXF); host = xa(8 * MAXF); us = xa(8 * MAXF); ok = xa(4 * MAXF);
    while (S < MAXF && fread(h, 1, 5, f) == 5) { memcpy(&n, h + 1, 4); if (n > sizeof b || fread(b, 1, n, f) != n) break; hdr g; if (h[0] != 'F' || n < 8 + sizeof(hdr) + NS) continue; memcpy(&g, b + 8, sizeof g); if (!S && fabs(g.mhz - 4 - fmhz) < 0.6) lo_mhz = g.mhz; if (g.mhz != lo_mhz || g.n != NS || g.fmt != 4 || g.rate != 6 || g.shift >= 16) continue; const uint8_t *q = b + 8 + sizeof g; int mn = 255, mx = 0; for (int i = 0; i < 2048; i++) { if (q[i] < mn) mn = q[i]; if (q[i] > mx) mx = q[i]; } if (mn == mx) continue; memcpy(raw + (size_t)S * NS, q, NS); shf[S] = (float)(1u << g.shift); memcpy(&host[S], b, 8); us[S] = g.us * 1e-6; t[S++] = g.t0 / 160e6 / (1 + ppm * 1e-6); }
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
/* The PSS filter is one carrier spacing wide: from half of that, 7.5 kHz, a false peak next to the right one is the higher one. So there are three filters, tuned to 0 and +-8.4 kHz, for steps of 400 Hz, lo to hi. The outer ones begin where they hear a satellite better than the first one does: without a step close to its place it would get a wrong Doppler and drift in confirm() */
#define RINGS 3
static const struct { double hz; int lo, hi; } RING[RINGS] = {{0, -15, 15}, {8400, 11, 26}, {-8400, -26, -11}};
static double carrier; static int blanked;
static void prep(void) {
    P2 = mk(NF, -1); plan *pb = mk(NB, 1), *pp = mk(NP, 1); foff = FC / (1 + ppm * 1e-6) - LO; k0 = lrint(foff / 800); res = foff - 800.0 * k0; float *lev = xa(4 * S), p[NS / 64]; for (int i = 0; i < S; i++) lev[i] = blockp(i, p); const float L = 2.5f * pct(lev, S, 0.25);
    float *m = xa(4 * NF), *pw = xa(4 * NF); double *pm = xa(8 * NF); int nu = 0; for (int i = 0; i < S; i++) { ok[i] = whiten(i, L, pw); if (ok[i] < 0.5f) continue; nu++; for (int k = 0; k < NF; k++) { m[k] += crealf(X[k]) * crealf(X[k]) + cimagf(X[k]) * cimagf(X[k]); pm[k] += pw[k]; } }
    if (nu < 40) die("too few clean snapshots"); for (int k = 0; k < NF; k++) m[k] /= nu; const float md = pct(m, NF, 0.5); float *d = xa(4 * NF); for (int k = 0; k < NF; k++) d[k] = fabsf(m[k] - md); const float th = md + 6 * 1.4826f * pct(d, NF, 0.5); uint8_t *bad = xa(NF); for (int k = 0; k < NF; k++) if (m[k] > th) for (int j = -2; j <= 2; j++) bad[(k + j + NF) % NF] = 1;
    double a = 0, c = 0; int na = 0, nc = 0; for (int k = 0; k < NF; k++) { blanked += bad[k]; const double fr = lo_mhz + (k < NF / 2 ? k : k - NF) * 8e-4; if (bad[k]) continue; if (fr >= fmhz - 2.25 && fr <= fmhz + 2.25) { a += pm[k]; na++; } if (fr >= lo_mhz + 2 && fr <= lo_mhz + 6) { c += pm[k]; nc++; } } carrier = (na > 0 && nc > 0 && a > 0 && c > 0) ? 10 * log10(a / na / (c / nc)) : 0.0;
    static cf TR[RINGS][3][1251]; for (int ring = 0; ring < RINGS; ring++) for (int r = 0; r < 3; r++) { cf (*T)[1251] = TR[ring]; double e = 0; for (int b = -625; b <= 625; b++) { double complex s = 0; for (int k = 0; k < 62; k++) { const double f = (k < 31 ? k - 31 : k - 30) * 15e3 + RING[ring].hz - b * 800.0, w = M_PI * f / 15e3; s += ZC[r][k] * (fabs(w) < 1e-9 ? 1.0 : sin(w) / w * cexp(I * w)); } T[r][b + 625] = conj(s); e += creal(s * conj(s)); } for (int b = 0; b < 1251; b++) T[r][b] *= 1 / sqrt(e); }
    Z = xa((size_t)S * sizeof *Z); for (int ring = 0; ring < RINGS; ring++) for (int r = 0; r < 3; r++) PW[ring][r] = xa((size_t)S * LP * 2); static cf B[NB], y[NB], C[NP], v[NP]; const float g = 1 / sqrtf(NF);
    for (int i = 0; i < S; i++) { if (ok[i] < 0.5f) continue; whiten(i, L, NULL); for (int k = 0; k < NF; k++) if (bad[k]) X[k] = 0;
        for (int k = -NB / 2; k < NB / 2; k++) B[(k + NB) % NB] = X[((k0 + k) % NF + NF) % NF]; fft(pb, B, y); for (int j = 0; j < LB; j++) { const float q = g * zs; float a1 = crealf(y[j]) * q, b1 = cimagf(y[j]) * q; Z[i][j][0] = a1 > 32000 ? 32000 : a1 < -32000 ? -32000 : a1; Z[i][j][1] = b1 > 32000 ? 32000 : b1 < -32000 ? -32000 : b1; }
        for (int ring = 0; ring < RINGS; ring++) for (int r = 0; r < 3; r++) { memset(C, 0, sizeof C); for (int b = -625; b <= 625; b++) C[(b + NP) % NP] = X[((k0 + b) % NF + NF) % NF] * TR[ring][r][b + 625]; fft(pp, C, v); for (int j = 0; j < LP; j++) { const float q = (crealf(v[j]) * crealf(v[j]) + cimagf(v[j]) * cimagf(v[j])) * 256; PW[ring][r][(size_t)i * LP + j] = q > 65535 ? 65535 : q; } } }
    free(raw); raw = NULL; free(m); free(pw); free(pm); free(d); free(bad); free(lev); free(pb->w); free(pb); free(pp->w); free(pp);
}

/* one OFDM symbol at time u after the start of snapshot i, Doppler fi: the 300 carriers, or only the 62 in the middle, which are all that PSS and SSS have */
typedef struct { int i, ns, l; float xx, u; cf g[300]; } sym;
static plan *P5; static sym *Y; static int ny, cy;
static double tau_at(double tau, double f, double a, double d) { return tau - (f * d + 0.5 * a * d * d) / fmhz; }
/* y[k] *= e^(i (a + b k)). Eight at a time, each with its own factor that goes on by eight steps. unit() stands alone because GCC 14.2, the compiler of Raspberry Pi OS, breaks off with an internal error when it sees the two cexp() side by side */
static __attribute__((noinline)) double complex unit(double x) { return cexp(I * x); }
static void turn(cf *y, int n, double a, double b) { double complex q = unit(a), s = unit(b); cf r[8]; for (int m = 0; m < 8; m++) r[m] = q, q *= s; s *= s; s *= s; s *= s; const cf s8 = s; int k = 0; for (; k + 8 <= n; k += 8) for (int m = 0; m < 8; m++) { y[k + m] *= r[m]; r[m] *= s8; } for (int m = 0; m < 8 && k < n; m++, k++) y[k] *= r[m]; }
static void demod(int i, double u, double fi, cf *g, int all) { static cf b[512], o[512]; const int j = ceil(u * FB - 1e-6), n = all ? 150 : 31; const double w = -2 * M_PI * (res + fi) / FB, e = -2 * M_PI * 15e3 * (j / FB - u); const float q = 1 / (zs * sqrtf(512)); for (int k = 0; k < 512; k++) b[k] = CMPLXF(Z[i][j + k][0], Z[i][j + k][1]) * q; turn(b, 512, w * j, w); fft(P5, b, o); memcpy(g + 150 - n, o + 512 - n, n * sizeof *g); memcpy(g + 150, o + 1, n * sizeof *g); turn(g + 150 - n, n, -e * n, e); turn(g + 150, n, e, e); }      /* the carriers -n to -1 and 1 to n */
static double TM, TA, TB;      /* amps() uses the snapshots from TA to TB, and counts their time from TM. track() sets that to all and 0 */
/* symbols wanted: bit 0 CRS, bit 1 PSS+SSS, bit 2 PBCH, bit 3 all of subframes 1, 5 and 6, bit 4 PSS alone */
static void track(const int *sel, int n, double f, double a, double tau, double tr, int want) {
    ny = 0; TM = 0; TA = -1e9; TB = 1e9; for (int e = 0; e < n; e++) { const int i = sel[e]; const double d = x[i] - tr, fi = f + a * d; double s0 = fmod(tau_at(tau, f, a, d) * 1e-6 - t[i], 10e-3); if (s0 > 0) s0 -= 10e-3; if (s0 <= -10e-3) s0 += 10e-3;
        for (int q = 0; q < 60; q++) { const int ns = q % 20; const double b = s0 + q * 5e-4; if (b > 1.1e-3 || b < -6e-4) continue; for (int l = 0; l < 14; l++) { const int ll = l < 7 ? l : l - 7 + 10; /* 10.. = PBCH symbols 0..3 */ if (l < 7 ? !((want & 1 && (l == 0 || l == 4)) || (want & 18 && ns % 10 == 0 && l >= (want & 2 ? 5 : 6)) || (want & 8 && (ns / 2 % 5 == 1 || ns / 2 == 5))) : !(want & 4 && ns == 1 && l < 11)) continue; const double u = b + OFF(l < 7 ? l : l - 7); if (u < 0 || (int)ceil(u * FB - 1e-6) + 512 > LB) continue;
            if (ny == cy) { cy = cy ? 2 * cy : 1024; Y = realloc(Y, cy * sizeof(sym)); if (!Y) die("memory"); } sym *y = &Y[ny++]; y->i = i; y->ns = ns; y->l = ll; y->xx = d; y->u = u; demod(i, u, fi, y->g, want & 13); } } }
}
/* CRS amplitude per snapshot, normalised so that noise gives a constant mean; returns number of snapshots */
static cf (*R)[50]; static int cR, *ro, nr; static struct { float x, u; int c, i; } *rw;                          /* carrier products with the conjugate reference, a row for each symbol, in Y it is number ro. rw: what amps() needs to know of it, close together: xx, u to the middle of the symbol, first carrier, snapshot */
static void ref(int id) { crs(id); if (cR < ny) { cR = cy; R = realloc(R, (size_t)cR * sizeof *R); ro = realloc(ro, (size_t)cR * sizeof *ro); rw = realloc(rw, (size_t)cR * sizeof *rw); if (!R || !ro || !rw) die("memory"); } nr = 0; for (int s = 0; s < ny; s++) if (Y[s].l == 0 || Y[s].l == 4) { const int q = Y[s].l == 4; for (int m = 0; m < 50; m++) R[nr][m] = Y[s].g[6 * m + CK[q]] * conjf(CR[Y[s].ns][q][m]); rw[nr].x = Y[s].xx; rw[nr].u = Y[s].u + 33.3e-6; rw[nr].c = CK[q]; rw[nr].i = Y[s].i; ro[nr++] = s; } }
static int amps(double df, double da, double dt, cf *A, int *who) {
    static cf (*T)[3]; static int cT; if (cT < nr) { cT = cR; T = realloc(T, cT * sizeof *T); if (!T) die("memory"); } const float f = df, a = da, d = dt, tm = TM, mhz = fmhz; int n = 0;
    /* how to turn a row: both halves of the band begin with their own phase, and then every step is the same. In a loop of its own, so that the sines come from the vector library where there is one */
    for (int s = 0; s < nr; s++) { const float x = rw[s].x - tm, st = 2 * (float)M_PI * 0.015f * (d - (f + 0.5f * a * x) * x / mhz), ph = 2 * (float)M_PI * (f + a * x) * rw[s].u, c = rw[s].c, p = st * (c - 150) - ph, q = st * (c + 1) - ph; T[s][0] = CMPLXF(cosf(p), sinf(p)); T[s][1] = CMPLXF(cosf(q), sinf(q)); T[s][2] = CMPLXF(cosf(6 * st), sinf(6 * st)); }
    for (int s = 0, e; s < nr; s = e) { for (e = s + 1; e < nr && rw[e].i == rw[s].i;) e++; if (rw[s].x < TA || rw[s].x > TB) continue;
        cf v[28] = {0}, h[4] = {0}; for (int k = s; k < e; k++) { const cf lo = T[k][0], hi = T[k][1]; const cf *restrict r = R[k]; for (int m = 0; m < 25; m++) v[m] += r[m] * lo + r[m + 25] * hi; }
        const cf w = T[s][2], w2 = w * w, w4 = w2 * w2; for (int m = 24; m >= 0; m -= 4) for (int k = 0; k < 4; k++) h[k] = h[k] * w4 + v[m + k];      /* the sum of v[m] * w^m */
        A[n] = (h[0] + w * h[1] + w2 * (h[2] + w * h[3])) / sqrtf(50 * (e - s)); if (who) who[n] = rw[s].i; n++; } return n; }
static double pwr(const cf *A, int n) { double s = 0; for (int i = 0; i < n; i++) s += crealf(A[i]) * crealf(A[i]) + cimagf(A[i]) * cimagf(A[i]); return s; }
static cf AA[MAXF]; static double S0;
static double zcrs(double df, double da, double dt) { const int n = amps(df, da, dt, AA, NULL); return n && S0 > 0 ? (pwr(AA, n) / S0 - n) / sqrt(n) : -9; }
/* steps in Doppler, drift and delay, coarse to fine, as long as one of them makes the fit better. dr 0: the drift stays. The last ones are that fine because of the delay: 0.005 us too much, and the drift is 10 Hz/s off */
static double climb(double *g, int from, int to, int dr) { static const double ST[6][3] = {{40, 20, 0.08}, {20, 10, 0.04}, {10, 5, 0.02}, {5, 2.5, 0.01}, {2.5, 1.2, 0.005}, {1.2, 0.6, 0.0025}}; double b = zcrs(g[0], g[1], g[2]);
    for (int L = from; L < to; L++) for (int it = 0; it < 8; it++) { int bi = -1; for (int k = 0; k < 6; k++) { if (!dr && k / 2 == 1) continue; double h[3] = {g[0], g[1], g[2]}; h[k / 2] += k & 1 ? -ST[L][k / 2] : ST[L][k / 2]; const double z = zcrs(h[0], h[1], h[2]); if (z > b) b = z, bi = k; } if (bi < 0) break; g[bi / 2] += bi & 1 ? -ST[L][bi / 2] : ST[L][bi / 2]; }
    return b; }
static uint32_t rs = 1; static int rid(int not) { int v; do { rs = rs * 1664525u + 1013904223u; v = (rs >> 8) % 504; } while (v == not); return v; }

/* SSS with the channel taken from the PSS: cell ID, half frame, delay of the frame start */
static double sss_id(const int *sel, int n, int r, double f, double ph, double tc, int *id, double *tau) {
    double be = -1, bd = 0; for (int k = -4; k <= 4; k++) { double e = 0; track(sel, n, f, 0, ph + 0.125 * k - OFF(6) * 1e6, tc, 16); for (int s = 0; s < ny; s++) if (Y[s].l == 6) { cf h = 0; for (int c = 0; c < 62; c++) h += Y[s].g[119 + c] * conjf(ZC[r][c]); e += crealf(h) * crealf(h) + cimagf(h) * cimagf(h); } if (e > be) be = e, bd = 0.125 * k; }
    track(sel, n, f, 0, ph + bd - OFF(6) * 1e6, tc, 2); static double Q[2][168]; memset(Q, 0, sizeof Q); double v = 0; for (int s = 0; s + 1 < ny; s++) { if (Y[s].l != 5 || Y[s + 1].l != 6 || Y[s].i != Y[s + 1].i) continue; cf h = 0; for (int c = 0; c < 62; c++) h += Y[s + 1].g[119 + c] * conjf(ZC[r][c]); h /= 62; float w[62]; for (int c = 0; c < 62; c++) w[c] = crealf(conjf(h) * Y[s].g[119 + c]); for (int hf = 0; hf < 2; hf++) for (int a = 0; a < 168; a++) { const float *q = SS[(Y[s].ns == 10) ^ hf][a][r]; float z = 0; for (int c = 0; c < 62; c++) z += q[c] * w[c]; Q[hf][a] += z; } v += (crealf(h) * crealf(h) + cimagf(h) * cimagf(h)) * 31; }
    int bh = 0, ba = 0; for (int hf = 0; hf < 2; hf++) for (int a = 0; a < 168; a++) if (Q[hf][a] > Q[bh][ba]) bh = hf, ba = a; *id = 3 * ba + r; *tau = fmod(ph + bd - OFF(6) * 1e6 + bh * 5e3 + 1e4, 1e4); return v > 0 ? Q[bh][ba] / sqrt(v) : 0;
}

/* MIB: all 144 x 1024 messages. The code is linear, so a codeword's signs are (bandwidth, PHICH, ports) x (frame number), CH x CS. CS[k]: which bits of the frame number turn coded bit k around. So the sums for all 256 of them are a Walsh-Hadamard transform. The 144 go side by side, 16 at a time: that makes vectors, and fits into the smallest cache */
static float CH[9][120][16], SC[9][1024][16]; static uint8_t CS[120]; static int RM[1920];
static void enc(uint32_t mib, uint16_t mask, float *o) { uint8_t b[40]; uint32_t c = 0; for (int i = 0; i < 24; i++) { b[i] = mib >> (23 - i) & 1; c ^= b[i] << 15; c = c & 0x8000 ? (c << 1 ^ 0x1021) & 0xffff : c << 1 & 0xffff; } c ^= mask; for (int i = 0; i < 16; i++) b[24 + i] = c >> (15 - i) & 1; int s = 0; for (int i = 34; i < 40; i++) s = s >> 1 | b[i] << 5; static const int G[3] = {0133, 0171, 0165}; for (int k = 0; k < 40; k++) { const int r = b[k] << 6 | s; for (int j = 0; j < 3; j++) o[40 * j + k] = 1 - 2 * __builtin_parity(r & G[j]); s = r >> 1; } }
static void mibtab(void) {
    static const uint16_t MK[3] = {0, 0xffff, 0x5555}; int w[120], n = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int r = 0; r < 2; r++) { const int i = 32 * r + PC[c] - 24; if (i >= 0) w[n++] = 40 * j + i; } for (int i = 0; i < 1920; i++) RM[i] = w[i % 120];
    float c[120]; for (int h = 0; h < 144; h++) { enc((uint32_t)(h / 24) << 21 | (uint32_t)(h / 3 % 8) << 18, MK[h % 3], c); for (int k = 0; k < 120; k++) CH[h / 16][k][h % 16] = c[k]; } for (int b = 0; b < 8; b++) { enc(1u << (10 + b), 0, c); for (int k = 0; k < 120; k++) CS[k] |= (c[k] < 0) << b; }
}
typedef struct { long long n; float q[480]; } pb; static pb *PB; static int npb, cpb;
static void mib(int id, double *best, double *runner, int *hb, int *sb) { uint8_t g[1920]; gold(id, 1920, g); memset(SC, 0, sizeof SC); double e = 0; long long n0 = PB[0].n; for (int i = 1; i < npb; i++) if (PB[i].n < n0) n0 = PB[i].n;
    for (int i = 0; i < npb; i++) { for (int k = 0; k < 480; k++) e += PB[i].q[k] * PB[i].q[k]; const int d = (int)((PB[i].n - n0) % 1024); for (int j = 0; j < 4; j++) { float w[120] = {0}; for (int k = 0; k < 480; k++) w[RM[480 * j + k]] += g[480 * j + k] ? -PB[i].q[k] : PB[i].q[k]; for (int p = 0; p < 9; p++) { float T[256][16] = {{0}}; for (int k = 0; k < 120; k++) for (int h = 0; h < 16; h++) T[CS[k]][h] += CH[p][k][h] * w[k];
        for (int b = 1; b < 256; b *= 4) for (int s = 0; s < 256; s++) if (!(s & 3 * b)) { float *restrict k = T[s], *restrict l = T[s + b], *restrict m = T[s + 2 * b], *restrict n = T[s + 3 * b]; for (int h = 0; h < 16; h++) { const float u = k[h] + l[h], v = k[h] - l[h], x = m[h] + n[h], y = m[h] - n[h]; k[h] = u + x; l[h] = v + y; m[h] = u - x; n[h] = v - y; } }
        for (int s = 0; s < 256; s++) for (int h = 0; h < 16; h++) SC[p][(4 * s + j - d) & 1023][h] += T[s][h]; } } }
    float b = -1e9f, r = -1e9f; *hb = *sb = 0; for (int p = 0; p < 9; p++) for (int s = 0; s < 1024; s++) for (int h = 0; h < 16; h++) { const float v = SC[p][s][h]; if (v > b) r = b, b = v, *hb = 16 * p + h, *sb = s; else if (v > r) r = v; } const double se = e > 0 ? sqrt(e) : 1.0; *best = e > 0 ? b / se : -9; *runner = e > 0 ? r / se : -9; }

/* SIB1, SIB2, SIB3 on the PDSCH: 25 resource blocks, one port. First as over the US: control region of 3 symbols, 6 blocks from sib1_rb_start on. If that fails, as its DCI says. TS 36.211 6.3 to 6.8, TS 36.212 5.1 and 5.3 */
typedef struct { cf g[14][300]; } grid; enum { RV0, RV2, RV3, RV1, SI2A, SI2B, SI3, NSW }; static grid SW[NSW];      /* summed soft values: subframe 5 by frame / 2 mod 4; frame mod 32 = 0 subframes 1 and 6; frame mod 32 = 2 subframe 1 */
typedef struct { int g, rv, sf; } part; typedef struct { int start, len, cfi, tbs; } alloc; typedef struct { char s1[99], s2[99], s3[99]; alloc a; int dci; } sibs;
static cf CT[MAXF][3][300]; static int cv[MAXF];      /* the control region of every subframe 5 in SW by itself: that of snapshot i, and which of RV0 to RV1 it is, or -1 if it has none */
static int slotof(int sfn, int sf) { return sf == 5 ? (sfn % 2 == SIB_FRAME ? RV0 + sfn / 2 % 4 : -1) : sfn % 32 == 0 ? (sf == 1 ? SI2A : SI2B) : sfn % 32 == 2 && sf == 1 ? SI3 : -1; }
static void solve(double *A, double complex *b, int n) { for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) { const double q = A[n * j + i] / A[n * i + i]; for (int k = i; k < n; k++) A[n * j + k] -= q * A[n * i + k]; b[j] -= q * b[i]; } for (int i = n - 1; i >= 0; i--) { for (int k = i + 1; k < n; k++) b[i] -= A[n * i + k] * b[k]; b[i] /= A[n * i + i]; } }
/* one piece: channel of every snapshot from its own CRS (common delay and Doppler first, then its own, then a polynomial over the carriers), soft values added into SW */
static void soft(const int *sel, int n, int id, double f, double a, double tau, double tm, long long n0, int f0) {
    enum { NG = 61, NW = 41 }; static cf E[2][NG][50]; static float M[NW][NG]; static cf (*Q)[NG]; static int cQ; track(sel, n, f, a, tau, tm, 9); ref(id); if (!nr) return; if (cQ < nr) { cQ = nr; Q = realloc(Q, cQ * sizeof *Q); if (!Q) die("memory"); }
#define KK(q, m) (KC(6 * (m) + CK[q]) / 150.0)
#define TT(r) ((Y[ro[r]].u - 5e-4) * 1e3)
    for (int q = 0; q < 2; q++) for (int g = 0; g < NG; g++) for (int m = 0; m < 50; m++) E[q][g][m] = cexp(-I * (g * 0.1 - 3) * KK(q, m)); memset(M, 0, sizeof M);
    for (int r = 0; r < nr;) { int e = r; float p = 0; while (e < nr && Y[ro[e]].i == Y[ro[r]].i) { for (int m = 0; m < 50; m++) p += crealf(R[e][m]) * crealf(R[e][m]) + cimagf(R[e][m]) * cimagf(R[e][m]); for (int g = 0; g < NG; g++) { const cf *w = E[Y[ro[e]].l == 4][g]; cf v = 0; for (int m = 0; m < 50; m++) v += R[e][m] * w[m]; Q[e][g] = v; } e++; }
        if (e - r > 1 && p > 0) for (int w = 0; w < NW; w++) { cf v[NG] = {0}; for (int k = r; k < e; k++) { const cf h = cexp(-I * (w * 0.02 - 0.4) * 2 * M_PI * TT(k)); for (int g = 0; g < NG; g++) v[g] += Q[k][g] * h; } for (int g = 0; g < NG; g++) M[w][g] += (crealf(v[g]) * crealf(v[g]) + cimagf(v[g]) * cimagf(v[g])) / p; } r = e; }
    int bw = 0, bg = 0; for (int w = 0; w < NW; w++) for (int g = 0; g < NG; g++) if (M[w][g] > M[bw][bg]) bw = w, bg = g;
    for (int r = 0, s = 0; r < nr;) { int e = r; const int i = Y[ro[r]].i; while (e < nr && Y[ro[e]].i == i) e++; while (Y[s].i != i) s++; int z = s, any = 0, to[64]; const double dx = x[i] - tm;
        for (; z < ny && Y[z].i == i; z++) { const sym *y = &Y[z]; const long long N = llrint((t[i] + y->u - y->ns * 5e-4 - OFF(y->l) - tau_at(tau, f, a, dx) * 1e-6) / 0.01); const int sf = y->ns / 2; to[z - s] = sf == 1 || sf == 5 || sf == 6 ? slotof((int)(((f0 + N - n0) % 1024 + 1024) % 1024), sf) : -1; any |= to[z - s] >= 0; }
        if (any && e - r > 1) { static double complex v[64 * 50]; static double kk[64 * 50], tt[64 * 50]; const int nn = 50 * (e - r); double g0 = bg * 0.1 - 3, w0 = (bw * 0.02 - 0.4) * 2 * M_PI, s0 = 0, nv = 0; double complex co[4] = {0}; int o = 1; for (int k = r; k < e; k++) for (int m = 0; m < 50; m++) kk[50 * (k - r) + m] = KK(Y[ro[k]].l == 4, m), tt[50 * (k - r) + m] = TT(k);
#define TURN double complex m1 = 0; for (int k = 0; k < nn; k++) m1 += v[k] = R[r + k / 50][k % 50] * cexp(-I * (g0 * kk[k] + w0 * tt[k])); m1 /= nn;
            { TURN double va = 0; for (int k = 0; k < nn; k++) va += creal((v[k] - m1) * conj(v[k] - m1)); s0 = creal(m1 * conj(m1)) * nn * nn / fmax(va, 1e-12); }
            if (s0 > 40) for (int it = 0; it < 5; it++) { TURN double A[9] = {0}; double complex b[3] = {0}; const double m2 = creal(m1 * conj(m1)); if (m2 <= 0) break; for (int k = 0; k < nn; k++) { const double c[3] = {1, kk[k], tt[k]}, im = cimag(v[k] * conj(m1)) / m2; for (int p = 0; p < 3; p++) { for (int q = 0; q < 3; q++) A[3 * p + q] += c[p] * c[q]; b[p] += c[p] * im; } } solve(A, b, 3); g0 += fmax(-0.3, fmin(0.3, creal(b[1]))); w0 += fmax(-0.3, fmin(0.3, creal(b[2]))); }
            { TURN (void)m1; o = s0 > 200 ? 4 : s0 > 60 ? 2 : 1; double A[16] = {0}; for (int k = 0; k < nn; k++) { double c[4] = {1, kk[k], kk[k] * kk[k], kk[k] * kk[k] * kk[k]}; for (int p = 0; p < o; p++) { for (int q = 0; q < o; q++) A[o * p + q] += c[p] * c[q]; co[p] += c[p] * v[k]; } } solve(A, co, o); for (int k = 0; k < nn; k++) { const double complex d = v[k] - (co[0] + kk[k] * (co[1] + kk[k] * (co[2] + kk[k] * co[3]))); nv += creal(d * conj(d)); } nv = fmax(nv / (nn - o), 1e-12); }
            for (int j = s; j < z; j++) if (to[j - s] >= 0) { const int l = Y[j].ns % 2 * 7 + Y[j].l; cf *d = SW[to[j - s]].g[l], *own = NULL; if (to[j - s] <= RV1 && l < 3) { if (cv[i] < 0) memset(CT[i], 0, sizeof *CT), cv[i] = to[j - s]; own = CT[i][l]; }
                const double p = w0 * (Y[j].u - 5e-4) * 1e3; for (int c = 0; c < 300; c++) { const double k = KC(c) / 150.0; const double complex h = (co[0] + k * (co[1] + k * (co[2] + k * co[3]))) * cexp(I * (g0 * k + p)); const cf b = Y[j].g[c] * conj(h) * (2 * M_SQRT2 / nv); d[c] += b; if (own) own[c] = b; } } }
        r = e; s = z; }
}
/* one transport block with CRC-24A; hex string of the message, or 0 */
static int block(const part *P, int np, int id, alloc A, char *hex) {
    static const int QPP[][3] = {{96, 11, 24}, {128, 15, 32}, {144, 17, 108}, {168, 101, 84}, {200, 13, 50}, {232, 85, 58}, {248, 33, 62}, {280, 103, 210}, {352, 21, 44}, {416, 25, 52}}; int f1 = 0, f2 = 0; for (int i = 0; i < 10; i++) if (QPP[i][0] == A.tbs + 24) f1 = QPP[i][1], f2 = QPP[i][2]; if (!f1) return 0;      /* TS 36.212 table 5.1.3-3 */
    const int K = A.tbs + 24, D = K + 4, r = (D + 31) / 32, n = 32 * r, nd = n - D;
    float d[3 * 420] = {0}; int w[3 * 448], any = 0; static uint8_t c[2 * 13 * 300]; uint8_t o[416]; for (int k = 0; k < n; k++) { const int i = PT[k / r] + 32 * (k % r), j = (i + 1) % n; w[k] = i >= nd ? i - nd : -1; w[n + 2 * k] = i >= nd ? D + i - nd : -1; w[n + 2 * k + 1] = j >= nd ? 2 * D + j - nd : -1; }
    for (int p = 0; p < np; p++) { int e = 0, at = r * (24 * P[p].rv + 2); gold(SI_RNTI << 14 | P[p].sf << 9 | id, sizeof c, c); for (int s = A.cfi; s < 14; s++) for (int k = 12 * A.start; k < 12 * (A.start + A.len); k++) { const int l = s % 7; if ((l == 0 && k % 6 == id % 6) || (l == 4 && k % 6 == (id + 3) % 6) || (P[p].sf == 5 && (s == 5 || s == 6) && k >= 114 && k < 186)) continue; const cf v = SW[P[p].g].g[s][k]; for (int q = 0; q < 2; q++, e++) { while (w[at % (3 * n)] < 0) at++; const float b = q ? cimagf(v) : crealf(v); d[w[at++ % (3 * n)]] += 0.8f * (c[e] ? -b : b); any |= b != 0; } } }
    if (!any || !turbo(d, K, f1, f2, 12, o)) return 0;
    for (int i = 0; i < A.tbs / 8; i++) { int v = 0; for (int k = 0; k < 8; k++) v = v << 1 | o[8 * i + k]; sprintf(hex + 2 * i, "%02x", v); } return 1;
}
/* PDCCH, common search space: the control message in front of SIB1 (DCI 1A with SI-RNTI) says where the block is. One alone is too weak, so those of all subframes are put together. Code and CRC are linear: what differs between two messages turns around coded bits that are known.
 * The redundancy version differs, and is known. Three bits are a process number. Here it is reserved (TS 36.212 5.3.3.1.3): phones ignore it, and a network can fill it as it likes. The satellites over the US always send 0. So does one of two real networks of phone masts, but the other one sends another number nearly every time (tower_sib1.c).
 * If it is always the same, the sum of all subframes is decoded. If not, that sum is destroyed. But two coded bits that the number turns around together keep their product. The sum of these products, and of the bits that it never turns around, says how well a message fits, and a Walsh-Hadamard transform says it for all messages at once.
 * x: the 14 bits of a message that count, 9 for the allocation, 4 of the MCS, which is 8 at most, and one for the column of the size table. Soft values are half a log likelihood ratio here, with the factor 0.8 as in block(): only so a product counts as much as a single bit should */
enum { NM = 193, K1 = 41, NY = 3 * K1, NX = 1 << 14, TRY = 3 }; typedef struct { float z; alloc a; } grant;
static const int XAT[17] = {10, 9, 8, 7, 6, 5, 4, 3, 2, 15, 14, 13, 12, 23, 18, 17, 16};      /* where x and the process number are in the message */
static struct { int x, h; float s0, rv[4]; } CB[NY]; static uint8_t PR[600][2]; static int npr;      /* of every coded bit: which bits of x and of the process number turn it around, its sign if all of them are 0, and what the redundancy version does to it. PR: pairs that the number turns around together, 507 */
static void coded(uint32_t m, uint32_t mask, uint8_t *o) { static const uint8_t G[3] = {0133, 0171, 0165}; uint8_t b[K1]; for (int i = 0; i < 25; i++) b[i] = m >> i & 1; const uint32_t c = crc(b, 25, 0x1021, 16) ^ mask; for (int i = 0; i < 16; i++) b[25 + i] = c >> (15 - i) & 1; for (int i = 0; i < K1; i++) { int g = 0; for (int q = 0; q < 7; q++) g |= b[(i - q + K1) % K1] << (6 - q); for (int j = 0; j < 3; j++) o[3 * i + j] = __builtin_parity(g & G[j]); } }
static void dcitab(void) {
    static const int RV[4] = {0, 2, 3, 1}; uint8_t o[NY]; for (int i = 0; i < 17; i++) { coded(1u << XAT[i], 0, o); for (int e = 0; e < NY; e++) if (i < 14) CB[e].x |= o[e] << i; else CB[e].h |= o[e] << (i - 14); }
    coded(1, SI_RNTI, o); for (int e = 0; e < NY; e++) CB[e].s0 = 1 - 2 * o[e]; for (int v = 0; v < 4; v++) { coded((uint32_t)(RV[v] >> 1) << 20 | (uint32_t)(RV[v] & 1) << 21, 0, o); for (int e = 0; e < NY; e++) CB[e].rv[v] = 1 - 2 * o[e]; }
    for (int i = 0; i < NY; i++) for (int j = 0; j < i; j++) if (CB[i].h && CB[i].h == CB[j].h) PR[npr][0] = i, PR[npr++][1] = j;
}
/* one more message that fits, z: how well. B: the TRY blocks that the best ones grant, the best first */
static void offer(grant *B, float z, int x, int cfi) {
    static const int T[2][16] = {{32, 56, 72, 104, 120, 144, 176, 224, 256}, {56, 88, 144, 176, 208, 224, 256, 328, 392}}; const int riv = x & 511, tbs = T[x >> 13][x >> 9 & 15]; if (riv > 324 || tbs < 72 || tbs == 88) return;      /* 25 * 26 / 2 allocations, TS 36.213 7.1.6.3 */
    int s = riv % 25, n = riv / 25 + 1, j = 0; if (s + n > 25) s = 24 - s, n = 27 - n; const grant g = {z, {s, n, cfi, tbs}}; while (j < TRY - 1 && memcmp(&B[j].a, &g.a, sizeof g.a)) j++; if (z <= B[j].z) return; for (; j && B[j - 1].z < z; j--) B[j] = B[j - 1]; B[j] = g;
}
static void dci1a(int id, int phich, int cfi, grant *B) {
    if (phich & 4) return;      /* extended PHICH spans 3 symbols */
    static const int NG[4] = {1, 3, 6, 12}; const int g = (NG[phich & 3] * 25 + 47) / 48, N = 46 - 3 * g + 75 * (cfi - 1), RR = (N + 31) / 32; if (!npr) dcitab();
    uint8_t used[50] = {0}; int fr[50], nf = 0, ord[NM], of[NM], no = 0, m = 0; for (int i = 0; i < 4; i++) used[(id % 50 + i * 25 / 2) % 50] = 1; for (int k = 0; k < 50; k++) if (!used[k]) fr[nf++] = k; for (int a = 0; a < g; a++) for (int i = 0; i < 3; i++) used[fr[(id + a + i * nf / 3) % nf]] = 1;      /* PCFICH + g PHICH groups */
    for (int k = 0; k < 300; k++) for (int l = 0; l < cfi; l++) if (l ? k % 4 == 0 : k % 6 == 0 && !used[k / 6]) ord[no++] = 300 * l + k; if (no != N) die("REG count");
    int z[NM]; for (int c = 0; c < 32; c++) for (int q = 0; q < RR; q++) { const int i = 32 * q + PC[c] - (32 * RR - N); if (i >= 0) z[m++] = i; } for (int i = 0; i < N; i++) of[z[(i + id) % N]] = ord[i]; int ci[NY]; m = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int q = 0; q < 2; q++) { const int i = 32 * q + PC[c] - (64 - K1); if (i >= 0) ci[m++] = 3 * i + j; }
    float sum[6][NY] = {{0}}, pr[6][600] = {{0}}; uint8_t sc[8 * NM]; gold(5 << 9 | id, 8 * N, sc);
#define PLACES for (int L = 4, w = 0; L <= 8; L += 4) for (int c = 0; c + L <= 16 && 9 * (c + L) <= N; c += L, w++)
    for (int n = 0; n < S; n++) if (cv[n] >= 0) { float a[8 * NM]; for (int q = 0, e = 0; q < N; q++) { const int l = of[q] / 300, k0 = of[q] % 300; for (int k = k0; k < k0 + (l ? 4 : 6); k++) { if (!l && k % 3 == id % 3) continue; const cf y = CT[n][l][k] * .4f; a[e] = sc[e] ? -crealf(y) : crealf(y); e++; a[e] = sc[e] ? -cimagf(y) : cimagf(y); e++; } }
        PLACES { float y[NY] = {0}; for (int i = 0; i < 72 * L; i++) y[ci[i % NY]] += a[72 * c + i]; for (int e = 0; e < NY; e++) sum[w][e] += y[e] *= CB[e].rv[cv[n]]; for (int p = 0; p < npr; p++) pr[w][p] += y[PR[p][0]] * y[PR[p][1]]; } }
    PLACES { uint8_t b[K1]; int r = 0, x = 0; viterbi_tb(sum[w], K1, b); for (int i = 25; i < K1; i++) r = r << 1 | b[i]; for (int i = 0; i < 14; i++) x |= b[XAT[i]] << i; if ((crc(b, 25, 0x1021, 16) ^ SI_RNTI) == (uint32_t)r && b[0] && !b[1] && !b[11] && !b[20] && !b[21] && !b[24]) offer(B, 1e9f, x, cfi);
        static float v[NX]; double e2 = 0; memset(v, 0, sizeof v); for (int e = 0; e < NY; e++) if (!CB[e].h) v[CB[e].x] += sum[w][e] * CB[e].s0, e2 += sum[w][e] * sum[w][e]; for (int p = 0; p < npr; p++) { const int i = PR[p][0], j = PR[p][1]; v[CB[i].x ^ CB[j].x] += pr[w][p] * CB[i].s0 * CB[j].s0; e2 += pr[w][p] * pr[w][p]; }
        for (int g = 1; g < NX; g *= 2) for (int i = 0; i < NX; i += 2 * g) for (int j = i; j < i + g; j++) { const float p = v[j], q = v[j + g]; v[j] = p + q; v[j + g] = p - q; } const float q = e2 > 0 ? 1 / sqrt(e2) : 0; for (int x = 0; x < NX; x++) if (v[x] * q > B[TRY - 1].z) offer(B, v[x] * q, x, cfi); }
}
static sibs sib(int cell, int phich) { sibs B = {0}; const int id = (cell + SIB_ID) % 504; static const int TB[4] = {176, 144, 72, 256}; static const part P1[4] = {{RV0, 0, 5}, {RV2, 2, 5}, {RV3, 3, 5}, {RV1, 1, 5}}, P2[2] = {{SI2A, 0, 1}, {SI2B, 0, 6}}, P3 = {SI3, 0, 1};
    for (int k = 0; k < 4 && !B.a.tbs; k++) for (int s = 0; s < 24 && !B.a.tbs; s += 6) { const alloc A = {s, 6, 3, TB[k]}; if (block(P1, 4, id, A, B.s1)) B.a = A; } grant G[TRY] = {{0}}; for (int c = 3; c > 0; c--) if (!B.a.tbs || c == B.a.cfi) dci1a(id, phich, c, G); if (B.a.tbs) B.dci = !memcmp(&G[0].a, &B.a, sizeof B.a);
    for (int k = 0; k < TRY && !B.a.tbs && G[k].a.tbs; k++) if (block(P1, 4, id, G[k].a, B.s1)) B.a = G[k].a, B.dci = 1; if (getenv("DBG")) fprintf(stderr, "sib1 attempts, cell %d%s\n", cell, B.a.tbs ? " pass" : "");
    if (B.a.tbs) { alloc A = B.a; A.tbs = 256; if (!block(P2, 1, id, A, B.s2) && !block(P2 + 1, 1, id, A, B.s2)) block(P2, 2, id, A, B.s2); A.tbs = 72; block(&P3, 1, id, A, B.s3); } return B; }
static void hexout(const char *k, const char *v) { if (*v) printf(",\"%s\":\"%s\"", k, v); else printf(",\"%s\":null", k); }

typedef struct { double z, f, ph, from, tc; int r; } cand; static int cc(const void *a, const void *b) { const double x = ((const cand *)a)->z, y = ((const cand *)b)->z; return (x < y) - (x > y); }
static double wrap(double d, double p) { d = fmod(d, p); return d > p / 2 ? d - p : d < -p / 2 ? d + p : d; }
static int nout; static struct { int id; double tau, x; } done[64]; static double h0;
/* A cell is looked for in windows and then followed in pieces. win, pl: their length in s; lap: windows that begin within the length of one; sss_min: sigma of the SSS from which the CRS are looked at. These values are for 12 snapshots per second and more */
static double win = 8.1, pl = 2, sss_min = 4.5; static int lap = 1, s2[MAXF];
/* An ESP32-S3 over its UART sends fewer, only 5 per second at 921600 baud. dt: s from one to the next. Then a window gets about 60 snapshots and a piece at least 20, a few more so that the last piece ends with the recording: a rest that fills no piece would be lost. That is still little, so the windows overlap, and 2.5 sigma are enough. One in six candidates of noise has that many, but their CRS show nothing */
static void slow(double dt) { win = fmax(win, 60 * dt); pl = fmax(pl, 20 * dt); pl = x[S - 1] / fmax(1, floor(x[S - 1] / pl)) + 1e-6; lap = 2; sss_min = 2.5; }
static int within(double a, double b, int *o) { int n = 0; for (int i = 0; i < S; i++) if (ok[i] >= 0.5f && x[i] >= a && x[i] < b) o[n++] = i; return n; }      /* the clean snapshots from a to b */
static int piece(int k, double *tm) { *tm = pl * (k + 0.5); return within(*tm - pl / 2, *tm + pl / 2, s2); }      /* those of piece k go into s2, its middle into tm */
static void confirm(const int *sel, int n, int id, double f, double tau, double tc) {
    track(sel, n, f, 0, tau, tc, 1); if (ny < 40) return; float v[8]; for (int k = 0; k < 8; k++) { ref(rid(id)); const int m = amps(0, 0, 0, AA, NULL); v[k] = pwr(AA, m) / m; } S0 = pct(v, 8, 0.5); ref(id); double b = -9, g[3] = {0, 0, 0};
    /* Doppler, drift and delay together: a wrong pair of Doppler and drift can fit one half of the window, and from there no single step leads to the right one. Drift 0 comes first, and a candidate that shows nothing there is given up */
    static const double DR[3] = {0, 80, -80}; for (int j = 0; j < 3; j++) { for (int i = -5; i <= 5; i++) for (int k = -6; k <= 6; k++) { const double z = zcrs(80 * i, DR[j], 0.08 * k); if (z > b) b = z, g[0] = 80 * i, g[1] = DR[j], g[2] = 0.08 * k; } if (b < 6) return; }
    if (fabs(f + g[0]) > 400 * RING[1].hi + 399) return;      /* best at the very end of the last step: it is farther away than the search reaches. It would seem to fit here, too, but with a wrong Doppler and drift */
    /* its own time: where the excess, less half of its mean, adds up to the most. That bridges weak moments: a satellite can change from 50 to 0.3 times the noise within a second. Only these snapshots say something about Doppler and drift: the noise of the others would move the drift at random. So the fit goes on with them alone, around their centre of gravity: seen from there, Doppler and drift do not depend on each other. That is also the moment that the Doppler is told for. The second time it knows better where to look, also beyond the edges of the window, which may have cut the satellite in two */
    const double tw = tc; double x2 = 0; for (int pass = 0; pass < 2; pass++) { static int around[MAXF], who[MAXF]; static double cs[MAXF + 1]; if (pass) { const int k = within(tc + TM - win / 2, tc + TM + win / 2, around); if (k >= 8 && ((around[0] < sel[0] && tc + TA < x[sel[0]] + 0.5) || (around[k - 1] > sel[n - 1] && tc + TB > x[sel[n - 1]] - 0.5))) { tau = tau_at(tau, f, 0, TM) + g[2]; f += g[0]; tc += TM; g[0] = g[2] = 0; track(around, k, f, 0, tau, tc, 1); ref(id); } TA = -1e9; TB = 1e9; }
        const int m = amps(g[0], g[1], g[2], AA, who); if (m < 8) return; for (int i = 0; i < m; i++) cs[i + 1] = cs[i] + (crealf(AA[i]) * crealf(AA[i]) + cimagf(AA[i]) * cimagf(AA[i])) / S0 - 1;
        const double half = fmin(fmax(cs[m] / m / 2, 0), 1); double top = -9, low = 0; int from = 0, bi = 0, bj = m; for (int j = 1; j <= m; j++) { const double v = cs[j] - half * j; if (v - low > top) top = v - low, bi = from, bj = j; if (v < low) low = v, from = j; } if (top <= 0) return; TA = x[who[bi]] - tc - 1e-3; TB = x[who[bj - 1]] - tc + 1e-3;
        double c = 0; x2 = 0; for (int i = bi; i < bj; i++) { const double w = (cs[i + 1] - cs[i]) / (cs[bj] - cs[bi]), d = x[who[i]] - tc; c += w * d; x2 += w * d * d; } x2 = fmax(x2 - c * c, 0); c -= TM; const double dt = tau_at(g[2], g[0], g[1], c), df = g[0] + g[1] * c; TM += c; b = -9; for (int j = -8; j <= 8; j++) for (int i = -1; i <= 1; i++) { const double z = zcrs(df + 40 * i, 20 * j, dt); if (z > b) b = z, g[0] = df + 40 * i, g[1] = 20 * j, g[2] = dt; } }
    b = climb(g, 0, 6, 1);
    /* how exactly the drift is known, as a standard error E: 25 Hz/s off, with the Doppler and the delay that suit this best, it fits worse by 25^2 / (2 E^2) in units of the noise of a snapshot */
    double worse = 0; const double rn = sqrt(amps(0, 0, 0, AA, NULL)); for (int q = -25; q <= 25; q += 50) { double h[3] = {g[0], g[1] + q, g[2] + q * x2 / fmhz / 2}; worse += rn * (b - climb(h, 2, 4, 0)); } const double derr = 25 / sqrt(fmax(worse, 0.064));
    double null = -9; { for (int k = 0; k < 4; k++) { ref(rid(id)); const double z = zcrs(g[0], g[1], g[2]); if (z > null) null = z; } } if (b < 8 || b < 2 * null) return; tau = tau_at(tau, f, 0, TM) + g[2]; f += g[0]; tc += TM; const double a = g[1], zfit = b;
    /* follow it through the dwell piece by piece. Where it is after a pause depends on the drift: search along the curve of all drifts within 60 Hz/s, and correct the drift. In so wide a search noise passes 5 now and then: it must be as clear as a new cell, 8 */
    static struct { double z, f, tau; } pc[64]; memset(pc, 0, sizeof pc); const int np = (int)((x[S - 1] + pl / 2) / pl), c0 = (int)(tc / pl);
    for (int dir = 1; dir >= -1; dir -= 2) { double ff = f, tt = tau, tr = tc, aa = a, gap = 0; for (int k = dir > 0 ? c0 : c0 - 1; k >= 0 && k < np && k < 64; k += dir) { double tm; const int m = piece(k, &tm); const double d = tm - tr; if (fabs(d) - gap > 9 || fabs(d) > PAUSE_MAX) break; if (m < 15) { gap += pl; continue; } const double fp = ff + aa * d, tp = tau_at(tt, ff, aa, d), far = gap > 0 && fabs(d) > 6 ? 2 * fmhz / d : 0; const int wt = far ? lrint(30 * d * d / fmhz / 0.08) : 6; track(s2, m, fp, aa, tp, tm, 1); ref(id); double bz = -9, hf = 0, ht = 0; for (int i = -2; i <= 2; i++) for (int j = -wt; j <= wt; j++) { const double h = 60 * i - far * 0.08 * j, z = zcrs(h, 0, 0.08 * j); if (z > bz) bz = z, hf = h, ht = 0.08 * j; } if (far && bz < 8) bz = 0; pc[k].z = bz; pc[k].f = fp + hf; pc[k].tau = tp + ht; if (bz > 5) ff = fp + (far ? hf : 0.5 * hf), aa -= far * ht / d, tt = tp + ht, tr = tm, gap = 0; } }
    /* PSS, SSS and MIB with the channel taken from the CRS */
    static double Q[336]; memset(Q, 0, sizeof Q); double pn[3] = {0}, pd = 0, sd = 0; npb = 0; static double amp[MAXF]; for (int i = 0; i < S; i++) amp[i] = -1; int nid2 = id % 3, nid1 = id / 3;
    double lf = f, ltau = tau, ltm = tc; int seen = 0; { double bz = 0; for (int k = 0; k < np && k < 64; k++) if (pc[k].z > bz) bz = pc[k].z, lf = pc[k].f, ltau = pc[k].tau, ltm = pl * (k + 0.5); }
    for (int k = 0; k < np && k < 64; k++) { double tm; const int m = piece(k, &tm); if (!m) continue; const int good = pc[k].z > PIECE_MIN; double pf, pt; if (good) { pf = pc[k].f; pt = pc[k].tau; lf = pf; ltau = pt; ltm = tm; seen = 1; } else { pf = lf + a * (tm - ltm); pt = tau_at(ltau, lf, a, tm - ltm); }
        track(s2, m, pf, a, pt, tm, good ? 7 : 1); ref(id); static int who[MAXF]; const int na = amps(0, 0, 0, AA, who); for (int i = 0; i < na; i++) amp[who[i]] = (crealf(AA[i]) * crealf(AA[i]) + cimagf(AA[i]) * cimagf(AA[i])) / S0 - 1; if (!good) continue;
        for (int s = 0; s < ny;) { int e = s; while (e < ny && Y[e].i == Y[s].i) e++; cf hs = 0; int c = 0; for (int j = s; j < e; j++) if (Y[j].l == 0 || Y[j].l == 4) { const int q = Y[j].l == 4; for (int i = 0; i < 50; i++) hs += Y[j].g[6 * i + CK[q]] * conjf(CR[Y[j].ns][q][i]); c++; }
            if (c) { hs /= 50 * c; const float h2 = crealf(hs) * crealf(hs) + cimagf(hs) * cimagf(hs); float q480[480]; memset(q480, 0, sizeof q480); int any = 0; long long N = 0; static const int pos[4] = {0, 96, 192, 336};
                for (int j = s; j < e; j++) { const sym *y = &Y[j]; if (y->l == 6) { for (int r = 0; r < 3; r++) { cf z = 0; for (int i = 0; i < 62; i++) z += y->g[119 + i] * conjf(ZC[r][i]); pn[r] += crealf(conjf(hs) * z); } pd += h2 * 31 * S0; }
                    if (y->l == 5) { float w[62]; for (int i = 0; i < 62; i++) w[i] = crealf(conjf(hs) * y->g[119 + i]); for (int hf = 0; hf < 2; hf++) for (int n1 = 0; n1 < 168; n1++) { const float *q = SS[(y->ns == 10) ^ hf][n1][nid2]; float z = 0; for (int i = 0; i < 62; i++) z += q[i] * w[i]; Q[hf * 168 + n1] += z; } sd += h2 * 31 * S0; }
                    if (y->l >= 10) { const int l = y->l - 10; int o = pos[l]; for (int i = 0; i < 72; i++) { if (l < 2 && i % 3 == id % 3) continue; const cf d = y->g[114 + i] * conjf(hs) / (float)S0; q480[o++] = crealf(d); q480[o++] = cimagf(d); } any = 1; const double dx = x[y->i] - tm; N = llrint((t[y->i] + y->u - 5e-4 - OFF(l) - tau_at(pt, pf, a, dx) * 1e-6) / 0.01); } }
                if (any) { if (npb == cpb) { cpb = cpb ? 2 * cpb : 64; PB = realloc(PB, cpb * sizeof *PB); if (!PB) die("memory"); } PB[npb].n = N; memcpy(PB[npb++].q, q480, sizeof q480); } }
            s = e; } }
    if (!seen || !npb || pd <= 0 || sd <= 0) return; const double sg = Q[nid1] / sqrt(sd); int rank = 1; for (int i = 0; i < 336; i++) rank += Q[i] > Q[nid1]; double best, run, ctl = -9; int hb, sb; mib(id, &best, &run, &hb, &sb); for (int k = 0; k < 3; k++) { double p, q; int u, w; mib(rid(id), &p, &q, &u, &w); if (p > ctl) ctl = p; }
    if (!(best >= 8 && best > 1.4 * fmax(run, ctl) && rank == 1)) return;
    /* on and off times: the interval with the largest summed excess */
    static double cs[MAXF + 1]; static int id2[MAXF]; int m = 0; cs[0] = 0; for (int i = 0; i < S; i++) if (amp[i] > -1) { id2[m] = i; cs[m + 1] = cs[m] + amp[i]; m++; } double bg = -9; int bi = 0, bj = m; for (int i = 0; i < m; i += 2) for (int j = i + 12; j <= m; j += 2) { const double q = (cs[j] - cs[i]) / sqrt(j - i); if (q > bg) bg = q, bi = i, bj = j; } if (m - bj < 2) bj = m;
    if (bj > bi) { const double lev = (cs[bj] - cs[bi]) / (bj - bi); double bq = -1e9; int ni = bi, nj = bj; for (int i = bi > 20 ? bi - 20 : 0; i <= bi + 20 && i < bj; i++) { const double q = -cs[i] + 0.5 * lev * i; if (q > bq) bq = q, ni = i; } bq = -1e9; for (int j = bj > ni + 20 ? bj - 20 : ni + 1; j <= bj + 20 && j <= m; j++) { const double q = cs[j] - 0.5 * lev * j; if (q > bq) bq = q, nj = j; } bi = ni; bj = nj; }
    char on[40] = "null", off[40] = "null"; if (bi > 8 && bi < m) snprintf(on, 40, "%.3f", h0 + x[id2[bi]]); if (bj > 0 && bj < m - 8) snprintf(off, 40, "%.3f", h0 + x[id2[bj - 1]]); double tn = 1e18; long long nmin = PB[0].n; for (int i = 1; i < npb; i++) if (PB[i].n < nmin) nmin = PB[i].n; tn = h0 + nmin * 0.01 - t[0];
    sibs B = {0}; const double smin = getenv("SIB_MIN") ? atof(getenv("SIB_MIN")) : SIB_MIN; if (best >= smin) { memset(SW, 0, sizeof SW); memset(cv, -1, sizeof cv); for (int k = 0; k < np && k < 64; k++) if (pc[k].z > PIECE_MIN) { double tm; const int q = piece(k, &tm); if (q) soft(s2, q, id, pc[k].f, a, pc[k].tau, tm, nmin, sb); } B = sib(id, hb / 3 % 8); }
    static const int RB[6] = {6, 15, 25, 50, 75, 100}, PORTS[3] = {1, 2, 4}; const double dop = f; if (nout < 64) { done[nout].id = id; done[nout].tau = tau_at(tau, f, a, tw - tc); done[nout].x = tw; }
    printf("%s{\"pci\":%d,\"crs_z\":%.1f,\"crs_other_ids\":%.1f,\"pss_sigma\":%.1f,\"sss_sigma\":%.1f,\"sss_rank\":%d,\"mib_sigma\":%.1f,\"mib_runner\":%.1f,\"mib_wrong_id\":%.1f,\"rb\":%d,\"ports\":%d,\"frame_number\":%d,\"doppler_hz\":%.0f,\"drift_hz_s\":%.0f,\"drift_error_hz_s\":%.0f,\"delay_us\":%.2f,\"utc_of_frame\":%.3f,\"utc_of_doppler\":%.3f,\"on\":%s,\"off\":%s,\"pbch\":%d", nout ? "," : "", id, zfit, null, pn[nid2] / sqrt(pd), sg, rank, best, run, ctl, RB[hb / 24], PORTS[hb % 3], sb, dop, a, derr, tau, tn, h0 + tc, on, off, npb); if (B.a.tbs) printf(",\"sib1_hex\":\"%s\",\"sib1_rb_start\":%d,\"sib1_tbs\":%d,\"dci_1a_confirmed\":%s", B.s1, B.a.start, B.a.tbs, B.dci ? "true" : "false"); else printf(",\"sib1_hex\":null,\"sib1_rb_start\":null,\"sib1_tbs\":null,\"dci_1a_confirmed\":false"); hexout("sib2_hex", B.s2); hexout("sib3_hex", B.s3); printf("}"); nout++;
}
int main(int c, char **v) {
    if (c < 2) die("usage: c6_live_det CAPTURE [ppm [MHz]]"); if (c > 2) ppm = atof(v[2]); if (c > 3) fmhz = atof(v[3]); if (!(fmhz > 1700 && fmhz < 3000)) die("MHz: 1700 to 3000"); syncseq(ZC, SS); mibtab(); P5 = mk(512, -1); load(v[1]); prep(); { float *d = xa(4 * S); for (int i = 0; i < S; i++) d[i] = host[i] - host[0] - x[i]; h0 = host[0] + pct(d, S, 0.02) - 0.045; for (int i = 1; i < S; i++) d[i - 1] = x[i] - x[i - 1]; const double dt = pct(d, S - 1, 0.5); if (dt > 1 / 12.0) slow(dt); free(d); } /* 45 ms: typical USB delay between the snapshot and the host clock */
    int nu = 0; for (int i = 0; i < S; i++) nu += ok[i] >= 0.5f; const double span = x[S - 1]; const double len = span / fmax(1, lrint(span / win)) + 1e-6; printf("{\"snapshots\":%d,\"usable\":%d,\"span_s\":%.2f,\"carrier_db\":%.3f,\"blanked_bins\":%d,\"ppm\":%.3f,\"esp_us0\":%.6f,\"utc0\":%.3f,\"cells\":[", S, nu, span, carrier, blanked, ppm, us[0], h0);
    static float s[BP], q[BP]; static int cnt[BP]; int *sel = xa(4 * S), nc = 0; static cand C[108 * MAXF / 40];     /* 54 from every window with at least 40 snapshots, and no snapshot is in more than 2 */
    /* a window begins with a snapshot, never in a pause: in the rest that a pause would leave of it, the drift cannot be told. The best candidates of all windows come first: the window in which a cell is found says its drift, and in an earlier one the cell may only just have come up */
    for (int at = 0; at < S;) { const double from = x[at]; const int n = within(from, from + len, sel); if (from + len > x[S - 1]) at = S; else while (x[at] < from + len / lap) at++;
        const double tc = n ? (x[sel[0]] + x[sel[n - 1]]) / 2 : 0; for (int r = 0; r < 3 && n >= 40; r++) for (int ring = 0, k0c = nc; ring < RINGS; ring++) { double m = 0, vv = 0; for (int e = 0; e < n; e++) { const uint16_t *p = PW[ring][r] + (size_t)sel[e] * LP; for (int j = 0; j < LP; j++) m += p[j], vv += (double)p[j] * p[j]; } m /= (double)n * LP; const double var = vv / ((double)n * LP) - m * m; if (var <= 0) continue; const float sd = sqrt(var); cand L[31 * 8]; int nl = 0;
            for (int fi = RING[ring].lo; fi <= RING[ring].hi; fi++) { const double f = 400 * fi; memset(s, 0, sizeof s); memset(cnt, 0, sizeof cnt); for (int e = 0; e < n; e++) { const int i = sel[e]; const uint16_t *p = PW[ring][r] + (size_t)i * LP; double ph = fmod(t[i] + f / FC * (x[i] - tc), 5e-3); if (ph < 0) ph += 5e-3; int j0 = (int)llround(ph / 5e-3 * BP) % BP; if (j0 < 0) j0 += BP; const int a = BP - j0 < LP ? BP - j0 : LP; for (int j = 0; j < a; j++) { s[j0 + j] += p[j]; cnt[j0 + j]++; } for (int j = a; j < LP; j++) { s[j - a] += p[j]; cnt[j - a]++; } }
                for (int j = 0; j < BP; j++) q[j] = cnt[j] ? (s[j] - (float)m * cnt[j]) / (sd * sqrtf(cnt[j])) : -9; for (int k = 0; k < 8; k++) { int b = 0; for (int j = 1; j < BP; j++) if (q[j] > q[b]) b = j; if (q[b] < 5.5f) break; L[nl++] = (cand){q[b], f, b * 5e3 / BP, from, tc, r}; for (int j = -9; j <= 9; j++) q[(b + j + BP) % BP] = -9; } }
            /* the best 6 of each filter: in a common list, false peaks of strong satellites in the outer ones would push out weak satellites nearby */
            qsort(L, nl, sizeof(cand), cc); for (int i = 0, k = 0; i < nl && k < 6; i++) { int dup = 0; for (int j = k0c; j < nc; j++) dup |= C[j].z >= L[i].z && fabs(wrap(L[i].ph - C[j].ph, 5e3)) < 4; if (!dup) C[nc++] = L[i], k++; } }
    }
    qsort(C, nc, sizeof(cand), cc);
    for (int k = 0; k < nc; k++) { const double tc = C[k].tc; const int n = within(C[k].from, C[k].from + len, sel); int id; double tau; const double sg = sss_id(sel, n, C[k].r, C[k].f, C[k].ph, tc, &id, &tau); int skip = sg < sss_min; for (int j = 0; j < nout && j < 64; j++) skip |= done[j].id == id || (done[j].x == tc && fabs(wrap(done[j].tau - tau, 5e3)) < 3); if (getenv("DBG")) fprintf(stderr, "window at %.1f s, root %d z %.1f f %.0f ph %.1f -> id %d sss %.1f%s\n", tc, C[k].r, C[k].z, C[k].f, C[k].ph, id, sg, skip ? " skip" : ""); if (!skip) confirm(sel, n, id, C[k].f, tau, tc); }
    printf("]}\n"); free(sel); return 0;
}
