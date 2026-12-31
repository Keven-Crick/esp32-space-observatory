/* fs_nmea.h - which satellites a GPS module hears, out of the text (NMEA 0183) that it sends every second. Plain C without ESP-IDF: tests/test_live_path.py runs it, too.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
 *
 * Privacy, by construction: a sentence is never stored. Its characters go one by one into the checksum, and only these fields are kept:
 *   RMC 2           A: there is a valid position. The position itself is in fields 3 to 6
 *   GGA 7           how many satellites are in it. The position itself is in fields 2 to 5 and 9
 *   GSA 2           its kind: 1 none, 2 without the height, 3 with it
 *   GSV 4, 8 ...    the number of a satellite, and three fields later its signal, only to tell whether there is one. Between them are elevation and azimuth
 * So neither the state below nor anything that is made of it holds a position, an elevation, an azimuth or a signal strength. */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define NMEA_SATS 48u
typedef struct { char sys[2]; uint16_t id; } nmea_sat_t;
typedef struct { bool valid; unsigned mode, used, n; nmea_sat_t sat[NMEA_SATS]; } nmea_second_t;
typedef struct {
    nmea_second_t last, next;        /* the last complete second, and the one that is coming in */
    unsigned long good;              /* sentences with the right checksum */
    /* the sentence that is coming in */
    enum { NMEA_NONE, NMEA_FIELDS, NMEA_CHECKSUM } at;
    char id[5], status;              /* GPRMC, BDGSV ...; field 2 of RMC */
    uint8_t sum, said;
    unsigned len, field, number, value, sat_id, n;      /* value: the one of GGA or GSA */
    nmea_sat_t sat[4];
} nmea_t;

static inline bool nmea_is(const nmea_t *g, const char *kind) { return !memcmp(g->id + 2, kind, 3); }
/* the fields that hold a number we want */
static inline bool nmea_wanted(const nmea_t *g) { return nmea_is(g, "GGA") ? g->field == 7 : nmea_is(g, "GSA") ? g->field == 2 : nmea_is(g, "GSV") && g->field >= 4 && (g->field % 4 == 0 || g->field % 4 == 3); }

static void nmea_field(nmea_t *g) {  /* a field is complete */
    if (nmea_wanted(g)) {
        if (!nmea_is(g, "GSV")) g->value = g->number;
        else if (g->field % 4 == 0) g->sat_id = g->number;
        else if (g->number && g->sat_id && g->n < 4) g->sat[g->n++] = (nmea_sat_t){{g->id[0], g->id[1]}, (uint16_t)g->sat_id};
    }
    g->field++;
    g->number = 0;
}

/* a sentence is complete and its checksum right -> true after RMC, the last of a second that matters */
static bool nmea_take(nmea_t *g) {
    g->good++;
    if (nmea_is(g, "GGA")) g->next.used = g->value;
    if (nmea_is(g, "GSA") && g->value > g->next.mode) g->next.mode = g->value;      /* one for each system */
    for (unsigned i = 0; i < g->n; i++) {      /* a module for two bands names a satellite twice */
        unsigned k = 0;
        while (k < g->next.n && memcmp(&g->next.sat[k], &g->sat[i], sizeof g->sat[i])) k++;
        if (k == g->next.n && k < NMEA_SATS) g->next.sat[g->next.n++] = g->sat[i];
    }
    if (!nmea_is(g, "RMC")) return false;
    g->next.valid = g->status == 'A';
    g->last = g->next;
    memset(&g->next, 0, sizeof g->next);
    return true;
}

/* one character from the module -> true if a second is complete */
static bool nmea_char(nmea_t *g, char c) {
    if (c == '$') {
        const nmea_second_t last = g->last, next = g->next;
        const unsigned long good = g->good;
        *g = (nmea_t){.last = last, .next = next, .good = good, .at = NMEA_FIELDS};
    } else if (g->at == NMEA_FIELDS) {
        if (c < ' ') { g->at = NMEA_NONE; return false; }      /* the line has ended without a checksum */
        if (c == '*') { nmea_field(g); g->at = NMEA_CHECKSUM; g->len = 0; return false; }
        g->sum ^= (uint8_t)c;
        if (c == ',') nmea_field(g);
        else if (!g->field) {
            if (c < 'A' || c > 'Z') { g->at = NMEA_NONE; return false; }      /* a name has only letters. The checksum misses one garbled sentence in 256 */
            if (g->len < sizeof g->id) g->id[g->len++] = c;
        }
        else if (nmea_wanted(g)) { if (c >= '0' && c <= '9' && g->number < 1000) g->number = 10 * g->number + (unsigned)(c - '0'); }
        else if (g->field == 2 && nmea_is(g, "RMC")) g->status = c;
    } else if (g->at == NMEA_CHECKSUM) {
        const int h = c >= '0' && c <= '9' ? c - '0' : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
        if (h < 0) { g->at = NMEA_NONE; return false; }
        g->said = (uint8_t)(g->said << 4 | h);
        if (++g->len < 2) return false;
        g->at = NMEA_NONE;
        return g->said == g->sum && nmea_take(g);
    }
    return false;
}

/* the satellites of one system with a signal, as bits: bit n - 1 for number n */
static uint64_t nmea_bits(const nmea_second_t *s, const char *sys) {
    uint64_t b = 0;
    for (unsigned i = 0; i < s->n; i++) if (!memcmp(s->sat[i].sys, sys, 2) && s->sat[i].id <= 64) b |= 1ull << (s->sat[i].id - 1);
    return b;
}

/* what the module says, as key=value. now: false if its last complete second is too long ago to count */
static int nmea_text(const nmea_t *g, bool now, char *t, size_t size) {
    static const nmea_second_t none;
    const nmea_second_t *s = now ? &g->last : &none;
    int o = snprintf(t, size, "valid=%d used=%u good=%lu heard=%s", s->valid, s->valid ? s->used : 0, g->good, s->n ? "" : "-");
    for (unsigned i = 0; i < s->n && o + 8 < (int)size; i++) o += snprintf(t + o, size - (size_t)o, "%s%c%c%02u", i ? "," : "", s->sat[i].sys[0], s->sat[i].sys[1], s->sat[i].id);
    return o;
}
