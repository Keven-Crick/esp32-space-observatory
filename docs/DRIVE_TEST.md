# Cell-tower drive testing (`scripts/drive_test.py`)

A standalone, receive-only, local-only command-line tool (with an optional live local browser dashboard, `--serve 8090`) for logging and watching nearby LTE and 5G NR cell towers with GPS coordinates while moving (idea credited to `@Maticated`). It sweeps your chosen cellular frequencies in a loop using an ESP32-C6 or ESP32-S3 flashed with the observatory firmware, decodes LTE (PSS/SSS/MIB and optional SIB1) and 5G NR (PSS/SSS), tags detections with local GPS (`gpsd` or NMEA 0183), and saves private (`0600`) CSV and optional GeoJSON files for tools like QGIS or spreadsheets.

It reuses the existing receive-only board driver and compiled C decoders (`make -C decoders`), adds zero new Python dependencies beyond `pyserial` (already installed in `.venv` by `scripts/update.sh`), and leaves the main web page and server untouched.

## Quick start

Build the decoders once if you have not already:

```bash
make -C decoders
```

### Live local browser dashboard + `gpsd` (`--serve 8090`)

Roll the antenna up on the window, start `drive_test.py` with `--serve 8090`, and open **`http://127.0.0.1:8090/`** on the laptop or Raspberry Pi in the car:

```bash
.venv/bin/python3 scripts/drive_test.py \
  --freqs 1955,2135,2650 \
  --gpsd \
  --serve 8090 \
  --out drive.csv \
  --geojson drive.geojson
```

`--serve` binds strictly to `127.0.0.1` (default port `8090` if omitted), serves a dark-mode read-only dashboard showing live per-cell frequency, PCI, PLMN/eNB/TAC, relative-SNR bar, rolling SNR sparkline, gain/clip %, and GPS fix/speed, and labels every screen `RX ONLY`, `LOCAL ONLY`, and **Relative uncalibrated SNR (not a calibrated dBm / RSRP RF power meter)**. Cells not decoded on the latest completed look of their LO are clearly marked `ABSENT (HISTORY)` with the current signal gauge suppressed and last-seen round/UTC shown; GPS coordinates are sampled together with UTC at the start of each retained RF burst. `--gpsd` defaults to `127.0.0.1:2947` (or pass `--gpsd HOST:PORT`).

### With an NMEA 0183 serial GPS or log file

```bash
.venv/bin/python3 scripts/drive_test.py \
  --freqs 1842,2140,2650 \
  --region EU \
  --nmea /dev/ttyUSB0 \
  --frames 60 \
  --out eu_drive.csv \
  --geojson eu_drive.geojson
```

Use `--nmea-baud` if your GPS serial port is not `9600` baud. Every `$GPGGA`/`$GNGGA` and `$GPRMC`/`$GNRMC` sentence is checksum-verified in pure Python; lines with bad checksums, void (`V`) status, or zero fix quality are rejected fail-closed.

### Fast sweep without GPS or SIB1

```bash
.venv/bin/python3 scripts/drive_test.py \
  --region US \
  --no-gps \
  --no-sib1 \
  --frames 30 \
  --out bench_scan.csv
```

Press `Ctrl+C` at any time (or pass `--rounds N`) to stop cleanly; the script always releases the antenna switch (`ANT 0` on C6) and closes the serial port.

## Options

| Flag | Default | Meaning |
|---|---|---|
| `--port PATH` | auto-detect | ESP32 serial port (`SERIAL_PORT` env, single Espressif USB device, or `/dev/ttyACM0`) |
| `--freqs MHz[,MHz...]` | region table | Comma-separated whole-MHz LO tunings (each LO covers about `+-6.9 MHz`); validated against your chip's tuning reach |
| `--region US\|EU\|APAC\|AU` | `US` | Uses the built-in tower search list when `--freqs` is omitted, and sets the 5G NR 15/30 kHz subcarrier spacing rule |
| `--frames N` | `30` | Snapshots per look (`20` to `120`; decoders require `>= 20`). `30` (~1.1 s) is fast for MIB + 5G NR; `50` to `80` (~2 to 3 s) gives `tower_sib1` enough even-frame subframes to decode LTE SIB1 reliably |
| `--gain N\|auto` | `auto` | `auto` starts at `75` and steps down `60 -> 45 -> 30` while the median `clip_pct` is above 10%, as next to a strong tower that overloads the ADC (ordinary towers gave at most 5% on our ESP32-S3); or pass a manual integer `0..gain_max` |
| `--ppm FLOAT` | auto | Crystal error in ppm. Falls back to `CLOCK_PPM` env, then `data/clock.json` (written by `observatory/server.py`; not used if it is of another board), then `0.0` |
| `--antenna 0\|1` | `1` | C6 antenna switch (`1` = U.FL external connector, `0` = onboard ceramic); ignored on boards without a switch such as S3 |
| `--sib1` / `--no-sib1` | `--sib1` | Run `tower_sib1` + strict `sib1_check` on MIB-decoded `>= 10 MHz` FDD LTE cells to log PLMN, TAC, CellID and eNodeB ID |
| `--gpsd [HOST:PORT]` | off | Read live `TPV` fixes (`mode >= 2`) from local `gpsd` (`127.0.0.1:2947`) |
| `--nmea PATH` | off | Read checksum-verified NMEA 0183 GGA/RMC from a serial device, FIFO or file |
| `--no-gps` | off | Explicitly log without GPS coordinates |
| `--out PATH` | required | Output CSV path (RFC 4180, created `0600`, flushed every look, spreadsheet formula-safe) |
| `--geojson PATH` | off | Optional RFC 7946 `FeatureCollection` of GPS-fixed detections (created `0600`, atomic `.tmp` + rename updates) |
| `--serve [PORT]` | off | Optional read-only live local browser dashboard on `127.0.0.1:PORT` (default `8090` when flag is given; strict CSP, loopback Host check) |
| `--rounds N` | `0` | Stop after `N` full sweeps (`0` = run until `Ctrl+C`) |

## CSV columns

`ts_utc,lat,lon,alt_m,speed_mps,gps_fix,tech,lo_mhz,fc_mhz,pci,bw_mhz,tier,snr_db_uncalibrated,mib_sigma,plmns,tac,cell_id_hex,enb_id,gain,clip_pct,die_temp_c`

- `ts_utc`: UTC timestamp (millisecond precision) when the capture started.
- `lat`, `lon`, `alt_m`, `speed_mps`, `gps_fix`: local GPS position and fix state (`3D`, `2D`, `no_fix`, `stale`, or `none`). If a live GPS fix goes stale for more than 15 seconds, coordinates are omitted until a fresh fix arrives so tunnel or dropout detections are not stamped with old coordinates.
- `tech`, `lo_mhz`, `fc_mhz`, `pci`, `bw_mhz`, `tier`: `LTE` or `5G NR`, tuned LO MHz, carrier or SSB centre MHz, physical cell ID, LTE bandwidth in MHz (when MIB decoded), and decode depth (`SIB1`, `MIB`, `SYNC` for LTE; `SSS`, `PSS` for 5G NR).
- `snr_db_uncalibrated`: relative decoder SNR in dB (see caveat below). Blank when the decoder could not estimate SNR.
- `mib_sigma`: LTE PBCH MIB detection significance in standard deviations (`>= 8` required for MIB). Blank for 5G NR.
- `plmns`, `tac`, `cell_id_hex`, `enb_id`: LTE SIB1 network code(s), tracking area code, 28-bit cell ID and 20-bit eNodeB ID (only populated when `--sib1` is on and strict bit-level `sib1_check` passes).
- `gain`, `clip_pct`, `die_temp_c`: actual manual gain used for the capture, median `100 * hdr.clip / hdr.n` across the `16,380`-sample snapshots (counts clipped I and Q components from the 4-bit packer, up to `200%` if both I and Q rail on every sample), and ESP32 die temperature in degrees C.

## Scientific and hardware limits

- **Uncalibrated SNR, not a calibrated power meter:** `snr_db_uncalibrated` is the decoder's relative signal-to-noise estimate (LTE CRS or 5G NR PSS). It is useful for comparing relative coverage along a route, spotting handoff boundaries and logging PCI/PLMN/TAC/eNB, **not** as calibrated RSRP, RSSI or dBm. When `--gain auto` steps down near strong towers, check `gain` and `clip_pct` alongside `snr_db_uncalibrated`.
- **Mid-band only:** Measured synthesizer limits are **`1777 to 2929 MHz` on ESP32-C6** and **`1830 to 2799 MHz` on ESP32-S3** (AWS, PCS, Band 1, Band 3 [full on C6, 1830+ MHz on S3], Band 7, Band 30, Band 40, Band 41). **`drive_test.py` tunes directly, and refuses everything outside these limits fail-closed, low-band LTE and 5G at 600, 700, 850 and 900 MHz included.** In our lab an ESP32-C6 has also read a tower at 751 MHz, through a harmonic of its mixer. That is [planned for v1.8.0](../README.md#towers-at-700-and-850-mhz), and this script does not do it.
- **TDD LTE and 5G SIB1:** `c6_band_det` and `tower_sib1` decode FDD LTE carriers (`tower_sib1` requires `>= 10 MHz` width); TDD LTE in Bands 40/41 is not decoded, while `nr_sync` detects 5G NR synchronization signals (PCI/tier `SSS`/`PSS`, no 5G SIB1).
- **Crystal calibration helps:** Run `observatory/server.py` briefly once at home so it measures your board's crystal into `data/clock.json`, or pass `--ppm` explicitly.

## Local-only privacy and permanent receive-only safety

- **Keep drive logs private:** Your CSV and GeoJSON files combine exact GPS coordinates, timestamps, tracking area codes and cell IDs. **Never upload them to public repositories, maps or issue trackers.**
- **Strict file permissions and zero remote traffic:** Output CSV and GeoJSON files are created with `0600` permissions (owner read/write only, refusing symlinks), temporary raw I/Q snapshots are stored in a private temporary directory and deleted on exit, the optional `--serve` dashboard binds strictly to `127.0.0.1` with strict CSP (`script-src 'self'`) and loopback Host-header checks (`421` on foreign hosts), and `drive_test.py` never connects to ListenToSpace, CelesTrak or any collector.
- **Permanent receive-only:** Like `observatory/receiver.py`, the script sends only receive and status commands (`SYNC`, `FSID`, `TXAUDIT`, `TEMP`, `ANT`, `BANDWIDTH`, `FREQ`, `GAIN`, `SY`, `TB`). It runs `TXAUDIT` (`rx_only=1`, `after_boot_blocked=0`, stable `boot_cal_tones`) on connect, after every capture before writing rows, and at the end of every sweep, halting immediately with exit code `7` on any audit failure.

## What was tested

- **Automated tests on Linux (`x86_64`) without hardware:** End-to-end live runs of `scripts/drive_test.py` against `tests/synthetic_board.py` over real POSIX pseudo-terminals (`PTY`) covering (a) ESP32-C6 + local mock `gpsd` TCP server (`mode=3` fix) producing `0600` CSV and `0600` GeoJSON with decoded LTE MIB + SIB1 (`plmns`, `tac`, `cell_id_hex`, `enb_id`) and 5G NR cells, verifying only receive commands were sent and `ANT 0` was restored; (b) live `--serve 0` local browser dashboard serving `GET /`, `GET /drive.js`, `GET /drive.css` and `GET /api/drive` with rolling per-cell SNR history, strict CSP, `421` on foreign `Host` headers, `404` on unknown paths and `405` on `POST`; and (c) ESP32-S3 in EU Band 3 (`1835 MHz` with `SY` below `1842 MHz`, zero `ANT` commands) with checksum-verified `--nmea` input and `--no-gps` mode.
- **Unit and fail-closed negative controls (`tests/test_drive_test.py`):** NMEA 0183 GGA/RMC parsing across N/S/E/W hemispheres with fail-closed rejection of bad checksums, void (`V`) fixes and malformed lines; adaptive gain step-down (`75 -> 60 -> 45 -> 30` on `clip_pct > 10%`, staying at `75` with one capture at the 4.7% of ordinary towers); out-of-range frequency refusal (`700 MHz`, `3500 MHz`, and S3 `1811 MHz` / `2850 MHz`); immediate halt without writing rows when `TXAUDIT` reports `after_boot_blocked=1` (both on connect and mid-run); `0600` file-mode enforcement with symlink refusal; and CSV spreadsheet formula-injection neutralization.
- **Not yet tested on a real car drive or physical GPS receiver:** Real-world mobile fading, Doppler at highway speed, USB GPS receivers and vehicle antenna placement have not been tested on physical roads yet. Field reports from real drives are welcome on the issue tracker (without attaching private drive logs).
