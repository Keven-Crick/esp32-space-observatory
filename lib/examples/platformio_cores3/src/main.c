/* main.c: prints every 5 seconds what LTE and 5G cells say about themselves, on the USB port of an M5Stack CoreS3.
 * The messages are stored below. They are synthetic: made after the standards, with invented area codes and cell numbers. The radio is never started.
 * With a receiver, call lte_carrier(), lte_cell() and nr_cell() with the bytes whose CRC has passed. README.md says where they come from.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <inttypes.h>
#include <stdio.h>
#include "esp32_cell_reader.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const uint8_t MIB[] = {0x62, 0x00, 0x00};
static const uint8_t SHARED_TOWER[] = {0x40, 0xd4, 0x14, 0x03, 0x00, 0xa0, 0x00, 0x20, 0x21, 0x24, 0x0f, 0x04, 0x04, 0x02, 0x10, 0x50, 0x00, 0x00, 0x00, 0x00};
static const uint8_t THREE_DIGITS[] = {0x40, 0x4c, 0x43, 0x06, 0x11, 0x23, 0x41, 0x5f, 0x97, 0x03, 0x82, 0x18, 0x01, 0x08, 0x28, 0x00, 0x00, 0x00, 0x00, 0x00};
static const uint8_t NR_CELL[] = {0x40, 0x00, 0x08, 0x26, 0x21, 0x26, 0x0a, 0xbc, 0xde, 0xf1, 0x23, 0x45, 0x67, 0x89, 0x80};

static void network(const ecr_plmn_t *p)
{
    const char *name = ecr_lookup_plmn(p->str);
    printf("    %s  %s%s\n", p->str, name ? name : "(not in the table)", p->reserved ? ", closed to customers" : "");
}

static void lte_carrier(const uint8_t *msg, size_t len, uint8_t ports)
{
    ecr_lte_mib_t m;
    const ecr_status_t s = ecr_parse_lte_mib(msg, len, ports, &m);
    if (s != ECR_OK) {
        printf("LTE MIB refused: %s\n", ecr_strerror(s));
        return;
    }
    const unsigned tenths = (unsigned)(m.bw_mhz * 10 + 0.5f);
    printf("LTE carrier: %u.%u MHz, %u resource blocks, %u antenna ports, frame %u\n", tenths / 10, tenths % 10, m.dl_bw_rb, m.tx_ports, m.sfn);
}

static void lte_cell(const uint8_t *msg, size_t len)
{
    ecr_lte_sib1_t c;
    const ecr_status_t s = ecr_parse_lte_sib1(msg, len, &c);
    if (s != ECR_OK) {
        printf("LTE SIB1 refused: %s\n", ecr_strerror(s));
        return;
    }
    printf("LTE cell: eNodeB %" PRIu32 ", sector %u, area %u, band %u, from %d dBm%s\n", c.enb_id, c.sector_id, c.tac, c.band, c.q_rx_lev_min, c.cell_barred ? ", barred" : "");
    for (unsigned i = 0; i < c.n_plmn; i++) network(&c.plmn[i]);
}

static void nr_cell(const uint8_t *msg, size_t len)
{
    ecr_nr_sib1_t c;
    const ecr_status_t s = ecr_parse_nr_sib1(msg, len, &c);
    if (s != ECR_OK) {
        printf("5G SIB1 refused: %s\n", ecr_strerror(s));
        return;
    }
    for (unsigned i = 0; i < c.n_networks; i++) {
        const ecr_nr_network_t *n = &c.network[i];
        printf("5G cell: number 0x%X%08" PRIX32 ", area ", (unsigned)(n->nr_cell_id >> 32), (uint32_t)n->nr_cell_id);
        if (n->has_tac) printf("%" PRIu32 "\n", n->tac); else printf("not given\n");
        network(&n->plmn);
    }
}

void app_main(void)
{
    for (;;) {
        lte_carrier(MIB, sizeof MIB, 2);
        lte_cell(SHARED_TOWER, sizeof SHARED_TOWER);
        lte_cell(THREE_DIGITS, sizeof THREE_DIGITS);
        nr_cell(NR_CELL, sizeof NR_CELL);
        lte_cell(SHARED_TOWER, 9);              /* only half a message: refused as a whole */
        printf("\n");
        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}
