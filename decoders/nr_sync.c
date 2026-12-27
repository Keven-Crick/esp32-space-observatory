/* nr_sync.c: 5G NR cells in one ESP32-C6 recording. Receive only, synchronisation signals only (TS 38.211 7.4.2, TS 38.104 5.4.3).
 *   nr_sync CAPTURE LO_MHZ PPM SCS_KHZ      SCS_KHZ 15 (PCS, AWS: every raster point) or 30 (Band 41: every third)
 * CAPTURE: FSB1 snapshots of observatory/receiver.py (16 MS/s, 16380 samples of 4 bits, 1 ms each). One JSON object on stdout.
 * 1. PSS: the 127-carrier sequence against every snapshot at every raster frequency, as a share q of the energy in its own band. For noise P(q > x) = (1 - x)^126.
 * 2. A PSS counts only when it comes back at the same place in the 20 ms period, within 2.5 us; without a cell ID it must be in at least 3 snapshots and 40 % of those that hold that place.
 * 3. SSS: all snapshots that hold that place, channel taken from the PSS, 336 candidates. Only a clear winner gives a cell ID (tier SSS); otherwise the tier is PSS and there is no cell ID.
 * No PBCH, no SIB1: an NR cell found here has not named its network.
 * NR_CTL=n (environment) replaces the PSS by a shift that no cell may use, NR_SHUFFLE=1 exchanges the times of the snapshots: negative controls used by scripts/test_repo.sh.
 * build: gcc -O3 -std=gnu11 -march=native -ffast-math -o nr_sync nr_sync.c -lm
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <complex.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef float complex cf;
#define NS 16380
#define NF 16000                 /* 1 ms, 1 kHz bins */
#define MAXS 600
#define MAXM 5120
#define MAXH 256
#define MAXC 24
#define QMIN 0.12f
static void die(const char *s) { fprintf(stderr, "nr_sync: %s\n", s); exit(1); }
static void *xa(size_t n) { void *p = calloc(1, n); if (!p) die("memory"); return p; }
static float n2(cf a) { return crealf(a) * crealf(a) + cimagf(a) * cimagf(a); }
static int cmpf(const void *a, const void *b) { const float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }

/* mixed radix 2, 4, 5 FFT, out of place (as in c6_band_det.c) */
typedef struct { int n, nf, f[16]; cf *w; float sg; } plan;
static plan *mk(int n, int sg) {
    plan *p = xa(sizeof *p); p->n = n; p->sg = sg; int m = n;
    while (m % 4 == 0) { p->f[p->nf++] = 4; m /= 4; }
    for (int r = 2; r <= 5; r++) while (m % r == 0) { p->f[p->nf++] = r; m /= r; }
    if (m != 1) die("size");
    p->w = xa(n * sizeof(cf)); for (int i = 0; i < n; i++) p->w[i] = cexp(sg * 2 * M_PI * I * i / n);
    return p;
}
static void rec(const plan *p, const cf *x, cf *y, int s, int k) {
    if (k == p->nf) { *y = *x; return; }
    const int r = p->f[k], n = p->n / s, m = n / r; for (int q = 0; q < r; q++) rec(p, x + q * s, y + q * m, s * r, k + 1);
    const cf *w = p->w; const int N = p->n;
    if (r == 4) for (int i = 0; i < m; i++) {
        const cf a = y[i], b = y[i + m] * w[i * s], c = y[i + 2 * m] * w[2 * i * s], d = y[i + 3 * m] * w[3 * i * s], e = a + c, f = a - c, g = b + d, h0 = b - d, h = p->sg * CMPLXF(-cimagf(h0), crealf(h0));
        y[i] = e + g; y[i + m] = f + h; y[i + 2 * m] = e - g; y[i + 3 * m] = f - h;
    } else for (int i = 0; i < m; i++) {
        cf t[5]; for (int q = 0; q < r; q++) t[q] = y[i + q * m] * w[(long)q * i * s % N];
        for (int o = 0; o < r; o++) { cf a = t[0]; for (int q = 1; q < r; q++) a += t[q] * w[(o * q % r) * (N / r)]; y[i + o * m] = a; }
    }
}
static void fft(const plan *p, const cf *x, cf *y) { rec(p, x, y, 1, 0); }

typedef struct __attribute__((packed)) { uint32_t magic, seq; uint64_t t0, us; uint32_t dur, slot; uint16_t n, mhz; uint8_t rate, fmt, shift, gain; int16_t dci, dcq; uint32_t clip, bytes; } hdr;
static int S; static double T[MAXS]; static cf (*X)[NF];
/* snapshots -> spectra, level flattened every 20 kHz, steady lines removed */
static void load(const char *path, int lo, double ppm) {
    FILE *f = fopen(path, "rb"); if (!f) die("open");
    static uint8_t b[1 << 17]; static cf z[NF]; uint8_t h[5]; uint32_t n; plan *P = mk(NF, -1); X = xa((size_t)MAXS * sizeof *X); static double p[NF]; static float sm[NF];
    while (S < MAXS && fread(h, 1, 5, f) == 5) {
        memcpy(&n, h + 1, 4); if (n > sizeof b || fread(b, 1, n, f) != n) break;
        if (h[0] != 'F') continue;
        if (n < 8 + sizeof(hdr) + NS) break;
        hdr g; memcpy(&g, b + 8, sizeof g); if (g.mhz != lo || g.n != NS || g.fmt != 4 || g.rate != 6) die("not a 16 MS/s capture at this LO");
        const uint8_t *q = b + 8 + sizeof g; cf m = 0; for (int k = 0; k < NF; k++) { z[k] = CMPLXF((float)((q[k] & 15) ^ 8) - 8, 8 - (float)((q[k] >> 4) ^ 8)); m += z[k]; }
        m /= NF; for (int k = 0; k < NF; k++) z[k] -= m;
        fft(P, z, X[S]); for (int k = 0; k < NF; k++) p[k] += n2(X[S][k]); T[S++] = g.t0 / 160.0 / (1 + ppm * 1e-6);
    }
    fclose(f); free(P->w); free(P); if (S < 20) die("fewer than 20 snapshots"); for (int i = S - 1; i >= 0; i--) T[i] -= T[0];
    for (int k = 0; k < NF; k += 20) { float t[121]; for (int j = -60; j <= 60; j++) t[j + 60] = p[(k + j + NF) % NF]; qsort(t, 121, 4, cmpf); for (int j = 0; j < 20; j++) sm[k + j] = t[60]; }
    for (int k = 0; k < NF; k++) { const float g = sm[k] <= 0 || p[k] / sm[k] > 6 ? 0 : 1 / sqrtf(sm[k] / S); for (int i = 0; i < S; i++) X[i][k] *= g; }
}

static int M, K, scs; static double sym; static float PS[3][127], SS[3][336][127]; static plan *PF, *PB; static cf *Z;      /* M: samples of 1 ms at M kHz; K: samples of one symbol; Z: all snapshots around one frequency */
static void sequences(void) {
    int x[127] = {0, 1, 1, 0, 1, 1, 1}, a[127] = {1}, b[127] = {1}; for (int i = 0; i < 120; i++) { x[i + 7] = (x[i + 4] + x[i]) & 1; a[i + 7] = (a[i + 4] + a[i]) & 1; b[i + 7] = (b[i + 1] + b[i]) & 1; }
    const char *e = getenv("NR_CTL"); const int c = e ? ((atoi(e) % 127) + 127) % 127 : 0;
    for (int u = 0; u < 3; u++) for (int n = 0; n < 127; n++) PS[u][n] = 1 - 2 * x[(n + 43 * u + c) % 127];
    for (int u = 0; u < 3; u++) for (int q = 0; q < 336; q++) for (int n = 0; n < 127; n++) SS[u][q][n] = (1 - 2 * a[(n + 15 * (q / 112) + 5 * u) % 127]) * (1 - 2 * b[(n + q % 112) % 127]);
}
typedef struct { float q; int u, i; double ph; } hit;                    /* ph: us within 20 ms */
static hit H[MAXH]; static int nh;
typedef struct { double fc, ph, s1, s2; int u, n, pci, looks, beams; float q; } cell;
static cell C[MAXC]; static int nc;
static double wrap(double d) { return d - 20e3 * floor(d / 20e3 + 0.5); }

static void pss(double fk) {                                             /* fk: frequency in kHz from the LO, clock error included */
    const int c = (int)lrint(fk); const double res = fk - c; cf t[MAXM], y[MAXM], W[3][MAXM]; float es = 0; static float e[MAXM + 1];
    for (int u = 0; u < 3; u++) {
        memset(t, 0, sizeof t); es = 0; for (int j = 0; j < K; j++) { double complex s = 0; for (int n = 0; n < 127; n++) s += PS[u][n] * cexp(2 * M_PI * I * ((n - 64) * scs + res) * j / M); t[j] = s; es += n2(t[j]); }
        fft(PF, t, W[u]); for (int k = 0; k < M; k++) W[u][k] = conjf(W[u][k]);
    }
    nh = 0;
    for (int i = 0; i < S; i++) {
        cf g[MAXM] = {0}, *z = Z + (size_t)i * M; for (int k = -64 * scs - scs / 2; k <= 63 * scs + scs / 2; k++) g[(k + M) % M] = X[i][((c + k) % NF + NF) % NF];
        fft(PB, g, z); e[0] = 0; for (int j = 0; j < M; j++) e[j + 1] = e[j] + n2(z[j]); const float low = 0.3f * e[M] * K / M;
        for (int u = 0; u < 3; u++) {
            for (int k = 0; k < M; k++) t[k] = g[k] * W[u][k];
            fft(PB, t, y); float best = 0; int at = 0;                   /* one PSS per snapshot and sequence: the best */
            for (int j = 0; j + K <= M; j++) { const float E = e[j + K] - e[j], q = n2(y[j]) / ((E > low ? E : low) * es); if (q > best) best = q, at = j; }
            if (best > QMIN && nh < MAXH) H[nh++] = (hit){best, u, i, fmod(T[i] + at * 1e3 / M, 20e3)};
        }
    }
}
static void carriers(const cf *z, double us, double res, cf *o) {        /* the 127 carriers of the symbol that starts us into the snapshot */
    const int a = (int)lrint(us * M * 1e-3); for (int n = 0; n < 127; n++) { cf s = 0; const float w = -2 * (float)M_PI * (float)((n - 64) * scs + res) / M; cf r = 1, st = cexpf(I * w); for (int j = 0; j < K; j++) { s += z[a + j] * r; r *= st; } o[n] = s; }
}
static void sss(cell *c, double res) {
    double Q[336] = {0}, v = 0; c->looks = 0;
    const cf turn = cexp(2 * M_PI * I * fmod(2 * sym * c->fc, 1.0));      /* TS 38.211 5.4: the transmitter restarts its carrier at every symbol, so SSS is turned against PSS by an angle that depends on the frequency */
    for (int i = 0; i < S; i++) {
        const double d = wrap(c->ph - T[i]); if (d < 1 || d + 2 * sym + K * 1e3 / M > 998) continue;
        cf p[127], s[127], h[127]; const cf *z = Z + (size_t)i * M; const int a = (int)lrint(d * M * 1e-3); carriers(z, d, res, p); carriers(z, a * 1e3 / M + 2 * sym, res, s); const double skew = lrint((a * 1e3 / M + 2 * sym) * M * 1e-3) * 1e3 / M - (a * 1e3 / M + 2 * sym);      /* us by which the second window was rounded */
        double best = -1, tau = 0; for (int q = -20; q <= 20; q++) {     /* delay of this look: flattest channel */
            double E = 0; for (int n = 0; n + 12 <= 127; n += 3) { cf b = 0; for (int j = 0; j < 12; j++) b += p[n + j] * PS[c->u][n + j] * cexpf(2 * (float)M_PI * I * (float)((n + j - 64) * scs * 1e-3 * 0.1 * q)); E += n2(b); }
            if (E > best) best = E, tau = 0.1 * q;
        }
        const cf rturn = turn * (cf)cexp(-2 * M_PI * I * res * 1e-3 * (2 * sym + skew));
        double ep = 0, ew = 0; for (int n = 0; n < 127; n++) { const cf r = cexpf(2 * (float)M_PI * I * (float)((n - 64) * scs * 1e-3 * tau)), g = cexpf(-2 * (float)M_PI * I * (float)((n - 64) * scs * 1e-3 * skew)); p[n] *= r; s[n] *= r * g * rturn; ep += n2(p[n]); ew += n2(s[n]); }
        for (int n = 0; n < 127; n++) { h[n] = 0; for (int j = -4; j <= 4; j++) if (n + j >= 0 && n + j < 127) h[n] += p[n + j] * PS[c->u][n + j]; }
        float w[127]; const double g = 127 / sqrt(ep * ew + 1e-30); for (int n = 0; n < 127; n++) { w[n] = crealf(conjf(h[n]) * s[n]) * g; v += w[n] * w[n]; }
        for (int q = 0; q < 336; q++) { double x = 0; for (int n = 0; n < 127; n++) x += w[n] * SS[c->u][q][n]; Q[q] += x; } c->looks++;
    }
    int b = 0; c->s1 = c->s2 = -99; for (int q = 0; q < 336; q++) { const double x = v > 0 ? Q[q] / sqrt(v) : 0; if (x > c->s1) c->s2 = c->s1, c->s1 = x, b = q; else if (x > c->s2) c->s2 = x; }
    c->pci = c->s1 >= 6 && c->s1 >= 1.45 * c->s2 ? 3 * b + c->u : -1;
}
static int byq(const void *a, const void *b) { const float x = ((const hit *)a)->q, y = ((const hit *)b)->q; return (x < y) - (x > y); }
static void look(double fc, int lo, double ppm) {
    const double fk = (fc / (1 + ppm * 1e-6) - lo) * 1e3; pss(fk); qsort(H, nh, sizeof(hit), byq); char used[MAXH] = {0}; const int c0 = nc;
    for (int a = 0; a < nh; a++) if (!used[a]) {
        int n = 0; double m = 0, sq = 0; for (int b = a; b < nh; b++) if (!used[b] && H[b].u == H[a].u && fabs(wrap(H[b].ph - H[a].ph)) < 2.5) { used[b] = 1; n++; m += H[b].q * wrap(H[b].ph - H[a].ph); sq += H[b].q; }
        if (n < 2 || sq < 0.3 || nc == MAXC) continue;
        cell c = {.fc = fc, .ph = fmod(H[a].ph + m / sq + 20e3, 20e3), .u = H[a].u, .n = n, .q = H[a].q, .beams = 1}; sss(&c, fk - lrint(fk));
        if (c.pci < 0 && (n < 3 || n < 0.4 * c.looks)) continue;                                                   /* a real PSS is in most snapshots that hold its place, a coincidence is not */
        int dup = 0; for (int j = c0; j < nc && !dup; j++) if (C[j].u == c.u && (C[j].pci == c.pci || c.pci < 0)) { dup = 1; C[j].beams += C[j].pci == c.pci; }      /* another beam of the same cell, or nothing new */
            else if (C[j].u == c.u && C[j].pci < 0) { C[j] = c; dup = 1; }
        if (!dup) C[nc++] = c;
    }
}

int main(int ac, char **av) {
    if (ac != 5) die("usage: nr_sync CAPTURE LO_MHZ PPM SCS_KHZ");
    const int lo = atoi(av[2]); const double ppm = atof(av[3]); scs = atoi(av[4]);
    if (scs != 15 && scs != 30) die("SCS 15 or 30");
    M = scs == 15 ? 2560 : 5120; K = M / scs; sym = 1e3 / scs * (1 + 144.0 / 2048); load(av[1], lo, ppm); sequences(); PF = mk(M, -1); PB = mk(M, 1); Z = xa((size_t)S * M * sizeof(cf));
    if (getenv("NR_SHUFFLE")) { uint32_t r = 7; for (int i = S - 1; i > 1; i--) { r = r * 1664525u + 1013904223u; const int j = 1 + (r >> 8) % i; const double t = T[i]; T[i] = T[j]; T[j] = t; } }
    const double half = 7.0 - 0.064 * scs; int points = 0;
    for (int n = (int)((lo - 8) / 1.2); n * 1.2 < lo + 8; n++) for (int m = scs == 30 ? 3 : 1; m <= (scs == 30 ? 3 : 5); m += 2) { const double f = n * 1.2 + m * 0.05; if (fabs(f - lo) <= half) { look(f, lo, ppm); points++; } }
    printf("{\"mode\":\"nr\",\"lo_mhz\":%d,\"scs_khz\":%d,\"snapshots\":%d,\"span_s\":%.2f,\"raster_points\":%d,\"cells\":[", lo, scs, S, T[S - 1] * 1e-6, points);
    for (int i = 0; i < nc; i++) {
        const cell *c = C + i; const double q = fmin(fmax(c->q, 1e-6), 1.0 - 1e-6); printf("%s{\"fc_mhz\":%.2f,\"scs_khz\":%d,\"n_id2\":%d,\"tier\":\"%s\",\"pss_share\":%.3f,\"pss_looks\":%d,\"snr_db\":%.1f,\"sss_sigma\":%.1f,\"sss_next\":%.1f,\"sss_looks\":%d,\"beams\":%d,\"phase_us\":%.1f", i ? "," : "", c->fc, scs, c->u, c->pci < 0 ? "PSS" : "SSS", c->q, c->n, 10 * log10(q / (1 - q)), c->s1, c->s2, c->looks, c->beams, c->ph);
        if (c->pci < 0) printf(",\"pci\":null}"); else printf(",\"pci\":%d}", c->pci);
    }
    printf("]}\n"); return 0;
}
