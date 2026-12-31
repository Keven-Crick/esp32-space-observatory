/* test_cell_reader.c: known messages must be read exactly, and everything else must be refused. Runs on a computer: make test, make sanitize
 * Every message here is synthetic: made after the standards, with invented area codes and cell numbers. Nothing was received.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include "esp32_cell_reader.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define COUNT(a) (sizeof (a) / sizeof *(a))
static int failed;

static void check(const char *what, bool ok)
{
    printf("%s %s\n", ok ? "PASS" : "FAIL", what);
    if (!ok) failed++;
}

static size_t bytes(const char *hex, uint8_t *b)
{
    size_t n = 0;
    for (unsigned v; sscanf(hex + 2 * n, "%2x", &v) == 1; n++) b[n] = (uint8_t)v;
    return n;
}

static void put(uint8_t *b, unsigned at, unsigned n, uint32_t v)        /* overwrite n bits */
{
    for (; n--; at++) b[at >> 3] = (uint8_t)((b[at >> 3] & ~(128 >> (at & 7))) | (v >> n & 1 ? 128 >> (at & 7) : 0));
}

static bool zero(const void *p, size_t n)
{
    for (const uint8_t *b = p; n; n--) if (*b++) return false;
    return true;
}

/* Every call gets its message in a block of exactly that size, so that the address sanitizer reports the first byte read beyond the end.
 * It also checks what holds for every call: after an error the result is all zero, and the message itself is never changed. */
static bool broken;

#define EXACT(name, type, call)                                                         \
    static ecr_status_t name(const uint8_t *b, size_t n, type *o)                       \
    {                                                                                   \
        uint8_t *m = malloc(n ? n : 1);                                                 \
        if (!m) exit(2);                                                                \
        memcpy(m, b, n);                                                                \
        memset(o, 0xAA, sizeof *o);                                                     \
        const ecr_status_t s = call;                                                    \
        if (memcmp(m, b, n) != 0 || (s != ECR_OK && !zero(o, sizeof *o))) broken = true; \
        free(m);                                                                        \
        return s;                                                                       \
    }
EXACT(lte, ecr_lte_sib1_t, ecr_parse_lte_sib1(m, n, o))
EXACT(nr, ecr_nr_sib1_t, ecr_parse_nr_sib1(m, n, o))
EXACT(mib, ecr_lte_mib_t, ecr_parse_lte_mib(m, n, 2, o))

/* ---- known messages. need: the bytes that are read; behind them is padding, or in 5G and with a release 14 extension a part that is not read ---- */
typedef struct { const char *what, *hex; size_t need; const char *plmns; unsigned reserved; uint16_t tac; uint32_t enb; uint8_t sector; int q; unsigned indicator, band; bool barred, reselection, complete; } lte_case;
static const lte_case LTE[] = {
    /* the three satellite cells and the 10 MHz tower that tests/check_decoders.py decodes from the synthetic recordings */
    {"satellite cell, PCI 211", "40400403000115f97018218010828000000000000000", 15, "001-01", 0, 1, 90007, 1, -124, 25, 25, false, true, true},
    {"satellite cell, PCI 87", "40400403000215f97028218010828000000000000000", 15, "001-01", 0, 2, 90007, 2, -124, 25, 25, false, true, true},
    {"satellite cell, PCI 340", "40400403000115faf018218010828000000000000000", 15, "001-01", 0, 1, 90031, 1, -124, 25, 25, false, true, true},
    {"tower, 10 MHz", "40400403000101092078203010828000000000000000", 15, "001-01", 0, 1, 4242, 7, -124, 4, 4, false, true, true},
    /* the others were encoded with PyCRATE from the ASN.1 of TS 36.331, not with code of this project */
    {"network code of 3 digits", "404c43061123415f970382180108280000000000", 16, "310-830", 0, 4660, 90007, 3, -124, 25, 25, false, true, true},
    {"tower shared by 2 networks", "40d4140300a0002021240f040402105000000000", 17, "505-01 505-02", 0, 1, 4242, 7, -124, 3, 3, false, true, true},
    {"6 networks, highest values, barred", "42c00403400750501a4681082b9885041ffffffffffe987c0210500000", 28, "001-01 001-001 505-03 234-10 234-15 310-410", 1u << 2 | 1u << 5, 65535, 0xFFFFF, 255, -44, 63, 63, true, false, true},
    {"every extension up to release 13, band 66", "6c4c424c112340109207b555555657d7f10032004f83c181bfc0f01c013dc5c3ddfc26003ed094f87c3c3c3c3c3ff817fe92622a0000", 52, "310-260", 0, 4660, 4242, 7, -120, 64, 66, false, true, true},
    {"TDD cell, band 41", "58400403000101092078268010813d02640000", 17, "001-01", 0, 1, 4242, 7, -122, 41, 41, false, true, true},
    {"extension of release 14: read, but not complete", "48400403000101092078213010828303c07004f7170f77f09800fb4253e1f0f0f0f0f0ffe05ffa4988ec0000", 42, "001-01", 0, 1, 4242, 7, -124, 20, 20, false, true, false},
};

typedef struct { const char *what, *hex; size_t need; const char *plmns; unsigned reserved; int tac; uint64_t cell; int ranac; bool barred, extension; unsigned bits; } nr_case;       /* tac, ranac: -1 = not sent. cell, tac, ranac: of the last network */
static const nr_case NR[] = {
    {"cell of the synthetic 5G recording", "400008200201000001001092003800000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000", 14, "001-01", 0, 1, 4242u << 12 | 3, -1, false, false, 109},
    {"network code of 3 digits", "4000082621260abcdef12345678980", 15, "310-260", 0, 0xABCDEF, 0x123456789, -1, false, false, 113},
    {"extension of release 16 behind the only network", "4000182002010000010010920038", 14, "001-01", 0, 1, 4242u << 12 | 3, -1, false, true, 109},
    {"3 networks, 2 cell numbers, an extension between them, barred", "622791ca00470d4140201000000800849001c16018001486150501fffffffffffffffff8", 36, "505-01 505-02 505-03", 1u << 2, 0xFFFFFF, 0xFFFFFFFFF, 255, true, true, 286},
    {"satellite cell of the 5G standard: no area code", "4000102002010010920038240f08000008000010", 11, "001-01", 0, -1, 4242u << 12 | 3, -1, false, true, 85},
};

static bool plmn_ok(const ecr_plmn_t *p)                                /* text and numbers agree */
{
    char s[24];
    snprintf(s, sizeof s, p->mnc_digits == 3 ? "%03u-%03u" : "%03u-%02u", (unsigned)p->mcc, (unsigned)p->mnc);
    return (p->mnc_digits == 2 || p->mnc_digits == 3) && strcmp(s, p->str) == 0;
}

static void known_lte(void)
{
    /* Same tower through v1310, then various combinations of the four hopping fields. */
    static const struct { const char *tail; ecr_status_t status; bool complete; } tails[] = {
        {"c100", ECR_OK, true}, {"e280", ECR_OK, true}, {"d1a0", ECR_OK, true}, {"c920", ECR_OK, true},
        {"c7d0", ECR_OK, true}, {"fed7a0", ECR_OK, true}, {"c160", ECR_OK, false},
        {"c101", ECR_ERR_PADDING, false}, {"d9a5", ECR_ERR_TRUNCATED, false}, {"e7ea", ECR_ERR_TRUNCATED, false}
    };
    for (size_t i = 0; i < COUNT(tails); i++) {
        uint8_t b[ECR_SIB1_MAX_BYTES];
        ecr_lte_sib1_t o;
        char hex[64], label[64];
        snprintf(hex, sizeof hex, "48400403000101092078213010828303c07004f71241%s", tails[i].tail);
        snprintf(label, sizeof label, "LTE v1320 to v1430: %s", tails[i].tail);
        const size_t n = bytes(hex, b);
        check(label, lte(b, n, &o) == tails[i].status && o.complete == tails[i].complete);
    }
    for (size_t i = 0; i < COUNT(LTE); i++) {
        const lte_case *c = &LTE[i];
        uint8_t b[ECR_SIB1_MAX_BYTES];
        const size_t n = bytes(c->hex, b);
        ecr_lte_sib1_t o;
        char list[64] = "", text[160];
        bool ok = lte(b, n, &o) == ECR_OK;
        for (unsigned k = 0; k < o.n_plmn; k++) {
            strcat(strcat(list, k ? " " : ""), o.plmn[k].str);
            ok &= plmn_ok(&o.plmn[k]) && o.plmn[k].reserved == (c->reserved >> k & 1);
        }
        ok &= strcmp(list, c->plmns) == 0 && o.tac == c->tac && o.enb_id == c->enb && o.sector_id == c->sector && o.cell_id == (c->enb << 8 | c->sector);
        ok &= o.q_rx_lev_min == c->q && o.freq_band_indicator == c->indicator && o.band == c->band;
        ok &= o.cell_barred == c->barred && o.intra_freq_reselection == c->reselection && o.complete == c->complete;
        for (size_t k = 0; k <= n; k++) ok &= lte(b, k, &o) == (k < c->need ? ECR_ERR_TRUNCATED : ECR_OK);        /* cut anywhere */
        snprintf(text, sizeof text, "LTE SIB1: %s; %zu shorter pieces refused", c->what, c->need);
        check(text, ok);
    }
}

static void known_nr(void)
{
    for (size_t i = 0; i < COUNT(NR); i++) {
        const nr_case *c = &NR[i];
        uint8_t b[ECR_SIB1_MAX_BYTES];
        const size_t n = bytes(c->hex, b);
        ecr_nr_sib1_t o;
        char list[64] = "", text[160];
        bool ok = nr(b, n, &o) == ECR_OK && o.n_networks > 0;
        for (unsigned k = 0; k < o.n_networks; k++) {
            strcat(strcat(list, k ? " " : ""), o.network[k].plmn.str);
            ok &= plmn_ok(&o.network[k].plmn) && o.network[k].plmn.reserved == (c->reserved >> k & 1);
        }
        const ecr_nr_network_t *w = &o.network[ok ? o.n_networks - 1 : 0];
        ok &= strcmp(list, c->plmns) == 0 && w->nr_cell_id == c->cell && o.cell_barred == c->barred && o.extension_present == c->extension && o.bits_read == c->bits;
        ok &= w->has_tac == (c->tac >= 0) && w->tac == (uint32_t)(c->tac < 0 ? 0 : c->tac) && w->has_ranac == (c->ranac >= 0) && w->ranac == (c->ranac < 0 ? 0 : c->ranac);
        for (size_t k = 0; k <= n; k++) ok &= nr(b, k, &o) == (k < c->need ? ECR_ERR_TRUNCATED : ECR_OK);
        snprintf(text, sizeof text, "5G SIB1: %s; %zu shorter pieces refused", c->what, c->need);
        check(text, ok);
    }
}

static void known_mib(void)
{
    static const unsigned RB[6] = {6, 15, 25, 50, 75, 100}, KHZ[6] = {1400, 3000, 5000, 10000, 15000, 20000};
    ecr_lte_mib_t o;
    const uint8_t tower[3] = {0x62, 0x00, 0x00};                        /* the tower above: 10 MHz, frame 512 */
    check("LTE MIB: tower, 10 MHz, frame 512", mib(tower, 3, &o) == ECR_OK && o.dl_bw_rb == 50 && o.bw_mhz == 10 && o.sfn == 512 && o.tx_ports == 2 && !o.phich_duration && !o.phich_resource && !o.spare);

    bool ok = true;
    for (uint32_t v = 0; v < 1u << 14; v++)                             /* every value of the fields, each with 3 patterns in the last 10 bits */
        for (uint32_t spare = 0; spare < 1024; spare += 511) {
            const uint32_t w = v << 10 | spare, bw = v >> 11;
            const uint8_t b[3] = {(uint8_t)(w >> 16), (uint8_t)(w >> 8), (uint8_t)w};
            const ecr_status_t s = mib(b, 3, &o);
            if (bw > 5) ok &= s == ECR_ERR_FORMAT;
            else ok &= s == ECR_OK && o.dl_bw_rb == RB[bw] && (unsigned)(o.bw_mhz * 1000 + 0.5f) == KHZ[bw] && o.phich_duration == (v >> 10 & 1) && o.phich_resource == (v >> 8 & 3) && o.sfn == (v & 255) * 4 && o.spare == spare;
        }
    check("LTE MIB: all 16384 values; the 2 bandwidths that do not exist are refused", ok);

    ok = true;
    for (unsigned p = 0; p < 256; p++) ok &= ecr_parse_lte_mib(tower, 3, (uint8_t)p, &o) == (p == 1 || p == 2 || p == 4 ? ECR_OK : ECR_ERR_ARG) && o.tx_ports == (p == 1 || p == 2 || p == 4 ? p : 0);
    check("LTE MIB: 1, 2 or 4 antenna ports, nothing else", ok);
    check("LTE MIB: 3 bytes, not fewer and not more", mib(tower, 0, &o) == ECR_ERR_TRUNCATED && mib(tower, 2, &o) == ECR_ERR_TRUNCATED && mib((const uint8_t[4]){0x62}, 4, &o) == ECR_ERR_OVERFLOW);
}

/* ---- what must be refused, made from the tower and the 5G cell above by changing single fields ---- */
static void refused(void)
{
    uint8_t L[22], N[69], b[ECR_SIB1_MAX_BYTES + 1] = {0};
    const size_t l = bytes(LTE[3].hex, L), n = bytes(NR[0].hex, N);
    ecr_lte_sib1_t o;
    ecr_nr_sib1_t p;
    ecr_lte_mib_t q;
    bool ok;
#define LTE_WITH(at, width, value) (memcpy(b, L, l), put(b, at, width, value), lte(b, l, &o))
#define NR_WITH(at, width, value) (memcpy(b, N, n), put(b, at, width, value), nr(b, n, &p))

    memset(&o, 0xAA, sizeof o), memset(&p, 0xAA, sizeof p), memset(&q, 0xAA, sizeof q);
    ok = ecr_parse_lte_sib1(NULL, l, &o) == ECR_ERR_ARG && ecr_parse_nr_sib1(NULL, n, &p) == ECR_ERR_ARG && ecr_parse_lte_mib(NULL, 3, 1, &q) == ECR_ERR_ARG && zero(&o, sizeof o) && zero(&p, sizeof p) && zero(&q, sizeof q);
    check("NULL pointers", ok && ecr_parse_lte_sib1(L, l, NULL) == ECR_ERR_ARG && ecr_parse_nr_sib1(N, n, NULL) == ECR_ERR_ARG && ecr_parse_lte_mib(L, 3, 1, NULL) == ECR_ERR_ARG && ecr_parse_lte_sib1(NULL, 0, NULL) == ECR_ERR_ARG);

    const size_t cut = bytes("4000082002010000", b);
    check("5G message that ends inside the area code", nr(b, cut, &p) == ECR_ERR_TRUNCATED);
    memset(b, 0, sizeof b), memcpy(b, L, l);
    ok = lte(b, ECR_SIB1_MAX_BYTES, &o) == ECR_OK && lte(b, ECR_SIB1_MAX_BYTES + 1, &o) == ECR_ERR_OVERFLOW;
    memcpy(b, N, n);
    check("longer than any SIB1", ok && nr(b, ECR_SIB1_MAX_BYTES, &p) == ECR_OK && nr(b, ECR_SIB1_MAX_BYTES + 1, &p) == ECR_ERR_OVERFLOW);
    memset(b, 0, sizeof b);
    ok = lte(b, l, &o) == ECR_ERR_FORMAT && nr(b, n, &p) == ECR_ERR_FORMAT;
    memset(b, 0xFF, sizeof b);
    check("all zeros, all ones", ok && lte(b, l, &o) == ECR_ERR_FORMAT && nr(b, n, &p) == ECR_ERR_FORMAT);

    ok = true;
    for (uint32_t v = 0; v < 4; v++) ok &= LTE_WITH(0, 2, v) == (v == 1 ? ECR_OK : ECR_ERR_FORMAT) && NR_WITH(0, 2, v) == (v == 1 ? ECR_OK : ECR_ERR_FORMAT);
    check("another kind of message (the 2 choice bits)", ok);

    ok = true;
    for (unsigned at = 118; at < 8 * l; at++) ok &= LTE_WITH(at, 1, 1) == ECR_ERR_PADDING;
    check("LTE: a single 1 anywhere in the 58 padding bits", ok);

    ok = true;
    for (uint32_t d = 0; d < 16; d++)
        for (unsigned k = 0; k < 5; k++) {                              /* 3 digits of the country, 2 of the network */
            const ecr_status_t want = d < 10 ? ECR_OK : ECR_ERR_FORMAT;
            ok &= LTE_WITH((k < 3 ? 10 : 11) + 4 * k, 4, d) == want && NR_WITH((k < 3 ? 27 : 28) + 4 * k, 4, d) == want;
        }
    check("digits A to F in a network code", ok);
    check("first network without a country code", LTE_WITH(9, 1, 0) == ECR_ERR_FORMAT && NR_WITH(26, 1, 0) == ECR_ERR_FORMAT);
    check("LTE: values that the standard does not have (signal level, period, window)", LTE_WITH(80, 6, 48) == ECR_OK && o.q_rx_lev_min == -44 && LTE_WITH(80, 6, 49) == ECR_ERR_FORMAT && LTE_WITH(97, 3, 7) == ECR_ERR_FORMAT && LTE_WITH(110, 3, 7) == ECR_ERR_FORMAT);
    check("LTE: 7 and 8 networks", LTE_WITH(6, 3, 6) == ECR_ERR_OVERFLOW && LTE_WITH(6, 3, 7) == ECR_ERR_OVERFLOW);

    const size_t e = bytes(LTE[7].hex, b);                              /* every extension: bits 224 to 231 hold the band, counted from 65 */
    put(b, 224, 8, 256 - 65);
    ok = lte(b, e, &o) == ECR_OK && o.band == 256;
    put(b, 224, 8, 257 - 65);
    check("LTE: no band above 256", ok && lte(b, e, &o) == ECR_ERR_FORMAT);
    const size_t f = bytes("484004030001010920782030108281320000", b);  /* from PyCRATE, too: tdd-Config-v1130 without tdd-Config */
    check("LTE: a field for TDD in an FDD cell", lte(b, f, &o) == ECR_ERR_FORMAT);

    /* 5G: k entries of m networks, together at most 12. Behind the first network the country code is left out: 10 bits each */
    ok = true;
    for (unsigned k = 1; k <= 16; k++)
        for (unsigned m = 1; m <= 16; m++) {
            unsigned at = 19;
            memset(b, 0, sizeof b), memcpy(b, N, 3), put(b, 15, 4, k - 1);
            for (unsigned i = 0; i < k && at < 2300; i++) {
                put(b, at, 7, m - 1), at += 7;                          /* no extension, no area code, no RAN area code */
                for (unsigned j = 0; j < m; j++) {
                    if (i + j == 0) put(b, at, 13, 1u << 12 | 0x505), at += 13; else put(b, at++, 1, 0);
                    put(b, at, 9, j % 10), at += 9;
                }
                put(b, at, 32, 0), put(b, at + 32, 5, i << 1 | 1), at += 37;
            }
            const ecr_status_t s = nr(b, ECR_SIB1_MAX_BYTES, &p);
            ok &= k * m <= 12 ? s == ECR_OK && p.n_networks == k * m && p.network[k * m - 1].nr_cell_id == k - 1 && p.network[k * m - 1].plmn.mcc == 505 && p.bits_read == at : s == ECR_ERR_OVERFLOW;
        }
    check("5G: up to 12 networks in any grouping, more are refused", ok);

    /* short 5G message with entries > 12 must fail immediately with OVERFLOW, not TRUNCATED */
    ok = true;
    for (unsigned k = 13; k <= 16; k++) {
        memcpy(b, N, 14);
        put(b, 15, 4, k - 1);
        ok &= nr(b, 14, &p) == ECR_ERR_OVERFLOW;
    }
    check("5G: short message with 13 to 16 entries returns OVERFLOW immediately", ok);

    /* UPER length determinant: non-canonical 2-octet length < 128 rejected; canonical 1-octet accepted */
    memset(b, 0, sizeof b), memcpy(b, L, l);
    put(b, 4, 1, 1); put(b, 118, 2, 2);                                 /* extension=1, v890 late=1 more=0 */
    put(b, 120, 8, 1);                                                  /* canonical 1-octet length = 1 */
    ok = lte(b, l, &o) == ECR_OK;
    put(b, 120, 16, 0x8001);                                            /* non-canonical 2-octet length = 1 */
    ok &= lte(b, l, &o) == ECR_ERR_FORMAT;
    put(b, 120, 16, 0x807F);                                            /* non-canonical 2-octet length = 127 */
    ok &= lte(b, l, &o) == ECR_ERR_FORMAT;
    check("UPER: non-canonical 2-octet length < 128 refused, canonical accepted", ok);

    /* 0-octet open type in 5G skip_additions and 0-octet semi-constrained integer in LTE SIB-Type */
    ok = true;
    for (unsigned ext_len = 0; ext_len <= 1; ext_len++) {
        unsigned at = 19;
        memset(b, 0, sizeof b), memcpy(b, N, 3), put(b, 15, 4, 1);      /* 2 entries */
        put(b, at, 7, 1u << 6 | 0), at += 7;                            /* entry 0: newer=1, no tac/ranac, 1 PLMN */
        put(b, at, 13, 1u << 12 | 0x505), at += 13; put(b, at, 9, 1), at += 9;
        put(b, at, 32, 0), put(b, at + 32, 5, 1), at += 37;             /* cell_id=0, notReserved */
        put(b, at, 8, 0x01), at += 8;                                   /* skip_additions: 1 part present */
        put(b, at, 8, ext_len), at += 8 + 8 * ext_len;                  /* open-type octet count */
        put(b, at, 7, 0), at += 7;                                      /* entry 1: newer=0, 1 PLMN */
        put(b, at++, 1, 0); put(b, at, 9, 2), at += 9;
        put(b, at, 32, 0), put(b, at + 32, 5, 3), at += 37;             /* cell_id=1, notReserved */
        const ecr_status_t s = nr(b, (at + 7) / 8, &p);
        ok &= ext_len ? (s == ECR_OK && p.n_networks == 2) : (s == ECR_ERR_FORMAT);
    }
    memset(b, 0, sizeof b), memcpy(b, L, l);
    put(b, 105, 10, 0x300);                                             /* SIB-Type ext=1, nsmall>=64, 0 octets */
    ok &= lte(b, l, &o) == ECR_ERR_FORMAT;
    check("UPER: 0-octet 5G open-type addition and LTE SIB-Type length refused", ok);
}

static void text(void)
{
    static const char *const KNOWN[][2] = {{"310-830", "T-Mobile"}, {"312-190", "T-Mobile"}, {"310-260", "T-Mobile"}, {"234-02", "O2"}, {"234-42", "O2 UK (Direct to Cell code)"}, {"234-10", "O2"}, {"440-55", "KDDI au"}, {"505-01", "Telstra"}, {"505-02", "Optus"}, {"505-03", "Vodafone"}, {"505-11", "Telstra (Direct to Cell code)"}, {"001-01", "Test"}, {"722-07", "Movistar Argentina"}, {"722-070", "Movistar Argentina"}, {"722-310", "Claro Argentina"}, {"722-34", "Personal Argentina"}, {"722-341", "Personal Argentina"}, {"724-02", "TIM Brazil"}, {"724-05", "Claro Brazil"}, {"724-06", "Vivo Brazil"}, {"724-21", "Ligue Telecom"}, {"724-32", "Algar Telecom"}, {"724-39", "Claro Brazil"}};
    static const char *const OTHER[] = {"", "505", "50501", "505-1", "505-001", "505-01 ", "999-99", "310-8300"};
    bool ok = ecr_lookup_plmn(NULL) == NULL;
    for (size_t i = 0; i < COUNT(KNOWN); i++) {
        const char *name = ecr_lookup_plmn(KNOWN[i][0]);
        ok &= name && strncmp(name, KNOWN[i][1], strlen(KNOWN[i][1])) == 0;
    }
    for (size_t i = 0; i < COUNT(OTHER); i++) ok &= ecr_lookup_plmn(OTHER[i]) == NULL;
    check("operator names; unknown codes have none", ok);

    ok = strcmp(ecr_strerror(ECR_OK), "ok") == 0 && strcmp(ecr_strerror((ecr_status_t)99), "unknown status") == 0;
    for (int i = ECR_OK; i <= ECR_ERR_OVERFLOW; i++)
        for (int k = ECR_OK; k < i; k++) ok &= strcmp(ecr_strerror((ecr_status_t)i), ecr_strerror((ecr_status_t)k)) != 0;
    check("every status has its own words", ok);
}

/* ---- 10,000 damaged messages, always the same ones. Whatever is accepted must be possible, whatever is refused must leave nothing behind ---- */
static uint32_t random32(void)
{
    static uint32_t x = 2463534242u;                                    /* xorshift, G. Marsaglia 2003 */
    x ^= x << 13, x ^= x >> 17, x ^= x << 5;
    return x;
}

static void damaged(void)
{
    unsigned taken = 0, refused_ = 0;
    bool ok = true;
    for (int i = 0; i < 10000; i++) {
        uint8_t b[ECR_SIB1_MAX_BYTES + 8];
        const uint32_t from = random32() % (COUNT(LTE) + COUNT(NR));
        size_t n = bytes(from < COUNT(LTE) ? LTE[from].hex : NR[from - COUNT(LTE)].hex, b);
        switch (random32() % 4) {
        case 0: n = random32() % (n + 1); break;                        /* cut */
        case 1: for (size_t k = random32() % n; k < n; k++) b[k] = (uint8_t)random32(); break;                 /* noise from some byte on */
        case 2: for (uint32_t k = random32() % 60; k; k--) b[n++] = (uint8_t)random32(); break;                 /* noise behind the end */
        default: break;
        }
        for (uint32_t k = random32() % 6; k && n; k--) b[random32() % n] ^= (uint8_t)(1u << random32() % 8);    /* up to 5 wrong bits */

        ecr_lte_sib1_t o, o2;
        ecr_nr_sib1_t p, p2;
        ecr_lte_mib_t q;
        const ecr_status_t so = lte(b, n, &o), sp = nr(b, n, &p), sq = mib(b, n < 3 ? n : 3, &q);
        ok &= lte(b, n, &o2) == so && nr(b, n, &p2) == sp && memcmp(&o, &o2, sizeof o) == 0 && memcmp(&p, &p2, sizeof p) == 0;      /* no state */
        if (so == ECR_OK) {
            ok &= o.n_plmn >= 1 && o.n_plmn <= ECR_LTE_MAX_PLMN && o.cell_id < 1u << 28 && o.cell_id == (o.enb_id << 8 | o.sector_id);
            ok &= o.q_rx_lev_min >= -140 && o.q_rx_lev_min <= -44 && o.freq_band_indicator >= 1 && o.freq_band_indicator <= 64 && o.band <= 256;
            for (unsigned k = 0; k < o.n_plmn; k++) ok &= plmn_ok(&o.plmn[k]);
        }
        if (sp == ECR_OK) {
            ok &= p.n_networks >= 1 && p.n_networks <= ECR_NR_MAX_PLMN && p.bits_read <= 8 * n;
            for (unsigned k = 0; k < p.n_networks; k++) ok &= plmn_ok(&p.network[k].plmn) && p.network[k].nr_cell_id >> 36 == 0 && p.network[k].tac >> 24 == 0;
        }
        if (sq == ECR_OK) ok &= q.sfn < 1024 && q.sfn % 4 == 0;
        taken += (so == ECR_OK) + (sp == ECR_OK), refused_ += (so != ECR_OK) + (sp != ECR_OK);
    }
    char t[160];
    snprintf(t, sizeof t, "10000 damaged messages, each read as LTE, 5G and MIB: SIB1 accepted %u times, refused %u times", taken, refused_);
    check(t, ok && taken > 500 && refused_ > 500);
}

int main(void)
{
    known_lte();
    known_nr();
    known_mib();
    refused();
    text();
    damaged();
    check("after every error the result was all zero, and no message was changed", !broken);
    if (failed) printf("%d FAILED\n", failed);
    else printf("PASS\n");
    return failed != 0;
}
