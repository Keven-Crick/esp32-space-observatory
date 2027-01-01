/* host.c: runs the receiver on an archived capture, on the build computer. usage: rx_host CAPTURE PPM [shuffle seed]; one JSON line per event */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "rx.h"
static uint8_t *raw; static int64_t *T; static int S; static rx R;
static const uint8_t *fetch(rx *r, int32_t i, int64_t *t) { (void)r; *t = T[i]; return raw + (size_t)i * NRAW; }
static void event(rx *r, const rx_event *e) {
    static const char *N[5] = {"", "cell", "mib", "sib1", "lost"}; static const int RB[6] = {6, 15, 25, 50, 75, 100}; printf("{\"ev\":\"%s\",\"at\":%.2f,\"idx\":%d,\"pci\":%d,\"z\":%.1f,\"doppler\":%.0f,\"frame_t\":%.6f", N[e->type], (double)(T[r->idx] - T[0]) / 7864.32e6, r->idx, e->pci, e->z16 / 16.0, e->f16 / 16.0, (double)(e->t + ((e->tau - e->t) % 78643200 + 78643200 + 39321600) % 78643200 - 39321600) / 7864.32e6);
    if (e->type >= 2) printf(",\"sfn\":%d,\"rb\":%d,\"ports\":%d,\"phich\":%d,\"n\":%d,\"ml\":%d", e->sfn, RB[e->rb], e->ports, e->phich, e->n, e->ml); if (e->type == 3) { printf(",\"rb_start\":%d,\"tbs\":%d,\"hex\":\"", e->start, 8 * e->tbs); for (int i = 0; i < e->tbs; i++) printf("%02x", e->msg[i]); printf("\""); } printf("}\n"); }
static uint32_t crc32(const uint8_t *p, size_t n) {
    static uint32_t t[256];
    if (!t[1]) for (uint32_t i = 0; i < 256; i++) { uint32_t c = i; for (int k = 0; k < 8; k++) c = (c >> 1) ^ ((c & 1u) ? 0xEDB88320u : 0u); t[i] = c; }
    uint32_t c = ~0u; while (n--) c = (c >> 8) ^ t[(c ^ *p++) & 255u]; return ~c;
}
int main(int c, char **v) {
    if (c < 3) return 2; FILE *f = fopen(v[1], "rb"); if (!f) return 2; const int32_t ppb = (int32_t)(atof(v[2]) * 1000); raw = malloc((size_t)1000 * NRAW); T = malloc(1000 * sizeof *T); if (!raw || !T) { fclose(f); free(raw); free(T); return 2; } static uint8_t b[1 << 17]; uint8_t h[5]; uint32_t n; uint64_t t; uint16_t mhz, ns; if (c > 3) srand((unsigned)atoi(v[3]));
    while (S < 1000 && fread(h, 1, 5, f) == 5) { memcpy(&n, h + 1, 4); if (n > sizeof b || fread(b, 1, n, f) != n) break; if (h[0] != 'F' || n < 8 + 52 + 4) continue; uint32_t mag, pay, want; memcpy(&mag, b + 8, 4); memcpy(&pay, b + 8 + 48, 4); if (mag != 0x31425346u || (uint64_t)8 + 52 + pay + 4 != n) continue; memcpy(&want, b + 8 + 52 + pay, 4); if (crc32(b + 8, 52 + pay) != want) continue; memcpy(&t, b + 8 + 8, 8); memcpy(&ns, b + 8 + 32, 2); memcpy(&mhz, b + 8 + 34, 2); if (mhz != 1997 || ns != NRAW || pay != NRAW || b[8 + 36] != 6 || b[8 + 37] != 4) continue; if (c > 3) t += (uint64_t)(rand() % 1600000); memcpy(raw + (size_t)S * NRAW, b + 8 + 52, NRAW); T[S++] = rx_time(t, ppb); }
    fclose(f);
    const double res = 1992.5e6 / (1 + ppb * 1e-9) - 1997e6 + 4.5e6; R.fetch = fetch; R.event = event; rx_init(&R, (int32_t)(res * 16)); for (int i = 0; i < S; i++) rx_step(&R, i);
    fprintf(stderr, "snapshots %d, state %zu bytes\n", S, sizeof R); free(raw); free(T); return 0;
}
