# make            all decoders, tuned for this computer
# make NATIVE=    portable build
CC ?= gcc
NATIVE ?= -march=native
# all warnings but two about style: short statements share a line here
WARN = -Wall -Wno-misleading-indentation -Wno-missing-braces
CFLAGS ?= -O3 -std=gnu11 $(NATIVE) -ffast-math $(WARN)
all: c6_live_det c6_band_det nr_sync tower_sib1 nr/polar_scl.so onchip/rx_host onchip/rx_host_ring
c6_live_det c6_band_det tower_sib1: %: %.c ltedec.c ltedec.h lte_cells.h snapshots.h
	$(CC) $(CFLAGS) -o $@ $(filter %.c,$^) -lm
nr_sync: nr_sync.c snapshots.h
	$(CC) $(CFLAGS) -o $@ $< -lm
nr/polar_scl.so: nr/polar_scl.c
	$(CC) -O3 -std=gnu11 $(WARN) -shared -fPIC -o $@ $< -lm
# the on-chip receiver on a computer: the ESP32-C6 memory layout, and the larger one for chips with PSRAM
onchip/rx_host: onchip/host.c onchip/rx.c onchip/rx.h onchip/rx_tab.h
	$(CC) -O2 -std=c11 -fno-strict-aliasing $(WARN) -o $@ onchip/host.c onchip/rx.c
onchip/rx_host_ring: onchip/host.c onchip/rx.c onchip/rx.h onchip/rx_tab.h
	$(CC) -O2 -std=c11 -fno-strict-aliasing $(WARN) -DRX_S3 -o $@ onchip/host.c onchip/rx.c
clean:
	rm -f c6_live_det c6_band_det nr_sync tower_sib1 nr/polar_scl.so onchip/rx_host onchip/rx_host_ring
.PHONY: all clean
