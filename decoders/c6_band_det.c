/* c6_band_det.c: what else the ESP32-C6 hears besides the 1992.5 MHz satellites. Receive only, public broadcast signals only. Pure C, one thread.
 *   c6_band_det lte CAPTURE LO_MHZ PPM [WIDE]    terrestrial LTE cells on every 100 kHz raster position within 6.9 MHz of the tuning, up to the MIB: see lte_cells.h. No SIB1, so no network name. The clock error may be up to WIDE ppm (0.6, at most 2) away from PPM.
 *   c6_band_det ble CAPTURE LO_MHZ CH     Bluetooth LE advertising packets that pass CRC-24, counted by type. Maker and service numbers are counted; addresses and other contents are never stored or printed.
 * CAPTURE: FSB1 snapshots of observatory/receiver.py (16 MS/s, 16380 samples of 4 bits). One JSON object on stdout.
 * build: gcc -O3 -std=gnu11 -march=native -ffast-math -o c6_band_det c6_band_det.c ltedec.c -lm
 * Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only */
#define PROGRAM "c6_band_det"
#include "lte_cells.h"
static int nout;
static void cell(const found *o) {
    if ((!o->mibok && !o->syncok) || (o->mibok && o->m.h >> 3 > 5)) return;
    printf("%s{\"fc_mhz\":%.1f,\"pci\":%d,\"tier\":\"%s\",\"pss_sigma\":%.1f,\"sss_sigma\":%.1f,\"sss_next\":%.1f,\"crs_z\":[%.1f,%.1f,%.1f,%.1f],\"crs_wrong_id\":%.1f,\"snr_db\":%.1f,\"mib_sigma\":%.1f,\"mib_next\":%.1f,\"mib_wrong_id\":%.1f,\"looks\":%d,\"clock_ppm\":%.2f", nout++ ? "," : "", o->fc, o->id, o->mibok ? "MIB" : "SYNC", o->pss, o->sss, o->sss_next, o->crs[0], o->crs[1], o->crs[2], o->crs[3], o->crs_wrong, o->snr, o->m.s, o->m.next, o->mib_wrong, o->m.looks, o->ppm);
    if (o->mibok) printf(",\"ports\":%d,\"rb\":%d,\"bw_mhz\":%g,\"frame_number\":%d}", o->ports, RB[o->m.h >> 3], BW[o->m.h >> 3], o->m.sfn); else printf(",\"ports\":null,\"rb\":null,\"bw_mhz\":null,\"frame_number\":null}");
}

/* ---- Bluetooth LE advertising: 1 Mbit/s GFSK, access address 0x8E89BED6 ---- */
typedef struct { int id, n; } tally; static tally CO[64], SV[64]; static void add(tally *t, int id) { for (int i = 0; i < 64; i++) if (!t[i].n || t[i].id == id) { t[i].id = id; t[i].n++; return; } }
static void show(const char *name, const tally *t) { printf(",\"%s\":[", name); for (int i = 0; i < 64 && t[i].n; i++) printf("%s[\"%04X\",%d]", i ? "," : "", t[i].id, t[i].n); printf("]"); }
/* maker numbers (type 0xFF) and 16-bit service numbers (2, 3, 0x16) in the data behind the 6 address bytes; nothing else is looked at or kept */
static void makers(const uint8_t *p, int n) { for (int j = 0; j + 1 < n && p[j] && j + p[j] < n; j += 1 + p[j]) { const int k = p[j] - 1, t = p[j + 1]; const uint8_t *x = p + j + 2; if (t == 0xFF && k >= 2) add(CO, x[0] | x[1] << 8); else if (t == 0x16 && k >= 2) add(SV, x[0] | x[1] << 8); else if (t == 2 || t == 3) for (int i = 0; i + 1 < k; i += 2) add(SV, x[i] | x[i + 1] << 8); } }
static void ble(int lo, int ch) {
    static const int F[3] = {2402, 2426, 2480}; if (ch < 37 || ch > 39) die("channel 37 to 39"); const double w = -2 * M_PI * (F[ch - 37] - lo) / 16.0; int T[40], sync = 0, good = 0, ty[16] = {0}; for (int i = 0; i < 40; i++) T[i] = i < 8 ? (i & 1 ? 1 : -1) : (0x8E89BED6u >> (i - 8) & 1 ? 1 : -1); int st = 0; for (int i = 0; i < 40; i++) st += T[i];
    uint8_t wh[2100]; { int r[7] = {1}; for (int i = 0; i < 6; i++) r[i + 1] = ch >> (5 - i) & 1; for (int n = 0; n < 2100; n++) { const int x = r[6]; wh[n] = x; for (int i = 6; i; i--) r[i] = r[i - 1]; r[0] = x; r[4] ^= x; } }
    enum { NT = 33 }; float tap[NT]; { float s = 0; for (int i = 0; i < NT; i++) { const double x = (i - NT / 2) * 2 * M_PI * 0.7 / 16; tap[i] = (i == NT / 2 ? 1 : sin(x) / x) * (0.54 + 0.46 * cos(M_PI * (i - NT / 2) / (NT / 2 + 1))); s += tap[i]; } for (int i = 0; i < NT; i++) tap[i] /= s; }
    static cf z[NS], y[NS]; static float d[NS], e[NS]; for (int i = 0; i < S; i++) { samples(i, z); cf r = 1, s = cexp(I * w); for (int k = 0; k < NS; k++) { z[k] *= r; r *= s; if (!(k & 255)) r /= cabsf(r); } memset(y, 0, sizeof y); for (int k = NT / 2; k < NS - NT / 2; k++) { cf a = 0; for (int j = 0; j < NT; j++) a += z[k + j - NT / 2] * tap[j]; y[k] = a; }
        const int L = NS - 8; for (int k = 0; k < L; k++) d[k] = cargf(y[k + 8] * conjf(y[k])); for (int k = 4; k < L - 4; k++) { float a = 0; for (int j = -4; j < 4; j++) a += d[k + j]; e[k] = a / 8; }
        for (int k = 0; k + 56 * 16 < L; k++) { float c = 0, m = 0, q = 0; for (int j = 0; j < 40; j++) { const float v = e[k + 16 * j]; c += v * T[j]; m += v; q += v * v; } m /= 40; const float sd = sqrtf(fmaxf(q / 40 - m * m, 0.f) + 1e-9f); if ((c - m * st) / (40 * sd) < 0.8f) continue;
            int bi = k; float bc = -9; for (int g = k; g < k + 16 && g + 56 * 16 < L; g++) { float c1 = 0, m1 = 0, q1 = 0; for (int j = 0; j < 40; j++) { const float v = e[g + 16 * j]; c1 += v * T[j]; m1 += v; q1 += v * v; } m1 /= 40; const float x = (c1 - m1 * st) / (40 * sqrtf(fmaxf(q1 / 40 - m1 * m1, 0.f) + 1e-9f)); if (x > bc) bc = x, bi = g, m = m1; }
            sync++; int len = 0, tp = 0, ok = 0; for (int o = -3; o <= 3 && !ok; o++) { const int b0 = bi + o + 640; if (b0 < 0) continue;
#define BIT(n) ((e[b0 + 16 * (n)] > m) ^ wh[n])
                if (b0 + 16 * 16 >= L) break; len = 0; tp = 0; for (int j = 0; j < 8; j++) len |= BIT(8 + j) << j; for (int j = 0; j < 4; j++) tp |= BIT(j) << j; const int n = 16 + 8 * len; if (len < 6 || b0 + 16 * (n + 24) >= L) continue; uint32_t c2 = 0x555555, rx = 0; for (int j = 0; j < n; j++) { const int f = (c2 >> 23 & 1) ^ BIT(j); c2 = (c2 << 1 & 0xffffff) ^ (f ? 0x65B : 0); } for (int j = 0; j < 24; j++) rx = rx << 1 | BIT(n + j); ok = rx == c2; if (ok && len > 6 && (tp == 0 || tp == 2 || tp == 4 || tp == 6)) { uint8_t a[256]; for (int i = 6; i < len; i++) { a[i - 6] = 0; for (int j = 0; j < 8; j++) a[i - 6] |= BIT(16 + 8 * i + j) << j; } makers(a, len - 6); } }
            if (ok) { good++; ty[tp]++; k = bi + 16 * (64 + 8 * len); } else k = bi + 640; } }
    static const char *NM[8] = {"ADV_IND", "ADV_DIRECT_IND", "ADV_NONCONN_IND", "SCAN_REQ", "SCAN_RSP", "CONNECT_IND", "ADV_SCAN_IND", "ADV_EXT_IND"}; printf("{\"mode\":\"ble\",\"channel\":%d,\"rf_mhz\":%d,\"gain\":%d,\"snapshots\":%d,\"listen_ms\":%.1f,\"span_s\":%.2f,\"sync\":%d,\"crc_ok\":%d,\"types\":{", ch, F[ch - 37], gain, S, S * NS / 16e3, us[S - 1] * 1e-6, sync, good); for (int i = 0, c = 0; i < 8; i++) if (ty[i]) printf("%s\"%s\":%d", c++ ? "," : "", NM[i], ty[i]); printf("}"); show("companies", CO); show("services", SV); printf("}\n");
}
int main(int c, char **v) { if (c != 5 && (c != 6 || strcmp(v[1], "lte"))) die("usage: c6_band_det lte CAPTURE LO_MHZ PPM [WIDE] | ble CAPTURE LO_MHZ CHANNEL"); const double wide = c > 5 ? atof(v[5]) : 0.6; if (!(wide >= 0 && wide <= 2)) die("WIDE: 0 to 2"); const int lo = atoi(v[3]); load(v[2], lo); if (!strcmp(v[1], "lte")) { const int n = lte("lte", lo, atof(v[4]), wide, 9, cell); printf("],\"candidates\":%d}\n", n); } else if (!strcmp(v[1], "ble")) ble(lo, atoi(v[4])); else die("mode"); return 0; }
