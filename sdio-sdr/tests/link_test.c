/* link_test.c: the driver's c6_sdr_link.h against the firmware's transmit queue (stream_core.h), both unchanged. The SDIO bus in between is modelled by a few registers:
 * a read of the packet length lets the chip run on, a CMD53 must have exactly the address and length the chip's protocol asks for, and any transfer can be made to fail.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- chip side ---- */
static uint32_t total, w_token, w_ack, w_base, chip_token;
static const uint32_t *offered;
static bool taken;
static void chip_send(const uint32_t *f) { offered = f; taken = false; total = (total + 16384) & 0xfffff; }
#define HW_HOT __attribute__((noinline))
#define HW_INDEX() 0u
static uint32_t dummy_bank[2][1];
#define HW_BANK(b) dummy_bank[b]
#define HW_SELECT(b) ((void)(b))
#define HW_WAIT_WORDS(n) ((void)(n))
#define HW_ENGINE_START() 0u
#define HW_ENGINE_STOP() ((void)0)
#define HW_TIME_US() ((int64_t)0)
#define HW_KEY() true
#define TX_SEND(f) chip_send(f)
#define TX_DONE() (taken)
#define TX_ABORT() (offered = NULL)
#define TX_RESYNC_WANTED() (w_token != chip_token)
#define TX_RESYNC_DONE() (chip_token = w_token, w_base = total, w_ack = chip_token)
#include "stream_core.h"
void box2tri_r8(const uint32_t *w, uint32_t *o, uint32_t n, box2tri_state_t *s) { (void)w; (void)o; (void)n; (void)s; }
static uint32_t value;
static void chip_run(void) { /* one turn of the counter mode: a new frame if there is room, then a look at SDIO */
    if (q.made + 1u - q.freed < q.n) {
        while (q.fill < C6SDR_PAYLOAD_WORDS) { q.crc = c6sdr_count(frame_at(), 60, value, q.crc); value += 60; q.fill += 60; }
        frame_close();
    }
    tx_poll();
}

/* ---- the kernel functions the driver uses ---- */
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
struct sdio_func { int dummy; };
static int fail_next, corrupt_next, protocol_errors;
#define le32_to_cpu(x) (x)
static void usleep_range(unsigned a, unsigned b) { (void)a; (void)b; chip_run(); }
static u32 crc32_le(u32 c, const u8 *p, size_t n) { while (n--) c = c >> 8 ^ crct[0][(c ^ *p++) & 255]; return c; }
static void sdio_writel(struct sdio_func *f, u32 v, unsigned a, int *e) { (void)f; *e = 0; if (a == 0x6c) w_token = v; else protocol_errors++; }
static u32 sdio_readl(struct sdio_func *f, unsigned a, int *e) {
    (void)f; *e = 0; chip_run();
    if (a == 0x60) return total | 0xabc00000u; /* the bits above the 20 are not defined */
    if (a == 0x70) return w_ack;
    if (a == 0x74) return w_base;
    protocol_errors++;
    return 0;
}
static int sdio_memcpy_fromio(struct sdio_func *f, void *to, unsigned a, int n) {
    (void)f;
    if (a != 0x1f800 - 16384 || n != 16384 || !offered || taken) { protocol_errors++; return -EIO; }
    if (fail_next) { fail_next = 0; return -EILSEQ; } /* the bus reported a CRC error half-way */
    memcpy(to, offered, 16384);
    if (corrupt_next) { ((u8 *)to)[5000] ^= 4; corrupt_next = 0; }
    taken = true;
    return 0;
}
#include "c6_sdr_link.h"

static int failures;
static void check(const char *name, bool good) { printf("%s %s\n", good ? "PASS" : "FAIL", name); failures += !good; }
static int pull(struct c6_link *l, int n) { /* as the driver's thread does; returns the number of resyncs */
    int syncs = 0;
    for (int got = 0; got < n;) {
        const int r = c6_link_fetch(l);
        if (r < 0) { syncs++; if (c6_link_resync(l)) return -1; }
        else if (r) { c6_link_account(l); got++; }
    }
    return syncs;
}
int main(void) {
    static u8 buf[16384];
    struct sdio_func func;
    tables_init();
    q.n = 4;
    for (uint32_t i = 0; i < q.n; i++) q.frame[i] = malloc(16384);
    q.h = (struct c6sdr_head){.magic = C6SDR_MAGIC, .version = 1, .mode = C6SDR_COUNTER, .run = 5};
    q.samples_per_word_x4 = 4;
    frame_open();
    for (int i = 0; i < 9; i++) chip_run();     /* the chip was running before the driver came */

    struct c6_link l = {.func = &func, .buf = buf, .token = 0xfffffffe};
    check("first resync", !c6_link_resync(&l));
    check("5,000 frames, over the 2^20 wrap of the length register 78 times: no hole, no CRC error", pull(&l, 5000) == 0 && l.frames == 5000 && !l.seq_gaps && !l.crc_errors && !l.bad_frames);
    fail_next = 1;
    check("failed transfer: one resync, exactly one frame missing and counted", pull(&l, 100) == 1 && l.seq_gaps == 1 && l.frames_missing == 1);
    corrupt_next = 1;
    pull(&l, 10);
    check("damaged frame: CRC error counted, and its number missing", l.crc_errors == 1 && l.seq_gaps == 2 && l.frames_missing == 2);

    struct c6_link m = {.func = &func, .buf = buf, .token = 77}; /* the module was unloaded and loaded again */
    check("second driver instance starts on a frame border", !c6_link_resync(&m) && pull(&m, 1000) == 0 && !m.seq_gaps && !m.crc_errors && !m.bad_frames);
    m.rd += 512;
    check("lost byte count: noticed and repaired by a resync", pull(&m, 100) == 1 && !m.crc_errors && !m.bad_frames);
    struct c6_link k = {.func = &func, .buf = buf, .token = w_ack - 1}; /* token+1 collides with current ACK */
    const u32 old_ack = w_ack;
    check("resync avoids colliding with existing chip ACK", !c6_link_resync(&k) && w_ack != old_ack && pull(&k, 50) == 0 && !k.seq_gaps && !k.crc_errors);
    chip_token = w_ack = w_token = 0;
    struct c6_link z = {.func = &func, .buf = buf, .token = 0xffffffffu}; /* wrap-to-0 collides with initial ACK=0 */
    check("resync wrap-to-0 avoids no-op against ACK=0", !c6_link_resync(&z) && w_ack != 0 && pull(&z, 50) == 0 && !z.seq_gaps && !z.crc_errors);
    check("only the registers, addresses and lengths of the protocol were used", !protocol_errors);
    for (uint32_t i = 0; i < q.n; i++) free(q.frame[i]);
    printf("RESULT %s\n", failures ? "FAIL" : "PASS");
    return failures != 0;
}
