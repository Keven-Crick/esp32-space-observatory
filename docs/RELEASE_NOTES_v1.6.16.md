# v1.6.16: Fit default 720p `/api/stream.mjpeg` frames inside VLC for Android's 122,880 B scan cap (#26)

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

Thanks to `@christopherwoodall` (`@TelepathicPug` on X, [#26](https://github.com/Keven-Crick/esp32-space-observatory/issues/26)) for testing the live MJPEG stream on a Sony Bravia TV, isolating VLC's 122,880 B scan limit, and confirming that `1280x720` at quality 70 (98,874 B live) locks on cleanly!

## What changed
- **Default 720p `/api/stream.mjpeg` fits inside VLC for Android's boundary scan window (`observatory/frame_render.py`, `observatory/server.py`, `tests/test_network.py`):** VLC for Android's `libvlc` multipart demuxer gives up scanning for the next frame boundary at `122,880 B` (~120 KiB), whereas `v1.6.12` to `v1.6.15` encoded default `1280x720` stream frames at JPEG quality `85` (~127 to 153 KB). `/api/stream.mjpeg` now encodes at JPEG quality `70` (typically ~80 to 113 KB even with 80 overhead satellites; 98,874 B measured live by `@christopherwoodall` on a Sony Bravia with VLC for Android 3.7.2) with an automatic quality-`55` step-down backstop if any `<= 1280x720` stream frame exceeds `115,000 B`, keeping full `1280x720` resolution and zero User-Agent sniffing while leaving single `/api/frame.jpg` stills at quality `85`.
- **Documentation (`docs/TV_STREAMING.md`):** recorded `@christopherwoodall` (`@TelepathicPug`)'s Sony Bravia VLC for Android test ([#26](https://github.com/Keven-Crick/esp32-space-observatory/issues/26)) and updated the VLC for Android guidance.

## Tested scope
- Verified locally on Linux `x86_64` with `SHA256SUMS`, `scripts/privacy_audit.py`, transmit audit, `tests/test_network.py` (asserting default `1280x720` MJPEG frames stay `< 118,000 B`), and `ffprobe`/`ffmpeg` live decoding. Default `1280x720` at quality `70` was confirmed locking on cleanly on a Sony Bravia Android 10 TV with VLC for Android 3.7.2 (`98,874 B` live) by `@christopherwoodall` in [#26](https://github.com/Keven-Crick/esp32-space-observatory/issues/26); the packaged `v1.6.16` release itself has not yet been re-tested on that TV.

## How to update
```bash
./scripts/update.sh
```
