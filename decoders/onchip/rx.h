/* rx.h: fixed-point LTE broadcast receiver for ESP32-class chips: PSS, SSS, MIB and SIB1 of the 1992.5 MHz Direct to Cell carrier from 1.024 ms snapshots
 * (16 MS/s, LO 1997 MHz). Receive only. ISO C11, integers only, no heap, no library calls. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include <stddef.h>
#include <stdint.h>
#define NRAW 16380                      /* samples per snapshot */
#ifdef RX_S3                            /* ESP32-S3 with 8 MB PSRAM: snapshots stay in a ring, so a cell found late is read from its start */
enum { NPIECE = 8, NCAND = 24, NTRK = 12, NPB = 32, NSIB = 12, RING = 440 };
#else                                   /* ESP32-C6: every snapshot is seen once */
enum { NPIECE = 6, NCAND = 8, NTRK = 4, NPB = 24, NSIB = 2, RING = 0 };
#endif
enum { NPS = 28, NW = 7862, NN = 1960, NBIN = 4800, NCRS = 5, ND = 3 * (100 + 172 + 204 + 284) };
typedef struct { int16_t r, i; } c16; typedef struct { int32_t r, i; } c32;
typedef struct { int64_t tau, tr; int32_t f, a; } path;                    /* frame start (mod 10 ms) at time tr, Doppler in 1/16 Hz and its drift per second. Time unit: Ts / 256, Ts = 1 / 30.72 MHz */
typedef struct { path p; int64_t t0; int32_t next, first, age; uint32_t P[13]; uint64_t V; c32 Q[2][168]; uint16_t score; uint8_t on, root, hits, win; } cand;
typedef struct { uint16_t n; uint16_t us[NCRS]; c16 g[NCRS][10]; } look;     /* reference signal products of one snapshot */
typedef struct { int32_t n; int8_t q[480]; } pbch;
typedef struct {
    path p, p0; int64_t fref; int32_t next, first, back, fs; uint32_t N; uint32_t pn[300]; look L[NPS]; int64_t tsum; pbch B[NPB]; uint32_t crs[20][2][4], sc[50];
    int16_t (*d)[ND]; int32_t z16; int16_t id, sfn0; uint8_t on, nl, blocks, bad, npb, tries, mib, bw, phich, ports, nsf, sib, ml, start, tbs; uint8_t msg[32];
} trk;
typedef struct { int type, pci, sfn, rb, ports, phich, start, tbs, z16, f16, n, ml; int64_t t, tau; const uint8_t *msg; } rx_event;                    /* type 1 cell found, 2 MIB, 3 SIB1, 4 lost */
typedef struct rx {
    uint32_t buf[16 + 8 + NRAW + 16]; c16 nar[NN]; uint8_t cur_ok; int32_t cur; int32_t idx, res; uint32_t q25;
    int8_t map[NPIECE][3][NBIN]; uint8_t cc[NPIECE][NBIN / 64]; uint16_t v[NPIECE][3]; uint16_t acc[3][NBIN]; uint16_t h0[NPS]; int64_t tp; int32_t np, ns; uint32_t pb[1089], pbm;
    cand c[NCAND]; trk k[NTRK]; int16_t sd[NSIB][4][ND]; uint8_t su[NSIB];
    uint8_t pw[256], m0[168], m1[168], rm[120], hp[120]; uint32_t csb[256][4], mk[3][4]; uint16_t rev11[2048], rev9[512], ord[ND]; uint16_t rvo[4][4];
    const uint8_t *(*fetch)(struct rx *, int32_t idx, int64_t *t); void (*event)(struct rx *, const rx_event *);
} rx;
void rx_init(rx *R, int32_t res_q4);                                       /* residual tuning error of the carrier after the fixed 4.5 MHz mixer, 1/16 Hz */
void rx_step(rx *R, int32_t idx);                                          /* snapshot idx is ready: fetch() returns its 4-bit I/Q bytes and start time */
int64_t rx_time(uint64_t cycles, int32_t ppb);                             /* 160 MHz cycles to Ts / 256, corrected for the crystal */
