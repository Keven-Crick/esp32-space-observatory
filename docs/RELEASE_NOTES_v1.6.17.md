# v1.6.17: Local-only cell-tower drive-test CLI & live dashboard (`scripts/drive_test.py`)

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

Thanks to `@Maticated` for suggesting a moving-car cell-tower drive-test mode and live dashboard, and to `@christopherwoodall` (`#27`, `#28`) for the XMC `0x70` flash troubleshooting guide and upstream `espressif/esp-idf#19822` report!

## What changed
- **Standalone local-only, receive-only cell-tower drive-test CLI (`scripts/drive_test.py`, `docs/DRIVE_TEST.md`, `tests/test_drive_test.py`, `README.md`):**
  - Rapidly sweeps user-selected mid-band LTE/5G frequencies (`--freqs`, validated against chip tuning range: `1777 to 2929 MHz` on C6, `1830 to 2799 MHz` on S3; no low-band `< 1.78 GHz`) with automatic gain step-down (`75 -> 60 -> 45 -> 30`) when nearby towers clip `> 2%` of ADC samples.
  - Optional **live local moving-car dashboard (`--serve [PORT]`, default `127.0.0.1:8090`):** dark-mode read-only page showing live per-cell frequency, PCI, PLMN/TAC/eNB, relative-SNR meter bar, rolling SNR sparkline, gain/clip %, and GPS fix/speed, with strict CSP (zero `unsafe-inline`), Host-header `421` check, `RX ONLY` and `LOCAL ONLY` badges, and an explicit banner noting relative uncalibrated SNR (not a calibrated dBm / RSRP RF power meter). Leaves `observatory/server.py` and all main `/` / `/kiosk` / `/tv` files untouched.
  - Optional local GPS tagging via `--gpsd` (`127.0.0.1:2947` JSON `TPV`, pure stdlib) or checksum-verified NMEA 0183 (`--nmea`), writing private `0600` (`O_NOFOLLOW`) CSV (formula-injection safe, `snr_db_uncalibrated`) and atomic `0600` GeoJSON for QGIS/spreadsheets. Never uploads to ListenToSpace or any network service, and runs `TXAUDIT` at connect and between looks (halting fail-closed on any violation).
- **XMC `0x70` flash boot-loop troubleshooting & interim patch (already merged in [#28](https://github.com/Keven-Crick/esp32-space-observatory/pull/28)):** added a dedicated row in `firmware/README.md` linking `espressif/esp-idf#19822` plus opt-in `firmware/bootloader-xmc-0x70.patch`.

## Tested scope
- Verified on Linux `x86_64` against `tests/synthetic_board.py` over real POSIX PTYs (ESP32-C6 + mock `gpsd` + `--serve 0` live HTTP/CSP/Host-421 checks; ESP32-S3 EU Band 3 + `--nmea` + `--no-gps`; `31/31` assertions PASS), `scripts/privacy_audit.py` (`0` hits), and transmit audit (`0` hits). Not yet tested on a real car drive, physical ESP32 board, or physical GPS receiver.

## How to update
```bash
./scripts/update.sh
```
