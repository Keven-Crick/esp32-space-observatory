# v1.6.9: Name LTE towers with repeatable nonzero SIB1 padding (#22)

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Name LTE towers whose SIB1 has nonzero trailing padding (`decoders/sib1_check.py`, `observatory/receiver.py`), thanks to @alheir (#22, #21):** when an LTE tower's SIB1 ends cleanly without an unread later extension (`clean_end`) but has nonzero trailing bytes, the receiver now names the tower once two separate recordings agree on the exact same `raw_hex` bytes. Zero-padded SIB1 messages still name on the first recording, while one-off, varying, or truncated-extension frames stay rejected.
- **Reflector guide cleanup (already on `main`):** `docs/window-reflector.md` now references the configured `MAX_DIE_C` pause limit (`65 °C` C6 / `68 °C` S3 default).

## How to update
```bash
./scripts/update.sh
```
