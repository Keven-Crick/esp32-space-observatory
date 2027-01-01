# Optional external hardware

The observatory needs one ESP32-C6 (or, with less, an ESP32-S3). Everything on this page is an extra. **Each section is optional and each needs external hardware**, except [aiming an antenna](#aim-an-antenna), which works with what you have; nothing here is required, and nothing here makes the C6 itself hear more than its tuning range, 1.78 to 2.93 GHz.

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
| **GPS module** on an ESP32-S3 | the crystal measured every second, without an LTE tower | its firmware has no input for one | [works](GPS_MODULE.md), tested on one board, for some hours with real satellites |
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

**On an ESP32-S3 the module can also sit on the board itself** ([five wires](GPS_MODULE.md)). Then the observatory finds it without any setting.

**The module hears these satellites, not the radio of the ESP32.** GPS, Galileo and QZSS are at 1575 MHz, BeiDou is at 1561 MHz, and GLONASS is around 1602 MHz. The ESP32-C6 begins at 1777 MHz, the ESP32-S3 at 1830 MHz.

Plug the module in, write its port into `.env`, and start the observatory again:
```bash
GNSS_PORT=/dev/ttyUSB0      # on Windows COM5 or similar
GNSS_BAUD=                  # its speed. Empty means 9600
```
The observatory now reads the module next to its normal work, and writes a line every second into `data/gnss.jsonl`. To watch it: `tail -F data/gnss.jsonl`. If the module is unplugged, it goes on by itself once it is back.
- **Which port?** `ls -l /dev/serial/by-id/` shows what is plugged in. A USB stick can take `/dev/ttyACM0`, where the observatory looks for the ESP32. Then use the long names in that folder, which stay the same: for the ESP32 as `SERIAL_PORT`, for the module as `GNSS_PORT`.
- **The terminal says that nothing is readable?** Set `GNSS_BAUD=38400` or `GNSS_BAUD=115200`.
- **A system is missing that your module can hear?** Perhaps it is switched off in the module. Or the line is too slow: a module that hears four or five systems says 1300 bytes a second or more, and at 9600 baud only 960 get through. Set the module to 38400 baud or more with the program of its maker, and write the same number into `GNSS_BAUD`.
- **What it writes:** `{"h":1798703400.56,"valid":1,"mode":3,"used":12,"prn":{"GP":[3,7,9],"BD":[11,23],"GA":[5,11,24],"GL":[2,17],"GQ":[2,3]}}`. That is the time of your computer in seconds since 1970, whether the module knows where it is (`valid`), in 2D or 3D (`mode`, 1 is neither), with how many satellites (`used`), and the numbers of those with a signal: `GP` is GPS, `BD` BeiDou, `GA` Galileo, `GL` GLONASS and `GQ` QZSS. A system without a signal is left out. **The position is not in it,** and neither are directions and signal strengths. The observatory never looks at the fields with the position. How strong each satellite is stays in memory, for [aiming the antenna](#aim-an-antenna).
- **Another program has the module, or another computer?** Then leave `GNSS_PORT` empty. That program can write this file instead. The numbers are 1 to 32 for GPS, 1 to 63 for BeiDou, 1 to 36 for Galileo, 1 to 32 for GLONASS (the slot in the orbit) and 1 to 10 for QZSS. Or it can pass on the NMEA, whatever numbers are in there: `your_program | python3 observatory/gnss_pipe.py -`. If `gpsd` has the module, that is `gpspipe -r | python3 observatory/gnss_pipe.py -`. It has to be gpsd 3.22 or newer: older ones ask a u-blox module for its satellites only every ten seconds, which is not enough for a report. The antenna of such a module cannot be aimed, because the file does not say how strong the satellites are.
- **To show these satellites on your public card,** add `--share-gnss-satellites` when you share. [What everybody sees then, and what it gives away](JOIN_LISTENTOSPACE.md#show-gps-beidou-and-siriusxm-too-optional). To look at it first: `.venv/bin/python3 observatory/server.py --preview-listentospace-public --share-gnss-satellites`. Your own page shows them by itself, in blue.

## Aim an antenna
This needs no extra hardware and no new firmware. Take the antenna in one hand, turn it or carry it around, and the station measures **one signal about ten times a second**. So you see at once whether a place or a direction is better. It works with the antenna of the ESP32, and with that of a [GPS module](#gps-module). Only a module on the pins of an ESP32-S3 needs [the new firmware](GPS_MODULE.md#firmware).

On the page choose **Aim**, then a target, and press **Start**. The page keeps the best value and shows how far you are below it. With **Sound** on you can watch the antenna instead of the screen: the closer to the best, the higher and faster the beeps.

| Aim at | What it is good for |
|---|---|
| **SiriusXM**, 2330.2 MHz, only with `REGION=US` | its satellites stand still in the southern sky. The best target for satellites, if your window sees the south |
| **the GPS module** | the antenna of the module, which is another receiver than the ESP32 |
| **the satellite frequency**, your `SAT_FREQ_MHZ` | comes and goes with every satellite. Compare over a minute or two, not over seconds |
| **phone masts:** one that the station has read, and with an antenna switch also a whole band | shows within a second whether the antenna works. The best place for a mast is not the best one for satellites |

- **What the number means:** how many decibels (dB) the signal stands above what the antenna hears on a quiet frequency beside it. It is not calibrated, so compare it only with itself: the same signal, on the same board. While nobody touches the antenna the number still moves by about half a dB up and down, for phone masts by up to 1 dB. So only a larger change is a better or a worse place.
- **A number near 0** means that the signal is too weak to stand out from the noise, not that something is broken: the station can decode satellites and masts that are weaker than the noise. Then aim at something else. On the ESP32-S3 that we tried, SiriusXM stood out, the satellite frequency and a single mast did not.
- **For a GPS module** it is the strength of each satellite in dB-Hz, once a second, as the module says it. Under a free sky the strongest have about 40 to 50. While the antenna of our module lay still, the mean of the four strongest drifted by almost 3 dB-Hz within two minutes. With the module on the pins of an ESP32-S3 this needs [the firmware of v1.7.0 or newer](GPS_MODULE.md#firmware), and after a start of the board it takes about 20 seconds until the module is on the list.
- **With an antenna switch,** as on the XIAO ESP32-C6, the station also measures the signal with the antenna switched off. That is what the board hears by itself. If both numbers are the same, nothing of this signal comes in through the antenna. An ESP32-S3 has no such switch. So it offers no whole band of masts, because nobody could tell such a wide signal from the curve of the receiver itself, and the number can be a few dB too high or too low. This error stays about the same as long as the board is connected. A new start can change it by up to about 1 dB.
- **The normal work rests meanwhile:** no scans, so no new satellites, and if you share, the report of these ten minutes may be missing. Afterwards it goes on by itself. A GPS module on USB does not disturb it.
- **It ends by itself** after 15 minutes, one minute after the last page has gone, when the chip gets too warm, and when you press Pause.
- **On a phone** you can take the page along: under **Aim** it shows the address to open. For that the observatory has to be [open to your network](HEADLESS.md). Do that only in a network that you trust.
- **The numbers stay with you.** They are in no file, no log and no report, and no other web page gets them, not even one that you let read your station.
- **Tested** on one XIAO ESP32-C6 and one ESP32-S3 with a GPS module on its pins (31 December 2026), each board with the firmware of v1.7.0 and with the one before. The first number came after 1 to 7 seconds, then ten per second. With the firmware of v1.7.0 it ran for 15 minutes without a break and ended by itself, and afterwards the normal work went on. The GPS module gave its first strengths after 2 seconds.
- **Not tried yet:** all antennas stood still, so nobody has seen how well the number follows a hand. Not tried either: an ESP32-S3 on its COM socket, a GPS module on USB, and other regions than the US.

For a program of your own:
```bash
curl http://127.0.0.1:8080/api/aim                         # what this station can aim at
curl -H 'Content-Type: application/json' -d '{"target":"masts:2110-2180"}' http://127.0.0.1:8080/api/rx/aim      # begin. {"target":null} ends it
curl -N http://127.0.0.1:8080/api/aim/live                 # the numbers as they come (Server-Sent Events)
```

## Raspberry Pi 5 over SDIO
You need a Pi 5, six wires under 10 cm, five 10 kOhm and six 33 Ohm resistors. See [`sdio-sdr/`](../sdio-sdr/README.md). It uses its own firmware, so this board is then not available to the observatory page. The recordings export to SigMF.

## Tablet or phone
Many tablets have an FM receiver, a GNSS chip and passive Wi-Fi scanning. A script on the tablet that writes JSON lines over SSH into `addon_pipe.py tablet` is all it takes. Leave out network names and addresses.

## LNA and filter
You need an LNA for 1.8 to 2.7 GHz, a U.FL adapter, and **a band filter in front of it**. The C6 has no filter before its mixer: a strong Wi-Fi access point raises the noise 40 MHz away by up to 18 dB, and an LNA without a filter makes that worse. Power the LNA from its own supply. Many LNA boards for this band are front ends with a transmit path: use a pure receive amplifier.

## Reflector
You need a 3D printer and stainless-steel mesh. See [`hardware/reflector/`](../hardware/reflector/README.md).

## Out of reach for the C6, with any antenna
- **Below 1.78 GHz and between 2.93 and 5.33 GHz:** GPS (a [module of its own](#gps-module) hears it), Iridium, ADS-B, weather satellites at 1.7 GHz, C-band. An external mixer could shift them in; none is part of this project. **One part is not out of reach: phone towers from 713 to 972 MHz.** A C6 has read one at 751 MHz in our lab, without extra hardware. No version can do it yet, it is [planned for v1.8.0](../README.md#towers-at-700-and-850-mhz).
- **Starlink's internet downlink at 10.7 to 12.7 GHz.** What the C6 receives is the Direct to Cell service, in the US on 1992.5 MHz: an LTE signal made for ordinary phones. That is why it works at all.
- **VLF and AM** would need the ADC pins of an ESP32, not its radio. Not included.
