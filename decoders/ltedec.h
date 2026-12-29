/* ltedec.h: see ltedec.c. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include <complex.h>
#include <stdint.h>
extern const uint8_t PC[32], PT[32];                                           /* column order in rate matching: convolutional and turbo code */
void gold(uint32_t cinit, int n, uint8_t *c);
void syncseq(float complex ZC[3][62], float SS[2][168][3][62]);                 /* PSS by root, SSS by half frame, N_ID1 and N_ID2 */
uint32_t crc(const uint8_t *b, int n, uint32_t poly, int len);
void viterbi_tb(const float *L, int K, uint8_t *out);
int turbo(const float *d, int K, int f1, int f2, int iters, uint8_t *out);
