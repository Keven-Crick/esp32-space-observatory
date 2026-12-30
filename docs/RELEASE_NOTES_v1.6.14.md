# v1.6.14: Optional UART0 console build for ESP32-S3 USB-UART bridge boards (#25)

**No firmware update is needed for native-USB C6 or S3 boards.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

Thanks to `@christopherwoodall` for the clean PR and real-hardware testing on both a CH343-bridged ESP32-S3 and VLC for Android!

## What changed
- **Optional UART0 console + burst transport build for ESP32-S3 (`firmware/build.sh`, `firmware/sdkconfig.defaults.uart-console`, `firmware/README.md`, [#25](https://github.com/Keven-Crick/esp32-space-observatory/pull/25)):** boards without native USB (such as ESP32-S3 modules behind a CH343 or CH9102 USB-to-UART bridge) can now be built from source with `UART_CONSOLE=1 firmware/build.sh esp32s3`, routing both the console and ESP-SDR's burst protocol onto UART0 at 921600 baud (the rate `scripts/check_board.py` and `observatory/receiver.py` already use). Default builds without `UART_CONSOLE=1` (and with `UART_CONSOLE=0`) stay completely unchanged, and `scripts/firmware_tx_audit.py` still audits every built image.
- **Field compatibility notes (`docs/TV_STREAMING.md`, `firmware/README.md`):** documented the VLC for Android `?w=640&h=360` MJPEG stream option (staying below VLC for Android's ~123 KB multipart boundary scan window) and the upstream ESP-IDF bootloader quirk on XMC `0x70` (`RDID 0x207018`) 16 MB flash chips, both reported in [#25](https://github.com/Keven-Crick/esp32-space-observatory/pull/25).

## Tested scope
- Verified on Linux `x86_64` (`SHA256SUMS`, `scripts/privacy_audit.py`, transmit grep audit, `sh -n firmware/build.sh`, and `tests/test_network.py`). The `UART_CONSOLE=1` ESP32-S3 build was verified on physical hardware (S3 QFN56 rev v0.2 behind a CH343 bridge, 9/9 `check_board.py` PASS + live `server.py`) by `@christopherwoodall` in [#25](https://github.com/Keven-Crick/esp32-space-observatory/pull/25); not rebuilt with ESP-IDF locally in this release step.

## How to update
```bash
./scripts/update.sh
```
