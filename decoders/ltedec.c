/* ltedec.c: what every LTE decoder here needs from 3GPP TS 36.211 6.11, 7.2 and TS 36.212 5.1: synchronisation and Gold sequences, tail-biting Viterbi (133, 171, 165), turbo Log-MAP with QPP interleaver, CRC.
 * One thread, no allocation that survives a call. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "ltedec.h"
const uint8_t PC[32] = {1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31, 0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30}, PT[32] = {0, 16, 8, 24, 4, 20, 12, 28, 2, 18, 10, 26, 6, 22, 14, 30, 1, 17, 9, 25, 5, 21, 13, 29, 3, 19, 11, 27, 7, 23, 15, 31};

void gold(uint32_t cinit, int n, uint8_t *c) {
    uint32_t a = 1, b = cinit;
    for (int i = 0; i < 1600 + n; i++) {
        if (i >= 1600) c[i - 1600] = (a ^ b) & 1;
        const uint32_t na = ((a >> 3) ^ a) & 1, nb = ((b >> 3) ^ (b >> 2) ^ (b >> 1) ^ b) & 1;
        a = a >> 1 | na << 30; b = b >> 1 | nb << 30;
    }
}
void syncseq(float complex ZC[3][62], float SS[2][168][3][62]) {
    static const int ROOT[3] = {25, 29, 34}; for (int r = 0; r < 3; r++) for (int i = 0; i < 62; i++) { const int n = i < 31 ? i : i + 1; ZC[r][i] = cexp(-I * M_PI * ROOT[r] * n * (n + 1) / 63.0); }
    int s[31] = {0, 0, 0, 0, 1}, c[31] = {0, 0, 0, 0, 1}, z[31] = {0, 0, 0, 0, 1}; for (int i = 0; i < 26; i++) { s[i + 5] = (s[i + 2] + s[i]) & 1; c[i + 5] = (c[i + 3] + c[i]) & 1; z[i + 5] = (z[i + 4] + z[i + 2] + z[i + 1] + z[i]) & 1; }
#define V(x, i) (1 - 2 * x[(i) % 31])
    for (int a = 0; a < 168; a++) { const int qp = a / 30, q = (a + qp * (qp + 1) / 2) / 30, mp = a + q * (q + 1) / 2, m0 = mp % 31, m1 = (m0 + mp / 31 + 1) % 31;
        for (int b = 0; b < 3; b++) for (int n = 0; n < 31; n++) { const int c0 = V(c, n + b), c1 = V(c, n + b + 3), z0 = V(z, n + m0 % 8), z1 = V(z, n + m1 % 8), s0 = V(s, n + m0), s1 = V(s, n + m1); SS[0][a][b][2 * n] = s0 * c0; SS[0][a][b][2 * n + 1] = s1 * c1 * z0; SS[1][a][b][2 * n] = s1 * c0; SS[1][a][b][2 * n + 1] = s0 * c1 * z1; } }
}
uint32_t crc(const uint8_t *b, int n, uint32_t poly, int len) {
    uint32_t r = 0, top = 1u << (len - 1), mask = len == 32 ? ~0u : (1u << len) - 1;
    for (int i = 0; i < n; i++) { const uint32_t f = ((r & top) != 0) ^ b[i]; r = (r << 1) & mask; if (f) r ^= poly & mask; }
    return r;
}
/* L[3*K] = d0,d1,d2 interleaved per bit, positive = 0. Three wraps, the middle one is read out. */
void viterbi_tb(const float *L, int K, uint8_t *out) {
    if (K <= 0) return;
    static const int G[3] = {0133, 0171, 0165}; float M[64] = {0}, N[64]; uint8_t *T = malloc((size_t)3 * (size_t)K * 64); if (!T) return; float sg[128][3];
    for (int r = 0; r < 128; r++) for (int j = 0; j < 3; j++) sg[r][j] = __builtin_popcount(r & G[j]) & 1 ? -1.f : 1.f;
    for (int t = 0; t < 3 * K; t++) {
        const float *l = L + 3 * (t % K);
        for (int ns = 0; ns < 64; ns++) { /* reg = b<<6 | s, ns = reg>>1: predecessors differ in the dropped bit */
            const int r0 = ns << 1, r1 = r0 | 1; const float a = M[r0 & 63] + sg[r0][0] * l[0] + sg[r0][1] * l[1] + sg[r0][2] * l[2], b = M[r1 & 63] + sg[r1][0] * l[0] + sg[r1][1] * l[1] + sg[r1][2] * l[2];
            N[ns] = a >= b ? a : b; T[64 * t + ns] = a < b;
        }
        float x = N[0]; for (int s = 1; s < 64; s++) if (N[s] > x) x = N[s];
        for (int s = 0; s < 64; s++) M[s] = N[s] - x;
    }
    int s = 0; for (int i = 1; i < 64; i++) if (M[i] > M[s]) s = i;
    for (int t = 3 * K - 1; t >= 0; t--) { if (t >= K && t < 2 * K) out[t - K] = s >> 5; const int r = s << 1 | T[64 * t + s]; s = r & 63; }
    free(T);
}
static inline float mx(float a, float b) { const float d = fabsf(a - b), m = a > b ? a : b; return d > 8 ? m : m + log1pf(expf(-d)); }
/* one constituent decoder: Ls systematic + a priori, Lp parity (K + 3 tail values each), Lo a posteriori, nothing subtracted. The trellis is terminated. */
static void bcjr(const float *Ls, const float *Lp, int K, float *Lo, float *A) {
    int nx[8][2], pa[8][2];
    for (int s = 0; s < 8; s++) for (int u = 0; u < 2; u++) { /* s = d1 d2 d3 (d1 newest, bit 2) ; g0 = 1 + D2 + D3, g1 = 1 + D + D3 */
        const int d1 = s >> 2 & 1, d2 = s >> 1 & 1, d3 = s & 1, f = u ^ d2 ^ d3; pa[s][u] = f ^ d1 ^ d3; nx[s][u] = f << 2 | d1 << 1 | d2;
    }
    const int N = K + 3; const float LOW = -1e20f; for (int s = 0; s < 8; s++) A[s] = s ? LOW : 0;
    for (int t = 0; t < N; t++) {
        float *a = A + 8 * t, *b = a + 8; for (int s = 0; s < 8; s++) b[s] = LOW;
        for (int s = 0; s < 8; s++) for (int u = 0; u < 2; u++) {
            if (t >= K && u != ((s >> 1 & 1) ^ (s & 1))) continue;
            const float g = a[s] + 0.5f * ((u ? -Ls[t] : Ls[t]) + (pa[s][u] ? -Lp[t] : Lp[t])); const int n = nx[s][u]; b[n] = b[n] <= LOW / 2 ? g : mx(b[n], g);
        }
        float m = b[0]; for (int s = 1; s < 8; s++) if (b[s] > m) m = b[s];
        for (int s = 0; s < 8; s++) b[s] = b[s] - m < LOW ? LOW : b[s] - m;
    }
    float B[8], C[8]; for (int s = 0; s < 8; s++) B[s] = s ? LOW : 0;
    for (int t = N - 1; t >= 0; t--) {
        const float *a = A + 8 * t; float z[2] = {LOW, LOW};
        for (int s = 0; s < 8; s++) { C[s] = LOW;
            for (int u = 0; u < 2; u++) {
                if (t >= K && u != ((s >> 1 & 1) ^ (s & 1))) continue;
                const float g = B[nx[s][u]] + 0.5f * ((u ? -Ls[t] : Ls[t]) + (pa[s][u] ? -Lp[t] : Lp[t])); C[s] = C[s] <= LOW / 2 ? g : mx(C[s], g); const float q = g + a[s]; z[u] = z[u] <= LOW / 2 ? q : mx(z[u], q);
            } }
        if (t < K) Lo[t] = z[0] - z[1];
        float m = C[0]; for (int s = 1; s < 8; s++) if (C[s] > m) m = C[s];
        for (int s = 0; s < 8; s++) B[s] = C[s] - m;
    }
}
/* d[3][K+4]: soft values of the three coded streams, positive = 0. Returns the iteration at which CRC-24A passed (1..iters), 0 when it never did. */
int turbo(const float *d, int K, int f1, int f2, int iters, uint8_t *out) {
    if (K <= 0) return 0;
    const int D = K + 4; const float *d0 = d, *d1 = d + D, *d2 = d + 2 * D; float *m = malloc(sizeof(float) * (size_t)(16 * (K + 8) + 8 * (K + 8))); int *p = malloc(sizeof(int) * (size_t)K);
    if (!m || !p) { free(m); free(p); return 0; }
    float *s1 = m, *p1 = s1 + K + 8, *s2 = p1 + K + 8, *p2 = s2 + K + 8, *e1 = p2 + K + 8, *e2 = e1 + K + 8, *L = e2 + K + 8, *A = L + K + 8; int ok = 0;
    for (int64_t i = 0; i < K; i++) p[i] = (int)((f1 * i + (int64_t)f2 * i % K * i) % K);
    memcpy(p1, d1, sizeof(float) * (size_t)K); memcpy(p2, d2, sizeof(float) * (size_t)K); memset(e2, 0, sizeof(float) * (size_t)K);
    const float t1s[3] = {d0[K], d2[K], d1[K + 1]}, t1p[3] = {d1[K], d0[K + 1], d2[K + 1]}, t2s[3] = {d0[K + 2], d2[K + 2], d1[K + 3]}, t2p[3] = {d1[K + 2], d0[K + 3], d2[K + 3]};
    for (int j = 0; j < 3; j++) { s1[K + j] = t1s[j]; p1[K + j] = t1p[j]; s2[K + j] = t2s[j]; p2[K + j] = t2p[j]; }
    for (int it = 1; it <= iters && !ok; it++) {
        for (int i = 0; i < K; i++) s1[i] = d0[i] + e2[i];
        bcjr(s1, p1, K, L, A); for (int i = 0; i < K; i++) e1[i] = L[i] - s1[i];
        for (int i = 0; i < K; i++) s2[i] = d0[p[i]] + e1[p[i]];
        bcjr(s2, p2, K, L, A); for (int i = 0; i < K; i++) { e2[p[i]] = L[i] - s2[i]; out[p[i]] = L[i] < 0; }
        int any = 0; for (int i = 0; i < K; i++) any |= out[i];
        ok = any && crc(out, K, 0x1864CFB, 24) == 0 ? it : 0;
    }
    free(m); free(p); return ok;
}
