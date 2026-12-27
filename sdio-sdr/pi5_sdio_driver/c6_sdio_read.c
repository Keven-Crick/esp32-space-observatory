/* c6_sdio_read: reads frames from /dev/c6_sdr0 (or a file or pipe), checks every one, records them if asked, and gives a verdict.
 *
 *   c6_sdio_read [-i /dev/c6_sdr0] [-s SECONDS] [-r MB_PER_S | -R] [-k FRAMES] [-o FILE]
 *     -s   how long to judge; default 600
 *     -r   lowest payload rate that passes; default 4.0 in counter mode, 99 % of nominal for I/Q
 *     -R   recorded input: judge to its end, no rate and no duration
 *     -k   frames to throw away first; default 8 from a device (they may be older than this program), 0 with -R
 *     -o   write the judged frames, for c6_sdio_verify.py
 *
 * Exit code 0 only if all of this holds: every frame whole, magic, version and CRC right; seq without a hole; index continuous; one run throughout; counter values correct;
 * the chip reports no drop, break, abort or gain change; the rate and the full duration were reached. Anything else, also no data at all, is exit code 1.
 * The last line is JSON. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "c6sdr_proto.h"
_Static_assert(sizeof(struct c6sdr_head) == C6SDR_HEAD_BYTES && sizeof(struct c6sdr_tail) == C6SDR_TAIL_BYTES, "frame layout");
_Static_assert(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__, "little-endian hosts only");

enum { SHORT, MAGIC, CRC, SEQ, INDEX, RUN, COUNTER, DROPPED, BREAKS, GAIN, ABORTED, REASONS };
static const char *const reason[REASONS] = {"truncated_frame", "bad_header", "bad_crc", "seq_gap", "index_jump", "run_changed", "counter_wrong", "dropped_on_chip", "ring_break", "gain_changed", "aborted"};
static unsigned long long bad[REASONS];
static volatile sig_atomic_t interrupted;
static void on_signal(int s) { (void)s; interrupted = 1; }
static double seconds_now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec; }

static uint32_t crct[8][256];
static void crc_init(void) {
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t c = i;
        for (int k = 0; k < 8; k++) c = c >> 1 ^ (c & 1 ? 0xEDB88320u : 0);
        crct[0][i] = c;
    }
    for (int k = 1; k < 8; k++) for (int i = 0; i < 256; i++) crct[k][i] = crct[k - 1][i] >> 8 ^ crct[0][crct[k - 1][i] & 255];
}
static uint32_t crc32_of(const uint8_t *p, size_t n) { /* n is a multiple of 4 */
    uint32_t c = ~0u;
    for (; n >= 8; n -= 8, p += 8) {
        uint32_t a, b;
        memcpy(&a, p, 4);
        memcpy(&b, p + 4, 4);
        a ^= c;
        c = crct[7][a & 255] ^ crct[6][a >> 8 & 255] ^ crct[5][a >> 16 & 255] ^ crct[4][a >> 24] ^ crct[3][b & 255] ^ crct[2][b >> 8 & 255] ^ crct[1][b >> 16 & 255] ^ crct[0][b >> 24];
    }
    for (; n; n--) c = c >> 8 ^ crct[0][(c ^ *p++) & 255];
    return ~c;
}

static bool have_last;
static struct c6sdr_head last;
static struct c6sdr_tail last_t;
static uint32_t samples_of(int mode) { return mode == C6SDR_COUNTER ? 4080 : mode == C6SDR_IQ4 ? 16320 : 8160; }
static int write_all(int fd, const uint8_t *p, size_t n) {
    while (n) {
        const ssize_t w = write(fd, p, n);
        if (w < 0) { if (errno == EINTR) continue; return -1; }
        p += (size_t)w;
        n -= (size_t)w;
    }
    return 0;
}
static void judge(const uint8_t *f) {
    struct c6sdr_head h;
    struct c6sdr_tail t;
    memcpy(&h, f, sizeof h);
    memcpy(&t, f + C6SDR_FRAME_BYTES - C6SDR_TAIL_BYTES, sizeof t);
    if (h.magic != C6SDR_MAGIC || h.version != C6SDR_VERSION || h.mode < C6SDR_COUNTER || h.mode > C6SDR_IQ8) { bad[MAGIC]++; return; }
    if (crc32_of(f, C6SDR_FRAME_BYTES - 4) != t.crc) { bad[CRC]++; return; }
    const uint64_t index = h.index_lo | (uint64_t)h.index_hi << 32;
    if (h.mode == C6SDR_COUNTER)
        for (uint32_t i = 0, v; i < C6SDR_PAYLOAD_WORDS; i++) {
            memcpy(&v, f + C6SDR_HEAD_BYTES + 4 * i, 4);
            if (v != h.index_lo + i) { bad[COUNTER]++; break; }
        }
    if (have_last) {
        if (h.run != last.run || h.mode != last.mode) bad[RUN]++;
        else {
            bad[SEQ] += h.seq != last.seq + 1;
            bad[INDEX] += index != (last.index_lo | (uint64_t)last.index_hi << 32) + samples_of(last.mode);
            bad[DROPPED] += t.dropped != last_t.dropped;
            bad[BREAKS] += t.breaks != last_t.breaks;
            bad[GAIN] += t.gain_bad != last_t.gain_bad;
            bad[ABORTED] += t.aborted != last_t.aborted;
        }
    }
    have_last = true;
    last = h;
    last_t = t;
}

int main(int argc, char **argv) {
    const char *in = "/dev/c6_sdr0", *out = NULL;
    double want_s = 600, min_rate = -1;
    long skip = -1;
    bool recorded = false, skip_set = false;
    for (int o; (o = getopt(argc, argv, "i:s:r:Rk:o:")) != -1;) {
        char *e = "";
        switch (o) {
        case 'i': in = optarg; break;
        case 's': want_s = strtod(optarg, &e); if (!*optarg || *e) { fprintf(stderr, "bad number: %s\n", optarg); return 2; } break;
        case 'r': min_rate = strtod(optarg, &e); if (!*optarg || *e || !(min_rate >= 0)) { fprintf(stderr, "bad number: %s\n", optarg); return 2; } break;
        case 'R': recorded = true; break;
        case 'k': skip = strtol(optarg, &e, 10); if (!*optarg || *e || skip < 0) { fprintf(stderr, "bad number: %s\n", optarg); return 2; } skip_set = true; break;
        case 'o': out = optarg; break;
        default: return 2;
        }
    }
    if (optind != argc || !(want_s > 0)) { fprintf(stderr, "usage: %s [-i DEVICE] [-s SECONDS] [-r MB_PER_S | -R] [-k FRAMES] [-o FILE]\n", argv[0]); return 2; }
    if (!skip_set) skip = recorded ? 0 : 8;
    crc_init();
    const struct sigaction sa = {.sa_handler = on_signal};
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    const int fd = open(in, O_RDONLY | O_NONBLOCK);
    if (fd < 0) { perror(in); return 1; }
    const int of = out ? open(out, O_WRONLY | O_CREAT | O_TRUNC, 0600) : -1;
    if (out && of < 0) { perror(out); close(fd); return 1; }

    static uint8_t buf[16 * C6SDR_FRAME_BYTES];
    size_t have = 0;
    unsigned long long frames = 0, timed = 0; /* timed: frames that arrived after the clock was started */
    double t0 = 0, t = 0;
    const char *end = "ended_early";
    while (!interrupted) {
        struct pollfd p = {.fd = fd, .events = POLLIN};
        const int r = poll(&p, 1, t > 0 ? 3000 : 60000); /* a minute to type RUN, then never 3 s without data */
        if (r < 0) { if (errno == EINTR) continue; end = "poll_error"; break; }
        if (r == 0) { end = "no_data"; break; }
        const ssize_t n = read(fd, buf + have, sizeof buf - C6SDR_FRAME_BYTES); /* less than a frame is left over in buf */
        if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
        if (n <= 0) { if (n == 0 && recorded) end = "end_of_file"; break; }
        have += (size_t)n;
        t = seconds_now();
        const size_t whole = have / C6SDR_FRAME_BYTES;
        size_t first = 0;
        while (first < whole && skip > 0) { first++; skip--; }
        for (size_t k = first; k < whole; k++) { judge(buf + k * C6SDR_FRAME_BYTES); frames++; }
        if (first < whole) {
            if (t0 == 0) t0 = t;
            else timed += whole - first;
            const size_t len = (whole - first) * C6SDR_FRAME_BYTES;
            if (of >= 0 && write_all(of, buf + first * C6SDR_FRAME_BYTES, len)) { perror(out); close(of); close(fd); return 1; }
        }
        have %= C6SDR_FRAME_BYTES;
        memmove(buf, buf + whole * C6SDR_FRAME_BYTES, have);
        if (!recorded && t0 > 0 && t - t0 >= want_s) { end = "time"; break; }
    }
    if (have) bad[SHORT]++;
    close(fd);
    if (of >= 0 && close(of)) { perror(out); return 1; }

    const double span = t0 > 0 ? t - t0 : 0, rate = span > 0 ? (double)timed * C6SDR_PAYLOAD_BYTES / span / 1e6 : 0;
    if (min_rate < 0) min_rate = last.mode == C6SDR_COUNTER ? 4.0 : last.mode == C6SDR_IQ4 ? 1.98 : 3.96;
    const bool full = !strcmp(end, recorded ? "end_of_file" : "time"), fast = recorded || rate >= min_rate;
    unsigned long long sum = 0;
    for (int i = 0; i < REASONS; i++) sum += bad[i];
    const bool pass = frames && full && fast && !sum;
    printf("{\"verdict\":\"%s\",\"end\":\"%s\",\"mode\":%u,\"frames\":%llu,\"seconds\":%.3f,\"payload_MB_per_s\":%.3f,\"min_MB_per_s\":%.3f,\"rate_ok\":%s,\"late_max\":%u", pass ? "PASS" : "FAIL", end, last.mode, frames,
           recorded ? 0.0 : span, recorded ? 0.0 : rate, recorded ? 0.0 : min_rate, recorded ? "null" : fast ? "true" : "false", last_t.late_max);
    for (int i = 0; i < REASONS; i++) printf(",\"%s\":%llu", reason[i], bad[i]);
    printf("}\n");
    return pass ? 0 : 1;
}
