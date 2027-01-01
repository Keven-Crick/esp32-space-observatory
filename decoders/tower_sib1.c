/* tower_sib1.c: network name (PLMN) of terrestrial LTE cells from ESP32-C6 I/Q snapshots. Receive only, public broadcast channel only. Pure C, one thread.
 *   tower_sib1 CAPTURE LO_MHZ PPM       one JSON object: every cell whose MIB decodes, with SystemInformationBlockType1 if its CRC-24A passes.
 * Cells and their MIB come from lte_cells.h. Here is the SIB1 receiver: 50, 75 or 100 resource blocks, 1, 2 or 4 antenna ports, FDD, normal PHICH duration.
 * One snapshot is about 1 ms, so it holds only a piece of a subframe. SIB1 does not change during a capture, therefore the pieces of all even-frame subframes 5 are added.
 * Controls (environment): RNTI=0xFFFE, IDOFF=1 (descrambling only), ODD=1 (odd frames), SHUFFLE=seed (every snapshot moved by 0.2 to 9.8 ms after the cell was found), FORCE=1 (skip the MIB test), HALF=0 or 1 (only every second subframe). DBG=1: detail on stderr.
 * build: gcc -O3 -std=gnu11 -march=native -ffast-math -o tower_sib1 tower_sib1.c ltedec.c -lm
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#define PROGRAM "tower_sib1"
#include "lte_cells.h"
#define WIN 1067                 /* 66.7 us at 16 MS/s */
#define MAXT 64
#define MAXO 300
typedef struct { int i, f, ns, l; float w; } srow;               /* one demodulated symbol: snapshot, frame, slot, symbol, weight (1 if the snapshot holds all of it) */
typedef struct { int len, start, prb[2][100], n; } alloc;          /* resource blocks of the even and the odd slot */
static int env(const char *k, int d) { const char *v = getenv(k); return v ? (int)strtol(v, NULL, 0) : d; }
static struct { int lo, id, np, rb, n, h, sfn; long n0; double fc, fr, ppm, hz, p; } C;      /* the cell at work: ports, resource blocks, carriers, bandwidth and PHICH bits of the MIB; by how many Hz its carrier is too high in this recording; its power in one carrier, where noise is 1 */
static int nout, attempts;
static cf (*Yg)[1200]; static srow *Rw; static int nY, *Ix; static cf (*Hc)[MAXS][1200];                         /* symbols, their index, channel of each port */
#define ROW(i, f, ns, l) Ix[((i) * 4 + ((f) & 3)) * 140 + (ns) * 7 + (l)]
static int KC2(int k) { return k < C.n / 2 ? k - C.n / 2 : k - C.n / 2 + 1; }

/* flatten the spectrum over the whole snapshot, remove steady lines, shift the cell to 0 Hz */
static cf (*Zs)[NS];
static void flatten(void) {
    static plan *f, *b; static double P[NS]; static float s[NS]; cf *z = xa(NS * sizeof *z), (*F)[NS] = xa((size_t)S * sizeof *F); if (!f) f = mk(NS, -1), b = mk(NS, 1); memset(P, 0, sizeof P);
    for (int i = 0; i < S; i++) { samples(i, z); fft(f, z, F[i]); for (int k = 0; k < NS; k++) P[k] += n2(F[i][k]) / S; }
    for (int k = 0; k < NS; k += 20) { float t[121]; for (int j = -60; j <= 60; j++) t[j + 60] = P[(k + j + NS) % NS]; const float m = nth(t, 121, 60); for (int j = 0; j < 20 && k + j < NS; j++) s[k + j] = m; }
    if (!Zs) Zs = xa((size_t)S * sizeof *Zs);
    for (int i = 0; i < S; i++) { for (int k = 0; k < NS; k++) F[i][k] *= s[k] <= 0 || P[k] / s[k] > 4 ? 0 : 1 / sqrtf(s[k] * NS); fft(b, F[i], Zs[i]); }
    free(z); free(F);
}
/* all = 0: whole reference symbols only. 1: also those of SIB1, and what the snapshot holds of a symbol at its edges. In a part w of a symbol the carriers are not orthogonal any more, which adds noise of w (1 - w) times the power of the cell. That is nothing in a weak one; in a strong one such a symbol counts less */
static void demod(int all) {
    static cf *E; static int En; if (En != C.n) { free(E); E = xa((size_t)C.n * WIN * sizeof *E); En = C.n; for (int k = 0; k < C.n; k++) for (int j = 0; j < WIN; j++) E[k * WIN + j] = cexp(-2 * M_PI * I * fmod(KC2(k) * 15e3 / 16e6 * j, 1.0)); }
    if (!Yg) Yg = xa((size_t)S * 18 * sizeof *Yg), Rw = xa((size_t)S * 18 * sizeof *Rw), Ix = xa((size_t)S * 560 * sizeof(int)); memset(Ix, -1, (size_t)S * 560 * sizeof(int)); nY = 0;
    const double w = -2 * M_PI * ((C.fc - C.lo) * 1e6 - C.ppm * C.fc + C.hz) / 16e6; const int odd = env("ODD", 0);
    for (int i = 0; i < S; i++) { const double t = us[i] / (1 + C.ppm * 1e-6); const long m0 = (long)floor((t - C.fr) / 500);
        for (long m = m0 - 1; m < m0 + 4; m++) for (int l = 0; l < 7; l++) { const double u = C.fr + 500 * m + OFF(l) - t; const int j = (int)ceil(u * 16 - 1e-6); const int a0 = j < 0 ? -j : 0, a1 = j + WIN > NS ? NS - j : WIN; const float part = (float)(a1 - a0) / WIN, g = 1 / (1 + (1 - part) * (float)C.p); if (part < (all ? .2f : 1) || nY >= S * 18) continue; const long f = (long)floor(m / 20.0); const int ns = (int)(m - 20 * f);
            const int sib = ns / 2 == 5 && ((C.sfn + f - C.n0) & 1) == odd, pil = l == 0 || l == 4 || (l == 1 && C.np == 4); if (!pil && !(all && sib)) continue;
            float xr[WIN], xi[WIN]; for (int q = a0; q < a1; q++) { const cf a = Zs[i][j + q] * (cf)cexp(I * fmod(w * (j + q), 2 * M_PI)); xr[q] = crealf(a); xi[q] = cimagf(a); }
            for (int k = 0; k < C.n; k++) { const float *e = (const float *)(E + (size_t)k * WIN); float re = 0, im = 0; for (int q = a0; q < a1; q++) { re += xr[q] * e[2 * q] - xi[q] * e[2 * q + 1]; im += xr[q] * e[2 * q + 1] + xi[q] * e[2 * q]; } Yg[nY][k] = CMPLXF(re, im) * (cf)cexp(-2 * M_PI * I * KC2(k) * 0.015 * (j / 16.0 - u)) * g / sqrtf(WIN); }
            ROW(i, f, ns, l) = nY; Rw[nY++] = (srow){i, (int)f, ns, l, g * part}; } }
}
/* pilots of port p, comb q (0, 1), snapshot i, summed over the symbols of the snapshot. Zp: each one of ports 0 and 1 times the same one half a millisecond before, summed over all; Zn: how many */
static cf (*Hp)[2][MAXS][200]; static float (*Np)[2][MAXS]; static int Kp[4][2]; static double complex Zp; static double Zn;
static void pilots(void) {
    if (!Hp) Hp = xa(4 * sizeof *Hp), Np = xa(4 * sizeof *Np); memset(Hp, 0, 4 * sizeof *Hp); memset(Np, 0, 4 * sizeof *Np); Zp = Zn = 0; static cf RS[4][20][2][200]; const int P = 2 * C.rb;
    for (int p = 0; p < C.np; p++) for (int ns = 0; ns < 20; ns++) for (int q = 0; q < (p < 2 ? 2 : 1); q++) { const int l = p < 2 ? 4 * q : 1; uint8_t c[440]; gold(1024u * (7 * (ns + 1) + l + 1) * (2 * C.id + 1) + 2 * C.id + 1, 440, c); for (int m = 0; m < P; m++) RS[p][ns][q][m] = CMPLXF(1 - 2 * c[2 * (m + 110 - C.rb)], 1 - 2 * c[2 * (m + 110 - C.rb) + 1]) * (float)M_SQRT1_2; }
    for (int p = 0; p < C.np; p++) for (int q = 0; q < 2; q++) Kp[p][q] = ((p == 0 ? 3 * q : p == 1 ? 3 - 3 * q : p == 2 ? 3 * q : 3 + 3 * q) + C.id) % 6;
    for (int r = 0; r < nY; r++) for (int p = 0; p < C.np; p++) { const srow *s = &Rw[r]; if (p < 2 ? s->l != 0 && s->l != 4 : s->l != 1) continue; const int q = p < 2 ? s->l == 4 : s->ns % 2; const cf *g = RS[p][s->ns][p < 2 ? q : 0]; for (int m = 0; m < P; m++) Hp[p][q][s->i][m] += Yg[r][Kp[p][q] + 6 * m] * conjf(g[m]); Np[p][q][s->i] += s->w;
        for (int b = r - 1; p < 2 && b >= 0 && Rw[b].i == s->i; b--) if (Rw[b].l == s->l && 20 * (s->f - Rw[b].f) + s->ns - Rw[b].ns == 1) { const cf *o = RS[p][Rw[b].ns][q]; cf z = 0; for (int m = 0; m < P; m++) z += Yg[r][Kp[p][q] + 6 * m] * conjf(g[m]) * conjf(Yg[b][Kp[p][q] + 6 * m]) * o[m]; Zp += z; Zn += P; } }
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
static const int RVK[4] = {0, 2, 3, 1};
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
    nal = 0; memset(Pay, 0, sizeof Pay); const int P = C.rb == 50 ? 3 : 4, rb = C.rb; if (!compact) { const int nb = size1a(), r = bitsfor(rb * (rb + 1) / 2); for (int s = 0; s < rb; s += P) for (int q = 2; q <= 9 && s + q <= rb && nal < MAXO; q++) { alloc *a = &Al[nal]; a->start = s; a->len = a->n = q; for (int k = 0; k < q; k++) a->prb[0][k] = a->prb[1][k] = s + k; Pay[nal][0] = 1; put(Pay[nal], 2, r, rivof(q, s, rb)); nal++; } return nb; }
    const int G = rb == 50 ? 27 : rb == 75 ? 32 : 48, N1 = 2 * (G < rb - G ? G : rb - G) / 4, r = bitsfor(N1 * (N1 + 1) / 2); for (int g = 0; g < 2; g++) { const int G2 = rb == 50 ? 9 : 16, N = g ? rb / (2 * G2) * 2 * G2 / 4 : N1; for (int s = 0; s < N; s++) for (int L = 1; L <= 4 && s + L <= N && nal < MAXO; L++) { alloc *a = &Al[nal]; a->start = 4 * s + 1000 * g; a->len = 4 * L; dvrb(g, 4 * s, 4 * L, a); Pay[nal][0] = g; put(Pay[nal], 1, r, rivof(L, s, N)); nal++; } } return 1 + r + 5;
}
typedef struct { int i, f, k; } sub; static sub Su[MAXS]; static int nsu;
static int ratem(int n, int *ci) { const int R = (n + 31) / 32, Z = 32 * R - n; int m = 0; for (int j = 0; j < 3; j++) for (int c = 0; c < 32; c++) for (int q = 0; q < R; q++) { const int i = 32 * q + PC[c] - Z; if (i >= 0) ci[m++] = 3 * i + j; } return m; }
/* One control message: where it is, its format, and the size of the block (m: its MCS, and with format 1A the bit for 3 blocks instead of 2 in the size table). score: how much better it explains all subframes than random bits do (log likelihood).
 * trust: the factor for the soft values with which it does so best. Masts can send their reference signals with more power than everything else */
typedef struct { double score; float trust; int cfi, compact, L, cce, m, tbs; } hyp;
static int size(int compact, int m) { const int i = m & 31, t = compact ? i < 24 ? TC[i] : 0 : m < 32 ? i < 23 ? T2[i] : 0 : i < 18 ? T3[i] : 0; return t >= 120 && qpp(t + 24) ? t : 0; }      /* the shortest SIB1 has 113 bits */
static float Cw[192][MAXO], Turn[4][192], Vx[512][MAXO]; static int Fill[192], nb, nx, on[MAXS];      /* of one format: allocations as code words of +-1/2, signs of a redundancy version, which bits of m and of the process number turn a coded bit; bits of the payload, fillings of m and the process number; Vx: log likelihood of all that in one subframe; on: does a subframe have any of the control region? */
static void format(int compact) {                                  /* the code and its CRC are linear: codeword = allocation + redundancy version + one for every bit of the filling */
    const int r = bitsfor(C.rb * (C.rb + 1) / 2); uint8_t b[64], o[192]; nb = options(compact); nx = compact ? 32 : 512; const int n = 3 * (nb + 16); memset(Fill, 0, sizeof Fill);
    for (int q = 0; q < nal; q++) { encode(Pay[q], nb, (uint16_t)env("RNTI", 0xffff), o); for (int e = 0; e < n; e++) Cw[e][q] = o[e] ? -.5f : .5f; }
    for (int k = 0; k < 4; k++) { memset(b, 0, 64); if (!compact) put(b, 11 + r, 2, RVK[k]); encode(b, nb, 0, o); for (int e = 0; e < n; e++) Turn[k][e] = o[e] ? -1 : 1; }
    for (int i = 0; 1 << i < nx; i++) { memset(b, 0, 64); b[compact ? nb - 1 - i : i < 5 ? 6 + r - i : i == 5 ? 14 + r : 15 + r - i] = 1; encode(b, nb, 0, o); for (int e = 0; e < n; e++) Fill[e] |= o[e] << i; }
}
static void fits(const float *a, const hyp *h, int k) {            /* fills Vx, all fillings at once by a Walsh-Hadamard transform */
    int ci[192]; const int n = ratem(nb + 16, ci); float d[192] = {0}; for (int e = 0; e < 72 * h->L; e++) d[ci[e % n]] += a[72 * h->cce + e]; memset(Vx, 0, nx * sizeof *Vx);
    for (int e = 0; e < n; e++) { const float y = d[e] * Turn[k][e]; float *v = Vx[Fill[e]]; for (int q = 0; q < nal; q++) v[q] += y * Cw[e][q]; }
    for (int g = 1; g < nx; g *= 2) for (int i = 0; i < nx; i++) if (!(i & g)) { float *u = Vx[i], *v = Vx[i + g]; for (int q = 0; q < nal; q++) { const float x = u[q], y = v[q]; u[q] = x + y; v[q] = x - y; } }
}
static inline float ex(float y) { y = 1 + y / 1024; y = y > 0 ? y : 0; y *= y; y *= y; y *= y; y *= y; y *= y; y *= y; y *= y; y *= y; y *= y; return y * y; }      /* exp(y) for y <= 0: near enough, and the compiler does many at once */
static double lme(const float *v, int n) { float m = v[0], z = 0; for (int i = 1; i < n; i++) m = m > v[i] ? m : v[i]; for (int i = 0; i < n; i++) z += ex(v[i] - m); return m + log(z / n); }      /* log of the mean of exp(v) */
/* w: log likelihood of every allocation in the subframe of Vx. Format 1A has 3 bits for a process number. In the message for SIB1 they are reserved (TS 36.212 5.3.3.1.3): phones ignore them, and a network can fill them as it likes. One of two real ones always sends 0, the other one another number nearly every time. any = 0: it is 0. 1: each of the eight is as likely */
static void weigh(int m, float trust, int any, float *w) {
    if (!any) { for (int q = 0; q < nal; q++) w[q] = trust * Vx[m][q]; return; }
    float t[MAXO], z[MAXO] = {0}; memcpy(t, Vx[m], sizeof t); for (int h = 1; h < 8; h++) for (int q = 0; q < nal; q++) t[q] = t[q] > Vx[64 * h + m][q] ? t[q] : Vx[64 * h + m][q];
    for (int h = 0; h < 8; h++) for (int q = 0; q < nal; q++) z[q] += ex(trust * (Vx[64 * h + m][q] - t[q])); for (int q = 0; q < nal; q++) w[q] = trust * t[q] + logf(z[q] / 8);
}
/* A mast can put SIB1 on the same blocks every time, or on blocks that belong to the redundancy version, or only their number belongs to it and they are elsewhere every time. So: the log likelihood of every allocation in all subframes and in those of one redundancy version, and that of every number of blocks */
typedef struct { float same[MAXO], ver[4][MAXO]; double len[4][17]; } sums; static const double RARE = .1;      /* how often the number of blocks is another one all the same, for example at the edge of the carrier */
static void add(sums *T, const float *w, int k, double *E) {      /* one more subframe; E: its part of len */
    float m = w[0], x[MAXO]; double t[17] = {0}, z = 0; int n[17] = {0}; for (int q = 1; q < nal; q++) m = m > w[q] ? m : w[q]; for (int q = 0; q < nal; q++) x[q] = ex(w[q] - m), T->same[q] += w[q], T->ver[k][q] += w[q]; for (int q = 0; q < nal; q++) t[Al[q].len] += x[q], z += x[q], n[Al[q].len]++;
    for (int l = 0; l < 17; l++) if (n[l]) { const double e = m + log((1 - RARE) * t[l] / n[l] + RARE * z / nal); T->len[k][l] += e; if (E) E[l] = e; }
}
static double belief(const sums *T, double *b) {                   /* the log likelihood of all subframes, each of the three habits as likely as the others. b: that of each habit, of the second and of the third for every redundancy version */
    int n[17] = {0}; for (int q = 0; q < nal; q++) n[Al[q].len] = 1; double t[11]; if (!b) b = t; b[0] = lme(T->same, nal); b[1] = b[2] = 0;
    for (int k = 0; k < 4; k++) { float x[17]; int c = 0; for (int l = 0; l < 17; l++) if (n[l]) x[c++] = T->len[k][l]; b[1] += b[3 + k] = lme(T->ver[k], nal); b[2] += b[7 + k] = lme(x, c); } const float x[3] = {b[0], b[1], b[2]}; return lme(x, 3);
}
enum { TRY = 3 };
static int control(hyp *B) {                                       /* the control messages that explain all subframes best, the best one first, at most TRY and only one for each size of the block. Returns how many */
    enum { NT = 5 }; static const float TR[NT] = {1.4f, 1, .7f, .5f, .35f}; static float a[MAXS][1152]; static sums T[64][NT][2]; int nh = 0;
    for (int cfi = 1; cfi <= 3; cfi++) { int of[1000]; const int ncce = regs(cfi, of) / 9; double lc[NT][16] = {{0}};      /* lc: the same likelihood for random bits */
        for (int s = 0; s < nsu; s++) if ((on[s] = pdcch(Su[s].i, Su[s].f, cfi, a[s]))) for (int w = 0; w < NT; w++) for (int c = 0; c < 16; c++) { float t = 0; for (int q = 72 * c; q < 72 * c + 72; q++) { const float x = fabsf(a[s][q]) * TR[w] / 2; t += x + log1pf(expf(-2 * x)) - (float)M_LN2; } lc[w][c] += t; }
        for (int cp = 0; cp < 2; cp++) { format(cp); for (int L = 4; L <= 8; L += 4) for (int c = 0; c + L <= 16 && c + L <= ncce; c += L) { hyp h = {0, 1, cfi, cp, L, c, 0, 0}; double off[NT] = {0}; for (int w = 0; w < NT; w++) for (int x = c; x < c + L; x++) off[w] += lc[w][x]; if (off[0] <= 0) continue; memset(T, 0, sizeof T);
            for (int s = 0; s < nsu; s++) if (on[s]) { fits(a[s], &h, Su[s].k); for (int m = 0; m < (cp ? 32 : 64); m++) if (size(cp, m)) for (int w = 0; w < NT; w++) for (int any = 0; any < 2 - cp; any++) { static float v[MAXO]; weigh(m, TR[w], any, v); add(&T[m][w][any], v, Su[s].k, NULL); } }
            for (h.m = 0; h.m < (cp ? 32 : 64); h.m++) if ((h.tbs = size(cp, h.m))) { h.score = -1e9; for (int w = 0; w < NT; w++) { const float v[2] = {belief(&T[h.m][w][0], NULL), cp ? 0 : belief(&T[h.m][w][1], NULL)}; const double x = lme(v, 2 - cp) - off[w]; if (x > h.score) h.score = x, h.trust = TR[w]; }
                int j = 0; while (j < nh && !(B[j].cfi == cfi && B[j].compact == cp && B[j].tbs == h.tbs)) j++; if (j == nh && nh < TRY) B[nh++].score = -1e9; else if (j == nh) j--; if (h.score > B[j].score) { for (; j && B[j - 1].score < h.score; j--) B[j] = B[j - 1]; B[j] = h; } } } } }
    return nh;
}
/* soft values of one subframe with one allocation, put into the three coded streams */
static void block(const sub *u, const alloc *A, const hyp *h, float *d) {
    const int D = h->tbs + 28, r = (D + 31) / 32, n = 32 * r, nd = n - D; static int w[3 * 1152], wn; static uint8_t sc[8 * 1200]; static int key = -1; const int id = (C.id + env("IDOFF", 0)) % 504; const uint32_t RN = (uint32_t)env("RNTI", 0xffff);
    if (wn != n || w[3 * 1152 - 1] != D) { for (int k = 0; k < n; k++) { const int i = PT[k / r] + 32 * (k % r), j = (i + 1) % n; w[k] = i >= nd ? i - nd : -1; w[n + 2 * k] = i >= nd ? D + i - nd : -1; w[n + 2 * k + 1] = j >= nd ? 2 * D + j - nd : -1; } wn = n; w[3 * 1152 - 1] = D; } if (key != id) gold(RN << 14 | 5 << 9 | id, sizeof sc, sc), key = id;
    memset(d, 0, 3 * D * sizeof *d); int e = 0, at = r * (24 * RVK[u->k] + 2), pr = 0; for (int s = h->cfi; s < 14; s++) { const int l = s % 7, crs = l == 0 || l == 4 || (l == 1 && C.np == 4), rw = ROW(u->i, u->f, 10 + s / 7, l); int hold = -1; for (int b = 0; b < A->n; b++) for (int k = 12 * A->prb[s / 7][b], c = 0; c < 12; c++, k++) { if (crs && (C.np > 1 ? k % 3 == C.id % 3 : k % 6 == (C.id + (l == 4 ? 3 : 0)) % 6)) continue; if ((s == 5 || s == 6) && k >= C.n / 2 - 36 && k < C.n / 2 + 36) continue; if (hold < 0) { hold = k; continue; }
        float x[4] = {0}; if (rw >= 0) pair(rw, u->i, hold, k, pr & 1, x); pr++; hold = -1; for (int q = 0; q < 4; q++, e++) { while (w[at % (3 * n)] < 0) at++; d[w[at++ % (3 * n)]] += sc[e] ? -x[q] : x[q]; } } }
}
static float half(float u) { const float x = u / 2, y = x * (27 + x * x) / (27 + 9 * x * x); return y > .99f ? .99f : y < -.99f ? -.99f : y; }      /* about tanh(u / 2) */
/* Adds up the block of all subframes. Where it is in each of them is not certain in a weak one, so every allocation counts with its probability: first by the control message alone, then also by how well it agrees with the sum of the others */
static int solve(const hyp *h, uint8_t *msg, double *coh) {
    const int K = h->tbs + 24, N = 3 * (K + 4), W = (N + 15) / 16 * 16, *q = qpp(K), nz = 2 - h->compact; format(h->compact);
    float a[1152], *V = xa((size_t)nz * nsu * nal * sizeof *V); static sums T[2]; static double E[2][MAXS][17]; double b[2][11], *P = xa((size_t)nsu * nal * sizeof *P); int *al = xa((size_t)nsu * nal * sizeof *al), at[MAXS + 1], nc = 0; memset(T, 0, sizeof T); memset(E, 0, sizeof E);
    for (int s = 0; s < nsu; s++) if (pdcch(Su[s].i, Su[s].f, h->cfi, a)) { fits(a, h, Su[s].k); for (int z = 0; z < nz; z++) { float *v = V + ((size_t)z * nsu + s) * nal; weigh(h->m, h->trust, z, v); add(&T[z], v, Su[s].k, E[z][s]); } }
    const double t0 = belief(&T[0], b[0]), t1 = nz > 1 ? belief(&T[1], b[1]) : t0, all = fmax(t0, t1); int n[17] = {0}, nl = 0; for (int p = 0; p < nal; p++) nl += !n[Al[p].len]++;
    for (int s = 0; s < nsu; s++) for (int z = 0; z < nz; z++) { const int k = Su[s].k; const float *v = V + ((size_t)z * nsu + s) * nal; double x[17] = {0}, c = 0, m = -1e300; for (int l = 0; l < 17; l++) if (n[l]) m = fmax(m, E[z][s][l]); for (int l = 0; l < 17; l++) if (n[l]) c += x[l] = exp(T[z].len[k][l] - b[z][7 + k] - E[z][s][l] + m) / nl;
        for (int p = 0; p < nal; p++) { const int l = Al[p].len; P[s * nal + p] += exp(T[z].same[p] - all) + exp(b[z][1] - all + T[z].ver[k][p] - b[z][3 + k]) + exp(b[z][2] - all + v[p] - m) * ((1 - RARE) * nal / n[l] * x[l] + RARE * c); } }
    for (int s = 0; s < nsu; s++) { double m = 0; for (int p = 0; p < nal; p++) m = fmax(m, P[s * nal + p]); at[s] = nc; for (int p = 0; p < nal; p++) if (P[s * nal + p] > m * 1e-6) al[nc] = p, P[nc++] = log(P[s * nal + p] / m); } at[nsu] = nc;      /* P and al from at[s] to at[s + 1]: the allocations of subframe s with at least a millionth of the probability of the best one */
    float *U = xa((size_t)nc * W * sizeof *U), *own = xa((size_t)nsu * W * sizeof *own), *sum = xa(3 * W * sizeof *sum), *th = sum + W; double *w = xa(nc * sizeof *w); int hit = 0; uint8_t o[1100];
    for (int s = 0; s < nsu; s++) for (int c = at[s]; c < at[s + 1]; c++) { float *u = U + (size_t)c * W; block(&Su[s], &Al[al[c]], h, u); for (int k = 0; k < N; k++) u[k] *= h->trust; }
    for (int it = 0, moved = 1; it <= 12 && moved && !hit; it++) { moved = 0;
        for (int s = 0; s < nsu; s++) { float *v = own + s * W; double g[MAXO], m = -1e300, z = 0; for (int k = 0; k < W; k++) sum[k] -= v[k], th[k] = half(sum[k]), v[k] = 0;
            for (int c = at[s]; c < at[s + 1]; c++) { double e = P[c]; if (it) for (int j = 0; j < W; j += 16) { const float *u = U + (size_t)c * W + j; float x = 1; for (int k = 0; k < 16; k++) x *= 1 + half(u[k]) * th[j + k]; e += logf(x); } g[c - at[s]] = e; m = fmax(m, e); }
            for (int c = at[s]; c < at[s + 1]; c++) z += g[c - at[s]] = exp(g[c - at[s]] - m); for (int c = at[s]; c < at[s + 1]; c++) { const double x = g[c - at[s]] / z; moved |= fabs(x - w[c]) > .02; w[c] = x; if (x > 1e-4) for (int k = 0; k < W; k++) v[k] += (float)x * U[(size_t)c * W + k]; } for (int k = 0; k < W; k++) sum[k] += v[k]; }
        if (!it) { moved = 1; continue; } double num = 0, den = 0; for (int k = 0; k < N; k++) { double s1 = 0, s2 = 0, s4 = 0; for (int s = 0; s < nsu; s++) { const double u = own[s * W + k]; s1 += u; s2 += u * u; s4 += u * u * u * u; } num += (s1 * s1 - s2) / 2; den += (s2 * s2 - s4) / 2; } *coh = num / sqrt(den + 1e-9);
        attempts++; hit = turbo(sum, K, q[1], q[2], 12, o) > 0; }
    for (int i = 0; hit && i < h->tbs / 8; i++) { msg[i] = 0; for (int k = 0; k < 8; k++) msg[i] = msg[i] << 1 | o[8 * i + k]; }
    if (getenv("DBG")) { fprintf(stderr, "  cfi %d %s L%d cce%d TBS %d score %.1f trust %.2f process %s coherence %.1f %s:", h->cfi, h->compact ? "1C" : "1A", h->L, h->cce, h->tbs, h->score, h->trust, t1 > t0 ? "any" : "0", *coh, hit ? "PASS" : "none"); for (int s = 0; s < nsu; s++) { int b = at[s]; for (int c = b; c < at[s + 1]; c++) if (w[c] > w[b]) b = c; fprintf(stderr, " %d/%d:%d+%d(%.2f)", Su[s].i, Su[s].k, Al[al[b]].start, Al[al[b]].len, w[b]); } fprintf(stderr, "\n"); }
    free(U); free(own); free(sum); free(w); free(V); free(P); free(al); return hit;
}
static unsigned get(const uint8_t *m, int *p, int n, int nb) { unsigned v = 0; while (n--) { const int idx = *p >> 3; v = v << 1 | (idx < nb ? (m[idx] >> (7 - (*p & 7)) & 1) : 0); ++*p; } return v; }
static void report(const uint8_t *m, int n) {                      /* start of SystemInformationBlockType1, TS 36.331; the full parse is in sib1_check.py */
    int p = 0; if (n < 7 || get(m, &p, 2, n) != 1) { printf(",\"sib1\":\"other message\""); return; } p += 4; /* presence bits */ const int np = get(m, &p, 3, n) + 1; int mcc = 0; printf(",\"plmns\":["); for (int i = 0; i < np && p < 8 * n; i++) { if (get(m, &p, 1, n)) { mcc = 0; for (int k = 0; k < 3; k++) mcc = 10 * mcc + get(m, &p, 4, n); } const int d = 2 + get(m, &p, 1, n); int mnc = 0; for (int k = 0; k < d; k++) mnc = 10 * mnc + get(m, &p, 4, n); p++; printf("%s\"%03d-%0*d\"", i ? "," : "", mcc, d, mnc); }
    const unsigned tac = get(m, &p, 16, n), ci = get(m, &p, 28, n); printf("],\"tac\":%u,\"cell_id_hex\":\"0x%07x\",\"enb_id\":%u,\"raw_hex\":\"", tac, ci, ci >> 8); for (int i = 0; i < n; i++) printf("%02x", m[i]); printf("\"");
}
static void sib1(void) {
    if (C.rb < 50 || C.h & 4) { printf(",\"sib1\":\"not supported: %s\"", C.h & 4 ? "extended PHICH" : "bandwidth below 10 MHz"); return; }
    if (getenv("SHUFFLE")) { uint32_t s = env("SHUFFLE", 1); for (int i = 0; i < S; i++) s = s * 1664525u + 1013904223u, us[i] += 200 + (s >> 8) % 9600; }      /* only to exchange them is no control: some pieces of SIB1 then stand where another one belongs, and a few are enough */
    C.hz = C.p = 0; flatten(); demod(0); pilots(); const double d = drift(); C.ppm += d; C.fr -= us[S - 1] * 0.5e-6 * d;
    if (Zn > 0) C.hz = carg(Zp) / M_PI * 1e3 + d * C.fc, C.p = C.np * cabs(Zp) / Zn;      /* the oscillator of an ESP32-S3 is up to 460 Hz too low, whatever the crystal does. Over the 1 ms of SIB1 that takes up to 3 dB from a cell, but little from its MIB */
    if (getenv("DBG")) fprintf(stderr, "  carrier %+.0f Hz, %.1f dB\n", C.hz, 10 * log10(C.p)); demod(1); pilots();
    nsu = 0; int full = 0, seen = 0; double sy = 0; for (int i = 0; i < S; i++) for (int f = 0; f < 4; f++) { double c = 0; int fv = 0; for (int s = 0; s < 14; s++) { const int r = Ix[(i * 4 + f) * 140 + 70 + s]; if (r >= 0 && ((C.sfn + Rw[r].f - C.n0) & 1) == env("ODD", 0)) c += Rw[r].w, fv = Rw[r].f; } if (c && env("HALF", -1) >= 0 && seen++ % 2 != env("HALF", -1)) c = 0; if (c && nsu < MAXS) { Su[nsu++] = (sub){i, fv, (int)((((C.sfn + fv - C.n0) % 1024 + 1024) % 1024) / 2 % 4)}; full += c == 14; sy += c; } }
    printf(",\"board_s\":%.6f,\"frame_clock_s\":%.6f", board0, (C.sfn - C.n0) * 0.01 - C.fr * 1e-6); printf(",\"clock_ppm\":%.2f,\"sib1_subframes_touched\":%d,\"complete\":%d,\"equivalent\":%.1f", C.ppm, nsu, full, sy / 14.0); if (nsu < 3) { printf(",\"raw_hex\":null"); return; }
    uint8_t m[140] = {0}; int hit = 0; double coh = 0, c = 0; hyp H = {0}, B[TRY] = {0}; const int a0 = attempts; static const double MEM[4] = {4, 16, 2, 8}; for (int k = 0; k < 4 && !hit; k++) { channel(MEM[k]); const int n = control(B); for (int j = 0; j < n && !hit && B[j].score > B[0].score - 12; j++) { hit = solve(&B[j], m, &c); if (hit || !H.tbs) H = B[j], coh = c; } }
    printf(",\"control_symbols\":%d,\"dci\":\"%s\",\"dci_sigma\":%.1f,\"tbs\":%d,\"coherence_sigma\":%.1f,\"crc_attempts\":%d", H.cfi, H.compact ? "1C" : "1A", sqrt(2 * fmax(H.score, 0)), H.tbs, coh, attempts - a0); if (hit) report(m, H.tbs / 8); else printf(",\"raw_hex\":null");
}
static void cell(const found *o) {
    const int force = getenv("FORCE") != NULL; int h = o->m.h; if (!o->mibok && !force) return; if (force && !o->mibok) h = h % 8 + 8 * (3 + h / 8 % 3); if (h >> 3 > 5) return;
    printf("%s{\"fc_mhz\":%.1f,\"pci\":%d,\"ports\":%d,\"rb\":%d,\"bw_mhz\":%g,\"mib_sigma\":%.1f,\"mib_next\":%.1f", nout++ ? "," : "", o->fc, o->id, o->ports, RB[h >> 3], BW[h >> 3], o->m.s, o->m.next);
    C.id = o->id; C.np = o->ports; C.rb = RB[h >> 3]; C.n = 12 * C.rb; C.h = h; C.fc = o->fc; C.fr = o->fr; C.ppm = o->ppm; C.sfn = o->m.sfn; C.n0 = o->m.n0; static double was[MAXS]; memcpy(was, us, sizeof was); sib1(); memcpy(us, was, sizeof was); printf("}");
}
int main(int c, char **v) { if (c != 4) die("usage: tower_sib1 CAPTURE LO_MHZ PPM"); C.lo = atoi(v[2]); load(v[1], C.lo); const int n = lte("tower_sib1", C.lo, atof(v[3]), 0.6, getenv("FORCE") ? 0 : 9, cell); printf("],\"candidates\":%d,\"crc_attempts\":%d}\n", n, attempts); return 0; }
