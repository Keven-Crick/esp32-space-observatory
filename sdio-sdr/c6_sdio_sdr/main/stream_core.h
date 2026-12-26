/* stream_core.h: ring, filter, packing, frames and transmit queue. No register appears here: the file that includes it supplies the HW_ and TX_ macros,
 * main.c for the chip and tests/sim_core.c for the simulation. Both run exactly this code.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
 *
 * THE RING. The radio's dump engine writes one 32-bit word per sample at 16 MS/s and cannot be paused. Its 14-bit write index runs on for ever; a register chooses which of two
 * 16,384-word banks receives the words. The CPU may only touch the bank the engine is not writing.
 *   - Bank b always ends near the same index end_at[b]; the two ends are half a ring (8,192 words) apart. So the CPU changes banks every 512 us.
 *   - The exact change-over cannot be read from a register. It is found with marker words that no sample can equal: each bank keeps markers from end_at[b] on, and the first
 *     surviving marker is the end. Only overwritten markers are laid again, so the cost follows the real lateness.
 *   - 96 markers go into the next bank around the expected first word just before the change. When that bank comes back, the word before its first sample must still be a marker
 *     and the first sample must not. So both sides of every seam are checked: not one word lost, not one twice.
 *   - The CPU may be up to LATE_MAX words late. The simulation catches up after a single pause of 100 us at 94 % load. Beyond the limit the run restarts and the break is counted, never hidden. */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "c6sdr_proto.h"

#define RING      16384u
#define MASK      (RING - 1u)
#define UNIT      (RING / 2u)
#define LATE_MAX  7168u              /* CPU lateness the ring survives, words */
#define GUARD     (LATE_MAX + 256u)  /* markers kept behind each end */
#define SEAM      96u                /* markers laid around an expected start; the change comes about 25 words after the first */
#define SETTLE    16u                /* words the engine may still have on their way after a bank change */
#define STEP      1024u              /* ring words per slice of work, 64 us */
#define GROUP     32u                /* smallest slice: 4 outputs */
#define DECIM     8u
#define MARK      0xA5C33C5Au        /* bits 31..24 of a real word are 0 */
#define OUT_RATE  2000000u
_Static_assert(UNIT + GUARD + SEAM <= RING, "a bank must hold its unit and its markers");
_Static_assert(C6SDR_PAYLOAD_WORDS % (GROUP / DECIM / 2u) == 0, "a frame must hold whole groups");

typedef struct { int32_t prev_i, prev_q; uint32_t gain12, gain_bad; } box2tri_state_t;
/* Lab kernel, unchanged: 8:1 decimation by a 2-sample box and a triangle over 4 groups. In: ring words. Out: int16 I | int16 Q << 16, in 1/32 ADC step, never beyond -16384..16352. */
void box2tri_r8(const uint32_t *ring, uint32_t *out, uint32_t nblk, box2tri_state_t *st);

/* ---- CRC and packing ---- */
static uint32_t crct[4][256];
static uint8_t lut_i[4096], lut_q[4096];

static void tables_init(void) {
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t c = i;
        for (int k = 0; k < 8; k++) c = c >> 1 ^ (c & 1u ? 0xEDB88320u : 0u);
        crct[0][i] = c;
    }
    for (uint32_t i = 0; i < 256; i++)
        for (int k = 1; k < 4; k++) crct[k][i] = crct[k - 1][i] >> 8 ^ crct[0][crct[k - 1][i] & 255u];
}
/* The four tables lie within the reach of one base register, so a word costs 20 instructions. */
static inline __attribute__((always_inline)) uint32_t crc_word(uint32_t c, uint32_t w) {
    const uint8_t *const t = (const uint8_t *)crct + 2048;
    c ^= w;
#define CRC_AT(k, byte) (*(const uint32_t *)(const void *)(t + (byte) + (1024 * (k) - 2048)))
    return CRC_AT(3, c << 2 & 1020u) ^ CRC_AT(2, c >> 6 & 1020u) ^ CRC_AT(1, c >> 14 & 1020u) ^ CRC_AT(0, c >> 22 & 1020u);
#undef CRC_AT
}
static uint8_t code4(int32_t v, int32_t step) { /* nearest step, -8..7 */
    int32_t c = (2 * v + step) >= 0 ? (2 * v + step) / (2 * step) : -((-(2 * v + step) + 2 * step - 1) / (2 * step));
    return (uint8_t)((c > 7 ? 7 : c < -8 ? -8 : c) & 15);
}
/* dc_i and dc_q are measured before the sign of Q is corrected. A table entry covers 16 units, half an ADC step. */
static void lut_build(int32_t dc_i, int32_t dc_q, int32_t step) {
    for (uint32_t k = 0; k < 4096; k++) {
        const int32_t v = (int16_t)(uint16_t)(k << 4) + 8;
        lut_i[k] = code4(v - dc_i, step);
        lut_q[k] = (uint8_t)(code4(dc_q - v, step) << 4);
    }
}
static inline __attribute__((always_inline)) uint32_t pack4_word(const uint32_t *in) {
    const uint32_t a = in[0], b = in[1], c = in[2], d = in[3];
    return (uint32_t)(lut_i[(a & 0xffffu) >> 4] | lut_q[a >> 20]) | (uint32_t)(lut_i[(b & 0xffffu) >> 4] | lut_q[b >> 20]) << 8 |
           (uint32_t)(lut_i[(c & 0xffffu) >> 4] | lut_q[c >> 20]) << 16 | (uint32_t)(lut_i[(d & 0xffffu) >> 4] | lut_q[d >> 20]) << 24;
}
/* Eight bits need no table: the filter output >> 7 always fits int8. Inverting the bits of Q is the exact negative of a half-step code. */
static inline __attribute__((always_inline)) uint32_t pack8_word(const uint32_t *in) {
    return ((in[0] >> 7 & 0x00ff00ffu) | (in[1] << 1 & 0xff00ff00u)) ^ 0xffff0000u;
}
/* n outputs of the filter, a multiple of 4, become n/4 or n/2 words; one pass is one GROUP */
HW_HOT uint32_t c6sdr_pack4(const uint32_t *in, uint32_t *out, uint32_t n, uint32_t crc) {
    for (const uint32_t *const end = in + n; in != end; in += 4) {
        const uint32_t w = pack4_word(in);
        *out++ = w;
        crc = crc_word(crc, w);
    }
    return crc;
}
HW_HOT uint32_t c6sdr_pack8(const uint32_t *in, uint32_t *out, uint32_t n, uint32_t crc) {
    for (const uint32_t *const end = in + n; in != end; in += 4, out += 2) {
        const uint32_t w = pack8_word(in), v = pack8_word(in + 2);
        out[0] = w;
        out[1] = v;
        crc = crc_word(crc_word(crc, w), v);
    }
    return crc;
}
HW_HOT uint32_t c6sdr_count(uint32_t *out, uint32_t words, uint32_t v, uint32_t crc) {
    for (; words; words--) { *out++ = v; crc = crc_word(crc, v); v++; }
    return crc;
}

/* ---- frames and transmit queue ---- */
#define MAX_FRAMES 8
typedef struct {
    uint32_t *frame[MAX_FRAMES], *open; /* open: the frame being filled */
    uint32_t n;                    /* buffers; one is always being filled */
    uint32_t made, freed;          /* running totals: frames queued, frames done with */
    bool sending;
    uint32_t fill;                 /* payload words already in the open frame */
    uint32_t crc, seq, samples_per_word_x4;
    uint64_t index;
    struct c6sdr_head h;           /* template; seq and index change per frame */
    struct c6sdr_tail t;
    uint64_t sent;                 /* frames read by the host in this run */
} queue_t;
static queue_t q;
static uint32_t kout[STEP / DECIM];

static HW_HOT void frame_open(void) {
    uint32_t *f = q.open = q.frame[q.made % q.n], c = ~0u;
    q.h.seq = q.seq;
    q.h.index_lo = (uint32_t)q.index;
    q.h.index_hi = (uint32_t)(q.index >> 32);
    memcpy(f, &q.h, C6SDR_HEAD_BYTES);
    for (uint32_t i = 0; i < C6SDR_HEAD_BYTES / 4u; i++) c = crc_word(c, f[i]);
    q.crc = c;
    q.fill = 0;
}
static HW_HOT void frame_close(void) {
    uint32_t *f = q.open + (C6SDR_FRAME_BYTES - C6SDR_TAIL_BYTES) / 4, c = q.crc;
    const bool room = q.made + 1u - q.freed < q.n;
    if (!room) q.t.dropped++;      /* the buffer is used again; seq still counts the frame */
    memcpy(f, &q.t, C6SDR_TAIL_BYTES);
    for (uint32_t i = 0; i < C6SDR_TAIL_BYTES / 4u - 1u; i++) c = crc_word(c, f[i]);
    f[C6SDR_TAIL_BYTES / 4u - 1u] = ~c;
    if (room) q.made++;
    q.seq++;
    q.index += (uint64_t)C6SDR_PAYLOAD_WORDS * q.samples_per_word_x4 / 4u;
    frame_open();
}
static inline uint32_t *frame_at(void) { return q.open + C6SDR_HEAD_BYTES / 4u + q.fill; }
static HW_HOT void tx_poll(void) { /* the whole SDIO work of the CPU: no interrupt, one frame offered at a time */
    if (TX_RESYNC_WANTED()) {
        TX_ABORT();
        if (q.sending) { q.sending = false; q.freed++; q.t.aborted++; }
        TX_RESYNC_DONE();
    }
    if (q.sending) {
        if (!TX_DONE()) return;
        q.sending = false;
        q.freed++;
        q.sent++;
    }
    if (q.freed != q.made) { TX_SEND(q.frame[q.freed % q.n]); q.sending = true; }
}

/* ---- ring ---- */
static struct {
    uint32_t end_at[2], start[2], end; /* end: true end of the unit being worked on */
    uint32_t cur, proc, pos, left;     /* bank the engine writes; bank, next index and words left of the work */
    bool busy, first[2];
    uint32_t stitch[GROUP], held;      /* a group that crosses a seam */
    box2tri_state_t st;
} ring;

/* Call with both banks full of markers, the engine running into bank 0 and its index just read. */
static HW_HOT void ring_begin(uint32_t index, uint32_t gain12) {
    memset(&ring, 0, sizeof ring);
    ring.st.gain12 = gain12;
    ring.end_at[0] = (index + UNIT) & MASK;
    ring.end_at[1] = index & MASK;
    ring.start[0] = (index + 2u * GROUP) & MASK & ~(GROUP - 1u); /* these words are certainly written when the bank comes back */
    ring.first[0] = true;
}
/* Markers over n words from index a on; up to 3 more on either side, where a marker is right or will be overwritten. */
static inline __attribute__((always_inline)) void lay_marks(uint32_t *b, uint32_t a, uint32_t n) {
    for (const uint32_t end = a + n; (int32_t)(end - (a & ~3u)) > 0; a += 4) {
        uint32_t *const p = b + (a & MASK & ~3u);
        p[0] = p[1] = p[2] = p[3] = MARK;
    }
}
/* Changes the bank when it is time. False: the CPU was too late or a seam does not fit; the caller must restart the ring. */
static HW_HOT bool ring_poll(void) {
    uint32_t past = (HW_INDEX() - ring.end_at[ring.cur]) & MASK;
    if (past >= RING / 2u) return true;
    if (ring.busy) return past < LATE_MAX - STEP;
    if (past > LATE_MAX) return false;
    if (past > q.t.late_max) q.t.late_max = past;
    const uint32_t cur = ring.cur, next = cur ^ 1u;
    uint32_t *n = HW_BANK(next);
    lay_marks(n, HW_INDEX() - 8u, SEAM);
    HW_SELECT(next);
    HW_WAIT_WORDS(SETTLE);
    const uint32_t *b = HW_BANK(cur), e = ring.end_at[cur];
    uint32_t lo = past, hi = past + 200u;
    if (b[(e + hi) & MASK] != MARK) return false;
    while (lo < hi) {
        const uint32_t mid = (lo + hi) / 2u;
        if (b[(e + mid) & MASK] == MARK) hi = mid;
        else lo = mid + 1u;
    }
    const uint32_t end = (e + lo) & MASK, s = ring.start[cur], left = (end - s) & MASK;
    if (left < GROUP || b[s] == MARK || (!ring.first[cur] && b[(s - 1u) & MASK] != MARK)) return false;
    ring.first[cur] = false;
    ring.start[next] = end;
    ring.end = end;
    ring.proc = cur;
    ring.pos = s;
    ring.left = left;
    ring.cur = next;
    ring.busy = true;
    return true;
}
static HW_HOT void ring_out(const uint32_t *w, uint32_t words) {
    const uint32_t n = words / DECIM;
    box2tri_r8(w, kout, n, &ring.st);
    const bool iq4 = q.h.mode == C6SDR_IQ4;
    q.crc = (iq4 ? c6sdr_pack4 : c6sdr_pack8)(kout, frame_at(), n, q.crc);
    q.fill += iq4 ? n / 4u : n / 2u;
    if (q.fill == C6SDR_PAYLOAD_WORDS) frame_close();
}
static HW_HOT void ring_work(void) { /* one slice */
    uint32_t *b = HW_BANK(ring.proc);
    if (ring.held) {               /* finish the group that began in the other bank */
        while (ring.held < GROUP) { ring.stitch[ring.held++] = b[ring.pos]; ring.pos = (ring.pos + 1u) & MASK; ring.left--; }
        ring.held = 0;
        ring_out(ring.stitch, GROUP);
    } else if (ring.left >= GROUP) {
        const uint32_t room = (C6SDR_PAYLOAD_WORDS - q.fill) * (q.h.mode == C6SDR_IQ4 ? 4u : 2u) * DECIM;
        uint32_t n = ring.left & ~(GROUP - 1u);
        if (n > STEP) n = STEP;
        if (n > RING - ring.pos) n = RING - ring.pos;
        if (n > room) n = room;
        ring_out(b + ring.pos, n);
        ring.pos = (ring.pos + n) & MASK;
        ring.left -= n;
    } else {                       /* keep the rest for the next unit, then lay the overwritten markers again */
        while (ring.left) { ring.stitch[ring.held++] = b[ring.pos]; ring.pos = (ring.pos + 1u) & MASK; ring.left--; }
        lay_marks(b, ring.end_at[ring.proc], (ring.end - ring.end_at[ring.proc]) & MASK);
        if (ring.st.gain_bad) { ring.st.gain_bad = 0; q.t.gain_bad++; }
        ring.busy = false;
    }
}

/* ---- runs. The caller masks interrupts. ---- */
typedef enum { END_TIME, END_HOST, END_NO_DATA } end_t;
static HW_HOT end_t run_counter(int64_t stop_at) {
    uint32_t v = 0;
    for (;;) {
        for (uint32_t k = 0; k < C6SDR_PAYLOAD_WORDS / 60u; k++) {
            q.crc = c6sdr_count(frame_at(), 60, v, q.crc);
            v += 60;
            q.fill += 60;
            tx_poll();
        }
        while (q.made + 1u - q.freed >= q.n) { /* the test measures the link, so nothing is dropped: wait for the host */
            tx_poll();
            if (HW_KEY()) return END_HOST;
            if (stop_at && HW_TIME_US() >= stop_at) return END_TIME;
        }
        frame_close();
        if (HW_KEY()) return END_HOST;
        if (stop_at && HW_TIME_US() >= stop_at) return END_TIME;
    }
}
static HW_HOT end_t run_iq(int64_t t0, int64_t stop_at, uint32_t gain12) {
    uint32_t units = 0, bad_starts = 0;
    ring_begin(HW_ENGINE_START(), gain12);
    int64_t last_unit = HW_TIME_US();
    for (;;) {
        if (!ring_poll()) {        /* never hidden: seq and index jump, breaks counts it */
            HW_ENGINE_STOP();
            if (units == 0 && ++bad_starts > 100u) return END_NO_DATA;
            units = 0;
            q.t.breaks++;
            q.seq++;
            const int64_t dt = HW_TIME_US() - t0;
            const uint64_t by_clock = dt > 0 ? (uint64_t)dt * (OUT_RATE / 1000000u) : 0, least = q.index + q.fill * q.samples_per_word_x4 / 4u;
            q.index = by_clock > least ? by_clock : least;
            frame_open();
            ring_begin(HW_ENGINE_START(), gain12);
            last_unit = HW_TIME_US();
            continue;
        }
        if (ring.busy) {
            ring_work();
            if (!ring.busy) {      /* a unit is finished: once every 512 us */
                units++;
                last_unit = HW_TIME_US();
                if (HW_KEY()) return END_HOST;
                if (stop_at && HW_TIME_US() >= stop_at) return END_TIME;
            }
        } else {
            const int64_t now_us = HW_TIME_US();
            if (HW_KEY()) return END_HOST;
            if (stop_at && now_us >= stop_at) return END_TIME;
            if (now_us - last_unit > 50000) { HW_ENGINE_STOP(); return END_NO_DATA; }
        }
        tx_poll();
    }
}
