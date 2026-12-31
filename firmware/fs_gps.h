/* fs_gps.h - an optional GPS module on an ESP32-S3: its pulse against the crystal of the board, and which satellites it hears. RECEIVE ONLY.
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
 *
 *   PPS n     what the module says, then its last n pulses and its last n seconds of text (120 at most), then PPSEND
 *             hz: counts per second. edges: pulses so far. now_us: esp_timer. baud: speed of the text. good: its sentences with the right checksum
 *             sats: satellites of the last minutes, as the module names them, for example sats=GP01,GP14,BD06,GL72
 *             E counter esp_timer    of each pulse, oldest first. The counter has 32 bits and wraps every 53.7 s
 *             S esp_timer valid mode used heard    of each second, oldest first. mode: 1 no position, 2 without the height, 3 with it. heard: satellites with a signal, bit k for number k of sats, counted from 0, hexadecimal
 *
 *   CN0       how strong the satellites of the last second are, in dB-Hz, to aim the antenna of the module: CN0 us=S sats=GP03:41,BD06:33. us: as in its line S
 *             The strengths are kept only while somebody asks: from the first second that begins after a question, until 5 s after the last one. So the first one or two answers have none
 *
 * GPIO6, the pulse (1PPS): every rising edge is latched in hardware by the capture unit of MCPWM0, on the 80 MHz of the APB bus (12.5 ns). The interrupt only fetches the value and adds esp_timer.
 * A snapshot masks interrupts for 1 ms: that delays the fetch, not the stamp. This counter, CPU, samples and oscillator all come from the one crystal.
 * GPIO4, the text (NMEA, at 9600, 38400 or 115200 baud): input only. Nothing is ever sent to the module: no pin is given to the transmitter of UART1.
 * Both start with the first PPS. A board that is never asked does not touch these pins. How to connect a module: docs/GPS_MODULE.md */
#pragma once
#include "driver/mcpwm_cap.h"
#include "driver/uart.h"
#include "fs_nmea.h"
#define GPS_NMEA_GPIO 4
#define GPS_PPS_GPIO 6
#define GPS_RING NMEA_LINES
static volatile struct { uint32_t cap; int64_t us; } gps_ring[GPS_RING];
static volatile uint32_t gps_edges;
static uint32_t gps_hz;              /* 0: not started */
static const uint32_t gps_baud[] = {9600, 38400, 115200};      /* modules come with one of these */
static unsigned gps_speed;           /* which of them */
static int64_t gps_us;               /* since when: the last good sentence, or the last change of the speed */
static int64_t gps_asked;            /* when somebody last wanted to know how strong the satellites are */
static nmea_t gps_nmea;
static struct { int64_t us; nmea_second_t said; } gps_text[GPS_RING];      /* the last seconds, so that a long recording loses none */

static bool IRAM_ATTR gps_edge(mcpwm_cap_channel_handle_t c, const mcpwm_capture_event_data_t *e, void *arg) {
    (void)c; (void)arg;
    const uint32_t n = gps_edges;
    gps_ring[n % GPS_RING].cap = e->cap_value;
    gps_ring[n % GPS_RING].us = esp_timer_get_time();
    gps_edges = n + 1;
    return false;
}

static esp_err_t gps_start(void) {
#define GPS_TRY(x) do { const esp_err_t err = (x); if (err != ESP_OK) return err; } while (0)
    const uart_config_t u = {.baud_rate = (int)gps_baud[gps_speed], .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE, .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT};
    GPS_TRY(uart_param_config(UART_NUM_1, &u));
    GPS_TRY(uart_set_pin(UART_NUM_1, UART_PIN_NO_CHANGE, GPS_NMEA_GPIO, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE)); /* no transmit pin */
    GPS_TRY(gpio_set_pull_mode(GPS_NMEA_GPIO, GPIO_PULLUP_ONLY)); /* without a module the pin is open: silence then, instead of noise */
    GPS_TRY(uart_driver_install(UART_NUM_1, 4096, 0, 0, NULL, 0)); /* more than a module with five systems says in a second */
    GPS_TRY(uart_set_rx_full_threshold(UART_NUM_1, 40)); /* leaves 88 bytes, 7.6 ms or more, for the 1 ms in which a snapshot masks interrupts */
    mcpwm_cap_timer_handle_t t;
    const mcpwm_capture_timer_config_t tc = {.group_id = 0, .clk_src = MCPWM_CAPTURE_CLK_SRC_DEFAULT};
    GPS_TRY(mcpwm_new_capture_timer(&tc, &t));
    mcpwm_cap_channel_handle_t c;
    const mcpwm_capture_channel_config_t cc = {.gpio_num = GPS_PPS_GPIO, .prescale = 1, .flags.pos_edge = true};
    GPS_TRY(mcpwm_new_capture_channel(t, &cc, &c));
    GPS_TRY(gpio_set_pull_mode(GPS_PPS_GPIO, GPIO_PULLDOWN_ONLY)); /* without a module the pin is open: no pulses then, instead of noise */
    const mcpwm_capture_event_callbacks_t cb = {.on_cap = gps_edge};
    GPS_TRY(mcpwm_capture_channel_register_event_callbacks(c, &cb, NULL));
    GPS_TRY(mcpwm_capture_channel_enable(c));
    GPS_TRY(mcpwm_capture_timer_enable(t));
    GPS_TRY(mcpwm_capture_timer_start(t));
    gps_us = esp_timer_get_time();
    return mcpwm_capture_timer_get_resolution(t, &gps_hz);
#undef GPS_TRY
}

/* called while the board waits for a command, and between two snapshots */
void gps_poll(void);
void gps_poll(void) {
    uint8_t b[64];
    int n;
    if (!gps_hz) return;
    const unsigned long good = gps_nmea.good;
    while ((n = uart_read_bytes(UART_NUM_1, b, sizeof b, 0)) > 0)
        for (int i = 0; i < n; i++) if (nmea_char(&gps_nmea, (char)b[i])) {
            typeof(gps_text[0]) *t = &gps_text[gps_nmea.line++ % GPS_RING];
            t->us = esp_timer_get_time();
            t->said = gps_nmea.last;
        }
    const int64_t now = esp_timer_get_time();
    if (gps_nmea.loud && now - gps_asked > 5000000) nmea_loud(&gps_nmea, false);
    if (gps_nmea.good != good) gps_us = now;
    else if (now - gps_us > 3000000) {      /* nothing readable for 3 s: the next speed */
        gps_us = now;
        gps_speed = (gps_speed + 1) % 3;
        uart_set_baudrate(UART_NUM_1, gps_baud[gps_speed]);
    }
}

static char gps_line[640];

static bool gps_ready(void) {
    if (!gps_hz && gps_start() != ESP_OK) { burst_serial_send("ERR gps\n", 8); return false; }
    gps_poll();
    return true;
}

static void gps_strengths(void) {
    if (!gps_ready()) return;
    gps_asked = esp_timer_get_time();
    nmea_loud(&gps_nmea, true);
    int o = snprintf(gps_line, sizeof gps_line, "CN0 us=%" PRId64 " ", gps_nmea.line ? gps_text[(gps_nmea.line - 1) % GPS_RING].us : 0);
    o += nmea_strengths(&gps_nmea, gps_line + o, sizeof gps_line - 1 - (size_t)o);
    gps_line[o++] = '\n';
    burst_serial_send(gps_line, (size_t)o);
    memset(gps_line, 0, sizeof gps_line);
}

static void gps_report(unsigned want) {
    char *const t = gps_line;
    if (!gps_ready()) return;
    const uint32_t n = gps_edges;
    const int64_t now = esp_timer_get_time();
    want = want > GPS_RING - 8 ? GPS_RING - 8 : want;      /* a pulse may come while they are sent */
    const uint32_t seconds = want > gps_nmea.line ? gps_nmea.line : want;
    want = want > n ? n : want;
    int o = snprintf(t, sizeof gps_line, "PPS hz=%" PRIu32 " edges=%" PRIu32 " now_us=%" PRId64 " baud=%" PRIu32 " ", gps_hz, n, now, gps_baud[gps_speed]);
    o += nmea_list(&gps_nmea, t + o, sizeof gps_line - 1 - (size_t)o);
    t[o++] = '\n';
    burst_serial_send(t, (size_t)o);
    for (uint32_t i = n - want; i != n; i++) {
        o = snprintf(t, sizeof gps_line, "E %" PRIu32 " %" PRId64 "\n", gps_ring[i % GPS_RING].cap, gps_ring[i % GPS_RING].us);
        burst_serial_send(t, (size_t)o);
    }
    for (uint32_t i = gps_nmea.line - seconds, end = gps_nmea.line; i != end; i++) {
        o = snprintf(t, sizeof gps_line, "S %" PRId64 " ", gps_text[i % GPS_RING].us);
        o += nmea_said(&gps_text[i % GPS_RING].said, t + o, sizeof gps_line - 1 - (size_t)o);
        t[o++] = '\n';
        burst_serial_send(t, (size_t)o);
    }
    burst_serial_send("PPSEND\n", 7);
}
