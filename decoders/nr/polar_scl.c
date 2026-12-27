/* polar_scl.c: successive cancellation list decoder of a polar code, N <= 512 (TS 38.212 5.3.1), min-sum, list 1..32.
 * Written for this package from the definition of the code; shares nothing with the reference decoder.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only   build: gcc -O3 -std=gnu11 -shared -fPIC -o polar_scl.so polar_scl.c -lm */
#include <math.h>
#include <stdint.h>
#include <string.h>
#define NM 512
#define LM 32
/* a path keeps the LLRs of the current node of every stage (n/2 + n/4 + ... ) and the partial sums of its left halves */
typedef struct { float l[2 * NM]; uint8_t s[2 * NM], u[NM]; float m; } path;
static path A[2 * LM], B[2 * LM];
static void down(path *p, int N, int i) {              /* LLR of leaf i; stage of size h lives at offset h */
    int h = N; if (i) { h = 1; while (!(i & h)) h <<= 1; }      /* h: size of the right half that begins at leaf i */
    if (i) { const float *a = p->l + 2 * h; for (int k = 0; k < h; k++) p->l[h + k] = a[k + h] + (p->s[h + k] ? -a[k] : a[k]); }
    for (h >>= 1; h; h >>= 1) { const float *a = p->l + 2 * h; for (int k = 0; k < h; k++) { const float x = a[k], y = a[k + h], q = fminf(fabsf(x), fabsf(y)); p->l[h + k] = (x < 0) != (y < 0) ? -q : q; } }
}
static void up(path *p, int N, int i, int bit) {       /* partial sums after leaf i: s + h holds the finished left half of size h */
    uint8_t c[NM]; c[0] = bit; p->u[i] = bit; int h = 1;
    while (h < N && (i & h)) { for (int k = 0; k < h; k++) c[k + h] = c[k], c[k] ^= p->s[h + k]; h <<= 1; }
    if (h < N) memcpy(p->s + h, c, h);
}
/* out: L rows of N decided bits, best path first; returns the number of paths, met their metrics */
int scl(const float *llr, const uint8_t *frozen, int N, int L, uint8_t *out, float *met) {
    if (N < 1 || N > NM || (N & (N - 1)) || L < 1 || L > LM) return 0;
    path *a = A, *b = B; int n = 1; memcpy(a[0].l + N, llr, N * sizeof(float)); a[0].m = 0;
    for (int i = 0; i < N; i++) {
        for (int j = 0; j < n; j++) down(a + j, N, i);
        if (frozen[i]) { for (int j = 0; j < n; j++) { const float x = a[j].l[1]; if (x < 0) a[j].m -= x; up(a + j, N, i, 0); } continue; }
        float m[2 * LM]; int o[2 * LM]; for (int j = 0; j < n; j++) { const float x = a[j].l[1]; m[2 * j] = a[j].m + (x < 0 ? -x : 0); m[2 * j + 1] = a[j].m + (x > 0 ? x : 0); }
        for (int j = 0; j < 2 * n; j++) { int k = j; for (; k && m[o[k - 1]] > m[j]; k--) o[k] = o[k - 1]; o[k] = j; }
        const int q = 2 * n < L ? 2 * n : L; for (int j = 0; j < q; j++) { b[j] = a[o[j] >> 1]; b[j].m = m[o[j]]; up(b + j, N, i, o[j] & 1); }
        path *t = a; a = b; b = t; n = q;
    }
    for (int j = 0; j < n; j++) { int k = 0; for (int r = 0; r < n; r++) k += a[r].m < a[j].m || (a[r].m == a[j].m && r < j); memcpy(out + k * N, a[j].u, N); met[k] = a[j].m; }
    return n;
}
