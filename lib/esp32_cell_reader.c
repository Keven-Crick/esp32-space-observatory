/* esp32_cell_reader.c: see esp32_cell_reader.h. Unaligned PER by hand, field by field in the order of the standards; the names in the comments are theirs.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include "esp32_cell_reader.h"
#include <string.h>

/* ---- bit reader. The first error stays, and after it every read gives 0: so the parsers below need no test after each field ---- */
typedef struct {
    const uint8_t *buf;
    uint32_t at, end;                                           /* in bits */
    ecr_status_t status;
} reader;

static void fail(reader *r, ecr_status_t why)
{
    if (r->status == ECR_OK) r->status = why;
}

static bool has(reader *r, uint32_t n)
{
    if (n > r->end - r->at) fail(r, ECR_ERR_TRUNCATED);
    return r->status == ECR_OK;
}

static uint32_t get(reader *r, unsigned n)                      /* the next n bits, at most 32, the first one on top */
{
    uint32_t v = 0;
    if (!has(r, n)) return 0;
    for (; n; n--, r->at++) v = v << 1 | (r->buf[r->at >> 3] >> (7 - (r->at & 7)) & 1u);
    return v;
}

static uint32_t get_max(reader *r, unsigned n, uint32_t max)    /* n bits that can hold more than the standard allows */
{
    const uint32_t v = get(r, n);
    if (v <= max) return v;
    fail(r, ECR_ERR_FORMAT);
    return 0;
}

static bool flag(reader *r) { return get(r, 1) != 0; }
static void skip(reader *r, uint32_t n) { if (has(r, n)) r->at += n; }

static uint32_t octets(reader *r)                               /* the length in front of an octet string, here in bits */
{
    if (!flag(r)) return 8 * get(r, 7);
    if (!flag(r)) {
        const uint32_t n = get(r, 14);
        if (n < 128) {
            fail(r, ECR_ERR_FORMAT);
            return 0;
        }
        return 8 * n;
    }
    fail(r, ECR_ERR_FORMAT);                                    /* 16384 octets or more: not in a broadcast message */
    return 0;
}

static uint32_t nonzero_octets(reader *r)                       /* open type or semi-constrained integer: at least one octet */
{
    const uint32_t n = octets(r);
    if (!n) fail(r, ECR_ERR_FORMAT);
    return n;
}

/* ---- start and end of every parser ---- */
static ecr_status_t begin(reader *r, const uint8_t *buf, size_t len, size_t max, void *out, size_t size)
{
    if (out) memset(out, 0, size);
    if (!buf || !out) return ECR_ERR_ARG;
    if (len > max) return ECR_ERR_OVERFLOW;
    r->buf = buf;
    r->at = 0;
    r->end = 8 * (uint32_t)len;
    r->status = ECR_OK;
    return ECR_OK;
}

static ecr_status_t finish(const reader *r, void *out, size_t size)
{
    if (r->status != ECR_OK) memset(out, 0, size);
    return r->status;
}

/* ---- PLMN-Identity, the same in LTE and 5G ---- */
static uint16_t digits(reader *r, unsigned n, char *s)
{
    unsigned v = 0;
    for (; n; n--) {
        const unsigned d = get_max(r, 4, 9);
        *s++ = (char)('0' + d);
        v = 10 * v + d;
    }
    return (uint16_t)v;
}

static void read_plmn(reader *r, const ecr_plmn_t *before, ecr_plmn_t *p)
{
    if (flag(r)) {
        p->mcc = digits(r, 3, p->str);
    } else if (before) {                                        /* no country code: the one of the network before */
        p->mcc = before->mcc;
        memcpy(p->str, before->str, 3);
    } else {
        fail(r, ECR_ERR_FORMAT);
    }
    p->str[3] = '-';
    p->mnc_digits = (uint8_t)(2 + get(r, 1));
    p->mnc = digits(r, p->mnc_digits, p->str + 4);              /* the 0 behind the text is there since begin() */
}

/* ---- LTE SIB1: what releases 8 to 13 added. Read to find the end of the message, and the number of a band above 64 ---- */
static void read_late_extension(reader *r, ecr_lte_sib1_t *o)   /* lateNonCriticalExtension: a message of its own in an octet string */
{
    const uint32_t n = octets(r);
    reader in = *r;
    skip(r, n);
    if (r->status != ECR_OK || o->freq_band_indicator != 64) return;
    in.end = in.at + n;
    const bool more_bands = flag(&in), v9e0 = flag(&in);
    if (more_bands) skip(&in, 6 * (get(&in, 3) + 1));           /* multiBandInfoList */
    if (v9e0) {
        const bool named = flag(&in);
        skip(&in, 2);
        if (named) o->band = (uint16_t)(65 + get_max(&in, 8, 256 - 65));      /* freqBandIndicator-v9e0 */
    }
    fail(r, in.status);
}

static void read_selection_ce(reader *r)                        /* CellSelectionInfoCE-r13, CellSelectionInfoCE1-r13 */
{
    const bool qual = flag(r);
    get_max(r, 6, 48);                                          /* q-RxLevMin */
    if (qual) skip(r, 5);
}

static void read_bandwidth_reduced(reader *r)                   /* bandwidthReducedAccessRelatedInfo-r13, for LTE-M */
{
    const bool list = flag(r), downlink = flag(r), uplink = flag(r);
    skip(r, 1);                                                 /* si-ValidityTime */
    const bool tags = flag(r);
    skip(r, 3 + 2);                                             /* si-WindowLength-BR, si-RepetitionPattern */
    if (list)
        for (uint32_t n = get(r, 5) + 1; n; n--) {
            skip(r, 4);                                         /* si-Narrowband */
            get_max(r, 4, 9);                                   /* si-TBS */
        }
    if (downlink) skip(r, flag(r) ? 40 : 10);                   /* subframe bit maps */
    if (uplink) skip(r, 10);
    skip(r, 2 + 1);                                             /* startSymbolBR, si-HoppingConfigCommon */
    if (tags) skip(r, 2 * (get(r, 5) + 1));                     /* systemInfoValueTagList */
}

/* Each step begins with one bit for every optional part; the last of them says whether a newer step follows. Returns true if no step was left unread. */
static bool read_extensions(reader *r, bool tdd, ecr_lte_sib1_t *o)
{
    bool a, b, c, d, more;

    a = flag(r), more = flag(r);                                /* v890: lateNonCriticalExtension */
    if (a) read_late_extension(r, o);
    if (!more) return true;

    skip(r, 1), a = flag(r), more = flag(r);                    /* v920: ims-EmergencySupport, cellSelectionInfo */
    if (a) skip(r, flag(r) ? 5 + 3 : 5);                        /* q-QualMin, q-QualMinOffset */
    if (!more) return true;

    a = flag(r), b = flag(r), more = flag(r);                   /* v1130: tdd-Config, cellSelectionInfo */
    if (a && !tdd) fail(r, ECR_ERR_FORMAT);
    if (a) skip(r, 1);
    if (b) skip(r, 5);
    if (!more) return true;

    a = flag(r), skip(r, 1), more = flag(r);                    /* v1250: cellSelectionInfo, freqBandIndicatorPriority */
    skip(r, 1);                                                 /* category0Allowed */
    if (a) skip(r, 5);
    if (!more) return true;

    a = flag(r), skip(r, 1), b = flag(r), c = flag(r), more = flag(r);        /* v1310: hyperSFN, eDRX-Allowed, cellSelectionInfoCE, LTE-M */
    if (a) skip(r, 10);
    if (b) read_selection_ce(r);
    if (c) read_bandwidth_reduced(r);
    if (!more) return true;

    a = flag(r), more = flag(r);                                /* v1320: freqHoppingParametersDL */
    if (a) {
        a = flag(r), b = flag(r), c = flag(r), d = flag(r);
        if (a) skip(r, 1);                                      /* mpdcch-pdsch-HoppingNB */
        if (b) skip(r, 1 + 2);                                  /* the interval of mode A, for FDD or TDD */
        if (c) skip(r, 1 + 2);                                  /* the interval of mode B */
        if (d) skip(r, 4);                                      /* mpdcch-pdsch-HoppingOffset */
    }
    if (!more) return true;

    a = flag(r), more = flag(r);                                /* v1350: cellSelectionInfoCE1 */
    if (a) read_selection_ce(r);
    if (!more) return true;

    a = flag(r), more = flag(r);                                /* v1360: delta-RxLevMinCE1 */
    if (a) skip(r, 3);
    return !more;
}

ecr_status_t ecr_parse_lte_sib1(const uint8_t *buf, size_t len, ecr_lte_sib1_t *out)
{
    reader r;
    const ecr_status_t s = begin(&r, buf, len, ECR_SIB1_MAX_BYTES, out, sizeof *out);
    if (s != ECR_OK) return s;

    if (get(&r, 2) != 1) fail(&r, ECR_ERR_FORMAT);              /* BCCH-DL-SCH-Message: c1, systemInformationBlockType1 */
    const bool p_max = flag(&r), tdd = flag(&r), extension = flag(&r), csg = flag(&r);

    /* cellAccessRelatedInfo */
    uint32_t n = get(&r, 3) + 1;
    if (n > ECR_LTE_MAX_PLMN) {
        fail(&r, ECR_ERR_OVERFLOW);
        n = 0;
    }
    for (uint32_t i = 0; i < n; i++) {
        read_plmn(&r, i ? &out->plmn[i - 1] : NULL, &out->plmn[i]);
        out->plmn[i].reserved = !flag(&r);                      /* reserved, notReserved */
    }
    out->n_plmn = (uint8_t)n;
    out->tac = (uint16_t)get(&r, 16);
    out->cell_id = get(&r, 28);
    out->enb_id = out->cell_id >> 8;
    out->sector_id = (uint8_t)(out->cell_id & 0xFF);
    out->cell_barred = !flag(&r);                               /* barred, notBarred */
    out->intra_freq_reselection = !flag(&r);                    /* allowed, notAllowed */
    skip(&r, 1);                                                /* csg-Indication */
    if (csg) skip(&r, 27);                                      /* csg-Identity */

    /* cellSelectionInfo, p-Max, freqBandIndicator */
    const bool offset = flag(&r);
    out->q_rx_lev_min = (int16_t)(2 * ((int)get_max(&r, 6, 48) - 70));
    if (offset) skip(&r, 3);
    if (p_max) skip(&r, 6);
    out->freq_band_indicator = (uint8_t)(get(&r, 6) + 1);
    out->band = out->freq_band_indicator == 64 ? 0 : out->freq_band_indicator;

    /* schedulingInfoList: which other messages come when */
    for (n = get(&r, 5) + 1; n; n--) {
        get_max(&r, 3, 6);                                      /* si-Periodicity, 7 values */
        for (uint32_t k = get(&r, 5); k; k--) {                 /* SIB-Type: 4 bits, or a number that a later release added */
            if (!flag(&r)) skip(&r, 4);
            else if (!flag(&r)) skip(&r, 6);
            else skip(&r, nonzero_octets(&r));
        }
    }
    if (tdd) {
        get_max(&r, 3, 6);                                      /* subframeAssignment, 7 values */
        get_max(&r, 4, 8);                                      /* specialSubframePatterns, 9 values */
    }
    get_max(&r, 3, 6);                                          /* si-WindowLength, 7 values */
    skip(&r, 5);                                                /* systemInfoValueTag */
    out->complete = !extension || read_extensions(&r, tdd, out);

    /* the message is over: the network fills the transport block with zeros (TS 36.331, 8.5) */
    if (!out->complete) skip(&r, 2);                            /* at least the v1430 presence bits */
    else
        while (r.status == ECR_OK && r.at < r.end)
            if (flag(&r)) fail(&r, ECR_ERR_PADDING);
    return finish(&r, out, sizeof *out);
}

/* ---- LTE MIB ---- */
ecr_status_t ecr_parse_lte_mib(const uint8_t *buf, size_t len, uint8_t ports, ecr_lte_mib_t *out)
{
    static const uint8_t RB[6] = {6, 15, 25, 50, 75, 100};
    static const float MHZ[6] = {1.4f, 3, 5, 10, 15, 20};
    reader r;
    const ecr_status_t s = begin(&r, buf, len, ECR_LTE_MIB_BYTES, out, sizeof *out);
    if (s != ECR_OK) return s;
    if (ports != 1 && ports != 2 && ports != 4) return ECR_ERR_ARG;

    const uint32_t bw = get_max(&r, 3, 5);
    out->dl_bw_rb = RB[bw];
    out->bw_mhz = MHZ[bw];
    out->phich_duration = (uint8_t)get(&r, 1);
    out->phich_resource = (uint8_t)get(&r, 2);
    out->sfn = (uint16_t)(get(&r, 8) << 2);
    out->spare = (uint16_t)get(&r, 10);
    out->tx_ports = ports;
    return finish(&r, out, sizeof *out);
}

/* ---- 5G NR SIB1, up to the end of its list of networks ---- */
static void skip_additions(reader *r)                           /* what later releases added to a SEQUENCE: a bit map, then every part behind its length */
{
    if (flag(r)) fail(r, ECR_ERR_FORMAT);                       /* more than 64 parts */
    uint32_t parts = 0;
    for (uint32_t n = get(r, 6) + 1; n; n--) parts += flag(r);
    for (; parts; parts--) skip(r, nonzero_octets(r));
}

ecr_status_t ecr_parse_nr_sib1(const uint8_t *buf, size_t len, ecr_nr_sib1_t *out)
{
    reader r;
    const ecr_status_t s = begin(&r, buf, len, ECR_SIB1_MAX_BYTES, out, sizeof *out);
    if (s != ECR_OK) return s;

    if (get(&r, 2) != 1) fail(&r, ECR_ERR_FORMAT);              /* BCCH-DL-SCH-Message: c1, systemInformationBlockType1 */
    const bool selection = flag(&r);
    skip(&r, 10);                                               /* one bit for each optional part behind the list */
    if (selection) {                                            /* cellSelectionInfo */
        const bool offset = flag(&r), sul = flag(&r), qual = flag(&r), qual_offset = flag(&r);
        get_max(&r, 6, 48);                                     /* q-RxLevMin */
        if (offset) skip(&r, 3);
        if (sul) get_max(&r, 6, 48);
        if (qual) skip(&r, 5);
        if (qual_offset) skip(&r, 3);
    }

    /* cellAccessRelatedInfo */
    skip(&r, 1);                                                /* newer fields of it, behind the list */
    out->cell_barred = flag(&r);                                /* cellReservedForOtherUse */
    const ecr_plmn_t *before = NULL;
    const uint32_t entries0 = get(&r, 4) + 1;
    if (entries0 > ECR_NR_MAX_PLMN) fail(&r, ECR_ERR_OVERFLOW);
    for (uint32_t entries = entries0; entries && r.status == ECR_OK; entries--) {        /* PLMN-IdentityInfo */
        const bool newer = flag(&r), has_tac = flag(&r), has_ranac = flag(&r);
        const uint32_t n = get(&r, 4) + 1;
        ecr_nr_network_t *net = &out->network[out->n_networks];
        if (n > (uint32_t)(ECR_NR_MAX_PLMN - out->n_networks)) {
            fail(&r, ECR_ERR_OVERFLOW);
            break;
        }
        for (uint32_t i = 0; i < n; i++) {
            read_plmn(&r, before, &net[i].plmn);
            before = &net[i].plmn;
        }
        const uint32_t tac = has_tac ? get(&r, 24) : 0;
        const uint8_t ranac = (uint8_t)(has_ranac ? get(&r, 8) : 0);
        const uint64_t top = get(&r, 4), cell = top << 32 | get(&r, 32);
        const bool reserved = !flag(&r);                        /* reserved, notReserved */
        for (uint32_t i = 0; i < n; i++) {
            net[i].plmn.reserved = reserved;
            net[i].nr_cell_id = cell;
            net[i].tac = tac;
            net[i].ranac = ranac;
            net[i].has_tac = has_tac;
            net[i].has_ranac = has_ranac;
        }
        out->n_networks = (uint8_t)(out->n_networks + n);
        out->extension_present |= newer;
        if (newer && entries > 1) skip_additions(&r);
    }
    out->bits_read = (uint16_t)r.at;
    return finish(&r, out, sizeof *out);
}

/* ---- text ---- */
const char *ecr_lookup_plmn(const char *plmn)
{
    /* Public assignments, December 2026. "Direct to Cell code": the operator uses this code for its satellite service. That says nothing about
     * where a signal comes from. Add your own networks here. */
    static const struct { char plmn[8]; const char *name; } KNOWN[] = {
        {"001-01", "Test network"},
        {"234-02", "O2 UK (Direct to Cell code)"},
        {"234-10", "O2 UK"},
        {"234-15", "Vodafone UK"},
        {"234-20", "Three UK"},
        {"234-30", "EE"},
        {"234-42", "O2 UK (Direct to Cell code)"},
        {"310-210", "T-Mobile US (Direct to Cell code)"},
        {"310-260", "T-Mobile US"},
        {"310-410", "AT&T"},
        {"310-830", "T-Mobile US (Direct to Cell code)"},
        {"311-480", "Verizon"},
        {"311-580", "UScellular (T-Mobile US)"},
        {"311-588", "UScellular (T-Mobile US)"},
        {"311-589", "UScellular (T-Mobile US)"},
        {"312-190", "T-Mobile US (Direct to Cell code)"},
        {"313-100", "FirstNet (AT&T)"},
        {"440-55", "KDDI au"},
        {"505-01", "Telstra"},
        {"505-02", "Optus"},
        {"505-03", "Vodafone Australia"},
        {"505-11", "Telstra (Direct to Cell code)"},
        {"722-07", "Movistar Argentina"},
        {"722-070", "Movistar Argentina"},
        {"722-310", "Claro Argentina"},
        {"722-34", "Personal Argentina"},
        {"722-341", "Personal Argentina"},
        {"724-02", "TIM Brazil"},
        {"724-03", "TIM Brazil"},
        {"724-04", "TIM Brazil"},
        {"724-05", "Claro Brazil"},
        {"724-06", "Vivo Brazil"},
        {"724-10", "Vivo Brazil"},
        {"724-11", "Vivo Brazil"},
        {"724-21", "Ligue Telecom"},
        {"724-23", "Vivo Brazil"},
        {"724-32", "Algar Telecom"},
        {"724-33", "Algar Telecom"},
        {"724-34", "Algar Telecom"},
        {"724-38", "Claro Brazil"},
        {"724-39", "Claro Brazil"},
    };
    if (plmn)
        for (size_t i = 0; i < sizeof KNOWN / sizeof *KNOWN; i++)
            if (strcmp(plmn, KNOWN[i].plmn) == 0) return KNOWN[i].name;
    return NULL;
}

const char *ecr_strerror(ecr_status_t status)
{
    switch (status) {
    case ECR_OK:            return "ok";
    case ECR_ERR_ARG:       return "bad argument: a NULL pointer, or antenna ports other than 1, 2 or 4";
    case ECR_ERR_TRUNCATED: return "the message ends in the middle of a field";
    case ECR_ERR_FORMAT:    return "another kind of message, or a value that the standard does not allow";
    case ECR_ERR_PADDING:   return "bits behind the end of the message are not zero";
    case ECR_ERR_OVERFLOW:  return "too long, or more networks than the standard allows";
    }
    return "unknown status";
}
