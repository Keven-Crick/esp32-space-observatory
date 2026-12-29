/* ListenToSpace RX: signal levels between 314 and 917 MHz on the screen of a Flipper Zero, and as JSON lines over USB.
 *
 * Receive only. Of the radio functions of the firmware it calls eight: reset, idle, load settings, choose the antenna
 * path, tune, receive, read the level, sleep. The power table that it loads is zero. tests/test_flipper.py fails if a
 * call that could send a radio signal appears in this folder.
 *
 * Levels are read in FSK mode (MDMCFG2 = 0x00). In on/off keying mode, which the stock command line uses, one CC1101
 * read the same steady signals up to 13 dB higher, by an amount that depends on the symbol rate.
 * There is no critical section and no sleep instruction here: all waiting is done by the firmware's own delays.
 *
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#include <furi.h>
#include <furi_hal.h>
#include <furi_hal_usb_cdc.h>
#include <gui/gui.h>
#include <input/input.h>
#include <cli/cli_vcp.h>
#include <lib/drivers/cc1101_regs.h>

#define MAX_CHANNELS 121
#define USB_CHUNK    63 /* one less than a full packet, so that every packet ends its transfer */

typedef struct {
    const char* name; /* in the JSON line */
    const char* title; /* on the screen */
    uint32_t start_khz, step_khz;
    uint8_t channels;
} Band;

/* the ISS repeater, 437.800 MHz, is a channel of its own */
static const Band bands[] = {
    {"sonde", "Balloons 400-406", 400000, 50, 121},
    {"cubesat", "Satellites 435-438", 435000, 25, 121},
    {"ism315", "ISM 315", 314000, 50, 41},
    {"ism433", "ISM 433.92", 432920, 25, 81},
    {"ism868", "ISM 868.35", 867350, 50, 41},
    {"ism915", "ISM 915", 913000, 50, 81},
};

/* pairs of register and value, a zero pair, then the power table */
/* clang-format off */
static const uint8_t receiver[] = {
    CC1101_IOCFG0,   0x2E, /* data pin not driven */
    CC1101_FIFOTHR,  0x07,
    CC1101_PKTCTRL1, 0x00,
    CC1101_PKTCTRL0, 0x32, /* no packets: stay in receive */
    CC1101_FSCTRL1,  0x06, /* intermediate frequency 152 kHz */
    CC1101_MDMCFG4,  0xFD, /* channel filter 58 kHz */
    CC1101_MDMCFG3,  0x3B, /* 250 kBaud: the first level after a hop is ready sooner */
    CC1101_MDMCFG2,  0x00, /* 2-FSK, no sync word */
    CC1101_MDMCFG1,  0x00,
    CC1101_MDMCFG0,  0x00,
    CC1101_MCSM0,    0x08, /* the firmware calibrates at every tuning */
    CC1101_FOCCFG,   0x18,
    CC1101_AGCCTRL2, 0x03,
    CC1101_AGCCTRL1, 0x00,
    CC1101_AGCCTRL0, 0x92,
    CC1101_FREND1,   0xB6,
    CC1101_FREND0,   0x10,
    CC1101_FSCAL3,   0xEA,
    CC1101_FSCAL2,   0x2A,
    CC1101_FSCAL1,   0x00,
    CC1101_FSCAL0,   0x1F,
    CC1101_TEST2,    0x81, /* data sheet values for filters up to 325 kHz */
    CC1101_TEST1,    0x35,
    0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
};
/* clang-format on */

typedef struct {
    FuriMutex* lock; /* for everything the screen shows */
    FuriMessageQueue* keys;
    FuriSemaphore* usb_ready;
    int16_t level[MAX_CHANNELS]; /* half dBm */
    int16_t floor, peak;
    uint8_t band, shown, peak_at;
    bool all; /* one band after the other */
    char line[1024];
} App;

/* ---------- screen ---------- */
static void on_draw(Canvas* canvas, void* context) {
    App* app = context;
    char text[40];
    furi_mutex_acquire(app->lock, FuriWaitForever);
    const Band* b = &bands[app->band];
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_str(canvas, 0, 9, b->title);
    canvas_set_font(canvas, FontSecondary);
    if(app->all) canvas_draw_str_aligned(canvas, 127, 9, AlignRight, AlignBottom, "all");
    uint8_t width = app->shown > 60 ? 1 : 3;
    for(uint8_t i = 0; i < app->shown; i++) { /* 1 pixel is 1 dB, from 4 dB below the floor */
        int32_t h = (app->level[i] - app->floor) / 2 + 4;
        h = CLAMP(h, 40, 1);
        canvas_draw_box(canvas, 3 + i * width, 52 - h, width, h);
    }
    if(app->shown) {
        uint32_t khz = b->start_khz + app->peak_at * b->step_khz;
        snprintf(
            text,
            sizeof(text),
            "%lu.%03lu MHz %d dBm (%+d)",
            khz / 1000,
            khz % 1000,
            app->peak / 2,
            (app->peak - app->floor) / 2);
        canvas_draw_str(canvas, 0, 63, text);
    } else {
        canvas_draw_str(canvas, 0, 63, "Receive only. Listening...");
    }
    furi_mutex_release(app->lock);
}

static void on_input(InputEvent* event, void* context) {
    App* app = context;
    if(event->type == InputTypeShort) furi_message_queue_put(app->keys, &event->key, 0);
}

/* ---------- USB: JSON lines to the computer; what it says is dropped ---------- */
static void on_usb_done(void* context) {
    furi_semaphore_release(((App*)context)->usb_ready);
}

static CdcCallbacks usb_callbacks = {on_usb_done, NULL, NULL, NULL, NULL};

static void usb_line(App* app, size_t length) {
    uint8_t dropped[CDC_DATA_SZ];
    while(furi_hal_cdc_receive(0, dropped, sizeof(dropped)) > 0) {
    }
    for(size_t at = 0; at < length; at += USB_CHUNK) {
        if(!(furi_hal_cdc_get_ctrl_line_state(0) & CdcCtrlLineDTR)) { /* nobody listens */
            furi_semaphore_release(
                app->usb_ready); /* a packet that was cut off never reports back */
            return;
        }
        if(furi_semaphore_acquire(app->usb_ready, 100) != FuriStatusOk) return;
        furi_hal_cdc_send(0, (uint8_t*)app->line + at, MIN(length - at, (size_t)USB_CHUNK));
    }
}

/* ---------- radio ---------- */
static int16_t listen(uint32_t khz) {
    furi_hal_subghz_idle();
    furi_hal_subghz_set_frequency_and_path(khz * 1000);
    furi_hal_subghz_rx();
    furi_delay_us(600);
    int16_t best = INT16_MIN;
    for(uint8_t i = 0; i < 8; i++) { /* the highest of 8 levels in 4 ms */
        int16_t v = (int16_t)(furi_hal_subghz_get_rssi() * 2);
        best = MAX(best, v);
        furi_delay_us(500);
    }
    return best;
}

static int16_t median(const int16_t* v, uint8_t n) {
    for(uint8_t i = 0; i < n; i++) {
        uint8_t below = 0, same = 0;
        for(uint8_t k = 0; k < n; k++) {
            below += v[k] < v[i];
            same += v[k] == v[i];
        }
        if(below <= n / 2 && below + same > n / 2) return v[i];
    }
    return v[0];
}

/* one sweep. -> false when a key was pressed in the middle of it */
static bool sweep(App* app) {
    const Band* b = &bands[app->band];
    int16_t level[MAX_CHANNELS];
    uint8_t peak = 0;
    for(uint8_t i = 0; i < b->channels; i++) {
        if(furi_message_queue_get_count(app->keys)) return false;
        level[i] = listen(b->start_khz + i * b->step_khz);
        if(level[i] > level[peak]) peak = i;
        if(i % 8 == 0) furi_delay_ms(1); /* let the screen draw */
    }
    int n = snprintf(
        app->line,
        sizeof(app->line),
        "{\"lts\":1,\"band\":\"%s\",\"start_khz\":%lu,\"step_khz\":%lu,\"bw_khz\":58,\"half_dbm\":[",
        b->name,
        b->start_khz,
        b->step_khz);
    for(uint8_t i = 0; i < b->channels; i++) /* at most 6 characters each: 726 of 1024 */
        n += snprintf(app->line + n, sizeof(app->line) - n, i ? ",%d" : "%d", level[i]);
    n += snprintf(app->line + n, sizeof(app->line) - n, "]}\r\n");
    usb_line(app, n);
    furi_mutex_acquire(app->lock, FuriWaitForever);
    memcpy(app->level, level, sizeof(level[0]) * b->channels);
    app->shown = b->channels;
    app->peak_at = peak;
    app->peak = level[peak];
    app->floor = median(level, b->channels);
    furi_mutex_release(app->lock);
    return true;
}

static void show(App* app, uint8_t band) {
    furi_mutex_acquire(app->lock, FuriWaitForever);
    app->band = band;
    app->shown = 0;
    furi_mutex_release(app->lock);
}

int32_t listentospace_rx_app(void* unused) {
    UNUSED(unused);
    App* app = malloc(sizeof(App)); /* the firmware returns zeroed memory or stops */
    app->all = true;
    app->lock = furi_mutex_alloc(FuriMutexTypeNormal);
    app->keys = furi_message_queue_alloc(8, sizeof(InputKey));
    app->usb_ready = furi_semaphore_alloc(1, 1);

    Gui* gui = furi_record_open(RECORD_GUI);
    ViewPort* view = view_port_alloc();
    view_port_draw_callback_set(view, on_draw, app);
    view_port_input_callback_set(view, on_input, app);
    gui_add_view_port(gui, view, GuiLayerFullscreen);

    /* borrow the USB port from the command line */
    CliVcp* vcp = furi_record_open(RECORD_CLI_VCP);
    cli_vcp_disable(vcp);
    bool usb = furi_hal_usb_set_config(&usb_cdc_single, NULL);
    if(usb) furi_hal_cdc_set_callbacks(0, &usb_callbacks, app);

    furi_hal_power_suppress_charge_enter(); /* the charger makes noise */
    furi_hal_subghz_reset();
    furi_hal_subghz_load_custom_preset(receiver);

    const uint8_t count = COUNT_OF(bands);
    for(bool run = true; run;) {
        bool complete = sweep(app);
        view_port_update(view);
        InputKey key;
        while(run && furi_message_queue_get(app->keys, &key, 0) == FuriStatusOk) {
            if(key == InputKeyBack) run = false;
            if(key == InputKeyOk) app->all = !app->all;
            if(key == InputKeyLeft || key == InputKeyRight) {
                app->all = false;
                show(app, (app->band + (key == InputKeyRight ? 1 : count - 1)) % count);
            }
            complete = false;
        }
        if(complete && app->all) {
            furi_delay_ms(1000); /* time to look at it */
            if(!furi_message_queue_get_count(app->keys)) show(app, (app->band + 1) % count);
        }
    }

    furi_hal_subghz_idle();
    furi_hal_subghz_set_path(FuriHalSubGhzPathIsolate);
    furi_hal_subghz_sleep();
    furi_hal_power_suppress_charge_exit();

    if(usb) furi_hal_cdc_set_callbacks(0, NULL, NULL);
    furi_hal_usb_set_config(&usb_cdc_single, NULL);
    cli_vcp_enable(vcp);
    furi_record_close(RECORD_CLI_VCP);

    gui_remove_view_port(gui, view);
    view_port_free(view);
    furi_record_close(RECORD_GUI);
    furi_semaphore_free(app->usb_ready);
    furi_message_queue_free(app->keys);
    furi_mutex_free(app->lock);
    free(app);
    return 0;
}
