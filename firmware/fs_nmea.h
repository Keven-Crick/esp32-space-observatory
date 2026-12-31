/* fs_nmea.h - which satellites a GPS module hears, out of the text (NMEA 0183) that it sends every second. Plain C without ESP-IDF: tests/test_live_path.py runs it, too.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
 *
 * Privacy, by construction: a sentence is never stored. Its characters go one by one into the checksum, and only these fields are kept:
 *   RMC 2           A: there is a valid position. The position itself is in fields 3 to 6
 *   GGA 7           how many satellites are in it. The position itself is in fields 2 to 5 and 9
 *   GSA 2           its kind: 1 none, 2 without the height, 3 with it
 *   GSV 4, 8 ...    the number of a satellite, and three fields later its signal, only to tell whether there is one. Between them are elevation and azimuth
 * So neither the state below nor anything that is made of it holds a position, an elevation, an azimuth or a signal strength.
 * One exception, for whoever aims the antenna of the module: while loud is set, the strengths of the last second and of the one that is coming in are kept (fs_gps.h, CN0).
 * A satellite has the name that the module gives it, for example GP07 or GL72. What that means is known in one place only, observatory/gnss_pipe.py. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define NMEA_SATS 64u
#define NMEA_LINES 128u              /* a satellite keeps its place in the list until nothing was heard of it for so many seconds. So what was written down of one of them stays right */
typedef struct { char sys[2]; uint16_t id; } nmea_sat_t;
typedef struct { uint64_t sats; uint8_t valid, mode, used; } nmea_second_t;      /* sats: with a signal, bit k for place k of the list */
typedef struct {
    nmea_second_t last, next;        /* the last complete second, and the one that is coming in */
    uint32_t line;                   /* seconds that were written down. Whoever does that counts */
    unsigned long good;              /* sentences with the right checksum */
    uint8_t loud;                    /* are strengths kept? 0: no. 1: from the next second on, because the one that is coming in began without. 2: yes */
    uint8_t db[2][NMEA_SATS];        /* dB-Hz for each place of the list, in the last second and in the one that is coming in. Only zeros unless loud is set */
    unsigned places;
    struct { nmea_sat_t sat; uint32_t line; } list[NMEA_SATS];      /* line: when it was last heard */
    /* the sentence that is coming in */
    enum { NMEA_NONE, NMEA_FIELDS, NMEA_CHECKSUM } at;
    char id[5], status;              /* GPRMC, BDGSV ...; field 2 of RMC */
    uint8_t sum, said;
    unsigned len, field, number, value, sat_id, n;      /* value: the one of GGA or GSA */
    nmea_sat_t sat[4];
    uint8_t sat_db[4];
} nmea_t;

static inline bool nmea_is(const nmea_t *g, const char *kind) { return !memcmp(g->id + 2, kind, 3); }
/* the fields that hold a number we want */
static inline bool nmea_wanted(const nmea_t *g) { return nmea_is(g, "GGA") ? g->field == 7 : nmea_is(g, "GSA") ? g->field == 2 : nmea_is(g, "GSV") && g->field >= 4 && (g->field % 4 == 0 || g->field % 4 == 3); }

static void nmea_field(nmea_t *g) {  /* a field is complete */
    if (nmea_wanted(g)) {
        if (!nmea_is(g, "GSV")) g->value = g->number;
        else if (g->field % 4 == 0) g->sat_id = g->number;
        else if (g->number && g->sat_id && g->n < 4) {
            g->sat_db[g->n] = g->loud == 2 && g->number < 100 ? (uint8_t)g->number : 0;
            g->sat[g->n++] = (nmea_sat_t){{g->id[0], g->id[1]}, (uint16_t)g->sat_id};
        }
    }
    g->field++;
    g->number = 0;
}

/* a sentence is complete and its checksum right -> true after RMC, the last of a second that matters */
static bool nmea_take(nmea_t *g) {
    g->good++;
    if (nmea_is(g, "GGA")) g->next.used = (uint8_t)g->value;
    if (nmea_is(g, "GSA") && g->value > g->next.mode) g->next.mode = (uint8_t)g->value;      /* one for each system */
    for (unsigned i = 0; i < g->n; i++) {      /* a module for two bands names a satellite twice */
        unsigned k = 0, gone = NMEA_SATS;
        for (; k < g->places && memcmp(&g->list[k].sat, &g->sat[i], sizeof g->sat[i]); k++) if (g->line - g->list[k].line > NMEA_LINES) gone = k;
        if (k == g->places && gone < NMEA_SATS) k = gone;
        if (k == NMEA_SATS) continue;
        if (k == g->places) g->places++;
        g->list[k].sat = g->sat[i];
        g->list[k].line = g->line;
        g->next.sats |= 1ull << k;
        if (g->db[1][k] < g->sat_db[i]) g->db[1][k] = g->sat_db[i];      /* the stronger one of two bands */
    }
    if (!nmea_is(g, "RMC")) return false;
    g->next.valid = g->status == 'A';
    g->last = g->next;
    memset(&g->next, 0, sizeof g->next);
    memcpy(g->db[0], g->db[1], sizeof g->db[0]);
    memset(g->db[1], 0, sizeof g->db[1]);
    if (g->loud) g->loud = 2;
    return true;
}

/* one character from the module -> true if a second is complete */
static bool nmea_char(nmea_t *g, char c) {
    if (c == '$') {
        memset((char *)g + offsetof(nmea_t, at), 0, sizeof *g - offsetof(nmea_t, at));      /* forget the sentence before */
        g->at = NMEA_FIELDS;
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

/* the list, at most 410 characters */
static int nmea_list(const nmea_t *g, char *t, size_t size) {
    int o = snprintf(t, size, "good=%lu sats=", g->good);
    for (unsigned k = 0; k < g->places && o + 8 < (int)size; k++) o += snprintf(t + o, size - (size_t)o, "%s%c%c%02u", k ? "," : "", g->list[k].sat.sys[0], g->list[k].sat.sys[1], g->list[k].sat.id);
    return o;
}

/* strengths wanted from now on, or no more. Then nothing of them is left */
static void nmea_loud(nmea_t *g, bool on) {
    if (!on) { memset(g->db, 0, sizeof g->db); memset(g->sat_db, 0, sizeof g->sat_db); g->loud = 0; }
    else if (!g->loud) g->loud = 1;
}

/* how strong the satellites of the last second are, at most 581 characters */
static int nmea_strengths(const nmea_t *g, char *t, size_t size) {
    int o = snprintf(t, size, "sats=");
    const int none = o;
    for (unsigned k = 0; k < g->places && o + 12 < (int)size; k++)
        if (g->db[0][k]) o += snprintf(t + o, size - (size_t)o, "%s%c%c%02u:%u", o > none ? "," : "", g->list[k].sat.sys[0], g->list[k].sat.sys[1], g->list[k].sat.id, g->db[0][k]);
    return o > none ? o : o + snprintf(t + o, size - (size_t)o, "-");
}

/* one second */
static int nmea_said(const nmea_second_t *s, char *t, size_t size) { return snprintf(t, size, "%u %u %u %llx", s->valid, s->mode, s->used, (unsigned long long)s->sats); }
