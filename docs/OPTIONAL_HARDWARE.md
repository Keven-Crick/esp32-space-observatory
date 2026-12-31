# Optional external hardware

The observatory needs one ESP32-C6 (or, with less, an ESP32-S3). Everything on this page is an extra. **Each section is optional and each needs external hardware**; nothing here is required, and nothing here makes the C6 itself hear more than its tuning range, 1.78 to 2.93 GHz.

How add-ons plug in: any program that prints JSON lines can feed the page.
```bash
your_program | python3 observatory/addon_pipe.py NAME       # one JSON object per line
ADDONS=NAME .venv/bin/python3 observatory/server.py         # or ADDONS in .env, several with commas
```

| Add-on | Unlocks | Why the C6 cannot | Status here |
|---|---|---|---|
| **RTL-SDR** (24 to 1766 MHz) | ADS-B aircraft 1090 MHz, Meteor-M weather pictures 137 MHz, FM 88 to 108 MHz, sensors 433 / 915 MHz | outside its synthesiser range | interface ready, use the usual programs |
| **Flipper Zero** | levels and carriers at 400 to 406 MHz (weather balloons) and 435 to 438 MHz (satellites), packets at 315, 433.92, 868, 915 MHz | outside its range | [bridge included](../addons/flipper/README.md), stock firmware; tested on a synthetic Flipper, not yet on a real one |
| **GPS module** | satellites of GPS, BeiDou, Galileo, GLONASS and QZSS, as far as the module can, at 1561 to 1605 MHz | outside its range: the module hears them, with a receiver of its own | [reader included](#gps-module), for every module that speaks NMEA; tested with synthetic NMEA and with recordings of real modules from the gpsd project, not yet with a module on the port |
| **Raspberry Pi 5 over SDIO** | 2 MS/s without gaps instead of 1 ms every 24 ms | USB of the C6 is too slow | written and simulated, **not yet run on hardware** |
| **Android or Linux tablet** | FM radio, GNSS, Wi-Fi survey with its own chips | different receivers | interface ready |
| **GPS module** on an ESP32-S3 | the crystal measured every second, without an LTE tower | its firmware has no input for one | [works](GPS_MODULE.md), tested on one board, with real satellites in one short run |
| **LNA with filter** | weaker cells and satellites | the noise figure and the missing input filter of the C6 | not measured here |
| **Mesh reflector** | +1.7 to +2.8 dB on 2.33 GHz GEO, -1.2 to -1.8 dB room floor, +9 to +14% Starlink per-dwell (uncontrolled time of day) | sticker antenna radiates both ways | v1 printed and measured ([results](window-reflector.md)); v2 fit and RF performance are untested |
| **External SDR and dish** | broadcast and satellite TV, Ku band, deep space | range, bandwidth, link budget | not part of this project |

## RTL-SDR
You need an RTL-SDR (about $30) and an antenna for the band.
- **Sensors:** `rtl_433 -F json | python3 observatory/addon_pipe.py rtlsdr`
- **Aircraft:** `readsb` or `dump1090` decode 1090 MHz. Send a line per aircraft from their JSON output, for example with `jq -c '.aircraft[] | {title: .flight, detail: "alt \(.alt_baro) ft", freq_mhz: 1090}'`.
- **Weather satellites:** Meteor-M sends pictures on 137 MHz (LRPT). `SatDump` decodes them. A V-dipole outdoors is enough. The NOAA APT satellites have been switched off, do not plan for them.
- **FM and AM:** any RTL-SDR program. AM and shortwave need a V4 or an upconverter.

An RTL-SDR with the 1766 MHz upper limit cannot receive the 1992.5 MHz Direct to Cell carrier or [the UK carrier reported at 1807.6 MHz](https://github.com/Keven-Crick/esp32-space-observatory/issues/8#issuecomment-8160826822). Use it for the lower frequencies above, not to check the ESP32.

## Flipper Zero, below 1 GHz
You need a Flipper Zero with its stock firmware and an SD card, and a USB cable. **The full guide is in [`addons/flipper/`](../addons/flipper/README.md).** In short:
```bash
pip install pyserial                                                                  # once, in a virtual environment
python3 addons/flipper/flipper_bridge.py | python3 observatory/addon_pipe.py flipper  # on the Flipper: Settings > System > Debug: ON, no app open
ADDONS=flipper .venv/bin/python3 observatory/server.py                                # in a second window
ADDONS=flipper python3 observatory/server.py --demo                                   # or this, without an ESP32
```
- **What you get:** the noise floor and carriers from 400 to 406 MHz (weather balloons) and 435 to 438 MHz (amateur satellites, ISS repeater on 437.800 MHz), and levels and packets on 315, 433.92, 868.35 and 915 MHz (`--region EU`: 433.92 and 868.35). On the page, on `/kiosk` and in `/api/frame.png`.
- **What you do not get:** the data of a balloon or a satellite. The command line of the Flipper tells that a carrier is there and how strong it is. For decoding take an RTL-SDR.
- **How far it hears, calculated:** with the built-in antenna, outdoors in a quiet place, a balloon at 10 km but not at 30 km. Satellites as a rule not at all; they need an outdoor antenna, best a Yagi with a preamplifier, and the radio inside the Flipper has no connector for one. Indoors all of it gets much worse.
- **Receive only:** the bridge can send four commands, all of them receive or information commands, and refuses everything else.
- **Privacy:** the name and serial number of the Flipper and the codes of remote controls never leave the bridge.

[`addons/flipper/fap/`](../addons/flipper/fap/README.md) has the source of a small receive-only app with a narrower filter, about 10 dB less noise, and a trace on the screen. It compiles; it has not been run on a Flipper yet.

The firmware allows 300 to 348, 387 to 464 and 779 to 928 MHz.

## GPS module
You need a GPS module that speaks NMEA, as nearly all do: a USB stick, or a small board on a USB adapter for serial lines. Such a board needs power, ground, and its TX on RX of the adapter. Nothing is ever sent to the module, so its RX can stay free.

**Which satellites it hears depends on the module and its settings.** Many older ones hear only GPS. The ATGM336H hears GPS and BeiDou. Newer ones often hear more, some of them all of GPS, BeiDou, Galileo, GLONASS and QZSS. The data sheet of your module tells. QZSS satellites stay over Asia, Australia and the Pacific, so in much of America, Europe and Africa there are none to hear.

**On an ESP32-S3 the module can also sit on the board itself** ([five wires](GPS_MODULE.md)). Then the observatory writes the file below by itself, and you do not need `gnss_pipe.py`. That way it writes GPS and BeiDou only, for now.

**The module hears these satellites, not the radio of the ESP32.** GPS, Galileo and QZSS are at 1575 MHz, BeiDou is at 1561 MHz, and GLONASS is around 1602 MHz. The ESP32-C6 begins at 1777 MHz, the ESP32-S3 at 1830 MHz.
```bash
.venv/bin/python3 observatory/gnss_pipe.py /dev/ttyUSB0      # leave it running, next to the observatory. On Windows COM5 or similar
tail -F data/gnss.jsonl                                      # in another window: what it writes, a line every second
```
- **Which port?** `ls -l /dev/serial/by-id/` shows what is plugged in. A USB stick can take `/dev/ttyACM0`, where the observatory looks for the ESP32. Then use the long names in that folder, which stay the same: for the ESP32 as `SERIAL_PORT` in `.env`, for the module in the line above.
- **It says that nothing is readable?** Add `--baud 38400` or `--baud 115200`.
- **A system is missing that your module can hear?** Perhaps it is switched off in the module. Or the line is too slow: a module that hears four or five systems says 1300 bytes a second or more, and at 9600 baud only 960 get through. Set the module to 38400 baud or more with the program of its maker, and add the same number here with `--baud`.
- **What it writes:** `{"h":1798703400.56,"valid":1,"mode":3,"used":12,"prn":{"GP":[3,7,9],"BD":[11,23],"GA":[5,11,24],"GL":[2,17],"GQ":[2,3]}}`. That is the time of your computer in seconds since 1970, whether the module knows where it is (`valid`), in 2D or 3D (`mode`, 1 is neither), with how many satellites (`used`), and the numbers of those with a signal: `GP` is GPS, `BD` BeiDou, `GA` Galileo, `GL` GLONASS and `GQ` QZSS. A system without a signal is left out. **The position is not in it,** and neither are directions and signal strengths. The program never looks at the fields with the position.
- **You have a program of your own for the module?** It can write this file instead. The numbers are 1 to 32 for GPS, 1 to 63 for BeiDou, 1 to 36 for Galileo, 1 to 32 for GLONASS (the slot in the orbit) and 1 to 10 for QZSS. Or it can pass on the NMEA, whatever numbers are in there: `your_program | python3 observatory/gnss_pipe.py -`. If `gpsd` has the module, that is `gpspipe -r | python3 observatory/gnss_pipe.py -`. It has to be gpsd 3.22 or newer: older ones ask a u-blox module for its satellites only every ten seconds, which is not enough for a report.
- **To show these satellites on your public card,** add `--share-gnss-satellites` when you share. [What everybody sees then, and what it gives away](JOIN_LISTENTOSPACE.md#show-gps-beidou-and-siriusxm-too-optional). To look at it first: `.venv/bin/python3 observatory/server.py --preview-listentospace-public --share-gnss-satellites`. Your own page does not show them yet.
- **Without a screen:** this line in `crontab -e` starts it with the computer. Put the folder of this repository in the place of `FOLDER`: `@reboot cd FOLDER && .venv/bin/python3 observatory/gnss_pipe.py /dev/ttyUSB0 2> data/gnss.log`. If the module is unplugged, it goes on by itself once it is back.

## Raspberry Pi 5 over SDIO
You need a Pi 5, six wires under 10 cm, five 10 kOhm and six 33 Ohm resistors. See [`sdio-sdr/`](../sdio-sdr/README.md). It uses its own firmware, so this board is then not available to the observatory page. The recordings export to SigMF.

## Tablet or phone
Many tablets have an FM receiver, a GNSS chip and passive Wi-Fi scanning. A script on the tablet that writes JSON lines over SSH into `addon_pipe.py tablet` is all it takes. Leave out network names and addresses.

## LNA and filter
You need an LNA for 1.8 to 2.7 GHz, a U.FL adapter, and **a band filter in front of it**. The C6 has no filter before its mixer: a strong Wi-Fi access point raises the noise 40 MHz away by up to 18 dB, and an LNA without a filter makes that worse. Power the LNA from its own supply. Many LNA boards for this band are front ends with a transmit path: use a pure receive amplifier.

## Reflector
You need a 3D printer and stainless-steel mesh. See [`hardware/reflector/`](../hardware/reflector/README.md).

## Out of reach for the C6, with any antenna
- **Below 1.78 GHz and between 2.93 and 5.33 GHz:** GPS (a [module of its own](#gps-module) hears it), Iridium, ADS-B, weather satellites at 1.7 GHz, C-band. An external mixer could shift them in; none is part of this project.
- **Starlink's internet downlink at 10.7 to 12.7 GHz.** What the C6 receives is the Direct to Cell service, in the US on 1992.5 MHz: an LTE signal made for ordinary phones. That is why it works at all.
- **VLF and AM** would need the ADC pins of an ESP32, not its radio. Not included.
