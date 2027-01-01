/* p3a_ext.h - RECEIVE-ONLY measurement commands for ESP32-C6, ESP32-S3 and ESP32 (LX6).
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
 *
 * Extension of ESP-SDR by Florian Euchner / ESPARGOS (https://github.com/ESPARGOS/esp-sdr, commit 3ab3b65b, GPL-3.0). ESP-SDR found the debug path
 * that hands the ADC samples to the CPU and provides the receiver, gain, filter, LO and serial code that this file calls. It does not work without it.
 *
 * There is no transmit code here. The one function in Espressif's PHY library that starts a tone is refused after boot and every attempt is counted (TXAUDIT, see fs_ext.h).
 *
 *  PF i inc                          tone i of the phase logger, frequency = inc * fs / 2^32 (signed; 0 = DC term)
 *  PL count n rate T nt win          phase logger: every T CPU cycles a snapshot of n samples, started on the exact cycle, is reduced on the chip to nt complex
 *                                    tone amplitudes (Hann window if win = 1) and its power. Gap-free slot numbering, CRC-32 per block of 32 records.
 *  PB cycle                          start the next PL at this value of the 32-bit CPU cycle counter (less than 8 s ahead): several boards can then sample the same instants; CC reads the counter
 *  PN lo0 step count nfft navg rate settle mode      panorama: LO list in kHz, integer FFT, power codes. mode bit 0: hop by writing back cached synthesiser
 *                                    registers, bit 1: acquire the whole band first and transform afterwards, bit 2: keep the cache of the last PN
 *  SY pll_khz alt                    program the synthesiser directly (alt = 5/6 divider), no range check
 *  RR blk host first count / RW blk host reg val     analog registers; writes only in the synthesiser and clock-generator blocks 0x62, 0x63, 0x65
 */
#pragma once
#include <inttypes.h>
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_cpu.h"
#include "esp_heap_caps.h"
#include "esp_rom_crc.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "soc/soc.h"

#define P3_MAXT 16u
#define P3_PER 32u
static inline __attribute__((always_inline)) uint32_t p3_cc(void) { return esp_cpu_get_cycle_count(); }
/* Sends without the scheduler (the library's blocking send sleeps when the UART FIFO is full). On the UART a run ends with one extra newline after a pause: a USB bulk transfer completes on a short packet
 * only, so a last line that happened to end on a 64-byte boundary stayed in the USB bridge until the next byte (seen on the LX6 in 5 of 10 runs: the last line of a run came one command late). */
static void p3_put(const void *d, size_t n) {
    if (burst_serial_port() != BURST_SERIAL_UART) { burst_serial_send(d, n); return; }
    const uint8_t *p = d; const int64_t e = esp_timer_get_time() + 3000000;
    while (n && esp_timer_get_time() < e) { const size_t k = burst_serial_try_send(p, n > 64 ? 64 : n); p += k; n -= k; }
}
static void p3_end(void) { if (burst_serial_port() == BURST_SERIAL_UART) { esp_rom_delay_us(4000); p3_put("\n", 1); } }
static void p3_say(const char *f, ...) {
    static char t[400]; va_list a; va_start(a, f); int n = vsnprintf(t, sizeof t, f, a); va_end(a);
    if (n > 0) p3_put(t, (size_t)n < sizeof t ? (size_t)n : sizeof t - 1);
}

/* ---- chip layer ---- */
static uint32_t p3_s[6];
#if CONFIG_IDF_TARGET_ESP32C6
#define P3_MHZ 160u
#define P3_BUF ((volatile uint32_t *)IQ_BUFFER)
#define P3_MEM ((uint8_t *)0x40820000)       /* reserved with the dump bank, idle outside ring runs */
#define P3_MEM_N 0x20000u
#define P3_WORK ((uint8_t *)0x40850000)      /* upper half of the dump block: readable whenever the engine does not own it */
#define P3_WORK_N 0x10000u
#define p3_i2r rom_chip_i2c_readReg
#define p3_i2w rom_chip_i2c_writeReg
#define p3_temp fs_temp
#define p3_tones_after fs_tone_after
static void p3_pll(uint32_t khz) { phy_set_freq(khz / 1000u, (int)(khz % 1000u)); }
static void p3_ready(void) { prepare_rx(); fs_gain(); fs_filter_on(); }
static void p3_unready(void) { fs_filter_off(); }
static void p3_open(void) {
    p3_s[0] = REG_READ(SRAM_OWNER_REG); p3_s[1] = REG_READ(0x600a9014); p3_s[2] = REG_READ(0x600a20b4);
    REG_WRITE(0x600a9804, 0xffffffffu); REG_WRITE(0x600a9814, 0x7ffffu); REG_WRITE(0x600a980c, 0xffffffffu); REG_WRITE(0x600a9004, 0);
    REG_WRITE(0x600a9014, (p3_s[1] & ~0x01ffffffu) | (1u << 6) | (2u << 12) | (3u << 18));
    REG_WRITE(0x600a9008, (REG_READ(0x600a9008) & ~0x00078000u) | (15u << 15)); REG_WRITE(0x600a20b4, p3_s[2] & ~1u);
}
static void p3_close(void) { REG_WRITE(0x600a9004, 0); REG_WRITE(0x600a20b4, p3_s[2]); REG_WRITE(0x600a9014, p3_s[1]); }
#define P3_ARM(n, rate) \
    const uint32_t ctrl = (n) | FS_RATE_BITS(rate); REG_WRITE(SRAM_OWNER_REG, (p3_s[0] & ~0xf00u) | 0x400u); __asm__ volatile("fence rw,rw" ::: "memory"); (void)REG_READ(SRAM_OWNER_REG); \
    REG_WRITE(0x600a9004, ctrl | (1u << 18)); REG_WRITE(0x600a9004, ctrl | (1u << 31))
#define P3_GO() REG_WRITE(0x600a9004, ctrl | (1u << 31) | (1u << 19))
#define P3_GO2() REG_WRITE(0x600a9004, ctrl | (1u << 31))
#define P3_DONE() (REG_READ(0x600a9004) & (1u << 18))
#define P3_FREE() do { REG_WRITE(0x600a9004, 0); REG_WRITE(SRAM_OWNER_REG, p3_s[0]); __asm__ volatile("fence rw,rw" ::: "memory"); (void)REG_READ(SRAM_OWNER_REG); } while (0)
/* returns within about one cycle of `at`: coarse wait, then a computed jump into a run of one-cycle nops */
static inline __attribute__((always_inline)) void p3_align(uint32_t at) {
    uint32_t a, b;
    __asm__ volatile(".option push\n.option rvc\n1: csrr %0, 0x7e2\n sub %0, %2, %0\n li %1, 60\n bltu %1, %0, 1b\n la %1, 2f\n slli %0, %0, 1\n sub %1, %1, %0\n jr %1\n"
                     ".rept 64\n c.nop\n.endr\n2:\n.option pop\n" : "=&r"(a), "=&r"(b) : "r"(at));
}
#elif CONFIG_IDF_TARGET_ESP32S3
#define P3_MHZ 240u
#define P3_BUF ((volatile uint32_t *)IQ_BUFFER)
#define P3_MEM ((uint8_t *)0x3fcb0000)       /* ring banks 0 and 1: internal SRAM, idle outside ring runs. PSRAM is not used, so boards without it work the same */
#define P3_MEM_N 0x10000u
#define P3_WORK ((uint8_t *)0x3fcc0000)
#define P3_WORK_N 0x10000u
#define p3_i2r rom_chip_i2c_readReg
#define p3_i2w rom_chip_i2c_writeReg
#define p3_temp fs_temp
#define p3_tones_after fs_tone_after
static void p3_pll(uint32_t khz) { set_rf_freq_offset(0, khz / 1000u, (int)(khz % 1000u)); }
static void p3_ready(void) { prepare_rx(); fs_gain(); fs_filter_on(); }
static void p3_unready(void) { fs_filter_off(); }
static void p3_open(void) { p3_s[0] = REG_READ(SRAM_OWNER_REG); REG_WRITE(0x60033d5c, 0); REG_WRITE(0x60033d90, (1u << 6) | (2u << 12) | (3u << 18)); }
static void p3_close(void) { REG_WRITE(0x60033d5c, 0); }
#define P3_ARM(n, rate) const uint32_t ctrl = (n) | FS_RATE_BITS(rate); REG_WRITE(SRAM_OWNER_REG, (p3_s[0] & ~15u) | 4u); __asm__ volatile("memw" ::: "memory"); REG_WRITE(0x60033d5c, ctrl | (1u << 31))
#define P3_GO() REG_WRITE(0x60033d5c, ctrl | (1u << 31) | (1u << 19))
#define P3_GO2() REG_WRITE(0x60033d5c, ctrl | (1u << 31))
#define P3_DONE() (REG_READ(0x60033d5c) & (1u << 18))
#define P3_FREE() do { REG_WRITE(0x60033d5c, 0); REG_WRITE(SRAM_OWNER_REG, p3_s[0]); __asm__ volatile("memw" ::: "memory"); } while (0)
#elif CONFIG_IDF_TARGET_ESP32
#define P3_MHZ 240u
#define P3_BUF ((volatile uint32_t *)samples)
static uint8_t *p3_heap;
#define P3_MEM p3_heap
#define P3_MEM_N 0x16000u
#define P3_WORK ((uint8_t *)0x3fff0000)
#define P3_WORK_N 0x8000u
#define p3_i2r ram_chip_i2c_readReg
#define p3_i2w ram_chip_i2c_writeReg
#define p3_temp fs_temp
#define p3_tones_after fs_tone_after
static void p3_pll(uint32_t khz) { const unsigned c = p3_i2r(0x62, 1, 0); p3_i2w(0x62, 1, 0, c & ~0x80u); rom_set_rf_freq_offset(rtc_clk_xtal_freq_get() == 26 ? 1 : 0, khz / 1000u, (int)((khz % 1000u * 1024u + 500u) / 1000u)); }
static void p3_ready(void) { prepare_rx(); fs_gain(); fs_filter_on(); }
static void p3_unready(void) { fs_filter_off(); }
static void p3_open(void) {
    p3_s[0] = DPORT_REG_READ(ADC_CTRL) & ADC_ON_FORCE; DPORT_REG_WRITE(ADC_CTRL, DPORT_REG_READ(ADC_CTRL) | ADC_ON_FORCE); REG_WRITE(DUMP_CTRL, 0);
    p3_s[1] = DPORT_REG_READ(DPORT_IRAM_DRAM_AHB_SEL_REG); p3_s[2] = REG_READ(DUMP_BYTES); REG_WRITE(DUMP_BYTES, 0x03020100);
}
static void p3_close(void) { REG_WRITE(DUMP_CTRL, 0); REG_WRITE(DUMP_BYTES, p3_s[2]); DPORT_REG_WRITE(ADC_CTRL, (DPORT_REG_READ(ADC_CTRL) & ~ADC_ON_FORCE) | p3_s[0]); }
#define P3_ARM(n, rate) \
    const uint32_t ctrl = (n) | FS_RATE_BITS(rate); REG_WRITE(DUMP_CTRL, 0); DPORT_REG_WRITE(DPORT_IRAM_DRAM_AHB_SEL_REG, (p3_s[1] & ~DPORT_MAC_DUMP_MODE_M) | (3 << DPORT_MAC_DUMP_MODE_S)); REG_WRITE(DUMP_CTRL, ctrl | BIT(31))
#define P3_GO() REG_WRITE(DUMP_CTRL, ctrl | BIT(31) | BIT(19))
#define P3_GO2() REG_WRITE(DUMP_CTRL, ctrl | BIT(31))
#define P3_DONE() (REG_READ(DUMP_CTRL) & BIT(18))
#define P3_FREE() do { REG_WRITE(DUMP_CTRL, 0); esp_rom_delay_us(2); DPORT_REG_WRITE(DPORT_IRAM_DRAM_AHB_SEL_REG, p3_s[1]); __asm__ volatile("memw" ::: "memory"); } while (0)
#endif
#if !CONFIG_IDF_TARGET_ESP32C6
static inline __attribute__((always_inline)) void p3_align(uint32_t at) {
    uint32_t a, b;
    __asm__ volatile("1: rsr.ccount %0\n sub %0, %2, %0\n movi %1, 60\n bltu %1, %0, 1b\n movi %1, 2f\n slli %0, %0, 1\n sub %1, %1, %0\n jx %1\n"
                     ".begin no-transform\n.rept 64\n nop.n\n.endr\n.end no-transform\n2:\n" : "=&a"(a), "=&a"(b) : "a"(at));
}
#endif
#define P3_GRID (P3_MHZ / 16u)                /* CPU cycles per 16 MHz sample tick: slots on this grid always meet the sampler at the same phase */
static bool p3_mem_ok(void) {
#if CONFIG_IDF_TARGET_ESP32
    if (!p3_heap) p3_heap = heap_caps_malloc(P3_MEM_N, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    return p3_heap != NULL;
#else
    return true;
#endif
}

/* one snapshot that starts at CPU cycle `at`; *c0 = cycle right after the start command. An interrupt may have eaten the lead time before interrupts were masked:
 * then the start lies in the past and must not be waited for (the counter would have to wrap, 18 to 27 s). Such a slot is skipped and counted. */
static uint32_t p3_missed;
static IRAM_ATTR __attribute__((noinline)) bool p3_shot(unsigned n, unsigned rate, uint32_t at, uint32_t *c0) {
    const unsigned irq = portSET_INTERRUPT_MASK_FROM_ISR();
    P3_ARM(n, rate);
    if ((int32_t)(at - p3_cc()) < 90) { P3_FREE(); portCLEAR_INTERRUPT_MASK_FROM_ISR(irq); p3_missed++; *c0 = p3_cc(); return false; }
    p3_align(at);
    P3_GO();
    const uint32_t c = p3_cc();
    P3_GO2();
    bool done = false;
    while (!done && p3_cc() - c < 3000u * P3_MHZ) done = P3_DONE() != 0;
    P3_FREE();
    portCLEAR_INTERRUPT_MASK_FROM_ISR(irq);
    *c0 = c;
    return done;
}

/* ---- phase logger ---- */
static int32_t p3_inc[P3_MAXT]; static uint32_t p3_base; static bool p3_base_set;
typedef struct __attribute__((packed)) { uint16_t slot; int8_t dt; uint8_t sh; uint16_t pow; uint8_t clip, pad; } p3_rec_t;
typedef struct __attribute__((packed)) { uint32_t magic, first; uint16_t nrec, bytes; } p3_blk_t;
_Static_assert(sizeof(p3_rec_t) == 8 && sizeof(p3_blk_t) == 12, "wire");
static IRAM_ATTR __attribute__((noinline)) uint32_t p3_unpack(const volatile uint32_t *w, int16_t *x, unsigned n, unsigned *clip) {
    uint32_t p = 0; unsigned c = 0;
    for (; n; n--, x += 2) { const uint32_t v = *w++; const int32_t i = (int32_t)(v << 22) >> 22, q = (int32_t)(v << 12) >> 22; x[0] = (int16_t)i; x[1] = (int16_t)q; p += (uint32_t)(i * i + q * q); c += (uint32_t)(i + 494) > 988u || (uint32_t)(q + 494) > 988u; }
    *clip = c; return p;
}
static IRAM_ATTR __attribute__((noinline)) void p3_dft(const int16_t *x, const int16_t *t, unsigned n, int32_t *o) {
    int32_t re = 0, im = 0;
    for (n >>= 1; n; n--, x += 4, t += 4) {
        int32_t i = x[0], q = x[1], c = t[0], s = t[1]; re += i * c + q * s; im += q * c - i * s;
        i = x[2]; q = x[3]; c = t[2]; s = t[3]; re += i * c + q * s; im += q * c - i * s;
    }
    o[0] = re; o[1] = im;
}
static uint8_t *p3_rg; static uint32_t p3_rn, p3_w, p3_r, p3_drop; /* ring of whole blocks */
static uint32_t p3_blk, p3_txo;
static inline void p3_pump(void) {
    if (p3_r == p3_w) return;
    const uint32_t left = p3_blk - p3_txo; p3_txo += burst_serial_try_send(p3_rg + (p3_r % p3_rn) * p3_blk + p3_txo, left > BURST_USB_PACKET ? BURST_USB_PACKET : left);
    if (p3_txo == p3_blk) { p3_txo = 0; p3_r++; }
}
static void p3_logger(unsigned count, unsigned n, unsigned rate, uint32_t T, unsigned nt, unsigned win) {
    if (!p3_mem_ok()) { p3_say("ERR memory\n"); return; }
    uint8_t *m = P3_MEM; int16_t *x = (int16_t *)m, *tab = x + 2 * n; const size_t used = 4u * n * (1u + nt), rb = sizeof(p3_rec_t) + 4u * nt; p3_blk = sizeof(p3_blk_t) + P3_PER * rb + 4u;
    if (used + 3u * p3_blk > P3_MEM_N) { p3_say("ERR memory_args\n"); return; }
    p3_rg = m + used; p3_rn = (P3_MEM_N - used) / p3_blk; p3_w = p3_r = p3_txo = p3_drop = p3_missed = 0;
    for (unsigned k = 0; k < nt; k++) { uint32_t ph = 0; for (unsigned i = 0; i < n; i++, ph += (uint32_t)p3_inc[k]) { const float a = (float)(int32_t)ph * (float)(M_PI / 2147483648.0), g = 4096.0f * (win ? 0.5f - 0.5f * cosf(2.0f * (float)M_PI * ((float)i + 0.5f) / (float)n) : 0.5f); tab[2 * (k * n + i)] = (int16_t)lrintf(g * cosf(a)); tab[2 * (k * n + i) + 1] = (int16_t)lrintf(g * sinf(a)); } }
    p3_ready(); p3_open();
    uint32_t c0, late = 0, bad = 0, sent = 0, crc = 0, first = 0; unsigned nr = 0; int32_t acc[2 * P3_MAXT]; const char *why = "done";
    T -= T % P3_GRID; const uint32_t span = n * P3_MHZ / (rate == 0 ? 80u : rate == 1 ? 40u : 16u), lead = 7u * P3_MHZ, pumpmax = 18u * P3_MHZ;
    for (int i = 0; i < 3; i++) { p3_shot(n, rate, p3_cc() + 20u * P3_MHZ, &c0); esp_rom_delay_us(50); }
    p3_say("PLGO mhz=%u rate=%u n=%u T=%" PRIu32 " nt=%u cpu_mhz=%u blocks=%" PRIu32 " blk=%" PRIu32 " temp=%.1f\n", frequency_mhz, rate, n, T, nt, P3_MHZ, p3_rn, p3_blk, (double)p3_temp());
    uint32_t base = p3_cc() + 300u * P3_MHZ; if (p3_base_set && (int32_t)(p3_base - base) > 0) base = p3_base; p3_base_set = false; base -= base % P3_GRID; const int64_t us0 = esp_timer_get_time(); const uint32_t cu = p3_cc();
    uint8_t *b = p3_rg; bool room = true;
    for (unsigned k = 0; k < count; k++) {
        const uint32_t at = base + k * T; int32_t left = (int32_t)(at - p3_cc());
        if (left < (int32_t)lead) { late++; continue; }
        while ((left = (int32_t)(at - p3_cc())) > (int32_t)lead) if (left > (int32_t)(lead + pumpmax)) p3_pump();
        const uint32_t ms = p3_missed; const bool ok = p3_shot(n, rate, at, &c0);
        if (p3_missed != ms) { late++; continue; }
        if (!ok || p3_cc() - c0 < span) { if (++bad > 50) { why = "bad"; break; } continue; }
        unsigned clip; const uint32_t p = p3_unpack(P3_BUF, x, n, &clip) / n; uint32_t mx = 1;
        for (unsigned j = 0; j < nt; j++) { p3_dft(x, tab + 2 * j * n, n, acc + 2 * j); const uint32_t u = (uint32_t)(acc[2 * j] < 0 ? -acc[2 * j] : acc[2 * j]) | (uint32_t)(acc[2 * j + 1] < 0 ? -acc[2 * j + 1] : acc[2 * j + 1]); mx |= u; }
        const int s0 = 17 - __builtin_clz(mx), sh = s0 < 0 ? 0 : s0;
        if (!nr) { room = p3_w - p3_r < p3_rn; if (!room) p3_drop++; b = p3_rg + (p3_w % p3_rn) * p3_blk; first = k; crc = 0; }
        if (room) {
            uint8_t *d = b + sizeof(p3_blk_t) + nr * rb; const int32_t dt = (int32_t)(c0 - at); p3_rec_t h = {.slot = (uint16_t)k, .dt = (int8_t)(dt > 127 ? 127 : dt < -127 ? -127 : dt), .sh = (uint8_t)sh, .clip = (uint8_t)(clip > 255 ? 255 : clip)};
            if (p) { const unsigned e = 31u - (unsigned)__builtin_clz(p); h.pow = (uint16_t)(e << 8 | ((p << (31u - e)) >> 23 & 255u)); }
            memcpy(d, &h, sizeof h); int16_t *o = (int16_t *)(void *)(d + sizeof h); for (unsigned j = 0; j < 2 * nt; j++) o[j] = (int16_t)(acc[j] >> sh);
            crc = esp_rom_crc32_le(crc, d, rb);
        }
        if (++nr == P3_PER) {
            if (room) { const p3_blk_t h = {.magic = 0x314c3350u, .first = first, .nrec = P3_PER, .bytes = (uint16_t)rb}; memcpy(b, &h, sizeof h); const uint32_t c2 = esp_rom_crc32_le(crc, b, sizeof h); memcpy(b + p3_blk - 4, &c2, 4); __asm__ volatile("" ::: "memory"); p3_w++; sent += P3_PER; }
            nr = 0; if (burst_serial_stop_requested()) { why = "host"; break; }
        }
    }
    p3_close(); p3_unready(); rx_ready = false;
    const int64_t e = esp_timer_get_time() + 8000000; while (p3_r != p3_w && esp_timer_get_time() < e) p3_pump();
    p3_say("\nPLEND %s sent=%" PRIu32 " late=%" PRIu32 " missed=%" PRIu32 " bad=%" PRIu32 " drop=%" PRIu32 " partial=%u base=%" PRIu32 " cu=%" PRIu32 " us0=%" PRId64 " temp=%.1f tones_after=%" PRIu32 "\n", why, sent, late, p3_missed, bad, p3_drop, nr, base, cu, us0, (double)p3_temp(), p3_tones_after); p3_end();
}

/* ---- synthesiser state ---- */
#define P3_SR 28u
static inline unsigned p3_sr(unsigned i, unsigned *reg) { if (i < 20) { *reg = i; return 0x62; } *reg = i - 20; return 0x63; }
static uint8_t (*p3_sc)[P3_SR]; static uint8_t p3_cur[P3_SR]; static unsigned p3_scn; static bool p3_alt;
static void p3_sread(uint8_t *d) { for (unsigned i = 0; i < P3_SR; i++) { unsigned r; const unsigned b = p3_sr(i, &r); d[i] = (uint8_t)p3_i2r(b, 1, r); } }
static unsigned p3_swrite(const uint8_t *d) { unsigned k = 0; for (unsigned i = 0; i < P3_SR; i++) if (d[i] != p3_cur[i]) { unsigned r; const unsigned b = p3_sr(i, &r); p3_i2w(b, 1, r, d[i]); p3_cur[i] = d[i]; k++; } return k; }

/* ---- integer spectrum ---- */
static inline __attribute__((always_inline)) int32_t p3_mh(int32_t a, int32_t b) { return (int32_t)(((int64_t)a * b) >> 32); }
static IRAM_ATTR __attribute__((noinline)) void p3_fft(int32_t *x, const int32_t *w, unsigned n) { /* decimation in frequency, output bit-reversed, twiddles Q31 (cos, -sin) */
    for (unsigned half = n >> 1, st = 2; half; half >>= 1, st <<= 1)
        for (unsigned b = 0; b < n; b += 2 * half) {
            int32_t *p = x + 2 * b, *q = p + 2 * half; const int32_t *t = w;
            for (unsigned k = half; k; k--, p += 2, q += 2, t += st) {
                int32_t ar = p[0], ai = p[1]; const int32_t br = q[0], bi = q[1]; p[0] = ar + br; p[1] = ai + bi; ar -= br; ai -= bi; const int32_t c = t[0], s = t[1];
                q[0] = (int32_t)((uint32_t)(p3_mh(ar, c) - p3_mh(ai, s)) << 1); q[1] = (int32_t)((uint32_t)(p3_mh(ar, s) + p3_mh(ai, c)) << 1);
            }
        }
}
static uint8_t p3_code(uint64_t p) { /* 2 * 10 log10(p) - 60, i.e. half decibels, integer log2 with a 64-entry straight line (error < 0.03 dB) */
    if (!p) return 0;
    const unsigned e = 63u - (unsigned)__builtin_clzll(p); const uint32_t m = (uint32_t)((p << (63u - e)) >> 47) & 0xffffu; /* 16-bit fraction */
    static uint16_t lg[65]; if (!lg[64]) for (unsigned i = 0; i < 65; i++) lg[i] = (uint16_t)lrintf(4096.0f * log2f(1.0f + (float)i / 64.0f));
    const uint32_t i = m >> 10, l = (e << 12) + lg[i] + ((lg[i + 1] - lg[i]) * (m & 1023u) >> 10); const int32_t c = (int32_t)((l * 1541u + (1u << 19)) >> 20) - 60; /* 1541 / 2^20 * 4096 = 6.0206 */
    return (uint8_t)(c < 0 ? 0 : c > 255 ? 255 : c);
}
typedef struct __attribute__((packed)) { uint32_t magic, lo_khz, t_us; uint16_t idx, nfft, hop_us, clip; int16_t dci, dcq; uint8_t navg, gain, writes, vwin; } p3_pan_t;
_Static_assert(sizeof(p3_pan_t) == 28, "wire");
static void p3_hop(unsigned i, uint32_t lo, bool cached, unsigned *writes) {
    const bool alt = lo < 2210000u;
    if (cached) { if (alt != p3_alt) { rx_lo_select(alt); p3_alt = alt; } *writes = p3_swrite(p3_sc[i]); }
    else { if (p3_alt) { rx_lo_select(false); } p3_pll(alt ? (uint32_t)((uint64_t)lo * 6u / 5u) : lo); p3_alt = alt; if (alt) rx_lo_select(true); *writes = 255; }
}
static void p3_pan(uint32_t lo0, uint32_t step, unsigned count, unsigned nf, unsigned navg, unsigned rate, unsigned settle, unsigned mode) {
    if (!p3_mem_ok()) { p3_say("ERR memory\n"); return; }
    /* work area: transform, twiddles, window; accumulator and raw store in the big area */
    int32_t *x = (int32_t *)P3_WORK, *tw = x + 2 * nf; int16_t *wn = (int16_t *)(tw + nf); uint64_t *ac = (uint64_t *)P3_MEM; int8_t *raw = (int8_t *)(ac + nf); uint8_t *tx = (uint8_t *)wn + 2 * nf;
    if (8u * nf + 4u * nf + 2u * nf + nf > P3_WORK_N || ((mode & 2) && 8u * nf + 2u * nf * count > P3_MEM_N)) { p3_say("ERR memory_args\n"); return; }
    if (mode & 2) navg = 1;
    unsigned lg = 0; while ((1u << lg) < nf) lg++;
    for (unsigned i = 0; i < nf / 2; i++) { const double a = 2.0 * M_PI * i / nf; const double c = cos(a) * 2147483647.0, s = -sin(a) * 2147483647.0; tw[2 * i] = (int32_t)c; tw[2 * i + 1] = (int32_t)s; }
    for (unsigned i = 0; i < nf; i++) wn[i] = (int16_t)lrintf(16383.5f * (1.0f - cosf(2.0f * (float)M_PI * (float)i / (float)nf)));
    p3_ready(); unsigned wr = 0; uint32_t c0, cache_us = 0, bad = 0, sent = 0;
    if ((mode & 1) && !((mode & 4) && p3_scn == count)) {
        free(p3_sc); p3_sc = malloc(count * P3_SR); p3_scn = 0; if (!p3_sc) { p3_unready(); p3_say("ERR cache_memory\n"); return; }
        const int64_t a = esp_timer_get_time(); p3_alt = false; rx_lo_select(false);
        for (unsigned i = 0; i < count; i++) { p3_hop(i, lo0 + i * step, false, &wr); esp_rom_delay_us(150); p3_sread(p3_sc[i]); }
        p3_scn = count; cache_us = (uint32_t)(esp_timer_get_time() - a);
    }
    p3_alt = (rx_lo_read(RX_LO_BLOCK, RX_LO_HOST, RX_LO_REG) & RX_LO_MASK) != 0; p3_sread(p3_cur);
    p3_open(); static p3_pan_t h[128]; const int64_t s0 = esp_timer_get_time(); int64_t acq = 0;
    p3_say("PNGO lo0=%" PRIu32 " step=%" PRIu32 " count=%u nfft=%u navg=%u rate=%u mode=%u cache_us=%" PRIu32 " temp=%.1f\n", lo0, step, count, nf, navg, rate, mode, cache_us, (double)p3_temp());
    const int64_t s1 = esp_timer_get_time();
    for (unsigned pass = 0; pass < 2; pass++) {
        if (pass == 1 && !(mode & 2)) break;
        for (unsigned i = 0; i < count; i++) {
            p3_pan_t *g = &h[i];
            if (pass == 0) {
                const uint32_t a = p3_cc(); p3_hop(i, lo0 + i * step, mode & 1, &wr); esp_rom_delay_us(settle);
                *g = (p3_pan_t){.magic = 0x314e3350u, .lo_khz = lo0 + i * step, .idx = (uint16_t)i, .nfft = (uint16_t)nf, .navg = (uint8_t)navg, .writes = (uint8_t)(wr > 255 ? 255 : wr), .hop_us = (uint16_t)((p3_cc() - a) / P3_MHZ), .t_us = (uint32_t)(esp_timer_get_time() - s1)};
            }
            if (!(mode & 2)) memset(ac, 0, 8u * nf);
            uint32_t clip = 0; int32_t di = 0, dq = 0;
            for (unsigned v = 0; v < navg; v++) {
                if (pass == 0) {
                    if (!p3_shot(nf, rate, p3_cc() + 8u * P3_MHZ, &c0)) { bad++; continue; }
                    g->gain = (uint8_t)(P3_BUF[nf / 2] >> 20);
                    if (mode & 2) { int8_t *r = raw + 2u * nf * i; for (unsigned k = 0; k < nf; k++) { const uint32_t w = P3_BUF[k]; int32_t a = (int32_t)(w << 22) >> 23, b = (int32_t)(w << 12) >> 23; if ((uint32_t)(a + 128) > 255u) { a = a < 0 ? -128 : 127; clip++; } if ((uint32_t)(b + 128) > 255u) { b = b < 0 ? -128 : 127; clip++; } r[2 * k] = (int8_t)a; r[2 * k + 1] = (int8_t)b; } g->clip = (uint16_t)(clip > 65535 ? 65535 : clip); continue; }
                    for (unsigned k = 0; k < nf; k++) { const uint32_t w = P3_BUF[k]; const int32_t a = (int32_t)(w << 22) >> 22, b = (int32_t)(w << 12) >> 22; clip += (uint32_t)(a + 494) > 988u || (uint32_t)(b + 494) > 988u; di += a; dq += b; x[2 * k] = a * wn[k] >> 7; x[2 * k + 1] = b * wn[k] >> 7; }
                } else { const int8_t *r = raw + 2u * nf * i; for (unsigned k = 0; k < nf; k++) { x[2 * k] = r[2 * k] * 2 * wn[k] >> 7; x[2 * k + 1] = r[2 * k + 1] * 2 * wn[k] >> 7; di += 2 * r[2 * k]; dq += 2 * r[2 * k + 1]; } }
                p3_fft(x, tw, nf);
                if (mode & 2) for (unsigned k = 0; k < nf; k++) ac[k] = (uint64_t)((int64_t)x[2 * k] * x[2 * k]) + (uint64_t)((int64_t)x[2 * k + 1] * x[2 * k + 1]);
                else for (unsigned k = 0; k < nf; k++) ac[k] += (uint64_t)((int64_t)x[2 * k] * x[2 * k]) + (uint64_t)((int64_t)x[2 * k + 1] * x[2 * k + 1]);
            }
            if (pass == 0 && (mode & 2)) continue;
            if (!(mode & 2)) g->clip = (uint16_t)(clip > 65535 ? 65535 : clip);
            g->dci = (int16_t)(di / (int32_t)(nf * navg)); g->dcq = (int16_t)(dq / (int32_t)(nf * navg));
            for (unsigned k = 0; k < nf; k++) { unsigned r = 0; for (unsigned q = 0; q < lg; q++) r |= (k >> q & 1u) << (lg - 1 - q); tx[r] = p3_code(ac[k] / navg); }
            uint32_t crc = esp_rom_crc32_le(0, (const uint8_t *)g, sizeof *g); crc = esp_rom_crc32_le(crc, tx, nf);
            p3_put(g, sizeof *g); p3_put(tx, nf); p3_put(&crc, 4);
            sent++;
        }
        if (pass == 0) acq = esp_timer_get_time() - s1;
    }
    const int64_t s2 = esp_timer_get_time(); p3_close(); p3_unready(); rx_lo_select(false); rx_ready = false; (void)s0;
    p3_say("\nPNEND sent=%" PRIu32 " bad=%" PRIu32 " pass1_us=%" PRId64 " total_us=%" PRId64 " temp=%.1f tones_after=%" PRIu32 "\n", sent, bad, acq, s2 - s1, (double)p3_temp(), p3_tones_after); p3_end();
}

static bool p3_command(const char *line) {
    unsigned u[8]; int v;
    if (sscanf(line, "PF %u %d", &u[0], &v) == 2) { if (u[0] >= P3_MAXT) p3_say("ERR args\n"); else { p3_inc[u[0]] = v; p3_say("OK PF\n"); }
    } else if (sscanf(line, "PB %u", &u[0]) == 1) { p3_base = u[0]; p3_base_set = true; p3_say("OK PB in_us=%" PRId32 "\n", (int32_t)(p3_base - p3_cc()) / (int32_t)P3_MHZ);
    } else if (!strcmp(line, "CC")) { p3_say("CC %" PRIu32 "\n", p3_cc());
    } else if (sscanf(line, "PL %u %u %u %u %u %u", &u[0], &u[1], &u[2], &u[3], &u[4], &u[5]) == 6) {
        if (!u[0] || u[0] > 200000u || u[1] < 64 || u[1] > 4096 || (u[1] & 1) || (u[2] != 0 && u[2] != 1 && u[2] != 6) || u[3] < 5000 || !u[4] || u[4] > P3_MAXT || (uint64_t)u[0] * u[3] > 2000000000ull) p3_say("ERR args\n"); else p3_logger(u[0], u[1], u[2], u[3], u[4], u[5]);
    } else if (sscanf(line, "PN %u %u %u %u %u %u %u %u", &u[0], &u[1], &u[2], &u[3], &u[4], &u[5], &u[6], &u[7]) == 8) {
        if (!u[2] || u[2] > 128 || u[3] < 256 || u[3] > 4096 || (u[3] & (u[3] - 1)) || !u[4] || u[4] > 64 || (u[5] != 0 && u[5] != 1 && u[5] != 6) || u[6] > 20000 || u[7] > 7) p3_say("ERR args\n"); else p3_pan(u[0], u[1], u[2], u[3], u[4], u[5], u[6], u[7]);
    } else if (sscanf(line, "SY %u %u", &u[0], &u[1]) == 2) { /* leaves the receiver on this setting until the next FREQ */
        prepare_rx(); const uint32_t a = p3_cc(); rx_lo_select(false); p3_pll(u[0]); if (u[1]) rx_lo_select(true); const uint32_t d = (p3_cc() - a) / P3_MHZ; esp_rom_delay_us(300); uint8_t s[P3_SR]; p3_sread(s);
        char t[80]; int o = 0; for (unsigned i = 0; i < P3_SR; i++) o += snprintf(t + o, sizeof t - o, "%02x", s[i]); p3_say("OK SY us=%" PRIu32 " vwin=%u regs=%s ck=%02x\n", d, s[12] >> 2 & 3u, t, rx_lo_read(RX_LO_BLOCK, RX_LO_HOST, RX_LO_REG) & 255u);
    } else if (sscanf(line, "RR %x %u %u %u", &u[0], &u[1], &u[2], &u[3]) == 4) {
        if (u[3] < 1 || u[3] > 32) { p3_say("ERR args\n"); return true; }
        char t[100]; int o = 0; for (unsigned i = 0; i < u[3]; i++) o += snprintf(t + o, sizeof t - o, "%02x", (unsigned)(p3_i2r(u[0], u[1], u[2] + i) & 255u)); p3_say("RR %02x %u %u %s\n", u[0], u[1], u[2], t);
    } else if (sscanf(line, "RW %x %u %u %x", &u[0], &u[1], &u[2], &u[3]) == 4) {
        if ((u[0] != 0x62 && u[0] != 0x63 && u[0] != 0x65) || u[2] > 31 || u[3] > 255) { p3_say("ERR block\n"); return true; }
        p3_i2w(u[0], u[1], u[2], u[3]); esp_rom_delay_us(5); p3_say("RW %02x %u %u = %02x\n", u[0], u[1], u[2], (unsigned)(p3_i2r(u[0], u[1], u[2]) & 255u));
    } else if (sscanf(line, "P3ID%u", &u[0]) == 1) { p3_say("P3ID rx_only=1 cpu_mhz=%u heap=%u temp=%.1f tones_after=%" PRIu32 "\n", P3_MHZ, (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT), (double)p3_temp(), p3_tones_after);
    } else return false;
    return true;
}
