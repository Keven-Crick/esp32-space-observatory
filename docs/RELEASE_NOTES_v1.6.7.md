# v1.6.7: Clear cooling-pause notice, sensible ESP32-C6 temperature limit, and Step 6 heat guide

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Plain-English cooling pause notice on the live page:** when a board pauses for heat (`State: cooling`), the Receiver panel now shows a clear banner explaining that listening is paused, the current chip temperature, the temperature where it will resume, and what to do (airflow, shade, or `MAX_DIE_C` in `.env`), with zero layout change during normal operation.
- **Raised default ESP32-C6 pause limit from 53 °C to 65 °C:** the firmware's own hard thermal cutoff is 73 °C on both chips (`firmware/fs_ext.h`). Raising the host pause default from 53 °C to 65 °C keeps a safe margin below 73 °C while stopping ESP32-C6 stations in warm rooms from pausing indefinitely before calibrating.
- **First-station heat note:** added a short chip-temperature tip right inside Step 6 of `docs/FIRST_STATION.md` so new builders know immediately what `State: cooling` means.

## How to update
```bash
./scripts/update.sh
```
