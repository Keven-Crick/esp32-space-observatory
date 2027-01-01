# Before/After Experiment Comparison (`scripts/compare_runs.py`)

When you swap a sticker antenna, move a board away from Low-E coated double glazing, add a [45 mm window-mesh reflector](window-reflector.md), compare an ESP32-C6 against an ESP32-S3, or compare daytime heat against a cool night, it is easy to be fooled by satellite luck. Low-Earth-orbit passes come in uneven clusters from hour to hour, so a lucky 20-minute window can look like a huge gain even when nothing changed.

`scripts/compare_runs.py` (backed by `observatory/compare.py`, 100% pure Python standard library) compares two runs side by side with 95% confidence intervals, phone masts that both runs heard as a fixed terrestrial reference, confound warnings, and privacy-safe exports you can safely paste into a GitHub issue or spreadsheet.

## Try it without hardware

```bash
python3 scripts/compare_runs.py --split auto samples/demo_feed.jsonl
```

This splits the built-in synthetic demo recording at its midpoint and prints a plain-English summary (honestly returning `Too little data yet` because the demo clip is only a few minutes long).

## Common A/B workflows

### 1. Split one live log at the moment you changed the setup
Leave the observatory running across a hardware swap, note the UTC time when you changed the antenna or added the reflector, and split `data/live.jsonl*` there:

```bash
python3 scripts/compare_runs.py \
  --split 2026-12-31T02:00Z \
  --label-a "Bare sticker" \
  --label-b "45 mm mesh reflector" \
  data/live.jsonl*
```

Rotated logs (`live.jsonl.1` and `live.jsonl`) are ordered oldest-first automatically, and damaged lines are skipped cleanly.

### 2. Compare the latest rolling window against the window right before it
Pass a relative duration (`30m`, `6h`, `12h`, `24h`, `2d`) to compare `[t_end - W, t_end]` (After) against `[t_end - 2W, t_end - W]` (Before) measured back from the newest timestamp in the log:

```bash
python3 scripts/compare_runs.py --split 6h data/live.jsonl*
python3 scripts/compare_runs.py --split 12h --label-a "Night" --label-b "Day" --md data/live.jsonl*
```

### 3. Compare two separate log folders or explicit UTC windows
If you saved two separate runs (for example, two boards or two windows on different days), pass `--before` and `--after`:

```bash
python3 scripts/compare_runs.py \
  --before run_low_e_glass/live.jsonl* \
  --after run_open_window/live.jsonl* \
  --label-a "Low-E glass" \
  --label-b "Open window"
```

You can also trim either side to a specific UTC range (`START..END`, half-open `[start, end)`), or compare two non-overlapping windows inside one log:

```bash
python3 scripts/compare_runs.py \
  --before-window 2026-12-30T00:00Z..2026-12-30T06:00Z \
  --after-window 2026-12-30T08:00Z..2026-12-30T14:00Z \
  data/live.jsonl*
```

**Two boards at the same time?** Plug each of them straight into the computer if you can. Boards on one USB hub often share one channel: while a second board was sending through the same hub, our ESP32-S3 delivered about a quarter less. Otherwise you compare the hub, too. Run one observatory for each board, and give each its own `SERIAL_PORT`, `HTTP_PORT` and `DATA_DIR`: two in one folder overwrite each other's recordings.

### 4. Ask a running observatory over HTTP (local-only)
Without file arguments, `scripts/compare_runs.py` asks the running `observatory/server.py` (default `--url http://127.0.0.1:8080`):

```bash
python3 scripts/compare_runs.py --split 6h
python3 scripts/compare_runs.py --split 6h --csv > compare.csv
python3 scripts/compare_runs.py --split 6h --json > compare.json
python3 scripts/compare_runs.py --split 6h --md > compare.md
```

Or download directly from the server on your local machine:
- `http://127.0.0.1:8080/api/export/compare.json?split=6h&label_a=Before&label_b=After`
- `http://127.0.0.1:8080/api/export/compare.csv?split=auto`

Like `/api/export/towers.*` and `/api/export/passes.*`, these endpoints are strictly local-only and are never opened to foreign web pages even when `--allow-listentospace` (`ALLOW_WEB_ORIGIN`) is enabled.

## How to read the report

### Phone masts decide, and only about terrestrial signals
Nearby LTE and 5G masts do not fly away between runs. `compare.py` removes satellite-frequency LTE cells and 16 MS/s sampling images (matching `observatory/survey.py`), takes every cell `(tech, freq_mhz, pci)` that **both** runs heard, and computes the change of its median SNR, B minus A, in dB.

**One mast is one observation.** Sectors and carriers of a mast rise and fall together, so eight cells of one mast are not eight confirmations. Two cells count as one mast if their system information (SIB1) has the same site number and an operator in common. A cell without decoded SIB1 goes with the cells in its group of three numbers (`pci // 3`), because that is how operators usually number the sectors of a site. If both runs decoded SIB1 of a cell and it names another site or other operators, it is another mast that uses the same frequency and cell number, for example because the receiver was moved. Such a cell is left out, and a warning says how many there were. Each mast gives one value, the median change of its cells. LTE and 5G can hang on the same mast, too, so only the technology with more masts is used, and the report names it.

**It takes six masts.** Five of five masts that improve still happen by chance once in 16 (exact two-sided sign test, p = 0.0625), six of six once in 32. The report has the median change over the masts, its exact 95% confidence interval, which does not exist below six masts, and the p-value of the sign test.

**It says nothing about the sky.** An antenna that is turned towards a mast hears it better and may see less of the sky. So a verdict reads like this one: *"Setup B improved reception of shared terrestrial reference signals by 3.2 dB (95% CI 1.1 to 4.0 dB, 7 masts). Satellite reception remains inconclusive"*.

**What it cannot know:** two operators on one mast look like two masts, and so do sectors with unusual numbers if no SIB1 was decoded. And everything that changed between the runs is in the result, the temperature of the board and the people in the room included. Change one thing at a time, and if you can, change it back and compare again.

If you live in North America and sweep `2320-2345 MHz`, the three stationary geostationary SiriusXM TDM carriers give a second orbit-independent reference in dB.

### Satellites are described, not judged
The intervals and p-values of satellite metrics take every look and every detection as independent. Looks within one pass are not: 12 hits in a row are one good pass, not 12 successes. So one pass can push such an interval clear of zero although nothing about your setup changed. The report still shows the satellite metrics, and says this next to them, but they never name a winner.

**Do not compare satellites across v1.7.0.** Since then the receiver looks at them about every 8 s while it hears some, before about every 24 s, and it no longer stays with a cell that it has already named. So the hit rate per look, the detections per hour and the MIB sigma change with the program, whatever you did to the antenna. The terrestrial numbers can be compared.

### Satellite reception, per-band spectrum, and verdicts
- **Satellite reception:** hit rate (Wilson + Newcombe 95% CIs, exact Fisher / pooled-z p-value), named passes/h and detections/h (exact Garwood Poisson + conditional rate-ratio 95% CIs), MIB sigma (bootstrap median-difference 95% CI), and SIB1 decode fraction.
- **Per-band spectrum & Bluetooth LE:** median `floor_db`, `external_excess_db` (switched boards), clipped-sweep fraction, SiriusXM carrier excess, and BLE `crc_ok` packets per look.
- **Verdicts (`B better (terrestrial only)`, `A better (terrestrial only)`, `No clear difference`, `Too little data yet`):** a winner takes at least 6 masts whose median SNR change has a 95% confidence interval that excludes zero and, if satellites were looked for, at least 1.0 active hour on each side. What satellite metrics did meanwhile is in the reason. If only they moved, the verdict is `No clear difference`. There are automatic confound warnings for small samples (`< 20` dwells or `< 1.0 h`), changed satellite frequencies, `>= 8 C` die temperature shifts, thermal pauses, calibration mismatches, clipping spikes, and cells that turned out to be other masts.

## Privacy and reproducibility guarantees
Comparison exports (JSON, CSV, Markdown, and text) never emit `lat`, `lon`, `clock_ppm`, `port`, `pci`, `cell_id_hex`, `tac`, `enb_id`, `doppler_hz`, `delay_us`, `frame_number`, individual tower frequencies, or exact timestamps (all UTC times round down to 10-minute slots). CSV output neutralizes formula prefixes (`=`, `+`, `-`, `@`) via `survey.cell()`, and seeded bootstrap makes repeated runs byte-identical.

## Two ESP32-S3 boards at a window
Can an ESP32-S3 decode Starlink Direct to Cell? Two XIAO ESP32-S3 with external U.FL antennas stood at a window in the US, with the S3 firmware v1.3.0 and `c6_live_det`, and recorded 1992.5 MHz in pairs: 48 looks each.

| | Board A | Board B | Together |
|---|---|---|---|
| Different cells (28-bit numbers) | 58 | 60 | 74, 23.3 % more than the better one |
| Looks with SIB1 | 39 of 48 | 39 of 48 | 40 of 48 |

- **The network:** all 179 SIB1 said `310-830`. In all 68 cases in which both boards read the same message, the bytes were the same, and the Doppler of the two boards agreed (r = 0.9859).
- **The satellites,** worked out afterwards with `attribution.py` and the orbits of that time: 12 different eNodeB numbers, and all 12 fit a Direct to Cell satellite that was up (`pass_time_consistent`). 11 of them were `doppler_consistent`, with DCI 1A confirmed.
- **The controls:** a wrong time, a wrong place and the test for a ground station were rejected in 8 of 8 cases. A separate XIAO ESP32-C6 that ran live confirmed all 12, and all 11 that were `doppler_consistent` (r = 0.9727 for the Doppler on the same beam).
- **Live it works, too.** The numbers above were worked out from recordings. On 31 December 2026 one ESP32-S3 at a window read SIB1 in 525 of 705 receptions in three hours, of 437 different cells and from 135 different eNodeB numbers, and the observatory matched them to satellites while it ran. It named six in one public report of ten minutes, and only names that have passed [every test](../README.md#how-a-satellite-gets-its-name) are shared.
