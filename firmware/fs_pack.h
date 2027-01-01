/* fs_pack.h - a snapshot of the receiver, 10 bits for I and for Q, into 4 bits each: DC, scale, and the packing itself. Plain C, also compiled by tests/test_multiband_win_compat.py.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
 *
 * fs_level() goes before the header, less than 1 ms. fs_code_make() and fs_pack4(), the samples of one packet at a time, then run while the host fetches the packet before: that costs no time of its own. */
#pragma once
#include <stdint.h>
#ifndef IRAM_ATTR
#define IRAM_ATTR
#endif
static inline __attribute__((always_inline)) int32_t fs_i(uint32_t w) { return (int32_t)(w << 22) >> 22; }
static inline __attribute__((always_inline)) int32_t fs_q(uint32_t w) { return (int32_t)(w << 12) >> 22; }
static uint8_t fs_code[2][1024];      /* a value of 10 bits -> its 4 bits, for I and for Q */
typedef struct { int i, q; unsigned shift; uint32_t clip; } fs_level_t;

/* DC, scale, and about how many values will not fit. Every 7th of the 16380 samples tells it as well as all of them, in a seventh of the time: 7, because 16 / 7 MHz is on no grid of carriers, and one there would look like DC.
 * DC: the mean, then the mean of what lies near it, once more if that is somewhere else. Scale, if shift is 15: the largest 2^s with 1.5 * 2^s <= rms in the quieter part of the snapshot, so bursts cannot coarsen it */
static IRAM_ATTR fs_level_t fs_level(const uint32_t *d, unsigned n, unsigned shift) {
    const unsigned step = n < 4096 ? 1 : 7;
    int32_t a = 0, b = 0, k = 0;
    for (unsigned i = 0; i < n; i += step, k++) { a += fs_i(d[i]); b += fs_q(d[i]); }
    const int32_t all = k;
    fs_level_t l = {a / k, b / k, shift, 0};
    for (unsigned pass = 0; pass < 2; pass++) {
        a = b = k = 0;
        for (unsigned i = 0; i < n; i += step) {
            const int32_t x = fs_i(d[i]), y = fs_q(d[i]);
            if ((uint32_t)(x - l.i + 96) <= 192u && (uint32_t)(y - l.q + 96) <= 192u) { a += x; b += y; k++; }
        }
        if (k < all / 8) break;
        const int i0 = l.i, q0 = l.q;
        l.i = (a + (a < 0 ? -k / 2 : k / 2)) / k;
        l.q = (b + (b < 0 ? -k / 2 : k / 2)) / k;
        if ((unsigned)(l.i - i0 + 2) <= 4u && (unsigned)(l.q - q0 + 2) <= 4u) break;
    }
    if (shift == 15) {
        uint16_t below[6] = {0};      /* groups of 32 samples under each limit. Their 64 values add up to 51 * rms */
        unsigned groups = 0;
        for (unsigned i = 0; i + 32 * step <= n; groups++) {
            uint32_t s = 0;
            for (unsigned j = 0; j < 32; j++, i += step) { const int32_t x = fs_i(d[i]) - l.i, y = fs_q(d[i]) - l.q; s += (uint32_t)((x < 0 ? -x : x) + (y < 0 ? -y : y)); }
            for (unsigned j = 0; j < 6; j++) below[j] += s < 152u << j;
        }
        for (l.shift = 0; l.shift < 6 && below[l.shift] <= groups / 4; l.shift++) {}
    }
    const int32_t r = l.shift ? 1 << (l.shift - 1) : 0;
    for (unsigned i = 0; i < n; i += 2 * step) l.clip += ((uint32_t)(((fs_i(d[i]) - l.i + r) >> l.shift) + 8) > 15u) + ((uint32_t)(((fs_q(d[i]) - l.q + r) >> l.shift) + 8) > 15u);
    l.clip *= 2 * step;
    return l;
}

static IRAM_ATTR void fs_code_make(const fs_level_t *l) {
    const int32_t r = l->shift ? 1 << (l->shift - 1) : 0;
    for (int32_t v = -512; v < 512; v++) {
        const int32_t x = (v - l->i + r) >> l->shift, y = (v - l->q + r) >> l->shift;
        fs_code[0][v & 1023] = (uint8_t)((x < -8 ? -8 : x > 7 ? 7 : x) & 15);
        fs_code[1][v & 1023] = (uint8_t)(((y < -8 ? -8 : y > 7 ? 7 : y) & 15) << 4);
    }
}

/* in place, from the first sample on: p never overtakes d */
static inline __attribute__((always_inline)) void fs_pack4(const uint32_t *d, uint8_t *p, unsigned n) {
    for (unsigned i = 0; i < n; i++) { const uint32_t w = d[i]; p[i] = fs_code[0][w & 1023] | fs_code[1][w >> 10 & 1023]; }
}
