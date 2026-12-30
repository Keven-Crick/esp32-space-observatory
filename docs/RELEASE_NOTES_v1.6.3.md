**It works in the UK, and an ESP32-S3 is worth plugging in on the first evening.** [@denisovan222](https://github.com/denisovan222) has decoded Starlink Direct to Cell on 1807.6 MHz with a $6 ESP32-C6 behind a window. New in the program: the phone towers and satellite passes that you heard, as a table for your spreadsheet. **An update is one line from now on.** New by [@alheir](https://github.com/alheir): the satellite decoder also reads formats that the US network does not use.

**To update:** in the folder of the repository, on macOS with `CC=gcc-16 NATIVE=-mcpu=native` before the second command:
```bash
git pull && scripts/update.sh
```
It restarts the observatory if that runs as a service, or shows the line that starts it. The next time, `scripts/update.sh` alone is enough.

**Nothing has to be flashed.** The firmware files are byte for byte the ones you have: the C6 file is unchanged since v1.2.0, the S3 file since v1.3.0.

## The UK, 28 December 2026
An independent report, in [#8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8). We have not seen the raw data. On the same day, some hours earlier, two people in Japan posted that they had heard satellites as well: [what we know about that](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/REGIONS.md#japan-kddi-and-starlink-21125-mhz).

| | |
|---|---|
| Board and antenna | Seeed XIAO ESP32-C6 with the firmware of v1.2.0, a wideband LTE sticker for 700 to 2700 MHz, indoors behind a window, no amplifier |
| Settings | `REGION=EU`, `SAT_FREQ_MHZ=1807.6` |
| Satellites | the first six SIB1 in about two hours, all with the network codes `234-02` and `234-42` |
| Width of the carrier | 5 MHz: the MIB said `rb = 25` on all 10 decodes with a number |
| Names that fit the sky | 7 of 7, no misfits |
| On the ground | the MIB of an LTE tower on 1821.3 MHz, and a fixed cell on 1807.6 MHz itself, seen 14 times without a SIB1 |

So a C6 does hear Band 3 below 1842 MHz, and in this one report the satellite numbers follow the same rule as in the US. **One station is not enough to rely on that: at v1.6.3 we advised leaving public sharing off in the UK** *(current guidance: public sharing is off by default and optional everywhere; see [docs/REGIONS.md](REGIONS.md#a-satellite-on-another-frequency) and [docs/JOIN_LISTENTOSPACE.md](JOIN_LISTENTOSPACE.md#start))*. To try it yourself:
```bash
SAT_FREQ_MHZ=1807.6 .venv/bin/python3 observatory/server.py --region EU
```
[The guide for the UK](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/REGIONS.md#uk-o2-satellite-18076-mhz-esp32-c6). Reports from other places help, also if you heard nothing.

## You have an ESP32-S3?
With this program it has not decoded a satellite yet, but it reads LTE towers with the name of the network ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)), Bluetooth, and the spectrum from 1.83 to 2.8 GHz. The README now says at the top [what each of the two chips can do](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/README.md#esp32-c6-or-esp32-s3), and has [a first evening with an S3](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/README.md#first-evening-with-an-esp32-s3).

## Added
- **One line to update, one to run it day and night.** [@thebaldgeek](https://github.com/thebaldgeek) ([#14](https://github.com/Keven-Crick/esp32-space-observatory/issues/14)) updated, and the receiver did not come back: started with the Python of the system, which has no `pyserial`, the page said *starting* and nothing else. Installing it as a service was no easier.
  - `scripts/update.sh` gets the newest version, builds the decoders, adds `pyserial` to `.venv` if it is missing, and restarts the service.
  - `scripts/install-service.sh` makes that service on Linux with `systemd`, for example on a Raspberry Pi. It starts with the computer. It opens the page to your network, or shares, only if you say so: [the options](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/HEADLESS.md#keep-it-running).
  - If your service was made with the text of our older guide, it may start the wrong Python. `scripts/update.sh` notices, and shows the line that puts it right.
- **Towers and satellite passes as CSV and JSON.** While the program runs, open `http://127.0.0.1:8080/api/export/towers.csv`; the other three are `towers.json`, `passes.csv` and `passes.json`. Or in a terminal, also from the log, which goes back one to two days:
  ```bash
  python3 scripts/export_survey.py towers > towers.csv
  python3 scripts/export_survey.py passes data/live.jsonl* > passes.csv
  ```
  It works with both chips and with `--demo`, and the page looks as before. **Your coordinates, area codes, cell numbers, Doppler and exact times are not in it.** Cell IDs with their frequency can still be looked up on public maps: [what to think of before you post a file](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/HEADLESS.md#take-the-results-along-csv-and-json).
- **SIB1 of satellites in other formats,** by [@alheir](https://github.com/alheir) ([#19](https://github.com/Keven-Crick/esp32-space-observatory/pull/19)). The decoder looks where the US network puts this message first. If it is not there, it now reads from the control message where it is, on how many resource blocks, after 3, 2 or 1 control symbols. The satellites in the UK did not need this. It has been tested with synthetic signals only.
- **Australia: both satellite channels read, in two cities.** [@justinmclean](https://github.com/justinmclean) decoded SIB1 on 2622.5 and 2627.5 MHz in Hobart and in Sydney, with an ESP32-S3 and a program of his own, [ESP32 Tower Compare](https://github.com/justinmclean/esp32-tower-compare) ([#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)). The network code was `505-11`, where Telstra's towers send `505-01`. The tables and the library in `lib/` now know it as *Telstra (Direct to Cell code)*, and the guide has [what he measured](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/REGIONS.md#australia-telstra-and-starlink-26225-and-26275-mhz). With this project nobody has reported a satellite from Australia yet.
- **Japan:** the guide has [the settings for 2112.5 MHz, and two reports from X](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/REGIONS.md#japan-kddi-and-starlink-21125-mhz). We have seen no recordings. The one that names a satellite and a time fits the orbit of that satellite.
- **For developers:** [how the receiver is driven](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/RF_TECHNIQUES.md) (snapshots on an exact cycle, fast retuning, tuning below 1842 MHz, false lines, the crystal, the transmit audit) and a [reference of the decoders](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/docs/DECODERS.md) (commands, JSON, recording format, C library).
- The C library in `lib/` knows the network `234-42`, O2 UK.

## Changed
- **Without `pyserial`, the page now says what is missing and what to do.** The receiver used to end without a word, also after `pip install serial`, which is another package.
- **A satellite that gets no name says why, with numbers.** Two of the UK satellites stayed unnamed because their public orbits were more than 72 hours old. The page only said that they were too old; now it says how old they are, and what the limit is.
- The tooltip of *RECEIVE ONLY* now says when the transmit counters are checked: during scans, and the blocked count at the end of each completed timed capture. Nothing else in the files of the web page has changed.
- Building the decoders no longer prints about 300 lines of warnings about style.
- The guide says why a station can hear much less by day than at night: in the sun, a C6 pauses at 53 °C until it is cooler. [If something goes wrong](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/firmware/README.md#if-something-goes-wrong).

## Receive only, permanently
No release will ever add a way to transmit. [What every release checks, and what that cannot show](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/SECURITY.md#permanent-receive-only-policy--what-every-release-checks).

## Checked
`scripts/test_repo.sh`, all 15 steps passed on Linux, on ARM64 and on x86-64:

| Step | Result |
|---|---|
| Checksums and privacy audit | all 187 files in `SHA256SUMS` match, 0 hits |
| Transmit calls in the sources | none |
| C decoders, `gcc -O2 -Wall` | 0 errors |
| Decoders on synthetic recordings, with negative controls | 33 checks passed |
| Live receiver against a synthetic board | 30 checks passed |
| `lib/`, plain and with ASan and UBSan | 36 checks passed, both times |
| Page, export, update and service, network client and collector | 180 checks passed |
| Australia preset and antenna check; crystal calibration and satellite names; Band 3 | 22, 46 and 21 checks passed |
| Positioning, with an invented receiver | found to within 4.2 km; the control finds nothing |
| 2 MS/s over SDIO, with damaged streams | 3 of 3 parts passed |
| Add-on input and Flipper Zero bridge | 29 checks passed |
| Printable parts | 9 STL files closed, 2 3MF files intact |

The two new scripts also ran for real on Debian 12 and 13 with `systemd`, in containers with a synthetic board: the service of the older guide and its repair, an update, new options, a restart of the computer, and a `.venv` whose Python was gone.

**Not checked:** the two scripts on a Raspberry Pi or on macOS. We have not run this version on a real board ourselves, and we have not received Band 3: no tower and no satellite uses it where our boards are. No firmware was built for this version; its sources are those of v1.6.2, byte for byte.

## Files
| File | For | SHA-256 |
|---|---|---|
| `esp32c6-space-observatory-v1.2.0-rx-only-merged.bin` | Seeed XIAO ESP32-C6 | `663809aa4854e16242229a0616ee0dd37785a8f730f1b7e42b8d8e74c4fcc995` |
| `esp32s3-space-observatory-v1.3.0-rx-only-merged.bin` | ESP32-S3 with native USB | `f9f3b2d61333894d25d094f78a93b8903f7bd5beb2e503c10463dbf7c6f271be` |

Both go to address `0x0`: [step by step](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/README.md#with-a-board). Check them with `sha256sum --ignore-missing -c FIRMWARE-SHA256SUMS.txt`. Their source is `firmware/` at [v1.2.0](https://github.com/Keven-Crick/esp32-space-observatory/tree/v1.2.0/firmware) (C6) and [v1.3.0](https://github.com/Keven-Crick/esp32-space-observatory/tree/v1.3.0/firmware) (S3), with [ESP-SDR `3ab3b65b`](https://github.com/ESPARGOS/esp-sdr/tree/3ab3b65b) and ESP-IDF `25fe69f9`. They contain Espressif's binary radio library.

## Thanks
[@denisovan222](https://github.com/denisovan222), for finding the frequency, for trying it, and for answering every question about it. [@alheir](https://github.com/alheir), for a third careful pull request with its own tests. [@justinmclean](https://github.com/justinmclean), for going out to measure in a second city, and for keeping apart what was measured and what is a guess. [@thebaldgeek](https://github.com/thebaldgeek), for saying plainly how hard an update was, and why.

**Built on [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors** (GPL-3.0-or-later, commit `3ab3b65b`). Licence: GPL-3.0, except the parts listed in [NOTICE.md](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.3/NOTICE.md).

**Full diff:** [v1.6.2...v1.6.3](https://github.com/Keven-Crick/esp32-space-observatory/compare/v1.6.2...v1.6.3)
