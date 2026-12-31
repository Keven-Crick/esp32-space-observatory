# ESP32 Space Observatory

**A $6 ESP32-C6, a sticker antenna and a window are enough to hear Starlink Direct to Cell satellites where a local carrier offers the service.** In the US (and in other countries where a mobile carrier has partnered to offer the service), one board without an amplifier decodes what Starlink Direct to Cell satellites broadcast to ordinary phones from 360 km up. Elsewhere, the same board still scans local LTE and 5G phone towers, Bluetooth, Wi-Fi and other bands (such as 2.33 GHz satellite radio in North America). This repository has the receive-only firmware, the decoders, and a live page with the sky above you.

This is a passive scanner: it measures radio energy and reads public, unencrypted broadcasts, above all the system information (MIB, SIB1) that every cell sends to all phones and that any cellular scanner can see. **It cannot decode phone calls, messages or other private traffic,** which are encrypted.

This project has no coin or token. Any that uses its name or links here isn't ours.

![The page in demo mode](docs/demo.png)
*Demo mode. Every signal and satellite in this picture is synthetic.*

| You want to | You need | Start here |
|---|---|---|
| see the page | Python 3.11 or newer, no hardware | [Try it now](#try-it-now-without-hardware) |
| build your first station (plain words, UK & US) | a XIAO ESP32-C6, U.FL antenna, Raspberry Pi, Linux or Mac | [First station guide](docs/FIRST_STATION.md) |
| receive Starlink Direct to Cell yourself | an ESP32-C6 (about $7 of parts) in a country with Direct to Cell | [Can I hear satellites where I live?](#can-i-hear-satellites-where-i-live), then [What you need](#what-you-need) |
| see the phone networks, Bluetooth and Wi-Fi around you | an ESP32-C6 or an ESP32-S3 | [C6 or S3?](#esp32-c6-or-esp32-s3) |
| look up what flies over you | only a browser | [ListenToSpace.com](https://listentospace.com/) |
| get unstuck | | [If something goes wrong](firmware/README.md#if-something-goes-wrong), or [ask](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) |

**Receive only, permanently.** No release will ever add a way to transmit. The sources are searched for transmit calls before every release, every C6 and S3 image is audited when it is built, and the software stops if the running firmware ever counts an attempt. [What is checked, and what that cannot show](SECURITY.md#permanent-receive-only-policy--what-every-release-checks).

**Built on [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors** (GPL-3.0-or-later, commit `3ab3b65b`). They found the undocumented path that hands the raw radio samples of an ESP32 to its CPU, and wrote the receive-only firmware that this project extends. [What is theirs, what is ours](firmware/README.md).

## Try it now, without hardware
```bash
git clone https://github.com/Keven-Crick/esp32-space-observatory.git && cd esp32-space-observatory
python3 observatory/server.py --demo
```
Open http://127.0.0.1:8080/. This needs Python 3.11 or newer and nothing else, on Linux, macOS or a Raspberry Pi. The [decoders](decoders/README.md) run on synthetic recordings, too.

## ESP32-C6 or ESP32-S3?
**For satellites take the C6. An S3 is worth flashing, too:** it shows the phone networks, Bluetooth and the spectrum around you.

| | ESP32-C6 (Seeed XIAO) | ESP32-S3 (with native USB) |
|---|---|---|
| **Starlink Direct to Cell** | **decoded:** 1992.5 MHz in the US, 1807.6 MHz in the UK, and by one user in several passes 2622.5 and 2627.5 MHz in Australia (two of ten satellites `doppler_consistent`, [#39](https://github.com/Keven-Crick/esp32-space-observatory/issues/39)) | **1992.5 MHz decoded (`310-830`, retrospective offline attribution):** two window XIAO ESP32-S3 boards with external U.FL antennas running stock v1.3.0 firmware and `c6_live_det` over 48 paired dwells produced (a) 74 unique 28-bit cells (`A=58`, `B=60`, `+23.3%` combined; 12 unique eNodeB IDs), (b) 40/48 SIB1 dwells combined (`39/48` each), (c) `310-830` on all 179 SIB1s (`68/68` dual-board byte-exact matches, Doppler `r=0.9859`), and (d) 12/12 candidate (`pass_time_consistent`) and 11/12 `doppler_consistent` + DCI 1A spacecraft via unmodified offline `attribution.py` against archived `[DTC]` elements (8/8 time, site and terrestrial negative controls rejected; 12/12 candidate and 11/11 `doppler_consistent` corroborated by a separate live XIAO C6, same-beam `r=0.9727`; live interactive `server.py` attribution on an S3 not yet run separately). With another program an S3 has also read SIB1 on [the satellite channels in Australia](docs/REGIONS.md#australia-telstra-and-starlink-26225-and-26275-mhz) ([#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)) |
| **LTE towers** | network name, width, level | the same ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)) |
| **5G towers** | found, with cell ID | it looks, none reported yet |
| **Bluetooth LE** | packets, counted by maker | the same |
| **Spectrum, waterfall** | 2.4 GHz, cellular bands, S-band, satellite radio, 5.8 GHz | the same without 5.8 GHz |
| Is a peak real? | control: a sweep with the antenna switched off | no switch, so no control; a second sweep removes most false lines, and satellite radio is [proven by its modulation](docs/RF_TECHNIQUES.md#5-telling-the-sky-from-the-board) |
| Tuning, measured | 1777 to 2929 MHz | 1830 to 2799 MHz |
| Band 3, 1805 to 1880 MHz | all of it | from 1830 MHz; towers from 1828.1 MHz, [`SAT_FREQ_MHZ`](docs/REGIONS.md#a-satellite-on-another-frequency) from 1825.5 MHz |
| Sharing on ListenToSpace.com | if you switch it on | the same, without the antenna indicator; [SiriusXM](docs/JOIN_LISTENTOSPACE.md#show-gps-beidou-and-siriusxm-too-optional) needs NumPy |

### First evening with an ESP32-S3
Do [steps 1 to 4](#with-a-board) with the file for the S3, and start with [your region](#outside-the-us-choose-your-region), for example `.venv/bin/python3 observatory/server.py --region EU`. The first start measures the crystal on an LTE tower, up to a quarter of an hour. Then:

| | How |
|---|---|
| **Which networks are around me?** | after an hour or two, open http://127.0.0.1:8080/api/export/towers.csv: every tower it heard, [as a table](docs/HEADLESS.md#take-the-results-along-csv-and-json) |
| **What goes on at 2.4 GHz?** | on the page, *Listen first to: 2400-2484 MHz*: Wi-Fi in the waterfall, Bluetooth packets by maker |
| **Band 3,** outside the US | `--region EU`, `APAC` or `AU`, and *Listen first to: 1805-1880 MHz* |

**Only a quick look?** `CLOCK_PPM=0 .venv/bin/python3 observatory/server.py` skips the measurement: spectrum and Bluetooth within minutes, but no towers. **No towers at all?** Try a window. One S3 read four of them indoors ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)), ours indoors found none in its first five rounds.

**No Direct to Cell where you live, or no window?** All of this works with a C6, too.

## Can I hear satellites where I live?
**Starlink Direct to Cell satellites only broadcast where a mobile carrier in your country offers the service on its licensed spectrum.** If no carrier in your country has launched Starlink Direct to Cell yet, there are no Starlink Direct to Cell downlinks to hear for now, though the same board still decodes local LTE and 5G phone towers, Bluetooth LE, Wi-Fi and spectrum sweeps (including 2.33 GHz SiriusXM satellite radio in North America).

The receiver also needs a 5 MHz LTE downlink inside the chip's tuning range (1777 to 2924 MHz on an ESP32-C6, 1825.5 to 2794.5 MHz on an ESP32-S3; lower cellular bands below 1.78 GHz are out of reach).

| Country | Carrier (from public announcements) | Frequency (`SAT_FREQ_MHZ`) | Reported decodes |
|---|---|---|---|
| **United States** | T-Mobile | 1992.5 MHz (default) | **decoded** on XIAO ESP32-C6 ([#5](https://github.com/Keven-Crick/esp32-space-observatory/issues/5), founding receiver and [ListenToSpace](https://listentospace.com/)) |
| **United Kingdom** | Virgin Media O2 | [1807.6 MHz](docs/REGIONS.md#uk-o2-satellite-18076-mhz-esp32-c6) (C6 only) | **decoded** on XIAO ESP32-C6 ([#8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8), one independent station) |
| **Australia** | Telstra | [2622.5 and 2627.5 MHz](docs/REGIONS.md#australia-telstra-and-starlink-26225-and-26275-mhz) | **decoded (one independent user, several passes):** SIB1 on both channels with a XIAO ESP32-C6 and the antenna on its board. Ten satellites fit. Two of them are `doppler_consistent`, and one of these was decoded on both channels within 7 seconds ([#39](https://github.com/Keven-Crick/esp32-space-observatory/issues/39), no raw recordings seen). With another program an ESP32-S3 has read SIB1 on both channels ([#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)) |
| **Japan** | KDDI au | [2112.5 MHz](docs/REGIONS.md#japan-kddi-and-starlink-21125-mhz) | three public X reports on ESP32-C6, including one `doppler_consistent` on built-in antenna (no raw recordings seen) |
| **Brazil** | Vivo | [2687.5 MHz](docs/REGIONS.md#brazil-vivo-and-starlink-26875-mhz) | **decoded (independent picture report):** XIAO ESP32-C6 running v1.6.11 named three satellites `doppler_consistent` on `724-35` (public X picture, no raw recordings seen) |
| **Other countries with a Direct to Cell carrier** | check your carrier's public announcements | depends on the carrier's licensed LTE band | none reported yet; [tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) what you find |
| **Countries without Direct to Cell** | none | none | **no Starlink Direct to Cell downlinks for now.** Phone towers, Bluetooth, Wi-Fi and spectrum sweeps (such as 2.33 GHz satellite radio in North America) still work |

**Not sure about your country?** Search your local carriers' names together with "Direct to Cell" or "satellite" in their public announcements, or ask your carrier. This list covers only what carriers and users have published, not an exhaustive coverage map.

## What you need
- **A Seeed XIAO ESP32-C6,** $5 to $6. Everything here was made for this board. Or an ESP32-S3, [for phone towers, Bluetooth and the spectrum](#esp32-c6-or-esp32-s3).
- **A flat sticker antenna with a U.FL plug,** about $2 to $4 each. In the US (1992.5 MHz), a 2.4 GHz sticker works well and heard 8 to 16 dB more than the small antenna on the board in an [independent test](https://github.com/Keven-Crick/esp32-space-observatory/issues/5). **In the UK and Europe (1.8 GHz, Band 3), get a wideband LTE U.FL sticker covering 1710 to 1880 MHz (700 to 2700 MHz)** instead of a 2.4 GHz-only sticker.
- **A USB-C cable that carries data,** a window with a view of the sky, and a **Raspberry Pi, Linux computer or Mac** (native Windows PowerShell support contributed by `@Qpsk1234` is in [docs/WINDOWS.md](docs/WINDOWS.md); checked on a clean Windows 11 x64 install for MSYS2 decoder builds, demo mode, and NTFS credential checks, while live reception on Windows has only been tried by `@Qpsk1234`). New to terminals? Start with the [First station guide](docs/FIRST_STATION.md).

Prices of 26 December 2026, without shipping and tax. Start without an amplifier; all [other hardware](docs/OPTIONAL_HARDWARE.md) is optional.

## With a board
Run all commands in the folder that `git clone` made [above](#try-it-now-without-hardware).

### 1. Download the file for your chip
The chip is printed on the board. The two files are different.

| Board | File | Tested on real hardware |
|---|---|---|
| **Seeed XIAO ESP32-C6** | [`esp32c6-space-observatory-v1.7.0-rx-only-merged.bin`](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/esp32c6-space-observatory-v1.7.0-rx-only-merged.bin) | this file: all board checks passed, and SIB1 of 5 of 5 Starlink cells in two looks. The one before it, v1.2.0: seven SIB1 on another board ([#5](https://github.com/Keven-Crick/esp32-space-observatory/issues/5)) |
| **ESP32-S3** | [`esp32s3-space-observatory-v1.7.0-rx-only-merged.bin`](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/esp32s3-space-observatory-v1.7.0-rx-only-merged.bin) | this file: all board checks passed, and SIB1 of 8 of 9 Starlink cells in two looks. The one before it, v1.3.0: Bluetooth decoded; LTE towers on four frequencies up to SIB1 in Argentina ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)); 1992.5 MHz `310-830` decoded on two window XIAO ESP32-S3 boards with external U.FL antennas over 48 paired dwells: 74 unique 28-bit cells (`A=58`, `B=60`), 40/48 SIB1 dwells (`39/48` each), 179 SIB1s (`68/68` dual-board byte matches), and retrospective offline `attribution.py` confirmed 12/12 candidate and 11/12 `doppler_consistent` + DCI 1A spacecraft (8/8 negative controls rejected, 12/12 corroborated by a separate live C6; live `server.py` run on S3 not yet run separately) |

**Already flashed? It is worth doing once more,** but you do not have to: older files go on working. With those of v1.7.0 a C6 sends 42 snapshots per second instead of 28, and an S3 47 instead of 32. To update the software: [one command](#updating). Checksums: [FIRMWARE-SHA256SUMS.txt](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/FIRMWARE-SHA256SUMS.txt).

### 2. Flash it at `0x0`
This replaces what is on the board. Close serial monitors and browser pages that use it. On an S3 with two sockets take the one marked USB. The one marked UART or COM works too, but is at least four times slower.

**On the command line,** the tested way. The port is the one that appears when you plug in: usually `/dev/ttyACM0` on Linux, `/dev/cu.usbmodem...` on macOS. For an S3, change `esp32c6` and the file name.
```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install esptool pyserial
python3 -m esptool --chip esp32c6 --port /dev/ttyACM0 write-flash 0x0 esp32c6-space-observatory-v1.7.0-rx-only-merged.bin
```
To keep what is on the board now, save it before the last line: `python3 -m esptool --port /dev/ttyACM0 read-flash 0 ALL backup.bin`.

**Or in Chrome or Edge:** open [ListenToSpace.com/#get](https://listentospace.com/#get), choose the chip, press the *WebSerial flasher* button and choose the port (`USB JTAG/serial debug unit`). The page has the same two files, checks file and chip, and sets the address by itself. [Espressif's page](https://espressif.github.io/esptool-js/) takes the downloaded file instead, but **suggests the address `0x1000`: change it to `0x0`**. Nobody has reported a browser write of these files yet: [tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) how it went. Step 3 still needs the first three lines above.

If the board does not answer, hold **BOOT**, tap **RESET**, release **BOOT**, and try again. A write that stops halfway does no harm: the loader is in the ROM of the chip. The [firmware guide](firmware/README.md) has every step in detail, and how to build the image yourself.

### 3. Check it
Unplug the board, plug it in again, and run:
```bash
python3 scripts/check_board.py /dev/ttyACM0
```
It should name your chip, and its last line should begin with `PASS`. No port? Try another cable; many carry only power. An answer, but weak signals on a XIAO C6? The [antenna check](firmware/README.md#5-check-the-board-optional) compares the antenna with the switch released.

### 4. Run the observatory
| | Linux, Raspberry Pi OS | macOS |
|---|---|---|
| Tools, once | `sudo apt install gcc make python3-venv` | `xcode-select --install`, then `brew install gcc` |
| Decoders, and `pyserial` in `.venv` | `scripts/update.sh` | `CC=gcc-16 NATIVE=-mcpu=native scripts/update.sh` (the number that `brew list gcc` shows) |
| USB permission | if needed: `sudo usermod -aG dialout $USER`, then log out and in again | nothing to do |

```bash
cp .env.example .env
```
Edit `.env` and keep it private:
- `SERIAL_PORT`: the port you found.
- `LAT` and `LON`: where you observe, for the sky view and the satellite names. A nearby town is close enough. While they are zero, no satellite gets a name.
- `ANTENNA`: `1` is the U.FL connector, `0` the ceramic antenna on the board.

```bash
.venv/bin/python3 observatory/server.py
```
Open http://127.0.0.1:8080/ and **give it time.** The first start measures the error of the board's crystal on an LTE tower: a few minutes with an ordinary crystal, up to a quarter of an hour with one that is more than 12 ppm off, as on the S3 that we measured. With no tower in reach, set `CLOCK_PPM`: 1 ppm is about 2 kHz here, and the satellite search covers 6 kHz to both sides. After that, one round takes about 40 s, and the first satellite usually needs a few.

**Still nothing?** Modern double glazing often has a thin metal coating that weakens radio: try uncoated glass, a window that is slightly open, or an outside wall clear of power lines (a tip from [@thebaldgeek](https://x.com/thebaldgeek/status/2137067932534370609), not measured here).

**The time of day matters, too.** It comes from your computer and decides which satellite was overhead. Within two minutes is enough, so any computer with internet time is right.

### Updating
```bash
scripts/update.sh
```
In the folder of this repository; on macOS with the two settings of step 4 in front. It gets the newest version, builds the decoders, adds `pyserial` if it is missing, and restarts the service if you have one. If not, it shows the line that starts the observatory. `.env` and `data/` stay as they are, and nothing is flashed. **From v1.6.2 or older, type `git pull` first,** because the script is new.

### Run 24/7 as a Linux service (systemd)
```bash
scripts/install-service.sh
```
The observatory then starts with the computer, for example a Raspberry Pi, and goes on when you close the terminal. `--host 0.0.0.0` opens the page to your network, `--share-listentospace-public` [shares publicly](#your-page-and-listentospacecom-from-one-board); without them neither happens. `--print` only shows the file that it would write.

After that, `sudo systemctl status space-observatory` tells how it is. `restart`, `stop` and `start` in the place of `status` do what they say, and `journalctl -u space-observatory -f` shows the log. [More about it](docs/HEADLESS.md#keep-it-running).

## Your page and ListenToSpace.com, from one board
The observatory is a page on your own computer. If you want, the same program also publishes a small summary on [ListenToSpace.com](https://listentospace.com/). **That is off until you switch it on,** and your own page loses nothing by it:
```bash
.venv/bin/python3 observatory/server.py --share-listentospace-public
```
It works with an ESP32-C6 and an ESP32-S3. There is no account, and no browser has to stay open. To see first what would become public, without sending anything, take `--preview-listentospace-public` instead.

| | Your own page: stays on your computer | ListenToSpace.com: public, only if you opt in |
|---|---|---|
| **Satellites** | every decode: name, Doppler, delay, frame number, exact time, direction | catalogue numbers of up to 32 named satellites per 10-minute window |
| **Counts** | every scan and detection | rounded, for the same window |
| **Phone towers** | LTE and 5G cells with cell number, area code and network | nothing |
| **Other radio** | Bluetooth packet counts, records of add-on receivers | nothing, or, each only with its own option, the satellites that an optional GPS module hears (GPS, BeiDou and others; not the radio of the ESP32) and carrier energy on SiriusXM satellite frequencies (not decoded) |
| **Place** | exact `LAT` and `LON` | nothing, or a map cell of 1° by 2° if you name it with `--share-coarse-grid` |
| **Reception quality** | every level, live | only with a map cell: decodes per scan, signal strength over 4-hour blocks, an antenna indicator, clock calibrated or not |
| **Past days** | what your station recorded, in `data/` | nothing, or daily totals of your map cell on the [reception map](https://listentospace.com/#map) for a year, if you also add `--share-reception-history` |
| **Identity** | the keys of your station | a random label. The server sees your internet address, as every web server does, and does not show it |

A summary is public until 15 minutes after its window and deleted from the server within 20. A record against duplicates, which is not public, stays for 7 days. Daily totals exist only of stations that agreed to them, without names of satellites or times. Separate anonymous multi-station summaries require at least five independent stations ([details](docs/JOIN_LISTENTOSPACE.md)). Wi-Fi names and Bluetooth addresses are never stored, not even on your own computer.

**This is not anonymous.** Which satellites you heard, and when, says something about where you are. Over many passes, or with other receivers nearby, somebody can narrow that down much further than the map cell: [what it can give away](docs/JOIN_LISTENTOSPACE.md#what-it-can-give-away). The left column stays home because it is worse: cell numbers and area codes name your area directly, and Doppler with exact times led back to the receiver within 17 to 130 km in [our own test](docs/POSITIONING.md).

To stop, end the program. To take the last summary and all daily totals back at once, run it with `--withdraw-listentospace-public`. [All about sharing](docs/JOIN_LISTENTOSPACE.md).

**Without sharing** you can still use the site: it predicts passes for any place, and your precise place stays in the browser tab. With `--allow-listentospace` it also shows your own station, only in your browser. It then gets the middle of your area, not the place of your antenna, and cannot give orders. That was checked in Chromium with the demo; Safari may refuse.

[![Watch the ListenToSpace launch clip: the International Space Station over Earth](docs/media/ListenToSpace-launch-poster.png)](https://raw.githubusercontent.com/Keven-Crick/esp32-space-observatory/main/docs/media/ListenToSpace-launch.mp4)
*The launch clip: 25 seconds, no audio. It shows predicted orbits, partly as a labelled time-lapse.*

## What a bare C6 board really hears
Measured with one XIAO ESP32-C6 and a flat sticker antenna behind a window in the US, without an amplifier. MIB and SIB are the system information that a cell broadcasts to every phone. σ tells how far a message stands above every wrong candidate; 8σ is the threshold.

| Signal | Result | How strong |
|---|---|---|
| **Starlink Direct to Cell**, 1992.5 MHz, 360 km up | **decoded:** MIB, SIB1, SIB2, SIB3 | MIB 10σ to over 100σ, summed over up to 16 s |
| LTE towers, 1.9 to 2.7 GHz | **decoded:** MIB, and SIB1 with the network | strong ones in a few seconds |
| 5G NR towers, 1.9 to 2.7 GHz | **decoded:** MIB of several cells, SIB1 of one | SIB1 from a single 1 ms snapshot in 6 of 18 tries |
| **Satellite radio**, 2.33 GHz, 36,000 km up | **received:** three QPSK carriers proven by their symbol rate. Programmes are encrypted | about +4, 0 and -2 dB signal to noise |
| Bluetooth LE, Wi-Fi, 2.4 GHz | **decoded:** advertising packets; Wi-Fi control frames (that decoder is not included) | strong |
| 5.8 GHz Wi-Fi through the **third harmonic** of the mixer | **decoded:** short control frames of a nearby access point | about 40 dB less sensitive (estimate) |
| S-band telemetry, 2.2 to 2.29 GHz | nothing found | needs a dish |

**Why it works:** Direct to Cell is made for ordinary phones, whose antennas are no better than a sticker. The board holds only 1 ms in every 24 ms or so, so the software adds up many weak looks and aims them at the right millisecond.

GPS, ADS-B, weather satellites, FM and everything else below 1.78 GHz are out of the tuning range, and so is Starlink internet at 11 GHz. [What other hardware would add](docs/OPTIONAL_HARDWARE.md).

### How a satellite gets its name
SIB1 carries a cell number, not a catalogue number. On the US network its first part is the number in the name `STARLINK-n`, [verified against orbits](docs/POSITIONING.md) on 4,118 decodes of 512 satellites. Elsewhere that is an assumption, checked so far mostly in one independent [UK report](https://github.com/Keven-Crick/esp32-space-observatory/issues/8), where 58 of 58 names checked overnight fit the sky; and a ground tower can send any number. So every decode is tested at the moment it arrives:

| Shown on the page | What passed | Shared, if you share |
|---|---|---|
| cell number only (`decoded_cell_only`) | SIB1 was decoded, but no Direct to Cell satellite has that number, it was below the horizon, its orbital elements are more than 72 hours old, or no `LAT` and `LON` are set | no |
| `STARLINK-n?` (`pass_time_consistent`) | exactly one satellite has the number, and it was above the horizon at this and every other recent decode of it | no |
| `STARLINK-n` (`doppler_consistent`) | also, its frequency drifted by at least 25 Hz/s in this pass, more than any fixed tower has shown here (15), **and** the names at this station agree with the sky: at least 3 numbers fit, and misfits are at most 2 or a ninth of those (**Names that fit the sky** in the Receiver panel) | yes |

One satellite can send several cells at once, most likely one per beam: in 21,278 detections from our US receiver, 58 % of looks with a numbered satellite held two or more cells, 87 % of those had at least two with the same satellite number, and 68 % of cells seen within 4 seconds of each other came from the same satellite.

The network code is recorded, but never counts as proof. **Limits:** a receiver position that is wrong by less than about 1,000 km, or a clock that is off by less than about 2 minutes, passes these tests.

### Other ESP32 chips
| | Tuning, measured | Decoded here | Not yet |
|---|---|---|---|
| ESP32 (LX6) | 1784 to 2910 MHz | Wi-Fi and Bluetooth; energy of LTE | satellites |
| ESP32-C3 | 1850 to 2750 MHz by ESP-SDR's list, not tested here | nothing | everything |

Ready-made firmware exists for the C6 and the [S3](firmware/README.md#esp32-s3); the patch also carries the ESP32. For the others use [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) itself.

## Outside the US: choose your region
```bash
.venv/bin/python3 observatory/server.py --region EU          # or REGION=EU in .env; US is the default
```
| `REGION` | Cellular bands, in MHz | Tunings of the tower search | Also swept |
|---|---|---|---|
| `US` | 1930 to 1990, 2110 to 2180, 2496 to 2690; towers also at 2350 to 2360 | 28 | 2.4 GHz, S-band, satellite radio, 5.8 GHz (C6 only) |
| `EU` (ITU Region 1, also Brazil) | Band 3: 1805 to 1880, Band 1: 2110 to 2170, Band 7: 2620 to 2690 | 17 | 2.4 GHz, S-band |
| `APAC` (ITU Region 3) | Bands 3 and 1, Band 40: 2300 to 2400, Band 41: 2496 to 2690 | 35 | 2.4 GHz |
| `AU` (Australia) | Bands 3, 1 and 7, as in `EU` | 17 | 2.4 GHz, S-band |

**Towers:** every round looks at one tuning, and every second round goes back to a tower it knows. LTE towers 10, 15 or 20 MHz wide are decoded up to SIB1, which names the network, narrower ones up to the MIB. LTE without a separate uplink, as in Bands 40 and 41, is not decoded, but 5G there is. Thanks to [@alheir](https://github.com/alheir), SIB1 is found whatever its length, up to 9 resource blocks, which brought in two real 10 MHz towers ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)), and all 28 US tunings keep getting their turn ([#16](https://github.com/Keven-Crick/esp32-space-observatory/pull/16)).

**Satellites:** `REGION` does not change the satellite frequency, and Starlink Direct to Cell downlinks only broadcast where a local mobile carrier offers the service (see [Can I hear satellites where I live?](#can-i-hear-satellites-where-i-live)). Satellites have been decoded on 1992.5 MHz over the US and, by one independent user, [on 1807.6 MHz in the UK](docs/REGIONS.md#uk-o2-satellite-18076-mhz-esp32-c6). In other countries where a carrier offers the service, `SAT_FREQ_MHZ` takes that carrier's 5 MHz LTE downlink (inside 1777 to 2924 MHz on a C6), for example [2622.5 in Australia](docs/REGIONS.md#australia-telstra-and-starlink-26225-and-26275-mhz), where [@gwgr](https://github.com/gwgr) has decoded SIB1 in several passes with this program ([#39](https://github.com/Keven-Crick/esp32-space-observatory/issues/39)) and [@justinmclean](https://github.com/justinmclean) has read it with a program of his own ([#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)), or [2112.5 in Japan](docs/REGIONS.md#japan-kddi-and-starlink-21125-mhz). SIB1 is also read in other formats than the one over the US, again thanks to [@alheir](https://github.com/alheir) ([#19](https://github.com/Keven-Crick/esp32-space-observatory/pull/19)); no satellite that needs this has been heard yet. **These settings are newer outside the US:** public sharing is off by default, and if you turn it on, the station only sends counts (the site shows them rounded) and satellite names that pass every orbit, Doppler-drift, and multi-satellite sky check (`doppler_consistent`), holding back doubtful names automatically. [Band 3, the UK, Australia, Japan, and what counts as proof](docs/REGIONS.md).

## More ways to use it
| | |
|---|---|
| **Day and night, without a screen** | open the page from any computer in your network, or over SSH, and let `systemd` keep it running: [docs/HEADLESS.md](docs/HEADLESS.md) |
| **As a table** | towers and satellite passes as CSV or JSON, for a spreadsheet or your own program: [four addresses and a script](docs/HEADLESS.md#take-the-results-along-csv-and-json) |
| **Before/after experiments** | reproducible antenna, window, reflector, board, and day-vs-night A/B comparisons with 95% CIs, the change on phone masts that both runs heard, and privacy-safe CSV/JSON/Markdown exports: [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) |
| **On the road (drive test)** | local-only, receive-only LTE and 5G cell-tower drive-test CLI with optional live local dashboard (`--serve 8090`), `gpsd` or NMEA GPS, and private (`0600`) CSV/GeoJSON (idea from `@Maticated`): [docs/DRIVE_TEST.md](docs/DRIVE_TEST.md) |
| **On your wall** | `/kiosk` for an old tablet, `/api/frame.png` and `/api/frame.bmp` for an e-ink frame, Home Assistant or a $14 ESP32 display: [docs/PHOTO_FRAME.md](docs/PHOTO_FRAME.md) |
| **On your TV** | `/tv` for a 10-foot living-room screen, `/api/stream.mjpeg` and `/api/frame.jpg` for VLC, Kodi, AirPlay, Chromecast or Home Assistant: [docs/TV_STREAMING.md](docs/TV_STREAMING.md) |
| **With a Flipper Zero** | signals below 1 GHz on the same page, receive only: [addons/flipper](addons/flipper/README.md) |
| **With a reflector** | a steel mesh 45 mm behind the sticker raised satellite radio by 1.7 to 2.8 dB: [measurements](docs/window-reflector.md), [parts to print](hardware/reflector/README.md) |
| **On Windows (PowerShell)** | native Windows host support (contributed by `@Qpsk1234`; MSYS2 decoder build, `--demo` and NTFS credential checks verified on a clean Windows 11 x64; live reception on Windows tried by `@Qpsk1234` only): [docs/WINDOWS.md](docs/WINDOWS.md) |
| **With an M5Stack Unit C6L** | fixed-antenna ESP32-C6 opt-in firmware build (`NO_RF_SWITCH=1`, keeps `GPIO3`/`GPIO14` untouched, contributed by `@Qpsk1234`): [docs/UNIT_C6L.md](docs/UNIT_C6L.md) |
| **As a group** | your own small server puts several stations on one map, apart from ListenToSpace.com: [collector](collector/README.md) |

## What is in this repository
| Folder | | State |
|---|---|---|
| [`firmware/`](firmware/README.md) | the extension of ESP-SDR for C6 and S3: snapshots on exact cycles, on-chip panorama, transmit audit | [ready to flash](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest); both images ran on real boards |
| [`decoders/`](decoders/README.md) | LTE, 5G NR, Bluetooth LE and satellite radio in C11 and Python; an integer-only receiver that fits on the chip | used on real signals; the on-chip one only offline |
| [`observatory/`](observatory/) | live receiver, page with 3D sky, frames and kiosk, demo | works |
| [`positioning/`](docs/POSITIONING.md) | finds the receiver on the globe from Doppler and area codes, without GPS | experimental: 17 to 130 km on one real archive |
| [`lib/`](lib/README.md) | two C files for your own firmware: a decoded LTE or 5G message becomes operator, area code and cell number. Knows some networks by name, among them T-Mobile US, O2 UK, Telstra and KDDI au (`440-55`) | tested with synthetic messages, not yet on a real chip |
| [`addons/flipper/`](addons/flipper/README.md) | a Flipper Zero as a receive-only ear below 1 GHz | tested on a synthetic Flipper, not yet on a real one |
| [`collector/`](collector/README.md) | many stations on one map, off by default | works, tested locally |
| [`sdio-sdr/`](sdio-sdr/README.md) | 2 MS/s without gaps into a Raspberry Pi 5, with Linux driver | experimental: simulated, never run on wires |
| [`hardware/reflector/`](hardware/reflector/README.md) | printable frame for the mesh reflector | v1 printed and measured; v2, the files here, not printed yet |
| [`docs/`](docs/) | the guides linked on this page, and two for developers: [how the receiver is driven](docs/RF_TECHNIQUES.md), [decoder reference](docs/DECODERS.md) | |
| [`scripts/`](scripts/), [`tests/`](tests/), [`samples/`](samples/README.md) | update and service, board and antenna checks, export, the test run, synthetic recordings | works |

## Your location is in your data
**Do not publish your `data/` folder.** A receiver log says where it was recorded, which is why every recording in this repository is synthetic. In live mode the program uses the network for three things, and only the first is on by default:
- **Orbital elements** come from CelesTrak, which limits how often one address may ask. After an HTTP 403 the observatory waits 2 hours and goes on receiving.
- **ListenToSpace.com:** [what is sent, and what stays](#your-page-and-listentospacecom-from-one-board).
- **A collector** that you name in `.env`: [what is sent](collector/README.md#what-a-station-sends-every-10-minutes).

How to keep a station private, and how to report a security problem: [SECURITY.md](SECURITY.md).

## Check it, change it
```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
scripts/test_repo.sh        # decoders, controls, live path, network client, privacy; no hardware, about 15 minutes
```
Needs Linux, `gcc` and `make`. Tested on Linux, x86-64 and ARM; the macOS commands follow from the code but have not been run.

Contributions are welcome, above all reports from other places, boards and antennas: [CONTRIBUTING.md](CONTRIBUTING.md). What changed in each version: [CHANGELOG.md](CHANGELOG.md).

## Projects that use something from here
**Building something?** Start with the [decoder reference](docs/DECODERS.md) (commands, JSON, recording format, C library) and [how the receiver is driven](docs/RF_TECHNIQUES.md) (exact timing, retuning, crystal). [Tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose), and it can be listed here. These are independent projects; questions about them go to their authors.
- **[esp-sideband](https://github.com/vincentkoc/esp-sideband)** by Vincent Koc: offline, receive-only replay of terrestrial 5G NR and LTE TDD broadcasts captured with an Observatory C6 ([PR #2](https://github.com/vincentkoc/esp-sideband/pull/2), merged 29 December 2026).
- **[Magnetosphere](https://github.com/Svyable/magnetosphere)** ([live](https://svyable.github.io/magnetosphere/)): space weather around the Earth, in the browser. Checks a frequency against the [tuning ranges measured here](#esp32-c6-or-esp32-s3) and links to the public stations on ListenToSpace.
- **[ESP32 Tower Compare](https://github.com/justinmclean/esp32-tower-compare)** by Justin Mclean, GPL-3.0: a handheld on an M5Stack CoreS3 that compares the 4G and 5G towers of Telstra, Optus and Vodafone in Australia. Its network reader borrows from the LTE reader of this project. It has also read SIB1 on Telstra's two satellite channels, in Hobart and in Sydney ([#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)).
- **[esp32-sdr-rs](https://github.com/offlabelsilicon/esp32-sdr-rs)** by offlabelsilicon, GPL-3.0: a software radio framework in bare-metal Rust for the ESP32-S3 and the classic ESP32. It credits two ideas: starting a capture on an exact CPU cycle, and fast retuning with cached registers. It can be built with transmit code; that is theirs, and none of it is here.

## Credits and licence
Copyright (C) 2026 Keven Crick and contributors. **GPL-3.0**, except the Linux module (GPL-2.0) and third-party parts: [NOTICE.md](NOTICE.md).

- **Florian Euchner / ESPARGOS and contributors**, [ESP-SDR](https://github.com/ESPARGOS/esp-sdr): the raw I/Q path, the receive-only firmware, the tuning below 2.21 GHz. See also F. Euchner et al., [ESPARGOS](https://arxiv.org/abs/2502.09405).
- Reception on a harmonic of the mixer is a known effect: J. A. Weldon et al., [doi:10.1109/4.972151](https://doi.org/10.1109/4.972151); Z. An, Q. Lin, L. Yang, [doi:10.1145/3241539.3241569](https://doi.org/10.1145/3241539.3241569).
- Positioning with Starlink signals: J. Khalife, M. Neinavaie, Z. Kassas, [doi:10.1109/TAES.2021.3113880](https://doi.org/10.1109/TAES.2021.3113880).
- three.js, the typeface Inter, NVIDIA Sionna (tables), Natural Earth, Yale Bright Star Catalogue, CelesTrak, NASA imagery in the launch clip.

Thanks to [LC-Linkous](https://github.com/LC-Linkous) (firmware guide, board and antenna checks, issue forms, first independent test, network fixes), [uselessbusinessclown](https://github.com/uselessbusinessclown) (code review and fixes), [alheir](https://github.com/alheir) (LTE towers on the ESP32-S3, SIB1 of 10 MHz towers and of other satellite formats, the full US tower search and [tracking down duplicate towers in Argentina](https://github.com/Keven-Crick/esp32-space-observatory/issues/21)), [thebaldgeek](https://github.com/thebaldgeek) (first field report, sharing from a headless computer, the push for one-line updates and a proper service), [denisovan222](https://github.com/denisovan222) (first UK satellite decode), [justinmclean](https://github.com/justinmclean) (first report from the satellite channels in Australia, from two cities), [gwgr](https://github.com/gwgr) (first report from Australia with this program, using the antenna on the board), [qpsk1234](https://github.com/qpsk1234) (`@Qpsk1234`: M5Stack Unit C6L GPIO3 safety catch and no-switch build, Windows PowerShell + MinGW-w64 host support, and `SAT_FREQS_MHZ` multi-band rotation for Japan D2C) and [RueClaw](https://github.com/RueClaw/public-data/blob/main/reviews/esp32-space-observatory.md) (independent review).
