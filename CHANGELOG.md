# Changelog

Every version, newest first. The [release pages](https://github.com/Keven-Crick/esp32-space-observatory/releases) have the details and the firmware files. To update: `scripts/update.sh`, and from v1.6.2 or older `git pull && scripts/update.sh`. Dates are UTC.

**Do I have to flash my board again?** No. The firmware for the ESP32-C6 has not changed since v1.2.0, and that for the ESP32-S3 not since v1.3.0.

## [v1.6.22](docs/RELEASE_NOTES_v1.6.22.md), 31 December 2026
- **Added: recent results survive restarts ([#31](https://github.com/Keven-Crick/esp32-space-observatory/pull/31), [#32](https://github.com/Keven-Crick/esp32-space-observatory/pull/32)).** On startup, `Store.load()` reloads up to 8 MiB from the tail of `data/live.jsonl` (and `.1` after rotation) into memory and `Survey` without re-logging or sending old records to collectors/ListenToSpace, rejects `NaN`/damaged lines, keeps an unterminated `.1` tail from swallowing line 1 of `live.jsonl`, and labels sweeps older than 10 minutes truthfully on `/kiosk` and rendered frames (thanks to `@asleugim` and `@uselessbusinessclown`).
- **Fixed: decode 144-bit SIB1 blocks (NTT docomo `440-26`, `2132.5 MHz`) and harden decoders & cell reader ([#36](https://github.com/Keven-Crick/esp32-space-observatory/pull/36)).** Added `144`-bit SIB1 (`K = 168`) to blind PDSCH SIB1 tables in `decoders/c6_live_det.c` and `decoders/onchip/rx.c` and updated Japan/Brazil docs (thanks to `@FlexGear_AI`); `c6_live_det` now uses the decoded MIB PHICH layout, retries remaining CCEs when a candidate block fails CRC, and uses 64-bit frame counters; `tower_sib1` bounds PDCCH candidates by available CCEs; `onchip/rx.c` eliminates signed-overflow/aliasing UB and fixes Doppler-killed track events; `sib1_check.py` accepts `tdd-Config-v1130` on TDD cells; and `lib/esp32_cell_reader.c` rejects non-canonical/zero-length UPER fields and short NR entry overflows immediately (thanks to `@uselessbusinessclown`).
- **Fixed: `/tv`, `/kiosk`, main-page polling, and photo-frame rendering ([#32](https://github.com/Keven-Crick/esp32-space-observatory/pull/32), [#33](https://github.com/Keven-Crick/esp32-space-observatory/pull/33)).** `UI_REV` now hashes all static assets and `/tv` + `/kiosk` auto-reload on update, `/tv` exits ceiling mode cleanly and preserves `show_bands`/`show_decodes` across OLED pixel shifts with a `roundRect` fallback for older Smart TVs, `app.js` bounds polling with timeouts and an in-flight guard, and `frame_render.py` fixes portrait/square `view=radar` overflow, 1-bit e-ink quiet-band shading, and explicit `fc_mhz: null` (thanks to `@uselessbusinessclown`).
- **Fixed: `±40 ppm` crystal retry masking, USB-disconnect recovery, Windows UTF-8 BOM configs, attribution finiteness, and member sender cleanup ([#34](https://github.com/Keven-Crick/esp32-space-observatory/pull/34)).** `receiver.calibrate()` tracks probed offsets so a failed PSS peak cannot mask a real tower in the `±40 ppm` pass, USB disconnect `close()` errors retry cleanly, `settings.py` reads UTF-8 with BOM and tab-separated `#` comments, `attribution.py` rejects non-finite inputs, and `member_sender.py` clears/prunes 4 h reception blocks on opt-out (thanks to `@uselessbusinessclown`).
- **Fixed: `scripts/drive_test.py` FIFO deadlock, Windows `COM` ports, NMEA fix-loss clearing, `gpsd` `altMSL: null` fallback, and cleanup ([#35](https://github.com/Keven-Crick/esp32-space-observatory/pull/35)).** Non-blocking FIFO reads and deadlock-free thread shutdown, Windows `COM<N>` recognition, void NMEA sentence fix clearing, `altMSL`/`alt`/`altHAE` fallback, `.tmp` GeoJSON cleanup, guaranteed `ANT 0`/port release on exit, and re-enabled missed-cell/burst-start GPS alignment tests (thanks to `@uselessbusinessclown`).
- **Fixed: build, service, update, board-check, survey export, and release scripts ([#32](https://github.com/Keven-Crick/esp32-space-observatory/pull/32), [#37](https://github.com/Keven-Crick/esp32-space-observatory/pull/37)).** `follow()` normalizes 32-char `+00:00` add-on timestamps, `survey.py`/`export_survey.py` order rotated logs oldest-first, support intermixed `--json` options on Python 3.11/3.12, and bridge out-of-order passes, `firmware/build.sh` validates target and isolates `UART_CONSOLE=1` in `build-s3-uart`, `install-service.sh` prevents systemd directive injection and writes units atomically (`0644`), `update.sh` handles custom wrappers and space-quoted paths, `check_board.py` aligns C6 pause temperature to `65 °C`, and `test_repo.sh`/`release.sh` validate CLI args and tags strictly (thanks to `@uselessbusinessclown`).

## [v1.6.21](docs/RELEASE_NOTES_v1.6.21.md), 30 December 2026
- **Fixed: C decoders opening recordings inside non-ANSI parent folders on Windows.** `receiver.tool()` now runs each decoder in the recording's folder with the bare filename, and `docs/WINDOWS.md` / `README.md` reflect clean Windows 11 (x64) verification of MSYS2 decoder builds, demo mode, and real NTFS credential/junction checks (plus normal-PowerShell and Smart App Control notes).

## [v1.6.20](docs/RELEASE_NOTES_v1.6.20.md), 30 December 2026
- **Fixed: a receiver that never found a tower.** On an ESP32-C6 the crystal was only searched to 12 ppm, and a generic board was 31 ppm off. Now the search goes on to 40 ppm when nothing decodes within 12, and it tells a tower from its image 100 kHz away. Next to strong towers the receiver was overloaded at its fixed gain; now it finds a lower one and records again. And outdoors, where the crystal follows the temperature, it looks for a tower again after six looks without one, not only after 6 hours ([#24](https://github.com/Keven-Crick/esp32-space-observatory/issues/24)).

## [v1.6.4](docs/RELEASE_NOTES_v1.6.4.md), 29 December 2026
- Thanks to @alheir (Argentina, #21), the tower list hides likely copies 16 MHz away, reads past optional LTE hopping fields and keeps cell details when a newer extension follows. Added names for Movistar, Personal and Claro in Argentina.
- Updated the UK results from @denisovan222 (#8), with 58 of 58 names fitting the sky. Thanks to @AboveWeston for prompting the [first station guide](docs/FIRST_STATION.md) and @vincentkoc for [esp-sideband](https://github.com/vincentkoc/esp-sideband).

## [v1.6.3](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.6.3), 29 December 2026
- **First satellites decoded in the UK,** on 1807.6 MHz with an ESP32-C6, by [@denisovan222](https://github.com/denisovan222) ([#8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8)). The settings are in the [guide to regions](docs/REGIONS.md#uk-o2-satellite-18076-mhz-esp32-c6).
- **Added: the towers and satellite passes that you heard, as CSV and JSON,** from the running program or from its log, with every board. Coordinates, area codes, cell numbers, Doppler and exact times are left out ([guide](docs/HEADLESS.md#take-the-results-along-csv-and-json)).
- **Added: SIB1 of satellites is also read in other formats than the one seen over the US.** Its place and length then come from the control message. By [@alheir](https://github.com/alheir) ([#19](https://github.com/Keven-Crick/esp32-space-observatory/pull/19)). Tested with synthetic signals; no satellite that needs it has been heard yet.
- **Added: one line to update, one to run the observatory as a service.** `scripts/update.sh` gets the newest version, builds the decoders, adds `pyserial` if it is missing and restarts the service. `scripts/install-service.sh` makes that service, for Linux with `systemd` ([guide](docs/HEADLESS.md#keep-it-running)). Asked for by [@thebaldgeek](https://github.com/thebaldgeek) ([#14](https://github.com/Keven-Crick/esp32-space-observatory/issues/14)).
- **Fixed: without `pyserial` the page stayed on *starting*,** and only the log had the reason. That happens when the server is started with the Python of the system. Now the page says what is missing and what to do. Found by [@thebaldgeek](https://github.com/thebaldgeek) ([#14](https://github.com/Keven-Crick/esp32-space-observatory/issues/14)).
- Changed: building the decoders no longer prints about 300 lines of warnings about style.
- Changed: a satellite that gets no name because of its orbital elements now says how old they are, and what the limit is.
- Added: the C library in `lib/` knows the networks `234-42`, O2 UK, and `505-11`, Telstra, both Direct to Cell codes.
- Guide: [@justinmclean](https://github.com/justinmclean) has read SIB1 on both satellite channels in Australia, in Hobart and in Sydney, with an ESP32-S3 and a program of his own ([#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)). [What he measured](docs/REGIONS.md#australia-telstra-and-starlink-26225-and-26275-mhz), and what is known about [Japan](docs/REGIONS.md#japan-kddi-and-starlink-21125-mhz).
- Fixed: the tooltip of *RECEIVE ONLY* on the page said that the transmit counters are read before and after every recording. Now it says when they are checked.
- Fixed: one network test could fail on a slow or busy computer, because its make-believe server hung up before it had read the whole request.
- Documentation: what an [ESP32-C6 and an ESP32-S3](README.md#esp32-c6-or-esp32-s3) can each do, and a first evening with an S3; why a station can hear less by day (the board gets too warm). For developers, [how the receiver is driven](docs/RF_TECHNIQUES.md) and a [reference of the decoders](docs/DECODERS.md).

## [v1.6.2](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.6.2), 29 December 2026
- **Fixed: LTE towers that never gave their network name.** SIB1 was only looked for in 3, 6 or 9 resource blocks (4 or 8 on wider carriers). Now every length from 2 to 9 is tried. Found, fixed and tested on real 10 MHz towers in Argentina by [@alheir](https://github.com/alheir) ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)).
- **Fixed: the tower search in the US skipped half of its frequencies.** As soon as one tower was known, 14 of the 28 tunings were never visited again. Also by [@alheir](https://github.com/alheir) ([#16](https://github.com/Keven-Crick/esp32-space-observatory/pull/16)).
- **Fixed: one broken reply from the network could stop the sky view, the reports to a collector or the list of its stations** until the next start, and orbits that were cut short on the way replaced the good copy. Now the program says so, asks again later and keeps the good copy. By [@LC-Linkous](https://github.com/LC-Linkous) ([#17](https://github.com/Keven-Crick/esp32-space-observatory/pull/17)).
- **Added: `scripts/antenna_check.py --region EU`, `APAC` or `AU`** tests the antenna on the cellular bands of that region. Before, it only knew those of the US. Also by [@LC-Linkous](https://github.com/LC-Linkous) ([#18](https://github.com/Keven-Crick/esp32-space-observatory/pull/18)).
- **Changed: a public summary names up to 32 satellites** per 10-minute window, before it was 8. Only for stations that share on ListenToSpace.com.
- Added: the C library in `lib/` knows the network `440-55`, KDDI au.
- Fixed: one network test failed when it happened to run across a 10-minute mark of UTC.
- Fixed: `verify_geometry.py` and `render_views.py` for the printable reflector did not start with build123d 0.15.
- Security policy: it now says exactly when the server ends with exit status 7 after a failed transmit audit.
- Documentation: a shorter README, which says at the top what the observatory cannot decode, new guides for [headless use](docs/HEADLESS.md) and [regions](docs/REGIONS.md), this changelog. In the sharing guide, what a station can give away now comes before how to start.
- Repository: the C decoders share their common code, and code that nothing used is gone. What they print is unchanged.

## [v1.6.1](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.6.1), 28 December 2026
- **Added: the receiver stops when the board has restarted unasked,** which it sees from the count of calibration tones.
- **Added: a written policy that this project never transmits,** with what every release checks and what that cannot show ([SECURITY.md](SECURITY.md)).
- Fixed: a satellite name needs three different cell numbers that fit the sky. One number heard on several networks no longer counts more than once.
- Fixed: a weak LTE tower can no longer spoil the crystal correction.
- Fixed: orbits are renewed as soon as a pause asked for by CelesTrak is over.
- Documentation: README rewritten, a `systemd` service for a Raspberry Pi. Releases are one command, `scripts/release.sh`.

## [v1.6.0](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.6.0), 28 December 2026
- **Added: the page in your network and public sharing work at the same time,** also from `.env` (`SHARE_LISTENTOSPACE_PUBLIC`, `SHARE_COARSE_GRID`). Asked for by [@thebaldgeek](https://github.com/thebaldgeek) ([#13](https://github.com/Keven-Crick/esp32-space-observatory/issues/13)).
- **Fixed: recordings below 1842 MHz were made on the wrong frequency.** LTE Band 3 below about 1840 MHz and satellites on 1807.6 MHz could not be received before.
- Added: `REGION=AU` and a table of Australian carriers (`decoders/carriers.py`).
- Added: [`lib/`](lib/README.md), a C library that reads LTE MIB and SIB1 and 5G SIB1, with an example for the M5Stack CoreS3.
- Added: the crystal correction follows LTE towers all the time, and a carrier that stays still is marked as a likely ground tower.
- Added: with a map cell, a shared summary also says how well the station receives.
- Fixed: after an HTTP 403, 429 or 5xx, CelesTrak is left alone for as long as it asks.
- Fixed: a ground tower with the cell number of a satellite, but another network or frequency, can no longer borrow its name.

## [v1.5.0](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.5.0), 27 December 2026
- **Added: sharing on ListenToSpace.com** with `--share-listentospace-public`, for the ESP32-C6. Off by default.
- **Changed: a satellite gets its name only after three tests:** its number, its orbit at that moment, and its motion. Prompted by a [review](https://github.com/RueClaw/public-data/blob/main/reviews/esp32-space-observatory.md) by RueClaw.
- **Fixed: many errors in the decoders, the collector, the server and the scripts,** found and fixed by [@uselessbusinessclown](https://github.com/uselessbusinessclown) ([#9](https://github.com/Keven-Crick/esp32-space-observatory/pull/9), [#10](https://github.com/Keven-Crick/esp32-space-observatory/pull/10), [#11](https://github.com/Keven-Crick/esp32-space-observatory/pull/11), [#12](https://github.com/Keven-Crick/esp32-space-observatory/pull/12)).
- **If you run a collector:** its database gets a new column at the first start, and older versions cannot write to it afterwards. Make a copy first.
- Added: settings to try O2 Satellite in the UK, after a lead by [@denisovan222](https://github.com/denisovan222) ([#8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8)).

## [v1.4.0](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.4.0), 27 December 2026
- Added: regions `EU` and `APAC`, and `SAT_FREQ_MHZ` for another satellite frequency.
- Added: `--allow-listentospace` lets ListenToSpace.com show your station in your own browser.
- Added: a receive-only bridge for the [Flipper Zero](addons/flipper/README.md).
- Fixed: band sweeps of an ESP32-S3 in `/kiosk` and `/api/frame.png`.
- Documentation: corrections by [@LC-Linkous](https://github.com/LC-Linkous) ([#6](https://github.com/Keven-Crick/esp32-space-observatory/pull/6)).

## [v1.3.0](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.3.0), 26 December 2026
- **Added: the ESP32-S3,** with a ready-made firmware file.
- Added: pictures for photo frames, a full-screen page for tablets, and a layout for phones ([guide](docs/PHOTO_FRAME.md)).
- Changed: the printable frame of the reflector, now without supports ([v2](hardware/reflector/README.md)).

## [v1.2.0](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.2.0), 26 December 2026
- **Added: a ready-made firmware file for the ESP32-C6,** flashed in two minutes without ESP-IDF.
- Added: `--host` and `--port`, to open the page from another computer. Asked for by [@thebaldgeek](https://github.com/thebaldgeek) ([#1](https://github.com/Keven-Crick/esp32-space-observatory/issues/1)).
- Added: a build guide, a board check and an antenna check ([#2](https://github.com/Keven-Crick/esp32-space-observatory/pull/2)), and issue forms ([#3](https://github.com/Keven-Crick/esp32-space-observatory/pull/3)), all by [@LC-Linkous](https://github.com/LC-Linkous).
- Fixed, all found by [@LC-Linkous](https://github.com/LC-Linkous): *Pause* frees the serial port, the server starts in a terminal with ESP-IDF, and the test run no longer trips over a `.venv`.

## [v1.1.0](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.1.0), 26 December 2026
- Measured: a steel mesh 45 mm behind the antenna raises satellite radio by 1.7 to 2.8 dB ([table](docs/window-reflector.md)). **Correction:** the files of this tag overstate the gain for Starlink. It was 9 to 14 %, not 25 to 28 %.
- Measured: with the phase correction of the 5G decoder, 158 of 165 cells got their ID on the air, without it 91 of 136.

## [v1.0.0](https://github.com/Keven-Crick/esp32-space-observatory/releases/tag/v1.0.0), 25 December 2026
- First release: receive-only firmware for the ESP32-C6, decoders for Starlink Direct to Cell, LTE, 5G NR, Bluetooth LE and satellite radio, the live page with a demo, positioning without GPS, and a collector.
