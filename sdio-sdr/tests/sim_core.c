/* sim_core.c: runs the firmware's stream_core.h, unchanged, against a model of the dump engine, the CPU's time and an SDIO host.
 * Every sample of the model has its own pseudo-random value, so one word lost or doubled anywhere changes the output. Frames are copied when the host has "read" them,
 * so a buffer that is reused too early shows as well. Usage: sim_core DIR writes iq4, iq8, counter, tone4 and tone8 .bin for the reader and the verifier.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define HW_HOT __attribute__((noinline))
static uint32_t mem[2][16384];
static double now, cpu_load;          /* time in ring words */
static uint64_t written, base;        /* words written by the engine; number of the first word of this engine start */
static unsigned owner;
static bool running;
static int fault;                     /* 1: lose one word at a bank change, 2: write one word twice, 3: change the gain for a while */
static double stall_at, stall_len, host_stall_at, host_stall_len, resync_at, end_us, host_words;

static uint32_t rnd(uint64_t n) { n = (n ^ n >> 30) * 0xbf58476d1ce4e5b9ull; n = (n ^ n >> 27) * 0x94d049bb133111ebull; return (uint32_t)(n >> 32); }
static bool tone;
static uint32_t word_at(uint64_t n) { /* noise of about 40 steps plus a constant offset, never beyond 10 bits */
    if (tone) {                       /* a carrier 300 kHz above the tuned frequency; the radio delivers I and Q as its mirror image, and an offset */
        const double w = 6.283185307179586 * 0.3 / 16 * (double)(n % 1600);
        return ((uint32_t)lrint(120 * cos(w) + 100) & 1023) | ((uint32_t)lrint(-120 * sin(w) - 40) & 1023) << 10 | 6u << 20;
    }
    const uint32_t r = rnd(n), i = ((r & 63) + (r >> 6 & 63) + 40) & 1023, q = ((r >> 12 & 63) + (r >> 18 & 63) - 100u) & 1023, g = fault == 3 && n > 400000 && n < 420000 ? 7 : 6;
    return i | q << 10 | g << 20;
}
static void spend(double words) {
    now += words;
    if (stall_len && now > stall_at) { now += stall_len; stall_len = 0; }
    while (running && fault != 4 && (double)written < now) { mem[owner][written & 16383] = word_at(written); written++; }
}
static uint32_t hw_index(void) { spend(1.5); return (uint32_t)written & 16383; }
static void hw_select(unsigned b) {
    spend(3);
    if (fault == 1 && written > 300000) { written++; now += 1; fault = 0; }
    if (fault == 2 && written > 300000) { mem[b][(written - 1) & 16383] = word_at(written - 1); fault = 0; }
    owner = b;
}
static uint32_t engine_start(void) {
    for (int b = 0; b < 2; b++) for (int i = 0; i < 16384; i++) mem[b][i] = 0xA5C33C5Au;
    now += 5000; running = true; owner = 0; base = written = (uint64_t)now; now = (double)written;
    return hw_index();
}
static void engine_stop(void) { running = false; }

static const uint32_t *tx_frame;
static double tx_done_at;
static bool token;
static uint8_t *log_buf;
static size_t log_n, log_max;
static void tx_send(const uint32_t *f) {
    tx_frame = f;
    double t = now;
    if (host_stall_len && t > host_stall_at) { t += host_stall_len; host_stall_len = 0; }
    tx_done_at = t + host_words;
}
static bool tx_done(void) {
    spend(1);
    if (now < tx_done_at) return false;
    if (log_n + 16384 <= log_max) { memcpy(log_buf + log_n, tx_frame, 16384); log_n += 16384; }
    return true;
}
static bool resync_wanted(void) { spend(1); if (resync_at && now > resync_at && now < tx_done_at) { resync_at = 0; token = true; } return token; }

#define HW_INDEX()         hw_index()
#define HW_BANK(b)         mem[b]
#define HW_SELECT(b)       hw_select(b)
#define HW_WAIT_WORDS(n)   spend(n)
#define HW_ENGINE_START()  engine_start()
#define HW_ENGINE_STOP()   engine_stop()
#define HW_TIME_US()       ((int64_t)(now / 16.0))
#define HW_KEY()           (now / 16.0 > end_us)
#define TX_SEND(f)         tx_send(f)
#define TX_DONE()          tx_done()
#define TX_ABORT()         ((void)0)
#define TX_RESYNC_WANTED() resync_wanted()
#define TX_RESYNC_DONE()   (token = false)
#include "stream_core.h"

/* Same results as the assembly kernel; rv32_check.py compares that one with the definition. Uses up the time of filter, packing and CRC. */
void box2tri_r8(const uint32_t *w, uint32_t *out, uint32_t n, box2tri_state_t *st) {
    static const int h[14] = {1, 1, 2, 2, 3, 3, 4, 4, 3, 3, 2, 2, 1, 1};
    for (uint32_t k = 0; k < n; k++, w += 8) {
        int32_t i = st->prev_i, q = st->prev_q, pi = 0, pq = 0;
        if ((w[0] ^ st->gain12 << 20) >> 20) st->gain_bad |= 1;
        for (int j = 0; j < 8; j++) {
            const int32_t x = (int32_t)(w[j] << 22) >> 22, y = (int32_t)(w[j] << 12) >> 22, a = h[7 - j], b = j >= 2 ? h[15 - j] : 0;
            i += a * x; q += a * y; pi += b * x; pq += b * y;
        }
        st->prev_i = pi; st->prev_q = pq;
        *out++ = ((uint32_t)i & 0xffffu) | (uint32_t)q << 16;
    }
    spend(8.0 * n * cpu_load);
}

static int failures;
static void check(const char *name, bool good) { printf("%s %s\n", good ? "PASS" : "FAIL", name); failures += !good; }
static struct c6sdr_head head(size_t k) { struct c6sdr_head h; memcpy(&h, log_buf + k * 16384, sizeof h); return h; }

/* recomputes a payload from the model's samples; first = number of the ring word that belongs to output 0 */
static bool payload_exact(size_t k, uint64_t first) {
    static uint32_t w[16320 * 8 + 8], o[16320 + 1], p[4080];
    const struct c6sdr_head h = head(k);
    const uint64_t idx = h.index_lo | (uint64_t)h.index_hi << 32;
    const uint32_t n = h.mode == C6SDR_IQ4 ? 16320 : 8160;
    if (!idx) return true;               /* the very first output still contains the empty filter */
    for (uint32_t i = 0; i < 8 * n + 8; i++) w[i] = word_at(first + 8 * idx - 8 + i);
    box2tri_state_t st = {.gain12 = 6};
    const double save = now; const bool r = running; running = false;
    box2tri_r8(w, o, n + 1, &st);
    now = save; running = r;
    (h.mode == C6SDR_IQ4 ? c6sdr_pack4 : c6sdr_pack8)(o + 1, p, n, 0);
    return !memcmp(p, log_buf + k * 16384 + 40, 16320);
}
static uint64_t start_word;
static end_t go_stop(unsigned mode, double load, double ms, int64_t stop_us) {
    now = 1000; written = 0; running = false; token = false; log_n = 0; cpu_load = load; end_us = ms * 1000 + now / 16;
    q.made = q.freed = 0; q.sending = false; q.seq = 0; q.index = 0; q.sent = 0;
    q.t = (struct c6sdr_tail){0};
    q.h = (struct c6sdr_head){.magic = C6SDR_MAGIC, .version = 1, .mode = (uint8_t)mode, .run = 0x600dcafe};
    if (mode != C6SDR_COUNTER) { q.h.gain = 70; q.h.rate_hz = OUT_RATE; q.h.freq_khz = 2437000; q.h.step = mode == C6SDR_IQ8 ? 128 : tone ? 600 : 100; q.h.flags = mode == C6SDR_IQ8; }
    if (mode == C6SDR_IQ4) { q.h.dc_i = tone ? 3200 : 3296; q.h.dc_q = tone ? 1280 : 1184; lut_build(q.h.dc_i, -q.h.dc_q, q.h.step); }
    q.samples_per_word_x4 = mode == C6SDR_COUNTER ? 4 : mode == C6SDR_IQ4 ? 16 : 8;
    frame_open();
    if (mode == C6SDR_COUNTER) return run_counter(stop_us);
    const end_t e = run_iq(HW_TIME_US(), stop_us, 6);
    return e;
}
static end_t go(unsigned mode, double load, double ms) { return go_stop(mode, load, ms, 0); }
static size_t seq_holes(void) { size_t h = 0; for (size_t k = 1; k < log_n / 16384; k++) h += head(k).seq != head(k - 1).seq + 1; return h; }
static bool all_exact(void) {
    /* ring.start[0] of the first unit, as in ring_begin(): the first index read is base + 2 */
    start_word = ((base + 2 + 64) & ~31ull);
    for (size_t k = 0; k < log_n / 16384; k++) if (!payload_exact(k, start_word)) return false;
    return log_n > 0;
}
static void save(const char *dir, const char *name) {
    char path[512];
    snprintf(path, sizeof path, "%s/%s", dir, name);
    FILE *f = fopen(path, "wb");
    if (!f || fwrite(log_buf, 1, log_n, f) != log_n || fclose(f)) { perror(path); exit(2); }
}
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    log_max = 400ull * 1048576;
    log_buf = malloc(log_max);
    tables_init();
    q.n = 4;
    for (uint32_t i = 0; i < q.n; i++) q.frame[i] = malloc(16384);
    host_words = 16384.0 / 15e6 * 16e6; /* a host that reads 15 MB/s */

    go(C6SDR_IQ4, 0.94, 5000);
    printf("     4-bit, 94 %% load: %zu frames, late_max %u words\n", log_n / 16384, q.t.late_max);
    check("4-bit, 5 s: no hole, no break, every payload byte exact across all seams", !seq_holes() && !q.t.breaks && !q.t.dropped && log_n / 16384 > 600 && all_exact());
    save(argv[1], "iq4.bin");
    go(C6SDR_IQ8, 0.94, 5000);
    printf("     8-bit, 94 %% load: %zu frames, late_max %u words\n", log_n / 16384, q.t.late_max);
    check("8-bit, 5 s: no hole, no break, every payload byte exact across all seams", !seq_holes() && !q.t.breaks && !q.t.dropped && log_n / 16384 > 1200 && all_exact());
    save(argv[1], "iq8.bin");
    go(C6SDR_COUNTER, 0, 3000);
    check("counter: no hole", !seq_holes() && !q.t.dropped && log_n / 16384 > 100);
    save(argv[1], "counter.bin");

    tone = true;
    go(C6SDR_IQ4, 0.94, 60);
    save(argv[1], "tone4.bin");
    go(C6SDR_IQ8, 0.94, 60);
    save(argv[1], "tone8.bin");
    tone = false;

    stall_at = 1e6; stall_len = 1600;
    go(C6SDR_IQ8, 0.94, 500);
    printf("     CPU away for 1,600 words: late_max %u, breaks %u, holes %zu, dropped %u, exact %d\n", q.t.late_max, q.t.breaks, seq_holes(), q.t.dropped, all_exact());
    check("a 100 us pause at 94 % load is absorbed without loss", !seq_holes() && !q.t.breaks && all_exact());

    /* negative controls: each fault must be seen */
    host_stall_at = 1.6e6; host_stall_len = 16e3 * 60;
    go(C6SDR_IQ8, 0.90, 500);
    printf("     host away for 60 ms: %u frames dropped, %zu holes\n", q.t.dropped, seq_holes());
    check("host pause: drops counted, hole in seq, what arrives is exact", q.t.dropped > 0 && seq_holes() == 1 && !q.t.breaks && all_exact());
    stall_at = 1e6; stall_len = 12000;
    go(C6SDR_IQ8, 0.90, 500);
    check("CPU pause beyond the limit: one break, hole in seq", q.t.breaks == 1 && seq_holes() == 1);
    fault = 1; go(C6SDR_IQ8, 0.90, 300);
    check("one word lost at a bank change: break", q.t.breaks == 1 && seq_holes() == 1);
    fault = 2; go(C6SDR_IQ8, 0.90, 300);
    check("one word doubled at a bank change: break", q.t.breaks == 1 && seq_holes() == 1);
    fault = 3; go(C6SDR_IQ8, 0.90, 300); fault = 0;
    check("gain change: counted", q.t.gain_bad > 0);
    go(C6SDR_IQ8, 1.10, 300);
    printf("     110 %% load: %u breaks\n", q.t.breaks);
    check("CPU too slow for the stream: breaks counted, no frame passes as whole", q.t.breaks > 0 && (!log_n || seq_holes() > 0));
    resync_at = 2e6; go(C6SDR_IQ8, 0.90, 300);
    printf("     resync: aborted %u, holes %zu, frames %zu\n", q.t.aborted, seq_holes(), log_n / 16384);
    check("resync while a frame is offered: one frame given up, hole in seq", q.t.aborted == 1 && seq_holes() == 1);
    fault = 4;
    check("stalled engine exits with END_NO_DATA", go(C6SDR_IQ8, 0.90, 500) == END_NO_DATA);
    check("stalled engine still honours stop_at", go_stop(C6SDR_IQ8, 0.90, 500, 10000) == END_TIME);
    fault = 0;
    printf("RESULT %s\n", failures ? "FAIL" : "PASS");
    for (uint32_t i = 0; i < q.n; i++) free(q.frame[i]);
    free(log_buf);
    return failures != 0;
}
