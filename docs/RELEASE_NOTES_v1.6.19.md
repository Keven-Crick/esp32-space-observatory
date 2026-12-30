# v1.6.19: Multi-band satellite rotation (`SAT_FREQS_MHZ`), opt-in Unit C6L firmware build (`NO_RF_SWITCH=1`), and experimental Windows host support

Huge thanks to `@Qpsk1234` (`qpsk1234` on GitHub) for contributing the M5Stack Unit C6L adaptation, Japan multi-carrier satellite rotation, and native Windows PowerShell support! His four original commits are preserved in the git history alongside pre-merge testing and hardening fixes.

**No firmware update is needed for Seeed XIAO ESP32-C6 or ESP32-S3.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Multi-frequency satellite rotation (`SAT_FREQS_MHZ`, `observatory/settings.py`, `receiver.py`, `survey.py`, `docs/REGIONS.md`):**
  - Set `SAT_FREQS_MHZ=2112.5,2132.5,2167.5` (or pass a comma-separated list in `SAT_FREQ_MHZ`) to rotate through multiple Direct to Cell downlink frequencies in time division, rotating the starting frequency each round, recording exact per-detection `fc_mhz`, excluding all configured satellite frequencies from LTE clock calibration, and skipping locked re-capture in multi-band mode when the blind pass already decoded SIB1.
  - Japan scope note: KDDI `2112.5 MHz` (`440-55`) was confirmed locally by `@Qpsk1234`; docomo `2132.5 MHz` (`440-26`) and SoftBank `2167.5 MHz` (`440-25`) remain unconfirmed.
- **Opt-in switchless ESP32-C6 firmware build for M5Stack Unit C6L (`NO_RF_SWITCH=1 firmware/build.sh`, `firmware/fs_ext.h`, `docs/UNIT_C6L.md`, `firmware/README.md`):**
  - Default `firmware/build.sh` keeps `FS_SWITCH=1` for the Seeed XIAO ESP32-C6 (`GPIO3`/`GPIO14` antenna switch untouched).
  - Building with `NO_RF_SWITCH=1 firmware/build.sh` sets `FS_NO_RF_SWITCH=1` (`FS_SWITCH=0`, `has_rf_switch=0`, `ANT 0` accepted, `ANT 1`/`ANT 2` refused, `GPIO3`/`GPIO14` never touched) so fixed-antenna boards like the **M5Stack Unit C6L** (where `GPIO3` is the `PI4IOE5V6408` IO-expander interrupt line) can build safely from source. Do not flash the prebuilt XIAO C6 binary onto a Unit C6L.
- **Experimental native Windows (PowerShell + MinGW-w64) host support (`observatory/receiver.py`, `observatory/member_sender.py`, `scripts/drive_test.py`, `decoders/nr/nrmib.py`, `decoders/win_compat.h`, `docs/WINDOWS.md`):**
  - Uses `.exe` decoder binaries and `polar_scl.dll` on `win32`, adds `decoders/win_compat.h` for MinGW-w64 `CMPLXF`, writes station credentials in binary LF mode (`O_BINARY`), preserves strict POSIX checks (`O_NOFOLLOW`, `O_NONBLOCK`, `st_uid`, `0600`/`0700`, `os.pwrite`) on Linux/macOS, and adds explicit fail-closed refusal of symlinks, NTFS directory junctions, and Windows reparse points (`FILE_ATTRIBUTE_REPARSE_POINT`) on Windows alongside a 67-byte CRLF trailing-junk fix.
  - Honest scope: `@Qpsk1234` built the MinGW-w64 decoders and ran live on his Windows PC with a Unit C6L; our pre-merge suite verified Linux native paths, C11 `-include win_compat.h` compilation, and mocked `win32` Python security paths, and has **not yet been re-run on a fresh physical Windows PC**.

## Tested scope
- Verified on Linux `x86_64` with `scripts/test_repo.sh` (`ALL 17 STEPS PASS`, `587` checks), `tests/test_multiband_win_compat.py` (`60/60` PASS including real POSIX PTY 3-band rotation, switchless C6 `has_rf_switch=0`, and Linux + mocked-`win32` `member_sender.py` security tests), `6/6` `firmware/fs_ext.h` preprocessor/syntax variants (`-Wall -Wextra -Werror`), independent credential security review, `scripts/privacy_audit.py` (`0` hits), transmit audit (`0` hits), and strict `SHA256SUMS`.

## How to update
```bash
./scripts/update.sh
```
