# Before/After Experiment Comparison (`scripts/compare_runs.py`)

When you swap a sticker antenna, move a board away from Low-E coated double glazing, add a [45 mm window-mesh reflector](window-reflector.md), compare an ESP32-C6 against an ESP32-S3, or compare daytime heat against a cool night, it is easy to be fooled by satellite luck. Low-Earth-orbit passes come in uneven clusters from hour to hour, so a lucky 20-minute window can look like a huge gain even when nothing changed.

`scripts/compare_runs.py` (backed by `observatory/compare.py`, 100% pure Python standard library) compares two runs side by side with 95% confidence intervals, paired fixed cellular tower ground truth, confound warnings, and privacy-safe exports you can safely paste into a GitHub issue or spreadsheet.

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

### Orbit-independent ground truth: paired fixed cellular towers
Nearby LTE and 5G towers do not fly away between runs. `compare.py` removes satellite-frequency LTE cells and 16 MS/s sampling images (matching `observatory/survey.py`), finds every exact `(tech, freq_mhz, pci)` tower heard in **both** runs, computes each tower's median SNR in A and B, and reports the paired median change `Delta = B - A` in dB with a deterministic 95% bootstrap confidence interval (`B = 1000`, seed `20261231`).

If you live in North America and sweep `2320-2345 MHz`, the three stationary geostationary SiriusXM TDM carriers give a second orbit-independent reference in dB.

### Satellites describe, towers decide
The intervals and p-values of satellite metrics take every look and every detection as independent. Looks within one pass are not: 12 hits in a row are one good pass, not 12 successes. So one pass can push such an interval clear of zero although nothing about your setup changed. The report still shows the satellite metrics, and says this next to them, but they never name a winner on their own.

### Satellite reception, per-band spectrum, and verdicts
- **Satellite reception:** hit rate (Wilson + Newcombe 95% CIs, exact Fisher / pooled-z p-value), named passes/h and detections/h (exact Garwood Poisson + conditional rate-ratio 95% CIs), MIB sigma (bootstrap median-difference 95% CI), and SIB1 decode fraction.
- **Per-band spectrum & Bluetooth LE:** median `floor_db`, `external_excess_db` (switched boards), clipped-sweep fraction, SiriusXM carrier excess, and BLE `crc_ok` packets per look.
- **Verdicts (`B better`, `A better`, `No clear difference`, `Too little data yet`):** `B better` and `A better` take at least 5 paired towers whose median SNR change has a 95% confidence interval that excludes zero. If only satellite metrics moved, or if they contradict the towers, the verdict is `No clear difference` and the reason says which. If satellites were looked for, both sides also need enough looks. There are automatic confound warnings for small samples (`< 20` dwells or `< 1.0 h`), changed satellite frequencies, `>= 8 C` die temperature shifts, thermal pauses, calibration mismatches, and clipping spikes.

## Privacy and reproducibility guarantees
Comparison exports (JSON, CSV, Markdown, and text) never emit `lat`, `lon`, `clock_ppm`, `port`, `pci`, `cell_id_hex`, `tac`, `enb_id`, `doppler_hz`, `delay_us`, `frame_number`, individual tower frequencies, or exact timestamps (all UTC times round down to 10-minute slots). CSV output neutralizes formula prefixes (`=`, `+`, `-`, `@`) via `survey.cell()`, and seeded bootstrap makes repeated runs byte-identical.
