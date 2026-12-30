# v1.6.18: Drive-test missed-cell distinction, burst-start GPS alignment, and Unit C6L GPIO3 safety note

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Distinguish missed/absent cells from live readings on the drive-test dashboard (`scripts/drive_test.py`, `docs/DRIVE_TEST.md`, `tests/test_drive_test.py`):** cells decoded on an earlier sweep are no longer shown as active live gauges after subsequent empty looks on their LO frequency. `/api/drive` now derives `present`, `current_snr_db_uncalibrated`, `last_snr_db_uncalibrated`, `last_seen_round`, and `missed_looks` from each LO's latest completed look (clearing `snr_db_uncalibrated` when absent), and the dashboard moves absent cells below live cells, marks them `ABSENT (HISTORY)` with `Not seen` and last-seen round/UTC, and suppresses the current signal gauge bar.
- **Align GPS fix with burst capture-start UTC (`scripts/drive_test.py`, `tests/test_drive_test.py`):** `run_drive_test()` now samples UTC and the freshest GPS fix together immediately before each `b.burst()` attempt and carries the retained adaptive-gain attempt's exact `(ts, gps)` pair into CSV, GeoJSON, and `/api/drive`.
- **Non-XIAO ESP32-C6 board safety note (`firmware/README.md`):** added an explicit warning that the prebuilt Seeed XIAO ESP32-C6 binary drives `GPIO3` and `GPIO14` as outputs for the XIAO's antenna switch, so owners of other C6 boards such as the **M5Stack Unit C6L** (where `GPIO3` is wired to the `PI4IOE5V6408` IO-expander interrupt line) should not flash the prebuilt XIAO file (thanks to `@Qpsk1234` for flagging this).

## Tested scope
- Verified on Linux `x86_64` with `SHA256SUMS`, `scripts/privacy_audit.py`, transmit audit, `tests/test_drive_test.py` (including missed-cell and moving-GPS regressions), and headless Chrome (`1440x900`, SwiftShader) checking live vs. `ABSENT (HISTORY)` rendering and suppressed gauge with zero console errors.

## How to update
```bash
./scripts/update.sh
```
