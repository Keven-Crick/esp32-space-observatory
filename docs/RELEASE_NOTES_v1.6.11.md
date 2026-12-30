# v1.6.11: Decode LTE towers that support LTE-M (#23)

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Decode LTE-M (eMTC) LTE towers (`decoders/lte_cells.h`), thanks to @400msstack (#23):** the terrestrial MIB search used by `c6_band_det`, `tower_sib1` and the live receiver previously assumed the last 10 bits of the MIB were always 0. Towers supporting LTE-M set the Release 13 `schedulingInfoSIB1-BR-r13` (5 bits) and Release 15 `systemInfoUnchanged-BR-r15` (1 bit) fields, causing them to be missed or misread. `mib()` now searches all 64 combinations of those 6 bits via a 64-point Walsh-Hadamard transform, and `identify()` skips weak SSS candidates early unless `FORCE` or `DBG` is set.
- **Regression tests (`samples/make_samples.py`, `tests/check_decoders.py`):** added an optional `mib_br` parameter to the synthetic LTE generator plus positive and negative-control checks for Rel-13/15 LTE-M MIB and SIB1 decoding.
- **Documentation updates (already on `main` since v1.6.10):** added Brazilian Band 3 and 2687.5 MHz field reports, aligned outside-US public sharing guidance, and updated `README.md` with ESP32-S3 1992.5 MHz retrospective orbital attribution results.

## How to update
```bash
./scripts/update.sh
```
