# Firmware: a receive-only extension of ESP-SDR

**The foundation is [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors (GPL-3.0-or-later).** They found the undocumented debug path that hands the raw ADC samples of an ESP32 to its CPU, and wrote the receiver, tuning, gain, filter and serial code. Without it there is nothing here. This folder holds our additions as seven headers and one patch against commit `3ab3b65b`.

| | from ESP-SDR `3ab3b65b` | added here |
|---|---|---|
| Raw 10-bit I/Q from the dump engine at 80, 40, 16 MS/s | yes | |
| Tuning 1842 to 2209 MHz through the 5/6 LO divider | yes | measured limits: 1777 to 2929 MHz on the C6, 1830 to 2799 on the S3, 1784 to 2910 on the ESP32. [Below 1842 MHz `FREQ` is not enough](#below-1842-mhz) |
| Manual gain, analog filter, recalibration | yes | |
| Start | through the Wi-Fi driver in `WIFI_MODE_NULL` | without the Wi-Fi driver: no MAC, no network stack in the image |
| Transmit interlock | receive-only by design | tone generator refused after boot and counted, `TXAUDIT` |
| `TB`: snapshots that start on an exact CPU cycle, `FSB1` frames with CRC-32 | | yes |
| `PN`: on-chip FFT panorama, on request with 76 us retuning (cached synthesiser registers) | | yes |
| `PL`: on-chip phase logger for up to 16 tones | | yes |
| `PPS`, `CN0`: pulses and satellites of an optional [GPS module](../docs/GPS_MODULE.md), ESP32-S3 only | | yes |
| `ANT 0/1/2`: board antenna, external antenna, **switch released** as a negative control (XIAO ESP32-C6; other boards have no switch and say so) | | yes |

**Which board?** The Seeed XIAO ESP32-C6 is the one everything was made for and tested with. An ESP32-S3 works too, with less: read [ESP32-S3](#esp32-s3) first, then use the same two options.

## Option A: ready-made file, 2 minutes, no ESP-IDF
For the **Seeed XIAO ESP32-C6**; for an ESP32-S3 the file and the command are [below](#flash-an-esp32-s3). Download **[`esp32c6-space-observatory-v1.7.1-rx-only-merged.bin`](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/esp32c6-space-observatory-v1.7.1-rx-only-merged.bin)** from the latest release. Check it against [FIRMWARE-SHA256SUMS.txt](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/FIRMWARE-SHA256SUMS.txt). It is one file with everything in it, and it goes to address **`0x0`**. Flashing replaces what was on the board.

> **Other ESP32-C6 boards (such as M5Stack Unit C6L):** the ready-made XIAO ESP32-C6 file drives `GPIO3` and `GPIO14` as outputs to power and select the XIAO's antenna switch. Check your board's schematic before flashing it. On the **M5Stack Unit C6L**, `GPIO3` is wired to the `PI4IOE5V6408` IO-expander interrupt line (`INT`), so do not flash the prebuilt XIAO file onto a Unit C6L; back up the full 16 MB flash first and build from source with `NO_RF_SWITCH=1 firmware/build.sh` instead (see [docs/UNIT_C6L.md](../docs/UNIT_C6L.md), thanks to `@Qpsk1234`).

**In the browser**, with Chrome or Edge on a computer. First close everything else that uses the board: serial monitors and other browser pages. The observatory may stay open: press *Pause* under **Station**, wait until it says "The serial port is free for other programs", and press *Resume* afterwards. Then use one of two pages.

*ListenToSpace.* It needs no download. It has worked on a real ESP32-S3 in Chrome; from an ESP32-C6 nobody has reported it yet:
1. Open https://listentospace.com/#get and choose **ESP32-C6** or **ESP32-S3**.
2. Press *Flash it from this page* and choose the port (`USB JTAG/serial debug unit`). The page has the two files of the release. It compares the SHA-256, asks the board which chip it is, and writes nothing if either is wrong. The address `0x0` is already set.
3. When it says *Done*, the board has restarted. If it does not answer, unplug it and plug it in again.

*Espressif's page,* with the file you downloaded:
1. Open https://espressif.github.io/esptool-js/, press **Connect** and choose the board (`USB JTAG/serial debug unit`).
2. **Change *Flash Address* from `0x1000`, which the page fills in, to `0x0`.** Set *Flash Size* to `keep`, so that the file is written unchanged. Choose the file. Press **Program**.
3. When it is done, press **Disconnect**, unplug the board and plug it in again.

**Tested so far:** the command line on both chips, and the button on ListenToSpace with an ESP32-S3. Nobody has told us yet how it went with Espressif's page. If a browser write stops halfway, flash again on the command line: the loader is in the ROM of the chip, and flashing does not change it.

**Or on the command line.** `esptool` can be called in two ways. They do the same thing, so pick the one that fits your terminal, and run it in the folder with the downloaded file. Put your own port in place of `/dev/ttyACM0`.

**In a normal terminal,** without ESP-IDF. Install `esptool` once, in a virtual environment such as the `.venv` of the main README:
```bash
python3 -m pip install esptool
esptool --chip esp32c6 --port /dev/ttyACM0 write-flash 0x0 esp32c6-space-observatory-v1.7.1-rx-only-merged.bin
```

**In a terminal with ESP-IDF loaded** (option B, step 2). `esptool` is already installed there, but the short command may not be found, so call it through Python:
```bash
python3 -m esptool --chip esp32c6 --port /dev/ttyACM0 write-flash 0x0 esp32c6-space-observatory-v1.7.1-rx-only-merged.bin
```

Not sure which one you have? The second form works in both, as long as `esptool` is installed. `esptool` 4 and older spell the command `write_flash`, and call the short form `esptool.py`.

If the board does not answer, hold BOOT, tap RESET, release BOOT, and try again.

Then run the two checks of [step 5](#5-check-the-board-optional), or go straight to [Run the observatory](../README.md#4-run-the-observatory).

**Did you flash before and get `no answer on /dev/ttyACM0`?** A build makes three files, and each has its own address. `esp_sdr.bin` at `0x0` or `0x1000`, or without the other two, usually leaves a board that does not start, although the flash tool reports no error. The merged file has only one address, `0x0`. For completeness, the parts that a build makes:

| File | Address |
|---|---|
| **`esp32c6-space-observatory-v1.7.1-rx-only-merged.bin`** | **`0x0`**, nothing else needed |
| `bootloader.bin` | `0x0` |
| `partition-table.bin` | `0x8000` |
| `esp_sdr.bin` | `0x10000` |

**Check the download:** `sha256sum --ignore-missing -c FIRMWARE-SHA256SUMS.txt`, with that file from the release page. **What is in it:** ESP-SDR `3ab3b65b` by Florian Euchner / ESPARGOS with the patch in this folder, GPL-3.0, built with option B and passed by `scripts/firmware_tx_audit.py`. The exact source is the folder `firmware/` at the tag [v1.7.1](https://github.com/Keven-Crick/esp32-space-observatory/tree/v1.7.1/firmware).

## Option B: build from source
**You need**
- a Seeed XIAO ESP32-C6 (or an [ESP32-S3](#esp32-s3)), and a 2.4 GHz antenna on its small round U.FL connector (you can change antennas later, this is just for getting started)
- a USB cable that carries data (some cables only charge)
- a computer with Linux or macOS, and several GB of free disk space for ESP-IDF, Espressif's toolkit for building ESP32 firmware

Read this full section before starting. Steps 2 to 5 share one terminal window. The first time takes a while, mostly for downloads; after that, a rebuild only needs steps 2 to 5.

### 1. Install ESP-IDF, once
On Debian, Ubuntu or Raspberry Pi OS, install what it needs first. On macOS: `brew install cmake ninja dfu-util`.
```bash
sudo apt install git wget flex bison gperf python3 python3-pip python3-venv cmake ninja-build ccache libffi-dev libssl-dev dfu-util libusb-1.0-0
```
Then download ESP-IDF, switch to the right version, and install the compiler for the C6 (for an S3 write `./install.sh esp32s3`):
```bash
mkdir -p ~/esp && cd ~/esp
git clone https://github.com/espressif/esp-idf.git && cd esp-idf
git checkout 25fe69f946311abdaf9ad56591f25fedbc20ac98
git submodule update --init --recursive
./install.sh esp32c6
```
The version matters: ESP-SDR pins this commit for the C6 and the S3, because the firmware depends on undocumented registers and on the inside of Espressif's radio library. `git checkout` prints a note about a "detached HEAD", which is normal. The last two commands take the longest.

To check the version, run `git rev-parse HEAD` in that folder. It should print `25fe69f946311abdaf9ad56591f25fedbc20ac98`.

### 2. Load the tools
```bash
. ~/esp/esp-idf/export.sh
```
The dot and the space at the start are part of the command. If you installed ESP-IDF somewhere else, change the path to yours. It ends with:
```
Done! You can now compile ESP-IDF projects.
```
This only lasts for the terminal window you are in. If you close it, run this step again in the new one.

### 3. Build
Stay in the same window. If you do not have **esp32-space-observatory** (this repository) yet, download it:
```bash
git clone https://github.com/Keven-Crick/esp32-space-observatory.git ~/esp32-space-observatory
```
Go to its top folder, not the one of ESP-IDF, and build. Change the path if yours is somewhere else:
```bash
cd ~/esp32-space-observatory
firmware/build.sh            # Seeed XIAO ESP32-C6 (default, FS_SWITCH=1)
# For fixed-antenna C6 boards such as M5Stack Unit C6L (FS_SWITCH=0, GPIO3/GPIO14 untouched):
# NO_RF_SWITCH=1 firmware/build.sh
# For an ESP32-S3:
# firmware/build.sh esp32s3
```
With `NO_RF_SWITCH=1`, the script builds into `build/esp-sdr/build-c6-noswitch/` with `FS_NO_RF_SWITCH=1` (so `FSID` reports `has_rf_switch=0`, `ANT 0` is accepted, `ANT 1`/`ANT 2` are refused, and `GPIO3`/`GPIO14` are never touched) and writes `build-c6-noswitch/esp32c6-noswitch-space-observatory-rx-only-merged.bin`. Without `NO_RF_SWITCH=1`, the default XIAO C6 build keeps `FS_SWITCH=1`. See [docs/UNIT_C6L.md](../docs/UNIT_C6L.md) for Unit C6L backup and flashing steps.
The script downloads ESP-SDR at `3ab3b65b` into `build/`, applies the patch, compiles, and then checks the finished image for anything that could transmit. The end looks like this, shortened:
```
esp_wifi_80211_tx                  not in the image
esp_wifi_connect                   not in the image
...
ram_start_tx_tone_step             called by __wrap_ram_start_tx_tone_step
__wrap_ram_start_tx_tone_step      called by nobody directly (through the PHY library's table)
PASS
```
**Go on only if the last line is `PASS`.** The build also prints `python -m esptool ...` commands. You can ignore them, step 4 does the same job. The very last line names the one file for address `0x0` that it made.

### 4. Flash
Plug in the board and find its port:
```bash
ls /dev/ttyACM*            # Linux, usually /dev/ttyACM0
ls /dev/cu.usbmodem*       # macOS
```
Only one program can use the port. If `observatory/server.py` is running, stop it with Ctrl+C, or press *Pause* on its page, under **Station**, and wait until it says "The serial port is free for other programs". Disconnect any browser page that uses the board.

Then, still in the top folder of esp32-space-observatory, with your port in place of `/dev/ttyACM0`:
```bash
idf.py -C build/esp-sdr -B build/esp-sdr/build-c6 -p /dev/ttyACM0 erase-flash flash
```
**This erases everything that was on the board.** It should finish without an error, and the board restarts by itself. You normally do not need the BOOT button.

### 5. Check the board, optional
Two small scripts ask the new firmware whether all is well. They change nothing except the antenna switch, which they put back. Unplug the board, plug it in again, and use the same terminal window. After option A, any terminal with `pyserial` will do: `python3 -m pip install pyserial`.

**Does the firmware answer correctly?**
```bash
python3 scripts/check_board.py /dev/ttyACM0
```
```
PASS  SYNC           the board answers
PASS  INFO           C6SDR 6 burst 16380
PASS  FSID           FSID chip=esp32c6 cpu_mhz=160 gain_max=79 mhz=2412 temp=43.8 uptime_us=8932762 cyc=1467300039 reset=1
PASS  VERSION?       revision 3ab3b65b-dirty, built 2026-12-26T17:42:10Z
PASS  TXAUDIT        TXAUDIT rx_only=1 boot_cal_tones=54 after_boot_blocked=0 slots=1
PASS  TEMP           TEMP 43.8 C
PASS  P3ID           P3ID rx_only=1 cpu_mhz=160 heap=112640 temp=43.8 tones_after=0
PASS  ANT 2          OK ANT 2
PASS  ANT 1          OK ANT 1
PASS  ANT 0          OK ANT 0
PASS  TXAUDIT again  TXAUDIT rx_only=1 boot_cal_tones=54 after_boot_blocked=0 slots=1

PASS: 11 passed, 0 warnings, 0 failed
```
Temperatures, times and the number of `boot_cal_tones` will differ. `-dirty` is right: it means ESP-SDR with this patch on top. `after_boot_blocked` must be 0. If it is not, unplug the board and [report it](../SECURITY.md).

**Does the antenna work?**
```bash
python3 scripts/antenna_check.py /dev/ttyACM0          # outside the US add --region EU, APAC or AU
```
Leave the antenna plugged in: the firmware connects and releases it with a switch on the board. Press Enter at least four times, each press flips the switch and measures. Press `b` to measure the small antenna on the board for comparison, and `q` to finish. If the antenna receives, the level goes up with ON and down with OFF:
```
[next: OFF] >
antenna OFF, measuring...
  Wi-Fi / Bluetooth  ########################......  24.4 dB lost against the last ON
  Cellular 1.9 GHz   #######################.......  22.7 dB lost against the last ON
  Cellular 2.1 GHz   ############################..  28.3 dB lost against the last ON
[next: ON] >
antenna ON, measuring...
  Wi-Fi / Bluetooth  #############.................  12.8 dB over OFF
  Cellular 1.9 GHz   ############################..  28.5 dB over OFF
  Cellular 2.1 GHz   ##########################....  26.1 dB over OFF
```
and `q` ends with:
```
PASS: signals follow the switch, so the antenna is receiving.
Antenna switch: board antenna (ANT 0), as after power-up.
```
Your numbers depend on what is on the air near you. One clear band is enough for a PASS. The script measures Wi-Fi and the cellular bands of the region: 1.9 and 2.1 GHz in the US, 1.8, 2.1 and 2.6 GHz with `EU` and `AU`, 1.8, 2.1, 2.3 and 2.5 GHz with `APAC`. Those outside the US have been tried on a synthetic board only. The summary also names frequencies, which can hint at the networks near you, so look it over before you post it.

### 6. Start the observatory
Follow [Run the observatory](../README.md#4-run-the-observatory) in the main README. **It includes one step that is easy to miss:** create `.env` with `cp .env.example .env`, and set `LAT` and `LON` in it.

### If something goes wrong
| You see | Try |
|---|---|
| `activate ESP-IDF first`, or `idf.py: command not found` | step 2 again, in this window, or use [option A](#option-a-ready-made-file-2-minutes-no-esp-idf) |
| `firmware/build.sh: No such file or directory` | you are in another folder: `cd` to the top folder of esp32-space-observatory |
| `Project directory ... build/esp-sdr does not exist` | step 3 has not run, stopped early, or ran in another folder |
| No port in the list | another USB cable (it must carry data), then another USB socket |
| Permission denied on the port | Linux: `sudo usermod -aG dialout $USER`, then log out and in again |
| The port is busy | something else uses it: `server.py`, a browser page, a serial monitor |
| `no answer on /dev/ttyACM0` from `server.py`, although flashing went well | the file went to the wrong address, or only one of three was flashed: use the merged file at `0x0`, [option A](#option-a-ready-made-file-2-minutes-no-esp-idf). Then unplug the board and plug it in again |
| `esptool` is not found | in a terminal with ESP-IDF loaded, write `python3 -m esptool`. In a normal one, activate your virtual environment, or install it: `python3 -m pip install esptool` |
| The board reboots every ~200 ms: a stream of ROM banners with `rst:0x3 (RTC_SW_SYS_RST)`, the same `Saved PC`, and `failed when running XMC startup flow, reboot!` - on every image, also after `erase_flash` | an XMC flash chip of model line 0x70 (esptool `flash-id`: Manufacturer `20`, Device `70xx`). The pinned ESP-IDF bootloader's XMC whitelist (`is_xmc_chip_strict()`) does not know this line, so it aborts on every boot although the chip works. Upstream report: [espressif/esp-idf#19822](https://github.com/espressif/esp-idf/issues/19822). Until it is fixed there, apply `firmware/bootloader-xmc-0x70.patch` to ESP-IDF (`git apply`) and build again. Post your `esptool flash-id` in that issue so the table can grow |
| `check_board.py` gets no answer right after you plugged in the board | close other programs and browser pages that use the port, plug the board in again, and check once more before you flash |
| `LAT and LON are not set (.env)` | [create your settings file](../README.md#4-run-the-observatory) |
| `pyserial is missing` | the server runs with the Python of the system, not with that of `.venv`. [Update](../README.md#updating), and start it as the script says |
| It hears much less by day than at night | the chip may get too warm: look at *Chip temperature* on the page, under **Station** and *All values*. At 65 °C an ESP32-C6 pauses (*Too warm, so it rests*) until it is cooler, an ESP32-S3 at 68 °C (the firmware itself stops a recording at 73 °C). Keep the board out of direct sun and give it airflow. You can adjust the pause limit with `MAX_DIE_C` in `.env` |
| Chrome on Linux says `The device has been lost` | unplug the board and plug it in again, then flash. `esptool` on the command line leaves the port in a state in which Chrome cannot read from it, and before v1.7.0 our own programs did so as well |
| The board does not answer while flashing | hold BOOT, tap RESET, release BOOT, then flash again |
| `server.py` or `check_board.py` says nothing and does not end, after the writing was cut off | the board has only a part of the file, so it does not start. Nothing is broken: end the program with `Ctrl+C`, and write the file again |
| `CelesTrak rate-limited (HTTP 403)` | nothing to do: the observatory asks again after 2 hours and receives meanwhile. Without an earlier copy of the orbits, satellites have no names until then |
| `build/esp-sdr was made with another version of the patch` | delete the folder `build/esp-sdr` and build again |
| `Could not exclusively lock port` | another program has the board: a second `server.py`, or a serial monitor |

### Tested
- **The ready-made files of v1.7.1:** the C6 file on one XIAO ESP32-C6, plugged straight into a laptop with an Intel USB controller, 1 January 2027. `check_board.py`: 11 passed, 0 failed, and 0 blocked tones. With the receiver itself 42.4, 42.4 and 42.7 snapshots per second in three runs of 340, none missing. The S3 file on one XIAO ESP32-S3, on a PC with an AMD 500 series controller, the same day. `check_board.py`: 9 passed, 0 failed. With the receiver 47.1 snapshots per second. In the stream that SDR++ uses, 150,000,257 of 150,000,257 samples in 10 minutes, counted by our own test program. A build before it, with the same change for the snapshots, sent 29,000 of 29,000 whole in 10.3 minutes. The same S3 file on a second ESP32-S3, behind a USB 2.0 hub with three other boards on it, on a laptop, 2 January 2027. `check_board.py`: 9 passed, 0 failed. 47.1 snapshots per second in six runs, 2,700 of 2,700 whole, as fast as with the file of v1.7.0. In the stream 15,000,151 of 15,000,151 samples in 60 s, and the GPS module on that board went on meanwhile: 64 pulses and 64 seconds of text in 64 s. Not tried: a C6 on a PC with such a slow port, a Raspberry Pi, Windows, macOS and the COM socket.
- **The ready-made files of v1.7.0,** 31 December 2026: written to one XIAO ESP32-C6 and one ESP32-S3 (N16R8) on the same Linux computer. `check_board.py`: 11 and 9 passed, 0 failed, with 44 and 37 calibration tones at boot and 0 blocked after it. The S3 sent 47 snapshots per second on its own USB. The C6 sent 42, and 40 to 42 while the S3 was sending to the same computer. With `observatory/receiver.py` the C6 decoded SIB1 of 5 of 5 Starlink cells in two looks, and the S3 of 5 of 7 in four, with its crystal measured by a GPS module. The S3 then took over a station at a window: in its first 10 minutes there, with 20 recordings, it read SIB1 in 35 of 41 receptions of Starlink cells, of 30 different cells from 8 satellites. The COM socket of an S3 was not tried with this file. In the night after that, the C6 file ran at a window in turns of about six minutes with v1.6.23 and the file that belongs to it. In 40 pairs of turns, with a test version of the program, it read SIB1 of 7.7 different Starlink cells per minute, and v1.6.23 of 3.5.
- **Files from before v1.7.0, by others.** [LC-Linkous](https://github.com/Keven-Crick/esp32-space-observatory/issues/5) with that of v1.2.0 on a XIAO ESP32-C6: all board checks passed, and 7 SIB1 of Direct to Cell in 12 minutes. [alheir](https://github.com/Keven-Crick/esp32-space-observatory/pull/15) with that of v1.3.0 on a XIAO ESP32-S3, indoors in Argentina with a small 2.4 GHz antenna: LTE towers on 1962.5, 1985.0, 2635.0 and 2670.0 MHz up to SIB1, in 4 or 5 of 5 recordings each. The same recordings with a wrong RNTI or in shuffled order gave none.
- **The antenna switch,** on one XIAO ESP32-C6: with the antenna on the U.FL connector the level was up to 13 dB (2.4 GHz), 25 dB (1.9 GHz) and 27 dB (2.1 GHz) higher than with the switch released.

## ESP32-S3
Any board with an ESP32-S3 and 4 MB of flash or more, for example an ESP32-S3-DevKitC-1 (N8R2, N16R8) or a XIAO ESP32-S3. **PSRAM is not used:** the firmware is built without it and needs internal memory only, so the same file is for boards with and without it.

**Tested on two boards:** one of revision 0.2 with 16 MB of flash and 8 MB of PSRAM (as on N16R8 modules), and a [XIAO ESP32-S3](https://github.com/Keven-Crick/esp32-space-observatory/pull/15). A board without PSRAM, and boards whose *flash* is octal (such as N32R8V), have not been tried. Reports are welcome.

### Flash an ESP32-S3
Download [`esp32s3-space-observatory-v1.7.1-rx-only-merged.bin`](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/esp32s3-space-observatory-v1.7.1-rx-only-merged.bin) from the latest release and check its [SHA-256](https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/FIRMWARE-SHA256SUMS.txt). The local build (`firmware/build.sh esp32s3`) instead names its output `esp32s3-space-observatory-rx-only-merged.bin`. Use whichever merged filename you actually have. **The address is `0x0`**, like on the C6. Flashing replaces what was on the board.

- **In the browser,** Chrome or Edge: as in [option A](#option-a-ready-made-file-2-minutes-no-esp-idf). On ListenToSpace choose **ESP32-S3**. On Espressif's page take this file, **change the address to `0x0`** and set *Flash Size* to `keep`; with `detect` that page changes the header of the file on boards with more than 4 MB of flash.
- **On the command line, in a normal terminal,** with `esptool` installed as in option A:
  ```bash
  esptool --chip esp32s3 --port /dev/ttyACM0 write-flash 0x0 esp32s3-space-observatory-v1.7.1-rx-only-merged.bin
  ```
- **On the command line, in a terminal with ESP-IDF loaded:**
  ```bash
  python3 -m esptool --chip esp32s3 --port /dev/ttyACM0 write-flash 0x0 esp32s3-space-observatory-v1.7.1-rx-only-merged.bin
  ```

Many S3 boards have **two USB sockets. Take the one marked `USB`:** it is the chip's own (`USB JTAG/serial debug unit`) and sends up to 47 snapshots per second. How many arrive depends on the USB port of the computer: a PC with an AMD 500 series controller got 15 with the file of v1.7.0, and gets 47 with that of v1.7.1. The one marked `UART` or `COM` works too since v1.7.0, with 11 at most. If the board does not answer the flash tool, hold BOOT, tap RESET, release BOOT. Afterwards unplug it, plug it in again, and run `python3 scripts/check_board.py`. `antenna_check.py` needs an antenna switch and says so.

**Several boards on one computer?** Plug each of them straight into the computer if you can. Boards on one USB hub often share one channel: while a second board was sending through the same hub, our ESP32-S3 delivered about a quarter less.

**A board whose only socket leads to a USB-to-UART bridge** (CH343, CH9102) on the standard TX/RX pins takes the same file. The firmware also answers on UART0, at 921600 baud, the rate at which `scripts/check_board.py` and the observatory open the port. Behind a CH343 the observatory then switches to 2 Mbaud, which gives 11 snapshots per second instead of 5, and back when it stops. Before v1.7.0 this needed a build of your own with `UART_CONSOLE=1`; that switch is gone, every build does both. Also note an upstream ESP-IDF quirk reported by @christopherwoodall ([#25](https://github.com/Keven-Crick/esp32-space-observatory/pull/25)): ESP32-S3 boards fitted with an XMC flash chip in the `0x70` line (RDID `0x207018`, 16 MB) flash cleanly in `esptool` but boot-loop with `failed when running XMC startup flow, reboot!` because the pinned ESP-IDF bootloader's `is_xmc_chip_strict()` check only lists `0x40`/`0x41`/`0x50`.

### S3 and C6 compared
| | ESP32-C6 (XIAO) | ESP32-S3 |
|---|---|---|
| Tuning, measured | 1777 to 2929 MHz | 1830 to 2799 MHz (the LO followed down to 1829.3) |
| 5.8 GHz through the third harmonic | Wi-Fi frames decoded | nothing in 90 snapshots, so the band is not offered |
| Antenna switch | yes: board, external, **released** as a control | **none.** Every panorama is without a control, and the page says so. The SiriusXM satellites are [proven by their modulation](../docs/RF_TECHNIQUES.md#5-telling-the-sky-from-the-board) instead |
| CPU clock, and unit of all cycle counts | 160 MHz | 240 MHz. The receiver converts; recordings are in cycles of 160 MHz from either chip |
| Gain index | 0 to 79 | 0 to 82, read back from the analog part |
| Snapshots of 1 ms, 4 bit, per second | 42 | 47 on the USB socket. On a COM socket 11 with a CH343 bridge, 5 with others |
| Oscillator against its setting | up to 114 Hz above, calculated; 27 Hz at 1997 MHz, measured | up to 366 Hz below; 259 Hz at 1997 MHz, measured. The satellite decoder takes it into account |
| Observatory pauses at a chip temperature of | 65 C (margin below the 73 C hard cutoff in `fs_ext.h`; ~44 C on a desk, up to ~69 C measured in direct sun in [window-reflector.md](../docs/window-reflector.md)) | 68 C (same 73 C cutoff in `fs_ext.h`; S3 runs at 240 MHz without a rest: ~55 C on a desk) |
| Panorama FFT | up to 4096 points | up to 4096 points |
| Continuous modes of ESP-SDR (`SPEC`, `RING`, `IQS`) | `SPEC` with 256 points | all of them; the second core is started by the first such command. `IQS` is the one for [SDR++](../docs/SDR_PROGRAMS.md) |

### I/Q orientation: the same on both chips
The samples on the wire are **(I, -Q)**: the true signal is `I - jQ`, and bin `+f` of a plain FFT is the radio frequency `LO - f`. This is the format of [ESP-SDR](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65b/docs/protocol.md) for all its chips. It is not a fault of the S3, and `FSID` says it: `iq_invert=1`. Every decoder and panorama here undoes it already. For your own program: negate Q first.

Checked on a real S3 with Bluetooth LE off the air, 12 recordings on the three advertising channels: `decoders/c6_band_det ble` found **82 packets with a correct CRC-24, and 0** in the same recordings with the sign of Q flipped.

### Lines that are not in the sky
Measured on one S3 on a desk, close to a Wi-Fi access point:
- **A comb with a tooth on every whole MHz from the tuning,** up to 30 dB high, at every tuning, but only at high gain (index 75, not 40) and only now and then. It comes from outside: 1 Mb/s Wi-Fi beacons repeat their spreading code every microsecond, and the mixer rectifies a strong one. Most bursts fell on two fixed places in a raster of 102.4 ms, the beacon interval, and they repeated themselves after exactly 1 us (correlation 0.7 to 0.95 in 34 of 35 bursts; after half a microsecond 0.04 to 0.63), and lay on one line of the I/Q plane. On a board without a switch `decoders/bands.py` therefore sweeps twice, the second time 0.5 MHz higher, so that the teeth do not pile up. In 16 rounds over six bands this left 91 unexplained lines; two sweeps with the same tuning left 444. Reduced, not gone.
- **Harmonics of the board's clocks:** steady lines on multiples of 8 MHz, for example 1872, 2000, 2080, 2160, 2256, 2320, 2352, 2448 and 2640 MHz. They stay where they are when the tuning moves.
- **Wi-Fi itself lifts the whole spectrum** in short bursts. Distance to the access point helps against all of it.

Without a switch there is no way to prove from one sweep that a line comes through the antenna. Take a decoded message as proof, not a hump.

## What "receive only" means here
- No command transmits. There is no frame-sending code in the image: `scripts/firmware_tx_audit.py` disassembles it, for the C6 and the S3, and fails if there is.
- `TXAUDIT` answers `rx_only=1 boot_cal_tones=N after_boot_blocked=M`. The observatory asks for it when it connects, at the start and end of every round, and after each panorama and cell look. Every timed capture (`TBEND`) and panorama (`PNEND`) also ends with the same blocked count `M` (`tones_after`), and the observatory checks that too. If `M` is ever not 0, or if `N` changes while the connection is open, the receiver stops. Another `N` means that the board has restarted unasked.
- **The limit:** Espressif's closed PHY library calibrates itself at every boot and makes a few dozen short test tones inside the chip while doing so (44 to 77 seen), as in every ESP-IDF image that uses the radio. If you need silence even then, cover the antenna port during boot.
- A command of our own test version switched the antenna port in a pattern (backscatter). That is not a transmitter, but it does put a modulated reflection on the air, so it is not in this release.

## Commands
Text lines over USB. How the timed snapshots, the fast retuning and the audit work, and how to use them from your own program: [RF_TECHNIQUES.md](../docs/RF_TECHNIQUES.md). Everything is described in the headers: `fs_ext.h` (`FSID TEMP TXAUDIT PLLD ANT TB`), `fs_gps.h` (`PPS CN0`), `p3a_ext.h` (`PF PL PB PN SY RR RW CC P3ID`; `P3ID` wants a number after it, as in `P3ID 0`). `RW` writes only in the synthesiser and clock blocks.

Two more, on the C6 only, are for experiments and need no change in normal use. `QUIET 0|1|2` sets what the CPU does during a snapshot: poll the dump engine (0, the default), only count cycles (1), or that on the 40 MHz crystal (2). `PBUS 0|1` sets whether the analog bus returns to its normal mode before the gain is written (1, the default).

The `ANT` command drives GPIO3 and GPIO14, the antenna switch of the Seeed XIAO ESP32-C6. On a fixed-antenna C6 board (such as the M5Stack Unit C6L), build with `NO_RF_SWITCH=1 firmware/build.sh` (or `-DFS_NO_RF_SWITCH=1`) so `FS_SWITCH=0` and no pin is touched ([docs/UNIT_C6L.md](../docs/UNIT_C6L.md)). On a no-switch C6 build, the S3, and the ESP32 no pin is touched: `ANT 0` answers `OK ANT 0 no_rf_switch`, `ANT 1` and `ANT 2` answer `ERR no_rf_switch`. `FSID` ends with `has_rf_switch=0` or `1`.

### Below 1842 MHz
`FREQ` takes any number from 100 to 6000 and answers `OK`, but ESP-SDR switches the 5/6 divider on only from 1842 to 2209 MHz. Below that the oscillator is asked for a frequency that it does not reach, and the receiver stands somewhere else: an ESP32-S3 stood at 2195 MHz after `FREQ 1812`, `FREQ 1823` and `FREQ 1835` alike. Send `SY` after it, with 6/5 of the frequency in kHz and a `1` for the divider:
```
FREQ 1835
SY 2202000 1
```
That holds for every `TB` until the next `FREQ` or `PN`. `PN` sets the divider by itself. `observatory/receiver.py` does all this since v1.6.0, with the firmware as it is: nothing has to be flashed again. Checked on a real S3 by harmonics of the board's own clocks, which stay on 1824 and 1840 MHz while the LO moves: with the LO on 1835 MHz the line at 1840 stood 28 dB over the noise, with `FREQ` alone there was none.

**On a C6 this clock-harmonic check has not been made,** but [an independent UK report](https://github.com/Keven-Crick/esp32-space-observatory/issues/8#issuecomment-8160826822) decoded LTE on 1807.6 and 1821.3 MHz with a XIAO ESP32-C6. The same two functions tune its panoramas, and its synthesiser was measured down to 1777 MHz here, though [ESP-SDR's table](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65b/docs/rx-controls.md#measured-reception-range) says that their C6 did not receive a test tone at 1850 MHz, while their S3 did. Reports from a C6 in Band 3 are very welcome.
