# The sky on your wall: photo frame, tablet or small display

The observatory can show itself on any screen in your home network. Want a living-room TV or a live video stream instead? See [docs/TV_STREAMING.md](TV_STREAMING.md). Three ways in for photo frames and tablets, one place to control them:

| Address | What it is | For |
|---|---|---|
| `/kiosk` | a full-screen page that updates itself | old tablets, phones, a Raspberry Pi with a monitor, a second screen |
| `/api/frame.png` | one finished picture | e-ink frames, Home Assistant, anything that loads a picture from an address |
| `/api/frame.bmp` | the same as BMP | small ESP32 displays without a PNG decoder |

![The picture in demo mode](photo-frame.png)
*Demo mode, 800 x 480. All signals and satellites are synthetic.*

The server draws the pictures itself with plain Python. Nothing to install, no browser needed on the frame.

## Start
```bash
.venv/bin/python3 observatory/server.py --host 0.0.0.0   # your receiver
python3 observatory/server.py --demo --host 0.0.0.0      # or only the demo, without a board
```
`--host 0.0.0.0` lets other devices in your network reach it. It works together with [public sharing](JOIN_LISTENTOSPACE.md#start), too. Then open the main page, go to **Station**, unfold **Photo frames and kiosk screens** at the bottom, choose a look and copy an address. **Every frame follows these settings**: kiosk screens within about 5 seconds, pictures the next time they are fetched.

## 1. Old tablet, phone or Raspberry Pi
Open `http://ADDRESS:8080/kiosk` and tap once for full screen.

- **iPhone, iPad:** Share, then *Add to Home Screen*. Opened from there it has no browser bars.
- **Android:** menu, then *Add to Home screen*, or just tap for full screen. Chrome installs it as an app only over HTTPS or on `localhost`; over plain HTTP the icon opens a browser tab.
- **Raspberry Pi with a screen:** `chromium --kiosk http://127.0.0.1:8080/kiosk`
- **Keep the screen on:** browsers allow a page to do this [only over HTTPS](https://developer.mozilla.org/en-US/docs/Web/API/Screen_Wake_Lock_API) or on `localhost`. On a tablet in your home network, set the display to never sleep instead. The page tells you which case you have when you tap it.
- **OLED:** the background is pure black, and the picture moves by up to 2 pixels every 3 minutes.

## 2. E-ink frame, Home Assistant, TRMNL
```
http://ADDRESS:8080/api/frame.png?palette=eink&w=800&h=480             four greys
http://ADDRESS:8080/api/frame.png?palette=eink&w=800&h=480&bits=1      pure black and white
```
- **Home Assistant:** Settings, Devices & services, add [Generic Camera](https://www.home-assistant.io/integrations/generic/), and enter the address as *Still Image URL*.
- **TRMNL:** the [Alias plugin](https://help.trmnl.com/en/articles/10701448-alias-plugin) makes the device fetch a picture straight from an address in your own network. It wants 800 x 480 and 1 bit (2 bit from firmware 1.6 on).
- **ESPHome:** [`online_image`](https://esphome.io/components/image/online_image/) reads PNG and BMP. It keeps the whole picture in memory, so take a board with PSRAM.

These three follow from the documentation of the makers and have not been tried here.

## 3. Your own frame from a $14 to $25 ESP32 display
**This is a second board, only a display.** It joins your Wi-Fi like any other gadget and knows nothing about radio. The receiver board stays receive only and never joins a network.

This is a complete program for the 2.8 inch "Cheap Yellow Display". It draws row by row, so it needs no PSRAM, and it comes back as often as the main page says.

```cpp
// A photo frame for the observatory: fetches a picture, draws it, waits. For the 2.8" "Cheap Yellow Display" (ESP32-2432S028R).
// Library: LovyanGFX. Board in the Arduino IDE: ESP32 Dev Module.
#include <WiFi.h>
#include <HTTPClient.h>
#define LGFX_AUTODETECT                 // finds the 2.8" board by itself; for another board put its LGFX settings here instead
#include <LovyanGFX.hpp>
#include <LGFX_AUTODETECT.hpp>

const char *SSID = "your network", *PASS = "its password", *SERVER = "http://ADDRESS-OF-THE-OBSERVATORY:8080";
LGFX lcd;
uint8_t row[960 * 3 + 3];
uint16_t line[960];

uint32_t u32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }

int show() {                             // -> seconds until the next picture
  HTTPClient http; const char *keep[] = {"Refresh-Seconds"}; http.collectHeaders(keep, 1); http.setTimeout(8000);
  http.begin(String(SERVER) + "/api/frame.bmp?palette=dark&rotate=0&w=" + lcd.width() + "&h=" + lcd.height());
  int code = http.GET(), wait = 15; uint8_t head[54]; WiFiClient *in = http.getStreamPtr();
  if (code == 200 && in->readBytes(head, 54) == 54 && head[0] == 'B' && head[1] == 'M' && head[28] == 24) {
    int w = u32(head + 18), h = u32(head + 22), n = (w * 3 + 3) & ~3; wait = http.header("Refresh-Seconds").toInt();
    if (w > 960) { http.end(); return 60; }
    for (int y = h - 1; y >= 0 && in->readBytes(row, n) == n; y--) {      // a BMP starts with its lowest row; one row at a time needs no PSRAM
      for (int x = 0; x < w; x++) line[x] = lcd.color565(row[3 * x + 2], row[3 * x + 1], row[3 * x]);
      lcd.pushImage(0, y, w, 1, line);
    }
  }
  http.end(); return constrain(wait, 5, 300);
}

void setup() { lcd.init(); lcd.setRotation(1); lcd.setSwapBytes(true); lcd.setBrightness(160); lcd.print("connecting"); WiFi.mode(WIFI_STA); WiFi.begin(SSID, PASS); }
void loop() { if (WiFi.status() == WL_CONNECTED) delay(1000UL * show()); else delay(500); }
```
It compiles for the ESP32 (Arduino core 4.0.0, LovyanGFX 1.3.2). It has not been run on a real display yet: if you try it, please [tell how it went](https://github.com/Keven-Crick/esp32-space-observatory/issues).

If red and blue are swapped or the picture is inverted, you have another version of the board; its maker's example has the right settings.

### Which display?
Prices in US dollars without shipping and tax, read on the makers' pages on 26 December 2026. They change. This is not advertising, there are no affiliate links, and **none of these has been tested here**.

| Display | Price | Panel | Board | Good to know |
|---|---|---|---|---|
| [Elecrow CrowPanel 3.5"](https://www.elecrow.com/esp32-display-3-5-inch-hmi-display-spi-tft-lcd-touch-screen.html) | $13.90 | 480 x 320, TN | ESP32 | cheapest 480 x 320 found. ILI9488, own LGFX settings needed |
| ESP32-2432S028R, the "Cheap Yellow Display" 2.8" | about $13 to $25 | 320 x 240 | ESP32, no PSRAM listed | many sellers and versions. The program above finds it by itself |
| [JC3248W535 3.5"](https://spotpear.com/shop/ESP32-S3-3.5-inch-LCD-Captive-TouchScreen-Display-480x320-Tablet-MP3-Video-Weather-Clock/JC3248W535.html) | $20.99 | 480 x 320, IPS | ESP32-S3, 8 MB PSRAM | good colours for the size |
| [Elecrow CrowPanel 5"](https://www.elecrow.com/esp32-display-5-inch-hmi-display-rgb-tft-lcd-touch-screen-support-lvgl.html) | $20.90 | 800 x 480, TN | ESP32-S3, 8 MB PSRAM | cheapest 800 x 480 found |
| [Elecrow CrowPanel 7"](https://www.elecrow.com/esp32-display-7-inch-hmi-display-rgb-tft-lcd-touch-screen-support-lvgl.html) | $24.90 | 800 x 480, TN | ESP32-S3, 8 MB PSRAM | **most screen for the money.** TN pales when seen from the side |
| [Waveshare ESP32-S3 4.3"](https://www.waveshare.com/esp32-s3-touch-lcd-4.3.htm) | from $27.99 | 800 x 480, IPS | ESP32-S3, 8 MB PSRAM | cheapest 800 x 480 IPS found |
| [Waveshare ESP32-S3 7"](https://www.waveshare.com/esp32-s3-touch-lcd-7.htm) | from $31.99 | 800 x 480, IPS | ESP32-S3, 8 MB PSRAM | **best for a wall**, looks right from every side |
| [Seeed TRMNL 7.5" kit](https://www.seeedstudio.com/TRMNL-7-5-Inch-OG-DIY-Kit-p-6481.html) | $44.90 | 800 x 480 e-ink | ESP32-S3 | cheapest e-ink of this size found, without a case |
| [Seeed reTerminal E1001](https://www.seeedstudio.com/reTerminal-E1001-p-6534.html) | $79.00 | 800 x 480 e-ink, 4 greys | ESP32-S3 | finished frame with battery and metal case |

An old tablet from a drawer costs nothing and looks better than all of them.

## All options of a picture
What is not in the address comes from the settings on the main page.

| Option | Values |
|---|---|
| `view` | `split` sky and decodes, `sky` sky and satellites, `radar` only the sky, `decodes` a big list |
| `palette` | `dark` pure black, `eink` black on white |
| `w`, `h` | 240 to 1920, 160 to 1080; other numbers are pulled into these limits |
| `preset` | `800x480`, `480x320`, `1024x600`, `1280x800`, `1280x720`, `1920x1080` instead of `w` and `h` |
| `rotate` | `0`, `90`, `180`, `270`, clockwise |
| `bits` | for `palette=eink`: `1` black and white, `2` four greys |

**Mounted upright?** `rotate` turns what is on the picture; `w` and `h` stay those of the panel. An 800 x 480 panel hung upright takes `w=800&h=480&rotate=90`. If your frame turns pictures itself, ask for `w=480&h=800`.

The answer has a header `Refresh-Seconds`, so that a display knows when to come back.

The settings can also be changed by a program in your network: `curl -H 'Content-Type: application/json' -d '{"view":"radar","refresh_s":60}' http://ADDRESS:8080/api/kiosk/config`. In live mode they are kept in `data/kiosk.json`.

**Colours** mean the same everywhere, and shapes say it too: a dot with a ring is a satellite whose message was decoded, a plain dot is a signal that is not proven to be from a satellite yet, a small circle is only predicted from its orbit. North is up, east is right, the middle is straight overhead.

## What a frame gives away
A picture has no coordinates, serial numbers, keys, area codes, cell numbers, Doppler or distances on it. **Its sky is that of the middle of your area, not that of your antenna.** An exact sky is as good as an address: from the heights and sides of a few satellites anybody can work out the place to less than a kilometre, even without a clock. The area is the one of four characters that radio amateurs use (Maidenhead, for example EM09 in Kansas), there about 110 by 170 km. So a photo of a frame can tell your area, but not where in it you are, however many of them somebody collects. A satellite that you heard, but that is below the horizon in the middle of the area, is only in the list of what was decoded.

`/kiosk` and `/tv` show the same sky for guests. **The main page shows the exact one. Please do not post a picture of it:** the button **Picture to share** on its page Station is made for that. Its picture has counts, the day and the kinds of signal, and no sky at all. Public sharing on ListenToSpace publishes names of satellites, too: [what it can give away](JOIN_LISTENTOSPACE.md#what-it-can-give-away).

There is no login. Whoever can open the kiosk page can also open the main page, which does show where the antenna is, and can change the look of the frames. Use it in a network you trust and never forward the port.
