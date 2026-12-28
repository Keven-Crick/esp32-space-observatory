# ESP32 Space Observatory

**A $6 ESP32-C6, a sticker antenna and a window are enough to hear satellites.** In the US, one board without an amplifier decodes what Starlink Direct to Cell satellites broadcast to ordinary phones from 360 km up. Here are the receive-only firmware, the decoders, and a live page with the sky above you.

![The page in demo mode](docs/demo.png)
*Demo mode. Every signal and satellite in this picture is synthetic.*

| You want to | You need | Start here |
|---|---|---|
| see the page | Python 3.11 or newer, no hardware | [Try it now](#try-it-now-without-hardware) |
| receive satellites yourself | about $7 of parts | [What you need](#what-you-need), then [With a board](#with-a-board) |
| have your own observatory and share, both at once | a running ESP32-C6 | [Local + ListenToSpace.com](#local-observatory--listentospacecom-simultaneous-from-one-setup) |
| look up what flies over you | only a browser | [ListenToSpace.com](https://listentospace.com/) |
| get unstuck | | [If something goes wrong](firmware/README.md#if-something-goes-wrong), or [ask](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) |

> **Receive only, permanently.** No release will ever add a way to transmit. The source is searched for transmit calls before every release ([`scripts/test_repo.sh`](scripts/test_repo.sh)), and every C6 and S3 image is audited when it is built ([`scripts/firmware_tx_audit.py`](scripts/firmware_tx_audit.py)). After start, the firmware refuses and counts every call of the radio's tone generator (`TXAUDIT`): if the count moves, the software stops. The bands it hears are licensed. [What this proves, and what it cannot](SECURITY.md#permanent-receive-only-policy--what-every-release-checks).

> **Built on [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors (GPL-3.0-or-later, commit `3ab3b65b`).** They found the undocumented path that hands the raw radio samples of an ESP32 to its CPU, and wrote the receive-only firmware this project extends. [What is theirs, what is ours](firmware/README.md).

## Local Observatory + ListenToSpace.com (Simultaneous From One Setup)
**One plugged-in ESP32-C6 serves BOTH your full local observatory AND [ListenToSpace.com](https://listentospace.com/) at the same time.** Zero tradeoff: your own page keeps everything. No browser has to stay open, and it works headless on a Raspberry Pi. Sharing is off until you switch it on:
```bash
python3 observatory/server.py --host 0.0.0.0 --share-listentospace-public
```
`--host 0.0.0.0` opens your page to your home network, the other option shares. Each also works alone. To keep both after a restart, put them into `.env` and start without options:
```bash
OBSERVATORY_HOST=0.0.0.0
SHARE_LISTENTOSPACE_PUBLIC=1
```

| | Your own page: 100%, stays on your computer | ListenToSpace.com: the safer part, only if you opt in |
|---|---|---|
| **Satellites** | every decode: name, Doppler, propagation delay, frame number (SFN), exact time, azimuth, elevation | catalogue numbers of up to 32 named satellites per 10-minute window (UTC). Public until 15 minutes after the window, deleted from the server within 20 |
| **Counts** | every scan and detection | rounded, for the same window |
| **Phone towers** | LTE and 5G cells: PCI, cell number (ECI), area code (TAC), network | nothing |
| **Other radio** | Bluetooth packet counts; add-on receivers, for example the sensors in your home and their IDs | nothing |
| **Place** | exact `LAT` and `LON` | nothing, or a map cell of about 1° × 2° with `--share-coarse-grid FM18` (your own four characters) |
| **Reception quality** | every level, live | only with a map cell: decodes per scan, median signal strength in whole dB over 4-hour UTC blocks, an antenna signal indicator, clock calibrated or not. Block labels and expiry time are visible; single reception times and Doppler are not |
| **Identity** | your station's keys, in a private folder | a random label. The server sees your internet address, as every web server does, and does not show it |

Select a row on your page for its complete record. Wi-Fi names and Bluetooth addresses are never stored, not even there.

**Why the left column stays home: it is a map to your door.** Area codes and cell numbers give your area away directly; Doppler and exact times do it by calculation, to within 17 to 130 km in [our own test](docs/POSITIONING.md).

**Everybody can see the right column. It exposes far less, but it is not anonymous.** Which satellites you heard, and when, still says something about where you are. Over many passes, or with other receivers nearby, somebody can narrow it down further than the cell on the map: [what it can give away](docs/JOIN_LISTENTOSPACE.md#what-it-can-give-away). Share without a cell, stop any time by ending the observatory, or take the last report back at once: `python3 observatory/server.py --withdraw-listentospace-public`. [Everything that is public, how to tell that it works, and how to stop](docs/JOIN_LISTENTOSPACE.md).

Sharing needs v1.6.0 or newer and an ESP32-C6; an ESP32-S3 cannot share yet. Without sharing, you can still
- **look** at predicted passes, and at Keven Crick's own receiver when it is on the air. No sign-up; your precise place stays in the browser tab. Passes are calculated. A *Received* badge marks a real SIB1 decode of the last minutes, not reception where the satellite is drawn now. Band levels never tell which satellite it was.
- **connect** your station with `python3 observatory/server.py --allow-listentospace`. The site then shows it in your own browser, only to you. It reads your **exact antenna coordinates**, too, and cannot give orders. Checked in Chromium with the demo; Safari may refuse.

[![Watch the ListenToSpace launch clip: the International Space Station over Earth](docs/media/ListenToSpace-launch-poster.png)](https://raw.githubusercontent.com/Keven-Crick/esp32-space-observatory/main/docs/media/ListenToSpace-launch.mp4)
*The launch clip: 25 seconds, no audio. It shows orbital predictions, partly as a labeled time-lapse.*

## Try it now, without hardware
```bash
git clone https://github.com/Keven-Crick/esp32-space-observatory.git && cd esp32-space-observatory
python3 observatory/server.py --demo
```
Open http://127.0.0.1:8080/. This needs Python 3.11 or newer and nothing else, on Linux, macOS or a Raspberry Pi. The decoders run on synthetic recordings, too: see [`decoders/`](decoders/README.md).

## What you need
- **A Seeed XIAO ESP32-C6,** about $5. Everything here was made for this board. An [ESP32-S3](firmware/README.md#esp32-s3) works with less: so far it has decoded Bluetooth and 4G LTE towers indoors, but no satellite.
- **A flat 2.4 GHz sticker antenna with a U.FL plug,** about $2 each in a pack of five. In an [independent test](https://github.com/Keven-Crick/esp32-space-observatory/issues/5) it heard 8 to 16 dB more than the small antenna on the board.
- **A USB cable that carries data,** a window with a view of the sky, and a computer with Linux or macOS or a Raspberry Pi.

Prices of 26 December 2026, without shipping and tax. Start without an amplifier; all [other hardware](docs/OPTIONAL_HARDWARE.md) is optional.

## With a board
Run all commands inside the folder of this repository, the one that `git clone` made [above](#try-it-now-without-hardware).

### 1. Match your board to its merged firmware
Read the model printed on the board. The two files are different.

| Board you have | Exact download (v1.6.2 release) | Hardware evidence |
|---|---|---|
| **Seeed XIAO ESP32-C6** | [`esp32c6-space-observatory-v1.2.0-rx-only-merged.bin`](https://github.com/Keven-Crick/esp32-space-observatory/releases/download/v1.6.2/esp32c6-space-observatory-v1.2.0-rx-only-merged.bin) | The release image passed all board checks on a XIAO C6, and the live software decoded seven Starlink SIB1 with it ([independent report #5](https://github.com/Keven-Crick/esp32-space-observatory/issues/5)). |
| **ESP32-S3 with native USB** | [`esp32s3-space-observatory-v1.3.0-rx-only-merged.bin`](https://github.com/Keven-Crick/esp32-space-observatory/releases/download/v1.6.2/esp32s3-space-observatory-v1.3.0-rx-only-merged.bin) | One native-USB board with 8 MB PSRAM passed the board checks and decoded BLE; an independent Seeed XIAO ESP32-S3 indoor test in Argentina decoded 4G LTE MIB and SIB1 on four carriers ([PR #15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)). No live satellite decode on S3 has been observed yet. |

**Already flashed? Do not flash again.** The C6 file is unchanged since v1.2.0 and the S3 file since v1.3.0. To update, run `git pull && make -C decoders` (macOS: [step 4](#4-run-the-observatory)) and restart the server. Verify a download with [FIRMWARE-SHA256SUMS.txt](https://github.com/Keven-Crick/esp32-space-observatory/releases/download/v1.6.2/FIRMWARE-SHA256SUMS.txt).

### 2. Plug in, find the port, then flash
**Flash one matching merged file at `0x0`**, not `esp_sdr.bin` by itself. This replaces what is on the board.

- Use a USB **data** cable. On an S3 with two sockets, use the native **USB** one, not UART or COM. Close serial monitors and browser pages that use the board first.
- If the board cannot be reached, hold **BOOT**, tap **RESET**, release **BOOT**, and try again. If Linux refuses the port, see *USB permission* in step 4.

**On the command line: the tested way.** The port is the one that appears when you plug in, typically `/dev/ttyACM0` on Linux or `/dev/cu.usbmodem…` on macOS. Put the downloaded file into this folder, or write its full path. For an S3, replace both `esp32c6` and the file name with the S3 pair above.

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install esptool pyserial
python3 -m esptool --chip esp32c6 --port /dev/ttyACM0 write-flash 0x0 esp32c6-space-observatory-v1.2.0-rx-only-merged.bin
```
To keep what is on the board now, save it before the last line: `python3 -m esptool --port /dev/ttyACM0 read-flash 0 ALL backup.bin`.

**Or in the browser,** with Chrome or Edge on a computer. Steps 3 and 4 still need the first three lines above.
1. Open **[ListenToSpace.com/#get](https://listentospace.com/#get)** and choose ESP32-C6 or ESP32-S3.
2. Press **WebSerial flasher — preview** and choose the port, usually called `USB JTAG/serial debug unit`. The page has the same two files, checks file and chip, writes nothing if either is wrong, and uses `0x0` by itself.
3. When it says *Done*, unplug the board and plug it in again.

[Espressif's page](https://espressif.github.io/esptool-js/) takes the file from step 1. **It suggests the address `0x1000`: change it to `0x0`**, or the board will not start ([step by step](firmware/README.md#option-a-ready-made-file-2-minutes-no-esp-idf)).

No browser write of these files has been reported yet, on either page: [tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) how it went. If one stops halfway, flash again on the command line: the loader is in the ROM of the chip and stays.

The [firmware guide](firmware/README.md) covers older esptool versions, both browser pages in detail, build-from-source, and the individual image offsets.

### 3. Confirm it runs before troubleshooting the antenna
Unplug the board and plug it in again. Then, with the Python environment active:
```bash
python3 scripts/check_board.py /dev/ttyACM0
```
Success is a responding board with the matching chip and a receive-only audit (`rx_only=1`, `after_boot_blocked=0`). An S3 reporting no antenna switch is expected.

- **No port?** Try another data cable or USB socket.
- **Flashed, but no answer?** Check that you used the merged file at `0x0`, then replug and verify the port.
- **Weak signals on a XIAO C6?** Before you change an antenna or add gain, use the [receive-only antenna check](firmware/README.md#5-check-the-board-optional). It compares the antenna with the released switch as a control.

### 4. Run the observatory
| | Linux, Raspberry Pi OS | macOS |
|---|---|---|
| Tools | `sudo apt install gcc make python3-venv` | `xcode-select --install`, then `brew install gcc` |
| Decoders, again after every update | `make -C decoders` | `make -C decoders CC=gcc-16 NATIVE=-mcpu=native` (the number that `brew list gcc` shows) |
| Python | `. .venv/bin/activate && pip install -r requirements.txt`, with the `.venv` of step 2 | the same |
| USB permission | If needed: `sudo usermod -aG dialout $USER`, then log out and back in | use your `/dev/cu.usbmodem…` port |

```bash
cp .env.example .env
```
Edit `.env` and keep it private:
- `SERIAL_PORT`: the port you found.
- `LAT` and `LON`: where you observe, for the sky view and the satellite names; a nearby town center is sufficient. If the server says `LAT and LON are not set (.env)`, they are still zero: check the file and restart the server.
- `ALT_KM`: your height in kilometers, optional.
- `ANTENNA`: on the tested XIAO C6, `1` is U.FL and `0` the ceramic antenna.

```bash
python3 observatory/server.py
```
Open http://127.0.0.1:8080/. To share at the same time, [add one option](#local-observatory--listentospacecom-simultaneous-from-one-setup).

**Give it time.** The first start measures the error of the board's crystal on an LTE tower: a few minutes on a C6, up to a quarter of an hour on an S3, which has to search three times as far. With no LTE tower in reach, set `CLOCK_PPM`. The first satellite usually needs a few rounds of 40 s.

**Still nothing? Check the window:** modern double glazing often has a thin metal (Low-E) coating that weakens radio, so try uncoated glass, a window that is slightly open, or an outside wall clear of power lines (tip from [@thebaldgeek](https://x.com/thebaldgeek/status/2137067932534370609), not measured here).

**Two different clocks.** Crystal correction (`CLOCK_PPM` / `clock.json`) is about frequency: 1 ppm is ~2 kHz at 1992.5 MHz, and the decoder searches ±6 kHz. Time of day comes from your computer in UTC and decides which craft was overhead; within about two minutes is enough (standard internet time sync is plenty). Satellite names depend on the time of day, not on the crystal.

### Headless: open the page from another computer
`server.py` receives day and night without a screen; the page is only a window into it. By default only the computer that runs it can open that page. To open it from any computer in your network:
```bash
python3 observatory/server.py --host 0.0.0.0          # add --port 9000 for another port; works with --demo, too
```
Then open `http://ADDRESS-OF-THAT-COMPUTER:8080/`, or `http://its-name.local:8080/`, on a Windows PC, a Mac or a phone in the same network: no PuTTY, no SSH tunnel. In `.env` it is `OBSERVATORY_HOST=0.0.0.0` (and `OBSERVATORY_PORT`). **The page has no login and shows where your antenna is: keep it in a network you trust, off the internet.**

**Without opening the page to your network,** leave the host setting out and use an SSH tunnel: type `ssh -L 8080:127.0.0.1:8080 USER@ADDRESS` on the computer where you sit (on Windows in PowerShell, not inside a PuTTY window), then open http://127.0.0.1:8080/ there.

### Keep it running 24/7 on a Raspberry Pi
Closing an SSH or PuTTY window ends the program you started in it (`SIGHUP`). A `systemd` service survives that, and reboots. Paste this inside this folder, with `.venv` active if you use one. **It opens the page to your network and shares publicly: delete the option you do not want.**
```bash
cat <<EOF | sudo tee /etc/systemd/system/space-observatory.service
[Unit]
Description=ESP32 Space Observatory
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$(whoami)
WorkingDirectory=$(pwd)
ExecStart=$(command -v python3) -u $(pwd)/observatory/server.py --host 0.0.0.0 --share-listentospace-public
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now space-observatory
```
Live log: `journalctl -u space-observatory -f` (`Ctrl+C` leaves the server running). After an update: `sudo systemctl restart space-observatory`.

Without `systemd`: `nohup python3 -u observatory/server.py --host 0.0.0.0 --share-listentospace-public > observatory.log 2>&1 &`, or run it inside `tmux`.

## What a bare C6 board really hears
Measured with one XIAO ESP32-C6 and a flat sticker antenna behind a window, no amplifier. MIB and SIB are the system information that a cell broadcasts to every phone. σ: how far a message stands above every wrong candidate; 8σ is the threshold.

| Signal | Result | How strong |
|---|---|---|
| **Starlink Direct to Cell**, 1992.5 MHz, 360 km up | **decoded:** MIB, SIB1, SIB2, SIB3. SIB1 carries [the number of the satellite](#how-a-satellite-gets-its-name) | MIB 10σ to over 100σ; summed over up to 16 s |
| LTE towers, 1.9 to 2.7 GHz | **decoded:** MIB, and SIB1 with the network | strong ones in a few seconds |
| 5G NR towers, 1.9 to 2.7 GHz | **decoded:** MIB of several cells, SIB1 of one | SIB1 from a single 1 ms snapshot in 6 of 18 tries |
| **Satellite radio**, 2.33 GHz, 36,000 km up | **received:** three QPSK carriers proven by symbol rate. Programmes are encrypted | about +4, 0 and -2 dB signal to noise |
| Bluetooth LE, Wi-Fi, 2.4 GHz | **decoded:** advertising packets; Wi-Fi control frames from raw I/Q (that decoder is not included) | strong |
| 5.8 GHz Wi-Fi through the **third harmonic** of the mixer | **decoded:** short control frames of a nearby access point | about 40 dB less sensitive (estimate) |
| S-band telemetry, 2.2 to 2.29 GHz | nothing found | needs a dish |

**Why it works:** Direct to Cell is made for ordinary phones, whose antennas are no better than a sticker. In 4.5 MHz the thermal noise is -107 dBm, plus perhaps 7 dB for the noise of the chip (assumed). The board holds only 1 ms in every 36 ms, so the software adds up many weak looks and aims them at the right millisecond.

### How a satellite gets its name
SIB1 carries a cell number, not an orbital catalogue ID. On the US network its first part matches the Starlink satellite number, [verified against orbits](docs/POSITIONING.md) on 4,118 decodes of 512 satellites. On other networks or frequencies a ground tower can share the same operator code or cell number, so every decode is checked at receive time before a satellite name is shown or shared:

| Shown on the page | What passed | Shared publicly / to a collector? |
|---|---|---|
| Cell number only (`decoded_cell_only`) | Decoded SIB1, but no unique Direct to Cell craft has that number, no `LAT`/`LON` is set, orbital elements are outside −4 to +72 h, or the craft was below the horizon at the decode timestamp (or at another recent decode of that number) | No |
| `STARLINK-n?` (`pass_time_consistent`) | Exactly one Direct to Cell craft matches the number and was above the horizon at the decode timestamp, with no contradiction | No |
| `STARLINK-n` (`doppler_consistent`) | All of the above, **plus** a within-dwell frequency drift of at least 25 Hz/s in this pass (which fixed ground towers do not reach, even under crystal drift) **and** the station's sky self-check passes (**Names that fit the sky** in the Receiver panel: at least 3 distinct numbers fit, with misfits at most 2 or one-ninth of fits) | Yes (only if you opt in) |

PLMN, the network code, is recorded for inspection but never used as proof. **Honest limits:** on non-US networks nobody has yet verified whether satellite cells follow the US numbering rule (watch **Names that fit the sky**), and horizon geometry alone cannot detect a receiver position wrong by under ~1,000 km or a host clock off by under ~2 minutes.

### Other ESP32 chips
| | Tuning, measured | Shown here | Not shown |
|---|---|---|---|
| **ESP32-C6** | 1777 to 2929 MHz | everything above | |
| ESP32-S3 | 1830 to 2799 MHz | Bluetooth LE packets and 4G LTE tower MIB/SIB1 ([PR #15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)); Wi-Fi frames from raw I/Q | satellites (not decoded on S3 yet; our own indoor desk board showed no LTE or satellite decodes) |
| ESP32 (LX6) | 1784 to 2910 MHz | Wi-Fi and Bluetooth; energy of LTE | satellites |
| ESP32-C3 | not tested here; ESP-SDR lists 1850 to 2750 MHz | nothing | everything |

The firmware of this repository is ready to flash for the C6 and the [ESP32-S3](firmware/README.md#esp32-s3); the patch also carries the ESP32. For the other chips use [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) itself.

### What no antenna makes possible on the bare chip
GPS, ADS-B, weather satellites, FM, sub-GHz: outside the tuning range. Starlink internet at 11 GHz: outside, and it needs a dish. Continuous wide recording: USB is too slow. [`docs/OPTIONAL_HARDWARE.md`](docs/OPTIONAL_HARDWARE.md) says what an RTL-SDR, a Flipper Zero, a Raspberry Pi 5, a tablet, an amplifier or a printed reflector would add.

## Outside the US: choose your region
```bash
python3 observatory/server.py --region EU          # or REGION=EU in .env; US is the default
```
| `REGION` | Cellular bands in the panoramas and the search for LTE and 5G towers | Besides |
|---|---|---|
| `US` | 1930 to 1990, 2110 to 2180, 2496 to 2690 MHz | 2.4 GHz, S-band 2200 to 2290 MHz, satellite radio 2.33 GHz, 5.8 GHz |
| `EU` (ITU Region 1) | Band 3: 1805 to 1880, Band 1: 2110 to 2170, Band 7: 2620 to 2690 MHz | 2.4 GHz, S-band 2200 to 2290 MHz |
| `APAC` (ITU Region 3) | Band 3, Band 1, Band 40: 2300 to 2400, Band 41: 2496 to 2690 MHz | 2.4 GHz |
| `AU` (Australia) | Band 3: 1805 to 1880, Band 1: 2110 to 2170, Band 7: 2620 to 2690 MHz | 2.4 GHz, S-band 2200 to 2290 MHz |

**Not known yet:** the bands of `EU`, `APAC` and `AU` are tested with synthetic signals only, and their gain settings have not been tried on the air. LTE towers are decoded in bands with separate uplink (FDD), so not in Bands 40 and 41; 5G is found there.

**Satellites have been decoded only on 1992.5 MHz over the US,** and `REGION` does not change that frequency. Where Direct to Cell uses another one, set `SAT_FREQ_MHZ`, for example `SAT_FREQ_MHZ=2112.55`. It must be an LTE carrier 5 MHz wide. For every such experiment:
- **Proof** is decoded SIB1 plus a Doppler shift that changes as in a pass. LTE or a network code alone can come from a ground tower on the same frequency. [The three checks](#how-a-satellite-gets-its-name) decide what the page calls it; watch **Names that fit the sky**.
- **Leave public sharing off:** outside the US a satellite could get a wrong name.
- **[Report the result](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose),** also if you heard nothing, with board, antenna and version.

### Band 3 (1.8 GHz): Europe, UK, Asia-Pacific, Australia
```bash
python3 observatory/server.py --region EU          # or APAC, or AU
```
To see the band in every round, choose **Listen first to: 1805-1880 MHz** on the page. The search for towers takes one frequency per round of about 40 s, and there are 17 in `EU` and `AU` and 35 in `APAC`: give it half an hour, in `APAC` an hour.

**Heard nothing here with v1.5.0 or older? Please look again.** Those versions never really tuned below 1842 MHz for their recordings, whatever the page said. They could not decode LTE towers below about 1840 MHz, nor find satellites on 1807.6 MHz at all. Fixed since v1.6.0; **nothing has to be flashed**. [What was wrong](firmware/README.md#below-1842-mhz)

| Board | Panorama | Carrier centers searched |
|---|---|---|
| ESP32-C6 | 1805 to 1880 MHz | all carriers 5 MHz wide or wider (Band 3 RF reception unverified on C6; see below) |
| ESP32-S3 | 1830 to 1880 MHz | from 1828.1 MHz on |

Each tuning searches candidate centers within ±6.9 MHz and attempts to decode up to 8 candidates above threshold. Towers 10, 15 or 20 MHz wide can be decoded up to SIB1, which names the network; narrower ones yield MIB only.

**Phones and cell maps show an EARFCN, not MHz.** In LTE Band 3 it is 1200 to 1949, and MHz = 1805 + 0.1 × (EARFCN − 1200):
```bash
python3 decoders/bands.py 1226          # EARFCN 1226 = 1807.6 MHz, and which chips reach it. With a point it takes MHz: 1842.5
```

**Antenna:** a 2.4 GHz sticker is not made for 1.8 GHz. Look for one with a U.FL plug whose data sheet names 1710 to 1880 MHz, usually sold as LTE or wideband LTE. Many S3 boards have only a 2.4 GHz antenna on the board: take one with a U.FL socket. We have not tried any of them in Band 3.

**Who has seen what so far:**

| Source | Board | Result |
|---|---|---|
| Our bench in the US, 28 December 2026. No tower uses Band 3 there, so this is tuning and noise, not reception | one ESP32-S3, indoors | the tuning is right, checked from 1830 to 1871 MHz; the noise stays within 1 dB from 1830 to 1884 MHz |
| `@olimooli` on X, 26 December 2026. An independent report; we have not seen the data | not named | LTE on the air, 1835 to 1865 MHz, "full MIB/SIB1" |
| [ESP-SDR](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65b/docs/rx-controls.md#measured-reception-range), October 2026: a test tone near 1850 MHz | one C6, one S3 | the S3 received it, **the C6 did not** |
| [`tests/test_band3.py`](tests/test_band3.py) | none, synthetic signals | towers from 1807.5 to 1855 MHz, 5 to 20 MHz wide, and satellites on 1807.6 MHz are decoded |

So how well an **ESP32-C6** hears Band 3 is an open question, and [your report](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) would help to answer it.

### UK / O2 Satellite: experimental receive-only settings (ESP32-C6)
**Nobody has reported a UK satellite decode with this project yet.** If you try it, please add the result to [#8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8), also if you heard nothing:
```bash
SAT_FREQ_MHZ=1807.6 python3 observatory/server.py --region EU
```
The page should then say *LTE cells on the satellite frequency, 1807.6 MHz*. To keep the settings, **change** the lines `REGION=` and `SAT_FREQ_MHZ=` that are already in `.env`; of two equal names the last one wins.

- **1807.6 MHz (LTE Band 3, EARFCN 1226) is a candidate, not a confirmed O2 downlink.** O2 Satellite [started on 26 February 2026](https://news.virginmediao2.co.uk/virgin-media-o2-becomes-the-first-uk-mobile-network-to-switch-on-direct-to-device-satellite-connectivity-with-the-launch-of-o2-satellite/) with Starlink Direct to Cell. [SI 2026/139, reg. 4(5)](https://www.legislation.gov.uk/uksi/2026/139/made#regulation-4) lists 1710.1–1715.9 and 1805.1–1810.9 MHz; those are band limits, not a carrier. The bandwidth is unverified, too, and the decoder needs 5 MHz.
- **Needs a C6 and v1.6.0 or newer.** For 1807.6 MHz the receiver has to tune to 1812 MHz, below the reach of the S3. Older versions never got there, so hearing nothing with them says nothing about O2: please try again. Tuning below 1842 MHz has been checked on an S3, not yet on a C6.
- **Antenna:** one for Band 3, [see above](#band-3-18-ghz-europe-uk-asia-pacific-australia).
- **What counts as proof, and why public sharing stays off:** [the same rules as everywhere](#outside-the-us-choose-your-region). An O2 mast on the ground sends LTE, too.

### Australia / Telstra and Starlink: experimental receive-only settings
**Nobody has reported a satellite decode in Australia with this project yet.** The frequencies come from the public licence register and from a measurement by others; this receiver has met them only as synthetic signals.
```bash
SAT_FREQ_MHZ=2622.5 python3 observatory/server.py --region AU          # then the second channel: SAT_FREQ_MHZ=2627.5
```
The page should then say *LTE cells on the satellite frequency, 2622.5 MHz*.

- **Why these two:** Telstra has offered [text messages over Starlink Direct to Cell](https://www.telstra.com.au/exchange/telstra-launch-satellite-messaging) since June 2025. Radio astronomers [measured that downlink](https://arxiv.org/abs/2610.14336) with the Australia Telescope Compact Array: two LTE carriers on 2622.5 and 2627.5 MHz, each 5 MHz wide, which is what this decoder needs. Start with 2622.5: a recording is 14 MHz wide, and around 2627.5 more of it belongs to Telstra's towers, which begin at 2630 MHz (9 MHz instead of 4).
- **Ground towers share these frequencies around Sydney, Melbourne and Brisbane:** 549, 537 and 129 registered sites within 50 km, and 392 more elsewhere in New South Wales, Victoria and Queensland, all with one 10 MHz carrier on 2625.0 MHz, across both channels. In tests with synthetic signals such a tower is not taken for a satellite, but a real one can drown it. None is registered within 50 km of Perth, Adelaide, Hobart, Canberra or Darwin. Telstra says that the satellites serve places beyond its own network, so your best chance is far from towers.
- **Hardware:** an antenna for LTE Band 7 (2600 MHz) is a better bet than a 2.4 GHz sticker; neither has been tried here. An ESP32-S3 reaches both channels, but has not decoded a satellite anywhere yet. Its Band 3 begins at 1830 MHz, so outside Hobart and Darwin it cannot hear Telstra there.
- **What counts as proof, where to report, and why public sharing stays off:** [the same rules as everywhere](#outside-the-us-choose-your-region). Telstra's towers send the network code `505-01`, too.

`python3 decoders/carriers.py Sydney` prints who holds which downlink in one city, and the page adds the name to the network code.

<details>
<summary>The table for all eight cities, in MHz</summary>

| | Telstra `505-01` | Optus `505-02` | Vodafone `505-03` |
|---|---|---|---|
| **Band 7:** all eight cities | 2620–2670 | 2670–2690 | none |
| **Band 1:** Sydney, Melbourne | 2125–2130, 2150–2160 | 2130–2150 | 2110–2125, 2160–2170 |
| Canberra | 2110–2130, 2150–2160 | 2130–2150 | 2160–2170 |
| Brisbane, Perth, Adelaide, Hobart, Darwin | 2110–2130 | 2130–2150 | 2150–2170 |
| **Band 3:** Sydney, Melbourne | 1805–1820 | 1850–1865 | 1820–1850 |
| Brisbane, Perth | 1805–1825 | 1850–1865 | 1825–1850 |
| Adelaide | 1805–1825 | 1850–1865 | 1825–1850, 1865–1870 |
| Canberra | 1805–1825 | 1855–1875 | 1825–1855, 1875–1880 |
| Hobart | 1805–1840 | 1860–1880 | 1840–1860 |
| Darwin | 1805–1840 | 1845–1870 | 1840–1845, 1870–1880 |

These are licences, not towers on the air. Source: [Register of Radiocommunications Licences](https://www.acma.gov.au/radiocomms-licence-data), complete download of 23 December 2026. Based on Australian Communications and Media Authority information. Telstra includes Delta Networks (2620 to 2630 MHz, same postal address), Vodafone includes TPG Internet.

</details>

## More ways to use it

### On your wall: tablet, photo frame, small display
![The photo frame picture in demo mode](docs/photo-frame.png)

Open `/kiosk` on an old tablet, or point an e-ink frame, Home Assistant or a $14 ESP32 display at `/api/frame.png` or `/api/frame.bmp`. The panel **Photo frame / kiosk** at the bottom of the main page sets layout, colours and pace. It works with `--demo`, too. How, and which cheap displays to hack: [`docs/PHOTO_FRAME.md`](docs/PHOTO_FRAME.md).

The main page itself fits phones, foldables and tablets; *Add to Home Screen* makes it look like an app.

### With a Flipper Zero (optional)
It adds what the ESP32 cannot tune to: 400 to 406 MHz, 435 to 438 MHz and the ISM bands below 1 GHz. No custom firmware, receive only:
```bash
python3 addons/flipper/flipper_bridge.py | python3 observatory/addon_pipe.py flipper     # then start the server with ADDONS=flipper
```
With `REGION=EU` add `--region EU` to the first command, too: 433.92 and 868.35 MHz instead of the four ISM channels. Setup in 5 minutes, and what a bare Flipper can and cannot hear: [`addons/flipper/`](addons/flipper/README.md).

### Your own collector (optional)
For a club or a group of friends: a small server that puts your stations on one map, separate from ListenToSpace.com. The panel **Stations of the network** says `none` until you name one in `.env`:
```bash
AGGREGATOR_URL=https://collector.example.org      # report to this collector, and show its stations
AGGREGATOR_TOKEN=the token its operator gave you
NETWORK_VIEW_URL=https://collector.example.org    # or only this line: show its stations without reporting anything
```
A report holds counts and a grid cell of 0.5 degrees, never your coordinates. How to run a collector, and exactly what is sent: [`collector/README.md`](collector/README.md).

## What is in the box
| Folder | | State |
|---|---|---|
| [`firmware/`](firmware/README.md) | receive-only extension of ESP-SDR for C6 and S3: snapshots on exact cycles, on-chip panorama, transmit audit | [ready to flash](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.6.2), or build it; both images ran on real boards |
| [`decoders/`](decoders/README.md) | LTE, 5G NR, Bluetooth LE and satellite radio carriers in C11 and Python; an integer-only receiver that fits on the chip | used on real signals; the on-chip one only offline |
| [`observatory/`](observatory/) | live receiver, page with 3D sky, [photo frame and kiosk](docs/PHOTO_FRAME.md), demo | works |
| [`positioning/`](docs/POSITIONING.md) | finds the receiver on the globe from Doppler and area codes, without GPS | **experimental:** 17 to 130 km on one real archive. To cross-check a position by Doppler it needs outside limits for clock and beams; it is not a GPS-spoofing detector |
| [`lib/`](lib/README.md) | for your own firmware: two C files that turn a decoded LTE or 5G message into operator, area code and cell number. No radio code | tested with synthetic messages, **not yet on a real chip** |
| [`addons/flipper/`](addons/flipper/README.md) | optional: a **Flipper Zero** as a receive-only ear below 1 GHz. Levels and carriers, no decoding of balloons or satellites | tested on a synthetic Flipper, **not yet on a real one** |
| [`collector/`](collector/README.md) | optional: many stations on one map. **Off by default** | works, tested locally |
| [`sdio-sdr/`](sdio-sdr/README.md) | 2 MS/s without gaps into a Raspberry Pi 5, with Linux driver | **experimental:** simulated, never run on wires |
| [`hardware/reflector/`](hardware/reflector/README.md) | printable frame for a 45 mm mesh reflector | v1 **printed and measured**; the v2 files here are checked in CAD and slicer, **not printed yet** |
| [`scripts/`](scripts/), [`tests/`](tests/), [`samples/`](samples/README.md) | board and antenna checks, the test run, synthetic recordings | works |

## 45 mm window mesh reflector (measured)
A flat steel mesh, 45 mm behind the sticker on the room side. With the first printed frame, stationary satellite radio at 2.33 GHz rose by 1.69 to 2.83 dB while the control moved by 0.17 dB, and noise from the room fell by 1.2 to 1.8 dB. Starlink rose by 9 to 14 % per look, but the two runs covered different hours of the day, so not all of that belongs to the reflector. [Full table and safety notes](docs/window-reflector.md) · [Frame v2, to print](hardware/reflector/README.md)

## Your location is in your data
**Do not publish your `data/` folder.** A receiver log says where it was recorded, which is why all recordings in this repository are synthetic. In live mode, three things can use the network:
- **Orbital elements** are fetched from CelesTrak, which limits how often one address may ask. After an HTTP 403 the observatory waits 2 hours and goes on receiving.
- **ListenToSpace.com**, only if you switch it on: [what is sent, and what stays](#local-observatory--listentospacecom-simultaneous-from-one-setup).
- **A collector**, only if you name one. `AGGREGATOR_URL` reports counts and a grid cell of 0.5 degrees, a coarser one, or none; `NETWORK_VIEW_URL` only reads. [What is sent](collector/README.md#what-a-station-sends-every-10-minutes).

## Check it
```bash
scripts/test_repo.sh        # decoders, controls, live path, network client, privacy; no hardware, about 15 minutes
```
Needs Linux, `gcc`, `make`, and `pip install -r requirements.txt`.

Tested on Linux, x86-64 and ARM. The macOS commands follow from the code but have not been run. For real boards, see the [evidence above](#1-match-your-board-to-its-merged-firmware).

## Community & Downstream Projects
Independent projects that use something from here. Questions about them go to their own authors.

| Project | What it does | What it uses from here |
|---|---|---|
| **[Magnetosphere](https://github.com/Svyable/magnetosphere)**<br>[live viewer](https://svyable.github.io/magnetosphere/) | Space weather around the Earth, in the browser: solar wind, magnetic field, aurora and ionosphere maps | Checks a frequency against the [tuning ranges measured here](#other-esp32-chips) for the ESP32-C6 and S3, and links to the [public stations](https://listentospace.com/#stations) on ListenToSpace |
| **[ESP32 Tower Compare](https://github.com/justinmclean/esp32-tower-compare)**<br>by Justin Mclean, GPL-3.0 | A standalone handheld on an M5Stack CoreS3 (ESP32-S3). Compares the 4G and 5G towers of Telstra, Optus and Vodafone in Australia, and logs what it takes for Starlink passes on Band 7 | Receives through [ESP-SDR](https://github.com/ESPARGOS/esp-sdr); its network reader borrows from the LTE reader of this project |
| **[esp32-sdr-rs](https://github.com/offlabelsilicon/esp32-sdr-rs)**<br>by offlabelsilicon, GPL-3.0 | A modular software radio framework in bare-metal Rust (`no_std`) for the ESP32-S3 and the classic ESP32. Receives only unless it is built with `--tx`; that transmit code is theirs, and none of it is in this project | Two ideas, which it credits: starting a capture on an exact CPU cycle (a `nop.n` sled on `CCOUNT`), and fast retuning with cached registers |

To build your own, start with [`lib/`](lib/README.md). Made something with it? [Tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose), and it can be listed here.

## Credits and licence
Copyright (C) 2026 Keven Crick and contributors. **GPL-3.0**, except the Linux module (GPL-2.0) and third-party parts: [NOTICE.md](NOTICE.md).

- **Florian Euchner / ESPARGOS and contributors**, [ESP-SDR](https://github.com/ESPARGOS/esp-sdr): the raw I/Q path, the receive-only firmware, the tuning below 2.21 GHz. See also F. Euchner et al., [ESPARGOS](https://arxiv.org/abs/2502.09405).
- Reception on a harmonic of the mixer is a known effect: J. A. Weldon et al., [doi:10.1109/4.972151](https://doi.org/10.1109/4.972151); Z. An, Q. Lin, L. Yang, [doi:10.1145/3241539.3241569](https://doi.org/10.1145/3241539.3241569).
- Positioning with Starlink signals: J. Khalife, M. Neinavaie, Z. Kassas, [doi:10.1109/TAES.2021.3113880](https://doi.org/10.1109/TAES.2021.3113880).
- three.js, the typeface Inter, NVIDIA Sionna (tables), Natural Earth, Yale Bright Star Catalogue, CelesTrak, NASA imagery in the launch clip.

Thanks to [LC-Linkous](https://github.com/LC-Linkous) (firmware guide, board and antenna checks, issue forms, first independent test), [uselessbusinessclown](https://github.com/uselessbusinessclown) (code review and fixes), [thebaldgeek](https://github.com/thebaldgeek) (first field report, [sharing from a headless computer](https://github.com/Keven-Crick/esp32-space-observatory/issues/13)), [denisovan222](https://github.com/denisovan222) (UK lead) and [RueClaw](https://github.com/RueClaw/public-data/blob/main/reviews/esp32-space-observatory.md) (independent review).

Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
