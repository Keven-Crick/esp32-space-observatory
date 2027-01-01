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
#define FS_MAGIC 0x31425346u
static uint32_t fsb1_crc32(const uint8_t *p, size_t n) {
    static uint32_t t[256];
    if (!t[1]) for (uint32_t i = 0; i < 256; i++) { uint32_t c = i; for (int k = 0; k < 8; k++) c = (c >> 1) ^ ((c & 1u) ? 0xEDB88320u : 0u); t[i] = c; }
    uint32_t c = ~0u; while (n--) c = (c >> 8) ^ t[(c ^ *p++) & 255u]; return ~c;
}
static int fsb1_ok(const uint8_t *b, uint32_t n, hdr *g) {
    if (n < 8 + sizeof(hdr) + 4) return 0;
    memcpy(g, b + 8, sizeof *g);
    if (g->magic != FS_MAGIC || (uint64_t)8 + sizeof(hdr) + g->bytes + 4 != n) return 0;
    uint32_t want; memcpy(&want, b + 8 + sizeof(hdr) + g->bytes, 4);
    return fsb1_crc32(b + 8, sizeof(hdr) + g->bytes) == want;
}
static void die(const char *s) { fprintf(stderr, PROGRAM ": %s\n", s); exit(1); }
static void *xa(size_t n) { void *p = calloc(1, n); if (!p) die("memory"); return p; }
static inline float n2(cf a) { return crealf(a) * crealf(a) + cimagf(a) * cimagf(a); }
static int cmpf(const void *a, const void *b) { const float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }

/* mixed radix FFT for lengths without a prime factor above 13, out of place; sg = -1 forward, +1 inverse, not scaled */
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
