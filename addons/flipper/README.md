# Flipper Zero as a second pair of ears, below 1 GHz

The ESP32 hears 1.78 to 2.93 GHz. A Flipper Zero on a USB cable adds what lies below: **weather balloons around 403 MHz, amateur satellites at 435 to 438 MHz, and the ISM bands at 315, 433.92, 868 and 915 MHz**. Its levels and detections appear on the page, on `/kiosk` and in `/api/frame.png`.

- **Stock firmware is enough.** Nothing is installed on the Flipper.
- **Receive only.** The program can send four different lines to the Flipper, all of them receive or information commands. Everything else is refused in the code, and tests check it.
- **It finds signals, it does not decode balloons or satellites.** The Flipper tells how strong a frequency is. For the data inside you need an [SDR](#to-really-decode-them).

> **State:** tested against a synthetic Flipper that follows the sources of the official firmware 1.5.1. **The bridge has not yet run on a real Flipper with stock firmware.** Reports are welcome.

## Start in 5 minutes
1. **On the Flipper:** SD card in. *Settings > System > Debug: ON*. The official firmware shows signal levels over USB only with this switch on; you can switch it off again afterwards. Close every app.
2. **On the computer:** close qFlipper and every browser tab with lab.flipper.net, because only one program can use the port. Plug the Flipper in and unlock it.
3. **In the folder of this repository:**

| | Linux, Raspberry Pi OS | macOS | Windows |
|---|---|---|---|
| once | `pip install pyserial` in a venv; `sudo usermod -aG dialout $USER`, log in again | `pip3 install pyserial` | `py -m pip install pyserial` |
| is it there? | `python3 addons/flipper/flipper_bridge.py --list-ports` | the same | `py addons\flipper\flipper_bridge.py --list-ports` |
| run | `python3 addons/flipper/flipper_bridge.py \| python3 observatory/addon_pipe.py flipper` | the same | `py addons\flipper\flipper_bridge.py \| py observatory\addon_pipe.py flipper` |

4. **In a second window:** `ADDONS=flipper .venv/bin/python3 observatory/server.py`, or put `ADDONS=flipper` into `.env`. Without an ESP32, `ADDONS=flipper python3 observatory/server.py --demo`: then everything on the page is synthetic except the lines of your Flipper. In the Windows command prompt, `set ADDONS=flipper` comes first, on its own line.

The macOS and Windows commands follow from the code but have not been run.

**ESP32 and Flipper on one Linux computer:** both are `/dev/ttyACM` something, in the order they were plugged in. Give `SERIAL_PORT` the path of the ESP32 in `/dev/serial/by-id/`. The bridge finds the Flipper by its USB identity and leaves other boards alone.

## Options
| | |
|---|---|
| `--band-plan sonde,cubesat,ism` | which bands; default all |
| `--region EU` | `ism` on 433.92 and 868.35 MHz only, as used in Europe; default `US`, all four channels. The app has its own list |
| `--dry-run` | print every command of one round, open no port |
| `--list-ports`, `--port` | choose between several Flippers |
| `--every 60` | seconds until a floor or a standing carrier is repeated |
| `--threshold 8` | dB above the floor that count as a signal |
| `--readings 2` | levels per channel, a quarter of a second each |
| `--dwell 5` | `ism`: seconds of listening for packets on each channel, 0 for none |

One round of all bands takes about 40 seconds. A shorter plan comes around faster.

## What it shows
| Line on the page | Meaning |
|---|---|
| Sub-GHz floor 400-406 MHz | median level of the band |
| Carrier near 403.500 MHz, +22 dB | one channel stands above its band in two sweeps in a row. "There since the start" means probably local: a charger, a computer, the Flipper itself |
| Carrier gone | not seen in three sweeps |
| Signal at 868.350 MHz | an ISM channel is louder than it usually is here |
| Princeton, 433.92 MHz, 2 pkt | the Flipper's own decoder recognised a remote control or sensor |
| Raw edges 400-406 MHz | only with Debug off: how often the on/off receiver changes its mind. Noise does that, too |

| Band plan | Channels | What is there |
|---|---|---|
| `sonde` | 400.0 to 406.0 MHz, every 0.5 MHz | weather balloons, for example Graw DFM-09 and Vaisala RS41, on narrow channels. Many stations launch about an hour before 00 and 12 UTC |
| `cubesat` | 435.0 to 438.0 MHz, every 0.5 MHz, and 437.800 MHz | amateur satellites; 437.800 MHz is the downlink of the FM repeater of the ISS, when it is on |
| `ism` | 315.0, 433.92, 868.35, 915.0 MHz; with `--region EU` 433.92 and 868.35 MHz | sensors, door openers, tyre valves |

A rise at 437.8 MHz is evidence for the ISS only if it comes and goes with a predicted pass. The same band carries ground stations and amateur radio.

**One new carrier proves nothing.** The rule for carriers was replayed on 2,899 real sweeps of 435 to 438 MHz, taken over 55 hours by one Flipper indoors with a 58 kHz filter. A local line was there practically all the time, slowly drifting through the band, and 2 to 5 times per hour another one counted as new. Nobody has compared them with satellite passes.

## What to expect, honestly
**Calculated for free space, not measured.** Assumptions: the built-in antenna loses 10 dB, a balloon sends 100 mW, a CubeSat 1 W, the ISS repeater 5 W. A signal has to stand 8 dB above the noise.

| Source, distance | Level at the chip | Stock command line (needs about -100 dBm) | App below (needs about -110 dBm) |
|---|---|---|---|
| Balloon, 10 km | -95 dBm | yes | yes |
| Balloon, 30 km | -104 dBm | no | yes |
| Balloon, 100 km | -115 dBm | no | no |
| ISS repeater overhead, 420 km | -111 dBm | no | borderline |
| ISS repeater, 1500 km, low in the sky | -122 dBm | no | no |
| CubeSat overhead, 500 km | -119 dBm | no | no |

- **These limits are for a quiet place outdoors.** On one Flipper indoors the noise at 433.92 MHz was 15 dB above the receiver's own, so most of the range is gone. Go outside, away from computers and chargers, and use a long USB cable.
- **So a bare Flipper hears a balloon that is near, and satellites as a rule not at all.** The band plan is there because looking costs nothing and an empty band is a result, too.
- **An outdoor antenna helps, but the radio inside the Flipper has no connector for one.** A dipole would gain about 10 dB, a hand-held Yagi 20 dB, and a preamplifier at the antenna saves the loss of the cable. For that you need an SDR or an external CC1101 module; this program uses the built-in radio only.
- **Levels are for comparing.** The stock command measures in on/off-keying mode through a 650 kHz filter. One CC1101 read the same steady signal up to 13 dB too high in that mode. That is why the page shows dB above the floor, and why the app exists.
- **Tuning range:** the firmware allows 300 to 348, 387 to 464 and 779 to 928 MHz. Weather satellites at 137 MHz and aircraft at 1090 MHz are out of reach.

### To really decode them
A balloon sends its position with frequency keying at 2500 to 4800 baud. The stock command line has no receiver for that; its raw capture is made for on/off keying. An RTL-SDR for about $30 with [radiosonde_auto_rx](https://github.com/projecthorus/radiosonde_auto_rx) does it well. For satellites: RTL-SDR, a Yagi or a turnstile antenna, a preamplifier, and [SatNOGS](https://satnogs.org/).

## Better levels: the app
[`fap/`](fap/README.md) is a small receive-only app that measures in frequency-keying mode through a 58 kHz filter, every 25 or 50 kHz, with a trace on the screen. It builds for the official firmware 1.5.1 and **has not been run on a Flipper yet**. When it runs, the bridge reads its sweeps by itself, with the same command as above.

## Privacy
- The name of your Flipper is part of its USB serial number, and of the port name on a Mac. The bridge drops name, serial number and radio address where it reads them; they are in no output, message or file, and `--list-ports` masks them.
- The Flipper prints the codes of remote controls it hears, also those of your neighbours. The bridge passes on the kind and the number of packets, never a code.
- Lists of what you receive and when can still say something about where you are. Do not publish `data/`.

## If it does not work
| Message | What to do |
|---|---|
| No Flipper Zero found | data cable? Flipper unlocked? On Windows look in the device manager under Ports |
| no access to the port | close qFlipper and the browser tab; on Linux join the group `dialout` |
| shows levels only with Debug switched on | *Settings > System > Debug: ON*, then start the bridge again |
| an app is open on the Flipper | leave the app with the back button |
| does not know its subghz command | the command lies on the SD card: insert it, and repair the firmware with qFlipper |

Not affiliated with Flipper Devices Inc.
