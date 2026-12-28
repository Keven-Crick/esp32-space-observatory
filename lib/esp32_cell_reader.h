/* esp32_cell_reader.h: reads what mobile networks broadcast to every phone, LTE (MIB, SIB1) and 5G NR (SIB1), into plain C structs.
 *
 * It starts where a receiver ends: with the bytes of a message whose CRC has passed. It holds no radio code and never touches a radio.
 * Two files, C11, no heap, no state between calls, nothing but the standard headers below; it may be called from any task.
 *
 *     ecr_lte_sib1_t cell;
 *     if (ecr_parse_lte_sib1(message, length, &cell) == ECR_OK)
 *         printf("%s area %u eNodeB %lu\n", cell.plmn[0].str, (unsigned)cell.tac, (unsigned long)cell.enb_id);
 *
 * Every parser fills *out only when it returns ECR_OK. After any error *out is all zero, so half a message is never mistaken for a cell.
 * Written from 3GPP TS 36.331 (LTE) and TS 38.331 (5G NR).
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#ifndef ESP32_CELL_READER_H
#define ESP32_CELL_READER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ECR_LTE_MIB_BYTES  3        /* 24 bits */
#define ECR_SIB1_MAX_BYTES 372      /* the longest SIB1: 2976 bits in 5G NR. LTE stops at 277 bytes */
#define ECR_LTE_MAX_PLMN   6        /* networks that can share one LTE cell */
#define ECR_NR_MAX_PLMN    12       /* networks that can share one 5G cell */

typedef enum {
    ECR_OK = 0,
    ECR_ERR_ARG,                    /* a NULL pointer, or a number of antenna ports other than 1, 2 or 4 */
    ECR_ERR_TRUNCATED,              /* the message ends in the middle of a field */
    ECR_ERR_FORMAT,                 /* another kind of message, or a value that the standard does not allow */
    ECR_ERR_PADDING,                /* a bit behind the end of the message is not zero */
    ECR_ERR_OVERFLOW                /* longer than such a message can be, or more networks than the standard allows */
} ecr_status_t;

/* One network code. "505-01" is mcc 505, mnc 1, mnc_digits 2. Two and three digits are different codes: "505-01" is not "505-001". */
typedef struct {
    char     str[8];                /* "MCC-MNC" */
    uint16_t mcc;
    uint16_t mnc;
    uint8_t  mnc_digits;            /* 2 or 3 */
    bool     reserved;              /* cellReservedForOperatorUse: closed to the ordinary customers of this network */
} ecr_plmn_t;

/* LTE, SystemInformationBlockType1 */
typedef struct {
    uint8_t    n_plmn;              /* 1 to 6 */
    ecr_plmn_t plmn[ECR_LTE_MAX_PLMN];
    uint16_t   tac;                 /* tracking area code */
    uint32_t   cell_id;             /* 28 bits */
    uint32_t   enb_id;              /* cell_id >> 8: the base station (eNodeB) */
    uint8_t    sector_id;           /* cell_id & 0xFF: the cell of that station */
    bool       cell_barred;
    bool       intra_freq_reselection;  /* true: if this cell is barred, a phone may take another one on the same frequency */
    int16_t    q_rx_lev_min;        /* dBm, -140 to -44: the weakest signal at which a phone may use the cell */
    uint8_t    freq_band_indicator; /* 1 to 64, as sent. 64 only says that the band has a higher number */
    uint16_t   band;                /* the LTE band, also above 64 (66, 71). 0: the message does not name it */
    bool       complete;            /* true: read to its end, and only zeros follow. false: it goes on with an extension of release 14
                                       or later, which is not read. All fields above are right, but the end could not be checked */
} ecr_lte_sib1_t;

/* LTE, MasterInformationBlock */
typedef struct {
    uint8_t  dl_bw_rb;              /* 6, 15, 25, 50, 75 or 100 resource blocks */
    float    bw_mhz;                /* 1.4, 3, 5, 10, 15 or 20 */
    uint8_t  phich_duration;        /* 0 normal, 1 extended */
    uint8_t  phich_resource;        /* 0 to 3: Ng = 1/6, 1/2, 1, 2 */
    uint16_t sfn;                   /* system frame number, a multiple of 4: the message holds the upper 8 of 10 bits. The lower 2 are known to the
                                       receiver only: add the place (0 to 3) of the received block in its 40 ms */
    uint8_t  tx_ports;              /* 1, 2 or 4, as passed in */
    uint16_t spare;                 /* the last 10 bits as sent, not checked: zero at first, but used by LTE-M since release 13 */
} ecr_lte_mib_t;

/* 5G NR: one network of a cell. Networks that share a cell can have their own area code and cell number. */
typedef struct {
    ecr_plmn_t plmn;
    uint64_t   nr_cell_id;          /* 36 bits. How many of them name the base station (22 to 32) is up to the operator, so they are not split */
    uint32_t   tac;                 /* 24 bits, if has_tac */
    uint8_t    ranac;               /* RAN area code, if has_ranac */
    bool       has_tac;             /* false: the network uses this cell only as an addition to another one, or it is a satellite cell of the 5G
                                       standard (NTN), which lists its areas in the extension */
    bool       has_ranac;
} ecr_nr_network_t;

/* 5G NR, the part of SIB1 that says whose cell it is. The rest of the message is neither read nor checked. */
typedef struct {
    uint8_t          n_networks;    /* 1 to 12 */
    ecr_nr_network_t network[ECR_NR_MAX_PLMN];
    bool             cell_barred;   /* cellReservedForOtherUse: ordinary phones treat the cell as barred. The flag named cellBarred is in the
                                       MIB of 5G, not in SIB1: ask your receiver for it, too */
    bool             extension_present; /* a network has fields of release 16 or later (PLMN-IdentityInfo); they are not read */
    uint16_t         bits_read;     /* where the part that was read ends */
} ecr_nr_sib1_t;

/* LTE SIB1: the whole BCCH-DL-SCH transport block without its CRC. Extracts the supported fields (releases 8 to 13); trailing padding bits are checked only when out->complete is true. */
ecr_status_t ecr_parse_lte_sib1(const uint8_t *buf, size_t len, ecr_lte_sib1_t *out);

/* 5G NR SIB1: the whole transport block without its CRC. */
ecr_status_t ecr_parse_nr_sib1(const uint8_t *buf, size_t len, ecr_nr_sib1_t *out);

/* LTE MIB: exactly 3 bytes, the 24 bits in front of the CRC. ports: number of antenna ports (1, 2 or 4), which the mask on that CRC tells. */
ecr_status_t ecr_parse_lte_mib(const uint8_t *buf, size_t len, uint8_t ports, ecr_lte_mib_t *out);

/* Name of the operator for a few well-known codes, written as in ecr_plmn_t.str; otherwise NULL. For display only. It never proves a
 * satellite: a code that is used for Direct to Cell can be sent by a tower on the ground just as well. */
const char *ecr_lookup_plmn(const char *plmn);

/* The status in words, never NULL. */
const char *ecr_strerror(ecr_status_t status);

#ifdef __cplusplus
}
#endif
#endif
