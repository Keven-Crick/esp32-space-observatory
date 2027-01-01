/* snapshots.h: what the C decoders share: the header of an FSB1 snapshot, a small FFT, errors and memory. A program defines its name first: #define PROGRAM "nr_sync"
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include <complex.h>
#if defined(__APPLE__) && !defined(__clang__) && !defined(CMPLXF)   /* gcc on macOS: Apple's complex.h has CMPLXF for clang only */
#define CMPLXF(x, y) __builtin_complex((float)(x), (float)(y))
#endif
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef float complex cf;
#define NS 16380                 /* samples of one snapshot: 1.02 ms at 16 MS/s, one byte each, (I, -Q) of 4 bits */
typedef struct __attribute__((packed)) { uint32_t magic, seq; uint64_t t0, us; uint32_t dur, slot; uint16_t n, mhz; uint8_t rate, fmt, shift, gain; int16_t dci, dcq; uint32_t clip, bytes; } hdr;
static void die(const char *s) { fprintf(stderr, PROGRAM ": %s\n", s); exit(1); }
static void *xa(size_t n) { void *p = calloc(1, n); if (!p) die("memory"); return p; }
static inline float n2(cf a) { return crealf(a) * crealf(a) + cimagf(a) * cimagf(a); }
/* the value that stands at place k when t is sorted. Only that one gets there (Hoare's FIND), which takes a fraction of the time. The others change their places, too */
static float nth(float *t, int n, int k) { for (int a = 0, z = n - 1; a < z;) { const float p = t[k]; int i = a, j = z; while (i <= j) { while (t[i] < p) i++; while (p < t[j]) j--; if (i <= j) { const float h = t[i]; t[i++] = t[j]; t[j--] = h; } } if (j < k) a = i; if (k < i) z = j; } return t[k]; }

/* mixed radix FFT (Stockham) for lengths without a prime factor above 13, out of place; sg = -1 forward, +1 inverse, not scaled. Inside, real and imaginary parts are apart: so the compiler can make vectors of nearly everything */
typedef struct { float *r, *i; } parts;
typedef struct { int n, nf, f[16]; float sg, *w; parts W, A, B; } plan;        /* w: the memory of W, the factors, and of A and B, where the steps in between go */
static plan *mk(int n, int sg) { plan *p = xa(sizeof *p); p->n = n; p->sg = sg; int m = n; while (m % 4 == 0) { p->f[p->nf++] = 4; m /= 4; } for (int r = 2; r <= 13; r++) while (m % r == 0) { p->f[p->nf++] = r; m /= r; } if (m != 1) die("size");
    float *w = p->w = xa(6 * n * sizeof(float)); p->W = (parts){w, w + n}; p->A = (parts){w + 2 * n, w + 3 * n}; p->B = (parts){w + 4 * n, w + 5 * n}; for (int i = 0; i < n; i++) { const double a = sg * 2 * M_PI * i / n; p->W.r[i] = cos(a); p->W.i[i] = sin(a); } return p; }
#ifdef __clang__
#define FREE                     /* clang does not know this */
#else
#define FREE _Pragma("GCC ivdep") /* no element is written twice. GCC cannot see that, and without this hint everything takes up to twice as long */
#endif
/* one step with radix r: m times s neighbours that are multiplied by the same factors. In the first step s is 1, and then it is the m that become vectors */
static inline __attribute__((always_inline)) void step(const plan *p, parts X, parts Y, int r, int m, int s) {
    const float sg = p->sg, *restrict xr = X.r, *restrict xi = X.i, *restrict wr = p->W.r, *restrict wi = p->W.i; float *restrict yr = Y.r, *restrict yi = Y.i; const int u = m * s, n = p->n;
#define IN(q) CMPLXF(xr[i * s + j + (q) * u], xi[i * s + j + (q) * u])
#define OUT(o, z) { const cf z_ = z; yr[(i * r + (o)) * s + j] = crealf(z_); yi[(i * r + (o)) * s + j] = cimagf(z_); }
#define W(o) CMPLXF(wr[(o) * i * s], wi[(o) * i * s])
#define TURN(z) CMPLXF(-sg * cimagf(z), sg * crealf(z))
#define ALL for (int i = 0; i < m; i++) FREE for (int j = 0; j < s; j++)
    if (r == 4) ALL { const cf a = IN(0), b = IN(1), c = IN(2), d = IN(3), e = a + c, f = a - c, g = b + d, k = b - d, h = TURN(k); OUT(0, e + g) OUT(1, (f + h) * W(1)) OUT(2, (e - g) * W(2)) OUT(3, (f - h) * W(3)) }
    else if (r == 5) ALL { const float c1 = 0.309016994f, c2 = -0.809016994f, s1 = 0.951056516f, s2 = 0.587785252f;      /* cosine and sine of 72 and 144 degrees */
        const cf z = IN(0), a = IN(1) + IN(4), b = IN(2) + IN(3), c = IN(1) - IN(4), d = IN(2) - IN(3), e = z + c1 * a + c2 * b, f = z + c2 * a + c1 * b, k = s1 * c + s2 * d, l = s2 * c - s1 * d, g = TURN(k), h = TURN(l); OUT(0, z + a + b) OUT(1, (e + g) * W(1)) OUT(2, (f + h) * W(2)) OUT(3, (f - h) * W(3)) OUT(4, (e - g) * W(4)) }
    else if (r == 2) ALL { const cf a = IN(0), b = IN(1); OUT(0, a + b) OUT(1, (a - b) * W(1)) }
    else for (int i = 0; i < m; i++) for (int o = 0; o < r; o++) for (int q = 0; q < r; q++) { const int l = (o * i * s + o * q % r * (n / r)) % n; const cf c = CMPLXF(wr[l], wi[l]); FREE for (int j = 0; j < s; j++) { const cf z = IN(q) * c; float *a = yr + (i * r + o) * s + j, *b = yi + (i * r + o) * s + j; *a = (q ? *a : 0) + crealf(z); *b = (q ? *b : 0) + cimagf(z); } }
#undef IN
#undef OUT
#undef W
#undef TURN
#undef ALL
#undef FREE
}
static void fft(const plan *p, const cf *x, cf *y) {
    parts a = p->A, b = p->B; for (int i = 0; i < p->n; i++) a.r[i] = crealf(x[i]), a.i[i] = cimagf(x[i]);
    for (int k = 0, m = p->n, s = 1; k < p->nf; k++) { const int r = p->f[k]; m /= r; if (s == 1) step(p, a, b, r, m, 1); else step(p, a, b, r, m, s); s *= r; const parts c = a; a = b; b = c; }
    for (int i = 0; i < p->n; i++) y[i] = CMPLXF(a.r[i], a.i[i]);
}
