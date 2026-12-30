# v1.6.20: Wider ESP32-C6 crystal calibration (`±40 ppm`), `100 kHz` raster-image rejection, adaptive tower gain, and empty-look lockout recovery

Huge thanks to `@asleugim` for the careful field measurements on a generic `ESP32-C6FH4`, for catching and correcting the `-31 ppm` vs. `+23 ppm` `100 kHz` channel-raster alias, and for contributing the fix and full regression suite in [#29](https://github.com/Keven-Crick/esp32-space-observatory/pull/29) (fixing [#24](https://github.com/Keven-Crick/esp32-space-observatory/issues/24))!

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Wider crystal search on ESP32-C6 (`±12 ppm` inner ring, widening to `±40 ppm` when needed, `observatory/receiver.py`):** ordinary tight crystals still calibrate fast inside `±12 ppm`, while boards further off (such as `@asleugim`'s `-31 ppm` C6FH4) automatically widen to `±40 ppm` on the same recording.
- **100 kHz channel-raster image discrimination (`observatory/receiver.py`, `docs/RF_TECHNIQUES.md`):** once a candidate MIB decodes, `calibrate()` also checks `±100 kHz / fc_mhz` (when within `±40 ppm`) and keeps the strongest MIB so a weaker `+100 kHz` raster image sitting closer to `0 ppm` cannot beat the true crystal error.
- **Adaptive tower gain step-down (`observatory/receiver.py`):** tower recordings still start at gain `75`, and only when median clipped I/Q values exceed `0.02` per sample do quick 12-snapshot probes at `60`, `45`, and `30` pick the first non-clipping (or least-clipping) gain and re-record. Satellite dwells remain at gain `75`.
- **Empty-look lockout recovery (`CAL_BLANK = 6`):** after six consecutive normal tower looks without a decoded MIB, `receiver.py` triggers a local `±4 ppm` re-search around the last `clock_ppm` before widening.
- **Docs & tests (`README.md`, `docs/RF_TECHNIQUES.md`, `CHANGELOG.md`, `docs/UNIT_C6L.md`, `docs/FIRST_STATION.md`, `docs/WINDOWS.md`, `tests/test_attribution_cal.py`, `tests/test_live_path.py`, `tests/synthetic_board.py`):** added synthetic clipping, raster-image, wide-crystal, and blank-look regression tests and bundled the recent `docs/` clarifications (`e107f60`).

## Tested scope
- Verified on Linux `x86_64` with `SHA256SUMS`, `scripts/privacy_audit.py`, transmit audit (`0` hits), `test_attribution_cal.py`, `test_live_path.py` (including real PTY `loud()` overloading-tower capture), `test_band3.py`, `test_au_preset.py`, `test_network.py`, `test_drive_test.py`, and `test_multiband_win_compat.py` (all PASS). Real-board crystal discovery (`-30.4` to `-30.9 ppm`) and gain step-down were reported by `@asleugim` on one generic `ESP32-C6FH4`; the six-empty-look recovery path has been verified synthetically so far.

## How to update
```bash
./scripts/update.sh
```
