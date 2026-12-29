# v1.6.8: Exact fractional MAX_DIE_C in the cooling banner and synced 65 °C docs

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Exact fractional cooling threshold on the live page:** if `MAX_DIE_C` is set to a fractional temperature such as `64.5`, the cooling-pause banner now shows `64.5 °C` instead of rounding to a whole degree, matching the Receiver panel facts.
- **Synced `.env.example` and `firmware/README.md`:** updated the remaining two ESP32-C6 default pause temperature notes from `53` to `65 °C`.

## How to update
```bash
./scripts/update.sh
```
