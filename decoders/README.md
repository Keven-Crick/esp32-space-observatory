# Decoders

C11 and Python, no SDR framework. `make` builds everything with gcc in a few seconds (clang on Linux does not work yet; on macOS take the gcc of Homebrew). `nr/nr_decode.py` and `siriusxm/sdars.py` need NumPy: `pip install -r requirements.txt` in `.venv`. All read the same recordings (`FSB1` snapshots, 16 MS/s, 4+4 bit, times in cycles of 160 MHz, samples as (I, -Q); from the ESP32-C6 or the ESP32-S3) and print one JSON object. **All arguments, every JSON field, the recording format and the negative controls: [docs/DECODERS.md](../docs/DECODERS.md).**

| Program | Reads | Up to |
|---|---|---|
| `c6_live_det` | Starlink Direct to Cell, LTE on 1992.5 MHz or a frequency you name, 5 MHz wide | PSS, SSS, MIB, DCI 1A, SIB1, SIB2, SIB3; Doppler, drift, delay. SIB1 in the format seen over the US, or as its control message says |
| `c6_band_det lte` | LTE cells on every 100 kHz raster position | MIB with 1, 2 or 4 antenna ports |
| `tower_sib1` | LTE towers of 10, 15, 20 MHz | SIB1: network, area code, cell number |
| `nr_sync` | 5G NR, 15 or 30 kHz | PSS, SSS, cell ID |
| `nr/nr_decode.py` | 5G NR | MIB (polar), control message, SIB1 (LDPC) |
| `c6_band_det ble` | Bluetooth LE advertising | packets with a valid CRC-24, counted by maker; addresses are never output |
| `siriusxm/sdars.py` | satellite radio carriers | symbol rate, QPSK, carrier offset, MER. Programmes are encrypted and not touched |
| `onchip/` | Starlink Direct to Cell | MIB and SIB1 with integers only, small enough for the C6 itself |

The C programs share `snapshots.h` (recording format, FFT) and `ltedec.c` (sequences and channel decoding of LTE); `lte_cells.h` finds the LTE cells for `c6_band_det` and `tower_sib1`.

Python helpers: `sched_sib1.py` (40 ms lock), `rrc.py` and `sib1_check.py` (ASN.1 of the LTE broadcasts), `bands.py` (panoramas), `sgp4_passes.py` and `spacecraft.py` (orbits).

```bash
make
./c6_live_det ../samples/d2c_1997.bin 2.5                     # 2.5: clock error of the board in ppm. A satellite frequency in MHz may follow
./tower_sib1 ../samples/lte_2140.bin 2140 2.5
./nr_sync ../samples/nr_2140.bin 2140 2.5 15 && python3 nr/nr_decode.py ../samples/nr_2140.bin 2141.05 15 123 --ppm 2.5
python3 siriusxm/sdars.py ../samples/sdars_2333.bin --ppm 2.5
./c6_band_det ble ../samples/ble_2404.bin 2404 37
```

## The 40 ms lock
SIB1 is on the air for 1 ms in every 20 ms. The USB link carries one snapshot of 1 ms every 36 ms, so a blind recording holds few complete ones. The receiver listens blindly for 4 s, finds the strongest cell, and has every later snapshot start exactly on subframe 5 of an even frame, corrected for Doppler and crystal error. Calculated gain in collected signal: 19 times, 12.8 dB. In the first seven live dwells all 1,680 locked snapshots held the complete SIB1.

## On the chip
`onchip/rx.c` is a complete receiver without floating point, heap, library or operating system: 21.7 KB of code, 22.7 KB of tables, 337 KB of state, 381 KB together. That fits the 512 KB of an ESP32-C6. Against the floating-point decoder on held-out live recordings: 38 of 38 MIBs and all 19 SIB1s it found were identical, but it found fewer SIB1s (19 of 54) because the C6 cannot store the past. With PSRAM (`-DRX_S3`) it is 42 of 54.
**Not flashed yet:** code size is from the real cross compiler, the speed (61 % of one core at 160 MHz) from a calibrated instruction model, not from silicon. The calling task needs a stack of at least 8 KB.

## Notes
- `nr_sync` turns SSS against PSS by the angle that the transmitter's carrier makes between symbols (3GPP TS 38.211, section 5.4). Without that, the cell ID is lost on off-raster frequencies; deploying the fix on a live window scanner raised the over-the-air 5G NR SSS cell-ID decode rate from 66.9 % (91 of 136) to 95.8 % (158 of 165).
- Bits come from CRCs, not from hope: a cell counts when a message passes its CRC, or when its synchronisation signals clearly beat all wrong ones. Negative controls are in `tests/check_decoders.py`.
- The code is dense: mathematics on long lines. It is small and has no dependencies, which was the aim.
