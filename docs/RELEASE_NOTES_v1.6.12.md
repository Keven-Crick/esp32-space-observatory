# v1.6.12: Living-Room TV Mode (`/tv`) and Live MJPEG Video Stream

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

Thanks to `@TelepathicPug` for suggesting TV streaming alongside the photo-frame mode!

## What changed
- **10-foot living-room TV page (`/tv`, `observatory/static/tv.html`, `observatory/static/tv.js`):** a dedicated additive 16:9 widescreen dashboard designed for 1080p and 4K televisions on your home network (`--host 0.0.0.0`), leaving the main `/` and `/kiosk` pages untouched. Includes pure black `#000000` OLED canvas, a 3.5% TV overscan safe margin, a gentle 4-pixel burn-in shift every 3 minutes, four TV-remote / keyboard views (`Wall` with Sky Dome + live Spectrum/Waterfall + KPIs/Decodes, full-screen `Sky`, full-screen `Spectrum`, and large-print `Decodes`), and the same living-room privacy rules as `/kiosk` (no coordinates, cell numbers, area codes, serial ports or station keys).
- **Zero-dependency HD JPEG and live MJPEG streaming (`observatory/frame_render.py`, `observatory/server.py`):** added `1280x720` and `1920x1080` frame presets, a built-in baseline JPEG encoder (`/api/frame.jpg`, pure Python stdlib with optional NumPy acceleration), and a bounded-concurrency live MJPEG stream (`/api/stream.mjpeg`, default `1280x720` every `5 s`, max 4 simultaneous streams with `503` backpressure) for VLC, Kodi, Apple TV, Fire TV, Android TV, and Home Assistant.
- **TV guide and tests (`docs/TV_STREAMING.md`, `README.md`, `docs/PHOTO_FRAME.md`, `tests/test_network.py`):** added setup instructions for Smart TV browsers, AirPlay/Chromecast, VLC/Kodi/Home Assistant, and Raspberry Pi HDMI kiosks, plus regression tests for `/tv`, `/api/frame.jpg` (NumPy and stdlib paths), and `/api/stream.mjpeg` concurrency and Host/CORS isolation.
- **Documentation updates (already on `main` since v1.6.11):** recorded Brazil `2687.5 MHz` (`724-35`) independent `v1.6.11` picture reports, Sydney `#20` orbital visibility consistency and `+/-2 kHz` calibrated beam pre-compensation follow-ups, and Japan `#23` `v1.6.11` LTE-M HackRF confirmation in `docs/REGIONS.md`.

## Tested scope
- Verified locally with `--demo`, `scripts/test_repo.sh`, `ffprobe`/`ffmpeg` decoding of `/api/frame.jpg` and `/api/stream.mjpeg`, and headless Chromium at `1920x1080`. Not tested on physical Smart TV browsers, Apple AirPlay, Google Chromecast, or physical VLC/Kodi/Home Assistant clients.

## How to update
```bash
./scripts/update.sh
```
