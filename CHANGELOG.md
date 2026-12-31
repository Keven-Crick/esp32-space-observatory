# Changelog

Every version, newest first. The [release pages](https://github.com/Keven-Crick/esp32-space-observatory/releases) have the details and the firmware files. To update: `scripts/update.sh`, and from v1.6.2 or older `git pull && scripts/update.sh`. Dates are UTC.

**Do I have to flash my board again?** No. The firmware for the ESP32-C6 has not changed since v1.2.0. That for the ESP32-S3 has changed since v1.3.0 only for an optional [GPS module](docs/GPS_MODULE.md) and for a faster COM socket.

## Unreleased
- **Fixed: satellites that could stay without a name because their Doppler drifts fast.** `c6_live_det` sometimes reported only half of a fast drift or less, mostly above 60 Hz/s. After the next pause in the recording it could then lose the satellite before SIB1 was read. Now it searches Doppler and drift together, and no longer judges the drift by the few seconds next to a pause. Across 384 identical synthetic recordings of weak satellites up to 120 Hz/s, drift is within 15 Hz/s in 319 of 384 vs 264 of 384 before (on the 322 recordings found by both, 315 of 322 vs 264 of 322, max error 36 vs 153 Hz/s; 326 vs 323 found). Across 12 real ESP32-C6 recordings (27 measurable cells), drift is within 20 Hz/s in 20 of 27 vs 18 of 27 before (6 vs 9 off by >40 Hz/s; 50 vs 49 cells found, 36 SIB1 each); real drifts above 120 Hz/s are not yet covered.
- **Added: an ESP32-S3 can share on ListenToSpace.com, too.** Until now only an ESP32-C6 could. Start it with `--share-listentospace-public`; you do not have to flash anything. An ESP32-S3 has no antenna switch, so its card has no SiriusXM and no antenna indicator. All else is the same.
- **Added: look before you share (`--preview-listentospace-public`).** The observatory runs as usual, and after every ten minutes the terminal shows exactly the report that would become public with your options. Nothing is sent to ListenToSpace, and no key is made ([guide](docs/JOIN_LISTENTOSPACE.md#look-before-you-share)).
- **Added: GPS and BeiDou satellites next to Starlink on your public card, if you want them there (`--share-gnss-satellites`, or `SHARE_GNSS_SATELLITES=1` in `.env`).** They are heard by an optional GPS module, not by the radio of the ESP32. The new `observatory/gnss_pipe.py` reads any module that speaks NMEA ([how to connect it](docs/OPTIONAL_HARDWARE.md#gps-module)); an ESP32-S3 with the [module on the board](docs/GPS_MODULE.md) needs no extra program. The position that the module finds never leaves your computer, but the list shows roughly in which region of the Earth you are and, together with your map cell, which way your window faces ([what it gives away](docs/JOIN_LISTENTOSPACE.md#show-gps-beidou-and-siriusxm-too-optional)). Off until you add it. `gnss_pipe.py` is tested with synthetic NMEA, not yet with a real module.
- **Added: SiriusXM on your public card, if you want it there (`--share-siriusxm`, or `SHARE_SIRIUSXM=1` in `.env`):** carrier energy on SiriusXM satellite frequencies (not decoded). It needs `REGION=US` and a board with an antenna switch, such as the XIAO ESP32-C6. It shows that you are in or near North America. Off until you add it.
- **Changed: a report says less than before.** It no longer lists which satellites were heard in the two minutes before it was sent. Nothing used that list.
- **Added: your days on the [reception map](https://listentospace.com/#map), if you want them there (`--share-reception-history`, or `SHARE_RECEPTION_HISTORY=1` in `.env`).** The map shows where stations measured satellites, day by day. It keeps daily totals of your map cell for a year, without names of satellites and without times. It is off until you add it, also for stations that share already: their summaries are still gone after 15 to 20 minutes ([what it keeps, and what it gives away](docs/JOIN_LISTENTOSPACE.md#keep-your-days-on-the-reception-map-optional)).
- **Improved: `--withdraw-listentospace-public` also works months later.** If the key of your station has expired by then, it is renewed first, and everything public of your station is taken back.
- **Fixed: a station that hears a satellite in every round sweeps all its bands again.** Since v1.6.23 the other bands wait for up to three rounds while a satellite is there. With one in every round it was then always the same half that got its turn: in the US for example 2320-2345 (SiriusXM), 2400-2484 and 2110-2180 MHz were not swept again, and the extra looks at known towers were missing. Now both halves take turns, each at least every eighth round.
- **Added: a GPS module on an ESP32-S3 can measure the crystal, without an LTE tower ([docs/GPS_MODULE.md](docs/GPS_MODULE.md)).** Five wires to a module such as the ATGM336H, and its pulse gives the error of the crystal every second, also while the chip warms up. On one board, with the frame timing of an LTE tower as the referee, 0.023 ppm were left while the chip warmed up (47 Hz at 2 GHz) and 0.010 ppm when it was warm (19 Hz). That is the crystal and the sampling clock. The synthesiser of the S3 can be up to 366 Hz low by itself, and the pulse does not correct that. With real satellites there is one short run so far: 15 cells, 5 of them with SIB1. It needs a new S3 firmware, for now built from source. The position is never stored or sent. Boards without a module go on as before.
- **Improved: an ESP32-S3 on its COM socket sends 11 snapshots per second instead of 5.** With the new firmware and a CH343 bridge the observatory uses 2 Mbaud, and gives the board back at the old rate.
- **Fixed: an ESP32-S3 on its COM socket could not find any satellite.** At 921600 baud it sends 5 snapshots per second, and `c6_live_det` skipped every 2 s with fewer than 15 of them: at that pace, all. With fewer than 12 per second it now goes by the number of snapshots instead of by seconds. In three recordings of 84 s from such a board it found nothing before, and now 16 cells, 4 of them with SIB1. An ESP32-C6 read two of these messages at the same time, with the same bytes. At 12 per second and more the results are the same as before.

## [v1.6.23](docs/RELEASE_NOTES_v1.6.23.md), 31 December 2026
**How to update:** `./scripts/update.sh` (no reflashing needed).
- **Added: reproducible before/after experiment comparison mode (`scripts/compare_runs.py`, `/api/export/compare.json`, `/api/export/compare.csv`).** Compare antennas, windows, reflectors, boards, or day-vs-night runs from `data/live.jsonl*` or a running local observatory with privacy-safe CSV, JSON, and Markdown exports ([docs/EXPERIMENTS.md](docs/EXPERIMENTS.md)). All cells of one phone mast count once, cells whose decoded SIB1 shows a different mast in the second run are excluded with a warning, and verdicts (`terrestrial only`) require at least 6 shared masts via an exact sign test. Satellite metrics stay descriptive, because looks within one pass are not independent and an antenna facing a tower may see less of the sky.
- **Added: a second look at satellites that only the whole recording shows ([#38](https://github.com/Keven-Crick/esp32-space-observatory/pull/38) by `@asleugim`).** If a weak or late-arriving beam only appears across the full 450-snapshot blind recording without its SIB1 name, the receiver now aims 280 locked 40 ms snapshots at it right away (`blind, then locked 40 ms`) and preserves the first finding if USB fails ([how](docs/RF_TECHNIQUES.md#2-waiting-for-one-message-the-40-ms-lock)). Tested with a synthetic satellite and on the air with an LTE tower, not yet with a satellite.
- **Improved: 40 ms lock on slow computers and next to cellular masts.** The receiver now accounts for host decoding time when aiming, and `c6_live_det` tracks a satellite across unrecorded host-decoding pauses up to 20 to 30 s (depending on drift rate, up from ~8 s; genuine recorded RF gaps still expire after 9 s). The planner also skips cells whose SIB1 cannot be read (such as a 10 MHz mast on the satellite frequency). Tested with synthetic signals.
- **Improved: faster satellite pass tracking without losing background bands.** When a satellite is actively overhead, background panorama sweeps defer for up to 3 rounds so more of the brief pass is captured, then catch back up automatically so cellular towers, SiriusXM, Bluetooth LE, and spectrum bands never starve. Normal rounds also scan 2.4 GHz every second round instead of redundantly every round.
- **Added: skip unwanted spectrum bands from `.env` (`SKIP_BANDS=5745-5825`).** Add `SKIP_BANDS=5745-5825` to `.env` and restart to skip 5.8 GHz sweeps and free up scan time and screen space (requested by [@thebaldgeek](https://github.com/thebaldgeek), [#14](https://github.com/Keven-Crick/esp32-space-observatory/issues/14)).

## [v1.6.22](docs/RELEASE_NOTES_v1.6.22.md), 31 December 2026
**How to update:** `./scripts/update.sh` (no reflashing needed).
- **Results survive restarts:** your page reloads recent history from `data/live.jsonl` after an update or reboot without re-sending old records ([#31](https://github.com/Keven-Crick/esp32-space-observatory/pull/31) by `@asleugim`, [#32](https://github.com/Keven-Crick/esp32-space-observatory/pull/32) by `@uselessbusinessclown`).
- **Better reception in Japan and near strong towers:** decodes NTT docomo's 144-bit satellite messages (`2132.5 MHz`, thanks to `@FlexGear_AI`) and fixes calibration masking near strong towers ([#34](https://github.com/Keven-Crick/esp32-space-observatory/pull/34), [#36](https://github.com/Keven-Crick/esp32-space-observatory/pull/36) by `@uselessbusinessclown`).
- **Smoother `/tv`, `/kiosk`, and photo frames:** fixes ceiling-mode view switches, older Smart TV drawing, automatic tab reload on updates, and clean e-ink quiet-band rendering ([#33](https://github.com/Keven-Crick/esp32-space-observatory/pull/33) by `@uselessbusinessclown`).
- **Cleaner Windows setup, USB reconnects, drive testing, and service scripts:** handles Windows Notepad `.env` files, USB disconnects, `drive_test.py` GPS/Windows `COM` fixes, and safer `install-service.sh` / `update.sh` scripts ([#34](https://github.com/Keven-Crick/esp32-space-observatory/pull/34), [#35](https://github.com/Keven-Crick/esp32-space-observatory/pull/35), [#37](https://github.com/Keven-Crick/esp32-space-observatory/pull/37) by `@uselessbusinessclown`).

## [v1.6.21](docs/RELEASE_NOTES_v1.6.21.md), 30 December 2026
- **Fixed: C decoders opening recordings inside non-ANSI parent folders on Windows.** `receiver.tool()` now runs each decoder in the recording's folder with the bare filename, and `docs/WINDOWS.md` / `README.md` reflect clean Windows 11 (x64) verification of MSYS2 decoder builds, demo mode, and real NTFS credential/junction checks (plus normal-PowerShell and Smart App Control notes).

## [v1.6.20](docs/RELEASE_NOTES_v1.6.20.md), 30 December 2026
- **Fixed: a receiver that never found a tower.** On an ESP32-C6 the crystal was only searched to 12 ppm, and a generic board was 31 ppm off. Now the search goes on to 40 ppm when nothing decodes within 12, and it tells a tower from its image 100 kHz away. Next to strong towers the receiver was overloaded at its fixed gain; now it finds a lower one and records again. And outdoors, where the crystal follows the temperature, it looks for a tower again after six looks without one, not only after 6 hours ([#24](https://github.com/Keven-Crick/esp32-space-observatory/issues/24)).

## v1.6.5 through v1.6.19, 29-30 December 2026
Summary of the releases between `v1.6.4` and `v1.6.20` (each release page has full details):
- **Living-room TV view, ceiling mode, and live video stream ([v1.6.12](docs/RELEASE_NOTES_v1.6.12.md), [v1.6.13](docs/RELEASE_NOTES_v1.6.13.md), [v1.6.15](docs/RELEASE_NOTES_v1.6.15.md), [v1.6.16](docs/RELEASE_NOTES_v1.6.16.md)):** added `/tv` for big screens and ceiling projection (`?ceiling=1`), synced kiosk show/hide switches, and tuned `/api/stream.mjpeg` frames to play cleanly in VLC on Android ([#26](https://github.com/Keven-Crick/esp32-space-observatory/issues/26)).
- **More countries, networks, and hardware ([v1.6.5](docs/RELEASE_NOTES_v1.6.5.md), [v1.6.6](docs/RELEASE_NOTES_v1.6.6.md), [v1.6.9](docs/RELEASE_NOTES_v1.6.9.md), [v1.6.11](docs/RELEASE_NOTES_v1.6.11.md), [v1.6.14](docs/RELEASE_NOTES_v1.6.14.md), [v1.6.19](docs/RELEASE_NOTES_v1.6.19.md)):** added Brazilian carrier names and live-page network labels, decoded towers with nonzero SIB1 padding ([#22](https://github.com/Keven-Crick/esp32-space-observatory/issues/22)) and LTE-M support ([#23](https://github.com/Keven-Crick/esp32-space-observatory/issues/23)), added multi-band satellite rotation (`SAT_FREQS_MHZ`), Windows PowerShell host support, optional UART0 S3 console builds ([#25](https://github.com/Keven-Crick/esp32-space-observatory/issues/25)), and opt-in switchless firmware builds for the M5Stack Unit C6L.
- **Thermal comfort, auto-reload, and local drive-test tool ([v1.6.7](docs/RELEASE_NOTES_v1.6.7.md), [v1.6.8](docs/RELEASE_NOTES_v1.6.8.md), [v1.6.10](docs/RELEASE_NOTES_v1.6.10.md), [v1.6.17](docs/RELEASE_NOTES_v1.6.17.md), [v1.6.18](docs/RELEASE_NOTES_v1.6.18.md)):** raised the default ESP32-C6 thermal pause limit to `65 C` with a clear cooling notice, added automatic tab reload after server updates, and added the local-only `scripts/drive_test.py` cell-tower scanner and live dashboard.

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
