# The sky on your TV: living-room screen and live video stream

You can put the observatory on a living-room TV in your home network, either as a full-screen 10-foot page or as a live video stream for media players.

| Address | What it is | For |
|---|---|---|
| `/tv` | a 10-foot living-room page with remote controls | Smart TV browser, AirPlay or Chromecast tab, Raspberry Pi behind the TV |
| `/api/stream.mjpeg` | a live MJPEG video stream (default 1280 x 720, every 5 s) | VLC, Kodi, Home Assistant, anything that plays an HTTP MJPEG stream |
| `/api/frame.jpg` | one finished JPEG picture (up to 1920 x 1080) | TVs, photo apps and Home Assistant cameras that prefer JPEG |
| `/api/frame.png` | the same picture as lossless PNG | crisp screenshots, Home Assistant still camera, e-ink frames ([docs/PHOTO_FRAME.md](PHOTO_FRAME.md)) |

The server draws the pictures and encodes the JPEG stream itself with plain Python (NumPy speeds up JPEG encoding if installed, and is not required). Nothing extra to install, and no cloud service is involved.

## Start
Start the observatory so other devices in your home network can reach it:

```bash
.venv/bin/python3 observatory/server.py --host 0.0.0.0   # your receiver
python3 observatory/server.py --demo --host 0.0.0.0      # or the demo, without a board
```

Replace `ADDRESS` below with the local IP address or `.local` name of the computer running the observatory (printed when the server starts).

## 1. Smart TV browser
Open `http://ADDRESS:8080/tv` in your TV's web browser.

The page is built for 1080p and 4K televisions read from across the room: pure black OLED background, a 3.5% overscan safe margin around all four edges, and a gentle 4-pixel shift every 3 minutes to protect OLED panels from static burn-in. The mouse cursor hides after 3 seconds.

### TV remote and keyboard controls
| Key | Action |
|---|---|
| `Left` / `Right` (or `1` to `4`) | switch view: `Wall` (sky dome, live spectrum + waterfall, KPIs and decodes), `Sky` (full-screen radar dome), `Spectrum` (full-screen spectrum + waterfall), `Decodes` (large passes and decoded signals wall) |
| `Up` / `Down` | switch the spectrum band (`Auto` cycles swept bands; any specific band stays pinned) |
| `Enter` / `Space` / `F` (or click) | toggle fullscreen (and request Screen Wake Lock when the browser allows it) |
| `C` | toggle ceiling projection mode (east on the left, sky only) |
| `H` or `?` | show the remote-control help overlay |

You can also open a specific view directly with `?view=wall`, `?view=sky`, `?view=spectrum` or `?view=decodes`, and pin a band with `?band=2400-2484`.

### Ceiling projection
Open `http://ADDRESS:8080/tv?view=sky&ceiling=1` (or press `C` from any TV view) to project the live sky onto a bedroom ceiling (idea from `@kedlinco`). Point the top of the projected picture north: east is mirrored to the left so satellites cross the ceiling in the same direction as the real sky above you, and all tabs, counters, lists and footers are hidden against a pure black background. Station title, refresh pace and band/decode visibility follow the settings of **Photo frames and kiosk screens** on the main page, under **Station** (while keeping `/tv` on its pure-black living-room palette by default).

## 2. AirPlay or Chromecast from a phone or laptop
Open `http://ADDRESS:8080/tv` in a browser on your phone or laptop on the same home Wi-Fi:

- **Apple TV / AirPlay TV:** mirror your screen or browser window via AirPlay, then press `F` or click for fullscreen.
- **Chromecast / Google TV:** in Chrome, open the menu, choose **Cast, save, and share -> Cast**, pick your TV, and press `F` for fullscreen.

## 3. VLC, Kodi or Home Assistant (live MJPEG stream)
Point any player that opens an HTTP network stream at:

```text
http://ADDRESS:8080/api/stream.mjpeg
```

- **VLC:** *Media -> Open Network Stream* (or *File -> Open Network* on macOS) and paste `http://ADDRESS:8080/api/stream.mjpeg`. For full 1080p: `http://ADDRESS:8080/api/stream.mjpeg?preset=1920x1080&interval=5`.
- **VLC for Android:** @christopherwoodall (`@TelepathicPug` on X, [#25](https://github.com/Keven-Crick/esp32-space-observatory/pull/25), [#26](https://github.com/Keven-Crick/esp32-space-observatory/issues/26)) measured that VLC for Android's multipart boundary scanner stops at 122,880 bytes (~120 KiB) per frame, and confirmed on a Sony Bravia Android 10 TV (VLC 3.7.2) that default `1280x720` at JPEG quality 70 (~98.9 KB live) locks on cleanly. From `v1.6.16` on, `/api/stream.mjpeg` encodes at JPEG quality 70 (automatically stepping down to 55 on dense skies so default 720p frames stay under 115 KB while single `/api/frame.jpg` stills stay at quality 85). Explicit `1920x1080` streams still exceed VLC for Android's limit; `http://ADDRESS:8080/api/stream.mjpeg?w=640&h=360` remains available as a lighter fallback.
- **Kodi:** save the URL above in a one-line `.strm` text file (for example `observatory.strm`) and open it from Videos.
- **Home Assistant:** Settings -> Devices & services -> add **Generic Camera**, set *Stream Source URL* to `http://ADDRESS:8080/api/stream.mjpeg` and *Still Image URL* to `http://ADDRESS:8080/api/frame.jpg?preset=1920x1080` (or `/api/frame.png?preset=1920x1080`).

### Stream and picture options
| Option | Values |
|---|---|
| `preset` | `1280x720` (stream default), `1920x1080`, `800x480`, `480x320`, `1024x600`, `1280x800` |
| `w`, `h` | custom size, pulled into 240 to 1920 wide and 160 to 1080 high |
| `view` | `split` (sky and decodes), `sky` (sky and satellites), `radar` (full-screen sky), `decodes` (large list) |
| `palette` | `dark` (pure black), `eink` (black on white) |
| `rotate` | `0`, `90`, `180`, `270` clockwise |
| `interval` | for `/api/stream.mjpeg` only: whole seconds between frames, `2` to `300` (default `5`) |

To protect the receiver from being starved by too many viewers, the server allows at most **4 concurrent MJPEG streams** at once and answers a 5th request with HTTP `503` (`Retry-After: 10`) until a viewer disconnects. Single frames (`/api/frame.jpg` and `/api/frame.png`) are cached for 2 seconds.

## 4. Raspberry Pi or mini PC behind the TV
Plug a Raspberry Pi or small Linux box into an HDMI port and launch Chromium in kiosk mode:

```bash
chromium --kiosk http://ADDRESS:8080/tv
```

If the observatory runs on the same Raspberry Pi, use `http://127.0.0.1:8080/tv` (on `localhost`, Chromium also allows the Screen Wake Lock API to keep the HDMI display awake). On a TV reached over plain HTTP on your LAN, disable screen blanking in the Pi or TV settings instead.

## What was tested
- Tested locally against the demo server: `/tv` in headless Chromium at `1920 x 1080` across all four views (`wall`, `sky`, `spectrum`, `decodes`), `/api/frame.jpg` (both with NumPy and with pure Python standard library) and `/api/stream.mjpeg` decoded cleanly by `ffprobe` and `ffmpeg`, plus automated tests for presets, bad parameters, the 4-stream concurrency limit, disconnect cleanup, Host-header checks and foreign-origin isolation.
- **Independent physical TV report:** @christopherwoodall (`@TelepathicPug` on X, [X post](https://x.com/TelepathicPug/status/2138297713493958832), [#26](https://github.com/Keven-Crick/esp32-space-observatory/issues/26)) ran `/api/stream.mjpeg` live on VLC for Android 3.7.2 on a Sony Bravia Android 10 TV, confirming both `?w=640&h=360` (48,434 B) and default `1280x720` at JPEG quality 70 (98,874 B live, locking on cleanly). The packaged `v1.6.16` release itself was verified locally with `tests/test_network.py` and `ffprobe`/`ffmpeg`.
- **Not tested on physical living-room hardware here:** Smart TV built-in browsers, Apple AirPlay, Google Chromecast, Kodi, Home Assistant and physical ceiling projectors have not been run on our own TV hardware. If you try one, please [let us know how it went](https://github.com/Keven-Crick/esp32-space-observatory/issues).

## Living-room privacy
`/tv`, `/api/frame.jpg`, `/api/frame.png` and `/api/stream.mjpeg` carry the same guest-safe boundary as [photo frames](PHOTO_FRAME.md):

- **Never shown on the TV or in streams:** antenna coordinates (`LAT`/`LON`), cell IDs, area codes (TAC), mobile network codes (PLMN), Doppler offsets, propagation delays, serial port paths or station keys.
- **The sky on `/tv` is that of the middle of your area, not that of your antenna.** The same holds for `/api/frame.jpg`, `/api/frame.png` and `/api/stream.mjpeg`. So a photo of your TV can tell your area, about 110 by 170 km in the central US, but not where in it you are ([what a frame gives away](PHOTO_FRAME.md#what-a-frame-gives-away)). Only the main page shows the exact sky: please do not post a picture of it. Its button **Picture to share**, on the page Station, makes one that you can post.
- **Keep it on your home network:** there is no login, and anyone on your LAN who can reach `/tv` can also reach the main page. Never forward port 8080 to the internet. `/tv`, `/api/frame.jpg` and `/api/stream.mjpeg` are never opened to foreign web origins even when `--allow-listentospace` is enabled.
