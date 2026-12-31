# v1.6.22: Restart history, 144-bit docomo SIB1, decoder/UPER hardening, TV/kiosk/frame fixes, calibration/Windows & drive-test fixes

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Recent results survive restarts ([#31](https://github.com/Keven-Crick/esp32-space-observatory/pull/31) by `@asleugim`, [#32](https://github.com/Keven-Crick/esp32-space-observatory/pull/32) by `@uselessbusinessclown`):**
  - On startup, `Store.load()` reloads up to `8 MiB` from the tail of `data/live.jsonl` (and `live.jsonl.1` right after rotation) into memory and `Survey` without re-logging or sending old records to collectors or ListenToSpace.
  - Rejects `NaN`/non-finite/damaged lines, prevents an unterminated `.1` tail from swallowing line 1 of `live.jsonl`, filters stale bands/frequencies after region/satellite changes, and labels sweeps older than 10 minutes truthfully on `/kiosk` and rendered frames.
- **144-bit docomo SIB1 decoding + decoder & C library hardening ([#36](https://github.com/Keven-Crick/esp32-space-observatory/pull/36) by `@uselessbusinessclown`, 144-bit find by `@FlexGear_AI`):**
  - Added `144`-bit SIB1 transport blocks (`K = 168` with CRC-24A, used by NTT docomo `440-26` on `2132.5 MHz`) to blind PDSCH SIB1 tables in `decoders/c6_live_det.c` and `decoders/onchip/rx.c`, and updated Japan/Brazil docs (`docs/REGIONS.md`, `docs/UNIT_C6L.md`, `docs/FIRST_STATION.md`).
  - `c6_live_det.c` now uses the decoded MIB PHICH layout, retries remaining CCEs if a candidate block fails CRC, and uses 64-bit frame counters (safe on Windows `LLP64` and 32-bit ARM); `tower_sib1.c` bounds PDCCH search by available CCEs; `onchip/rx.c` eliminates signed-overflow/strict-aliasing UB and fixes Doppler-killed track events; `sib1_check.py` accepts `tdd-Config-v1130` on TDD cells; and `lib/esp32_cell_reader.c` rejects non-canonical/zero-length UPER fields and short NR entry overflows immediately.
- **`/tv`, `/kiosk`, polling, and photo-frame rendering fixes ([#32](https://github.com/Keven-Crick/esp32-space-observatory/pull/32), [#33](https://github.com/Keven-Crick/esp32-space-observatory/pull/33) by `@uselessbusinessclown`):**
  - `UI_REV` hashes all static assets so `/tv` and `/kiosk` auto-reload cleanly on updates; `app.js` bounds polling with timeouts and an in-flight guard.
  - `/tv` exits ceiling mode cleanly on view switch, preserves `show_bands`/`show_decodes` across 3-minute OLED pixel shifts, and adds a `roundRect` fallback for older Smart TVs.
  - `frame_render.py` fixes portrait/square `view=radar` row overflow, sub-threshold 1-bit e-ink bar shading, and explicit `fc_mhz: null` detections.
- **Calibration, USB disconnect, Windows UTF-8 BOM, attribution & sharing hardening ([#34](https://github.com/Keven-Crick/esp32-space-observatory/pull/34) by `@uselessbusinessclown`):**
  - `receiver.calibrate()` tracks probed offsets so a failed PSS peak cannot mask a real tower in the `±40 ppm` pass; USB disconnect `close()`/`unlink()` errors retry cleanly.
  - `settings.py` opens `.env` and `config.json` with `utf-8-sig` (Windows Notepad/PowerShell BOM) and handles tab-separated `#` comments; `attribution.py` rejects non-finite inputs; `member_sender.py` clears and prunes 4-hour reception blocks on opt-out and ignores non-finite band excess values.
- **Drive-test GPS, Windows `COM` ports, and cleanup fixes ([#35](https://github.com/Keven-Crick/esp32-space-observatory/pull/35) by `@uselessbusinessclown`):**
  - `scripts/drive_test.py` fixes POSIX FIFO deadlocks via non-blocking `select()`, recognizes Windows `COM<N>`/`\\.\COM<N>` ports, clears stale fixes on checksum-valid void NMEA sentences, falls back across `altMSL`/`alt`/`altHAE` when `gpsd` sends `altMSL: null`, cleans up failed GeoJSON `.tmp` files, and guarantees `ANT 0`/port release on exit; re-enabled missed-cell/burst-start GPS tests in `tests/test_drive_test.py`.
- **Operations, build & survey script hardening ([#32](https://github.com/Keven-Crick/esp32-space-observatory/pull/32), [#37](https://github.com/Keven-Crick/esp32-space-observatory/pull/37) by `@uselessbusinessclown`):**
  - `follow()` normalizes 32-character `+00:00` add-on timestamps; `survey.py`/`scripts/export_survey.py` order rotated logs oldest-first, support intermixed `--json` options on Python 3.11/3.12 (`parse_intermixed_args()`), and bridge out-of-order passes.
  - `firmware/build.sh` validates target and isolates `UART_CONSOLE=1` into `build-s3-uart`; `scripts/install-service.sh` blocks line-break/username injection, escapes systemd quotes/backslashes, detects versioned `python3.x`, and installs the unit atomically (`0644`); `scripts/update.sh` handles custom wrapper scripts and space-quoted paths; `scripts/check_board.py` aligns C6 thermal pause to `65 °C`; and `scripts/test_repo.sh`/`scripts/release.sh` validate CLI arguments and multiline tags.

## Tested scope
- Verified on Linux `x86_64` across all 9 repository Python suites (`check_decoders.py`, `test_network.py`, `test_attribution_cal.py`, `test_multiband_win_compat.py`, `test_band3.py`, `test_drive_test.py`, `test_live_path.py`, `test_au_preset.py`, `test_flipper.py`), `make -C lib test` and `make -C lib sanitize` (ASan + UBSan), `make -C decoders clean all`, `sh -n` on modified shell scripts, `node --check` on `app.js`/`kiosk.js`/`tv.js`, strict `SHA256SUMS`, `scripts/privacy_audit.py` (`0` hits), and transmit audit (`0` hits). Physical Smart TVs, live USB GPS dongles, live ESP32-C6 docomo/TDD air captures, and live `sudo systemctl` installs were not re-tested on our bench.

## How to update
```bash
./scripts/update.sh
```
On Windows, see [Updating on Windows](WINDOWS.md#4-updating-on-windows).
