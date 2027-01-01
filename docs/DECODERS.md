# Decoder reference

The interfaces of the decoders, for programs that build on them: arguments, JSON, the recording format, and the C library. How to build them and what they are for is in [`decoders/`](../decoders/README.md); how the samples are made is in [RF_TECHNIQUES.md](RF_TECHNIQUES.md).

| You have | Take |
|---|---|
| the bytes of a decoded message, and want operator and cell | [`lib/esp32_cell_reader`](#the-c-library-libesp32_cell_reader), two C files |
| recordings in the [`FSB1` format](#the-recording-format) | the programs on this page |
| an ESP32 that has to decode by itself | [`decoders/onchip/`](#on-the-chip-decodersonchip) |
| a running observatory | [its towers and passes as CSV or JSON](HEADLESS.md#take-the-results-along-csv-and-json) |

**What you can rely on:** names, units and meaning of the arguments and JSON fields below, the recording format, and `esp32_cell_reader.h`. New fields can be added at any time, so skip those you do not know. If something here has to change, the [changelog](../CHANGELOG.md) says so. The text on stderr is for people.

All of it is GPL-3.0-only ([licence](../LICENSE)): a program that contains this code comes under the GPL 3, too. **Receive only, public broadcasts only:** nothing here decodes calls, messages or other private traffic.

## Common to all programs
- One recording in, **one JSON object on stdout,** exit code 0. Nothing found is no error: `"cells":[]`. On an error there is a message on stderr and the exit code is not 0. (`onchip/rx_host` prints one object per line instead.)
- `PPM` is the crystal error of the board, in parts per million. Synthetic samples have 2.5. Unknown? Let `c6_band_det lte` run on the recording of a tower with -12, -8, -4 and so on up to 12 (an S3 may need -40 to 40) and with 2 for `WIDE`, and take the `clock_ppm` of the answer with the highest `mib_sigma`. The [observatory does the same](RF_TECHNIQUES.md#6-the-crystal-measured-on-an-lte-tower).
- **σ (sigma)** says how far something stands above noise, in standard deviations. A MIB counts from 8 σ on, and only if it also beats the second best message and the same search with a wrong cell ID by 40 %.
- `pci` is the physical cell ID, 0 to 503 in LTE and 0 to 1007 in 5G. `plmns` are network codes such as `310-260`. **`tac`, `cell_id_hex`, `enb_id` and raw messages name the area where they were received:** keep them to yourself, or use the [export](HEADLESS.md#take-the-results-along-csv-and-json), which leaves them out.
- `DBG=1` in the environment prints details on stderr.

## The recording format
Little-endian. A file is a row of records, each a letter, a length and the content; skip letters that you do not know.

| Bytes | Content |
|---|---|
| 1 | `F` |
| 4 | length of the rest of the record |
| 8 | time at which the host had the snapshot, Unix seconds, double |
| 52 | header, below |
| `bytes` | the samples |
| 4 | CRC-32 (zlib) of header and samples |

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | u32 | `magic` | `FSB1` |
| 4 | u32 | `seq` | number of the snapshot in this run |
| 8 | u64 | `t0` | start, in CPU cycles. In a file always cycles of 160 MHz; from an S3 over USB, cycles of 240 MHz |
| 16 | u64 | `us` | the microsecond timer of the board at the same moment |
| 24 | u32 | `dur` | cycles from start to end, same unit as `t0` |
| 28 | u32 | `slot` | `k` of the [schedule](RF_TECHNIQUES.md#1-snapshots-that-start-on-an-exact-cycle) |
| 32 | u16 | `n` | number of samples |
| 34 | u16 | `mhz` | tuning of the receiver, MHz |
| 36 | u8 | `rate` | 0, 1 or 6: 80, 40 or 16 MS/s |
| 37 | u8 | `fmt` | 4, 8 or 10 bits for each of I and Q |
| 38 | u8 | `shift` | samples were divided by 2 to the power of this |
| 39 | u8 | `gain` | gain index |
| 40 | i16, i16 | `dci`, `dcq` | DC offset that was removed (`fmt` 4) |
| 44 | u32 | `clip` | clipped values. With `fmt` 4 since v1.7.0 14 times those in every 14th sample |
| 48 | u32 | `bytes` | length of the samples |

**The samples of `fmt` 4** are one byte each: I in the low half, Q in the high half, both signed (-8 to 7). They are **(I, -Q)**, so the true signal is `I - jQ`. The decoders take `fmt` 4, `rate` 6 and `n` = 16380 only. The writer is `Board.burst()` in [`observatory/receiver.py`](../observatory/receiver.py), a small one without hardware is `record()` in [`samples/make_samples.py`](../samples/make_samples.py).

## `c6_live_det`: LTE cells on one satellite frequency
```
c6_live_det CAPTURE [PPM [MHZ]]
```
`MHZ` is the centre of a carrier 5 MHz wide, 1992.5 if left out. The recording has to be made with a tuning 3.5 to 4.5 MHz above that. The observatory takes `floor(MHZ + 4.5)`, so 1997 for 1992.5. It finds cells up to 10.4 kHz below or above `MHZ`. It needs at least 60 snapshots and reads up to 1,000. It may have a pause, in which a slow computer was decoding: the cell is looked for again after it. With synthetic satellites that works up to 30 s, or 20 s if the drift changes by 4 Hz/s every second.

| Field | Meaning |
|---|---|
| `snapshots`, `usable`, `span_s` | how many, how many of them are at least half free of bursts, seconds from first to last |
| `carrier_db` | level of the carrier over the part from 2 to 6 MHz above the tuning |
| `ppm`, `utc0`, `esp_us0` | as given; time of the first snapshot by the host clock (Unix seconds) and by the board |
| `cells[]` | the cells, below |

| Field of a cell | Meaning |
|---|---|
| `pci`, `rb`, `ports` | from synchronisation signals and MIB. `rb` 25 is 5 MHz |
| `frame_number`, `utc_of_frame` | the number of one frame, and when it came (Unix seconds) |
| `mib_sigma`; `mib_runner`, `mib_wrong_id` | the MIB; the second best message, and the best one with a wrong cell ID |
| `pss_sigma`, `sss_sigma`, `sss_rank`, `crs_z`, `crs_other_ids` | the same for synchronisation and reference signals. `sss_rank` 1: no other cell ID fits better |
| `doppler_hz`, `utc_of_doppler` | offset from `MHZ` after the crystal correction, and when: the middle of the time in which the cell was there, weighted with its strength |
| `drift_hz_s` | how fast it changes. **This tells a satellite from a tower, and does not depend on `PPM`** |
| `drift_error_hz_s` | how exactly the drift is known, as far as noise decides (standard error); in practice it is a few Hz/s more. A cell that was there for only 1 or 2 s can have 20 Hz/s and more: then the drift says nothing |
| `delay_us`, `pbch` | start of the frames on the clock of the board, within 10 ms; number of MIB blocks added up |
| `on`, `off` | when the cell appeared or went away during the recording, otherwise `null` |
| `sib1_hex`, `sib2_hex`, `sib3_hex` | messages whose CRC-24A passed, or `null` |
| `sib1_rb_start`, `sib1_tbs`, `dci_1a_confirmed` | first resource block, size in bits, and whether the control message grants exactly this block |

**Formats of SIB1:** first as over the US, 6 resource blocks after 3 control symbols. If that fails, the program reads from the control message where the block is and how long, with 3, 2 or 1 control symbols, and tries the three messages that fit best. That is by [@alheir](https://github.com/alheir) ([#19](https://github.com/Keven-Crick/esp32-space-observatory/pull/19)) and tested with synthetic signals only. Three bits of the message are a process number. It means nothing here, and phones ignore it. The satellites over the US always send 0, but a network can also send another one every time, as some phone masts do. Up to v1.7.0 the program hardly ever found the block of such a network. Only cells with one antenna port, and blocks of up to 392 bits. `SIB_MIN` in the environment sets the σ from which SIB1 is tried (15).

## `c6_band_det`: LTE cells up to the MIB, and Bluetooth LE
```
c6_band_det lte CAPTURE TUNING_MHZ PPM [WIDE]
c6_band_det ble CAPTURE TUNING_MHZ CHANNEL          # 37, 38 or 39
```
20 to 400 snapshots. The tuning has to be the one of the recording.

**`lte`** looks at every 100 kHz within 6.9 MHz of the tuning. `WIDE` says how far the crystal error may be from `PPM`: 0.6 ppm if it is left out, 2 at most. Next to `cells` there are `pss_top`, the five best places as `[MHz, σ]`, and `candidates`.

| Field of a cell | Meaning |
|---|---|
| `fc_mhz`, `pci` | centre of the carrier, cell ID |
| `tier` | `MIB`: decoded. `SYNC`: only the synchronisation and reference signals, but clearly; then `ports`, `rb`, `bw_mhz` and `frame_number` are `null` |
| `bw_mhz`, `rb`, `ports`, `frame_number` | from the MIB |
| `snr_db` | of the reference signals; -99 if it could not be told |
| `clock_ppm` | crystal error of the board by this cell. On one S3 it was 0.1 ppm from that of a GPS module with 60 snapshots in 2 s, and 0.02 with 200 in 6 s (rms) |
| `mib_sigma`, `mib_next`, `mib_wrong_id`, `pss_sigma`, `sss_sigma`, `sss_next`, `crs_z`, `crs_wrong_id`, `looks` | how sure it is; `crs_z` for each of 4 antenna ports |

**`ble`** counts advertising packets with a correct CRC-24: `crc_ok`, `sync` (access addresses seen), `listen_ms`, `types`, and `companies` and `services` as `[number, packets]`. **Addresses are never stored or printed.** `PPM` is not needed.

## `tower_sib1`: the network of an LTE tower
```
tower_sib1 CAPTURE TUNING_MHZ PPM
```
The same search, then SIB1 of every cell with a MIB: FDD carriers 10, 15 or 20 MHz wide, with 1, 2 or 4 antenna ports. SIB1 is found on 2 to 9 neighbouring resource blocks (DCI 1A), or spread over 4, 8, 12 or 16 (DCI 1C). `fc_mhz`, `pci`, `ports`, `rb`, `bw_mhz`, `mib_sigma` and `mib_next` as above.

**How it reads a weak tower.** The recording holds only pieces of SIB1, so all of them are added up. Where the block is and how it is coded, says a control message in front of it (DCI). In a weak recording no single one can be read. So the program asks which message explains all of them together best, and leaves open what a network can choose:
- the format, the size of the block and the number of control symbols
- the place of the block: always the same, one for each redundancy version, or another one every time
- the process number in format 1A. These 3 bits mean nothing here, and phones ignore them. Of two real networks, one always sends 0 and the other one a different number nearly every time. Up to v1.7.0 the program expected 0, so towers of the second kind got their name only when they were strong

Up to three of the likeliest messages are tried one after the other, and that with four ways to average the channel, until a checksum fits. Nearly every tower that gets a name gets it at the first try. For one tower there are at most 144 tries, and each looks at the checksum up to 12 times. So if there is no SIB1 to read, a wrong one passes in at most 1 of 9,700 cases. The observatory also checks every field of the message, to the last bit.

**The error of the oscillator** is measured on the reference signals of the tower. An ESP32-S3 tunes up to 460 Hz too low, whatever its crystal does. Left alone, that costs a weak tower up to 3 dB.

**How weak a tower can be.** Of 240 synthetic towers at each level, in 170 snapshots as the observatory records them:

| Power of one carrier against the noise in it | −15 dB | −13 dB | −11 dB | −9 dB | −7 dB |
|---|---|---|---|---|---|
| MIB decoded | 29 | 131 | 208 | 223 | 234 |
| network name | 16 | 101 | 196 | 220 | 233 |
| network name up to v1.7.0 | 9 | 62 | 144 | 169 | 195 |

They are 10, 15 and 20 MHz wide, with one and two antenna ports and both formats, heard by an ESP32-C6 or an ESP32-S3 with their measured errors. Half of those with format 1A change the process number every time.

| Field of a cell | Meaning |
|---|---|
| `raw_hex` | SIB1 whose CRC-24A passed. **Missing or `null`: no network name.** `sib1` then says why if the format is not supported |
| `plmns`, `tac`, `cell_id_hex`, `enb_id` | its first fields: networks, area code, cell number |
| `tbs`, `dci`, `dci_sigma`, `control_symbols`, `coherence_sigma`, `crc_attempts` | size and format of the block, how sure the control message is, how many checksums were tried |
| `sib1_subframes_touched`, `complete`, `equivalent` | how much of the message the recording holds: pieces, whole ones, sum |
| `clock_ppm`, `board_s`, `frame_clock_s` | for comparing the clocks of two cells |

**All fields of the message,** also strictly checked to the last bit: `check(hex)` in [`decoders/sib1_check.py`](../decoders/sib1_check.py), or `message(hex)` in [`decoders/rrc.py`](../decoders/rrc.py), which reads SIB2 and SIB3, too.

## `nr_sync` and `nr_decode.py`: 5G NR
```
nr_sync CAPTURE TUNING_MHZ PPM SCS_KHZ                                    # 15, or 30 in Bands 40 and 41
nr/nr_decode.py CAPTURE FC_MHZ SCS_KHZ PCI [PCI ...] [--ppm PPM]          # FC_MHZ and PCI from nr_sync
```
**`nr_sync`,** 20 to 600 snapshots: `fc_mhz` is the centre of the synchronisation block, not of the carrier. `tier` `SSS`: cell ID known; `PSS`: only the first signal, `pci` is `null`. Also `snr_db`, `pss_share`, `pss_looks`, `sss_sigma`, `sss_next`, `sss_looks`, `beams`, `phase_us`. It reads no message, so it names no network.

**`nr_decode.py`** needs NumPy. For every `pci`: `mib_blocks` (0: none), `snr_db`, `mib`, and `sib1` with `hex` (`null`: not read) and `cells`, which has `plmn`, `trackingAreaCode` and `cellIdentity`. SIB1 needs the whole control region that the MIB names inside the recording.

## `sdars.py`: is there a satellite radio carrier?
```
siriusxm/sdars.py CAPTURE [--ppm PPM] [--control]
```
`carriers[]` with `mhz`, `found`, `z_symbol` (line at the symbol rate), `z_fourth` (line of QPSK), `offset_hz`, `mer_db`. `found` needs both lines, over 20 and over 10. Programmes are encrypted and not touched.

In the US, on a board without an antenna switch, the receiver runs it by itself, about every 8 minutes on 64 snapshots at 2333 MHz ([why](RF_TECHNIQUES.md#5-telling-the-sky-from-the-board)). In `live.jsonl` that is a record of the type `sdars`. **Never go by `z_fourth` alone:** on an ESP32-S3 indoors, lines of its own raised it to 311 without a satellite, while `z_symbol` stayed below 5 in all 94 pieces of 64 snapshots without one. **And keep recordings short:** the fourth power multiplies a drift of the crystal by four. One ESP32-S3 drifted by 54 Hz a second while it recorded, and in recordings of more than about 6 seconds its `z_fourth` fell again.

## On the chip: `decoders/onchip/`
PSS, SSS, MIB and SIB1 of the carrier on 1992.5 MHz in C11, with integers only: no heap, no library, no operating system. Include [`rx.h`](../decoders/onchip/rx.h), compile `rx.c`.
```c
static rx R;                                    /* 337 KB on a C6; 756 KB with -DRX_S3, for chips with PSRAM */
R.fetch = my_fetch;                             /* const uint8_t *my_fetch(rx *, int32_t idx, int64_t *t): 16,380 bytes of fmt 4, and *t = rx_time(t0, ppb) */
R.event = my_event;                             /* void my_event(rx *, const rx_event *) */
rx_init(&R, residual);                          /* what is left of the tuning error after the mixer of 4.5 MHz, in 1/16 Hz */
rx_step(&R, idx);                               /* after every snapshot */
```
`rx_event.type` is 1 for a cell, 2 for its MIB, 3 for a SIB1 (`msg`, `tbs` **bytes**), 4 for a cell that was lost. The bytes of type 3 go straight into `ecr_parse_lte_sib1()`. With `-DRX_S3`, `fetch` also has to return the last 440 snapshots.

`onchip/rx_host CAPTURE PPM` runs the same code on a computer and prints one JSON object per event: `ev` (`cell`, `mib`, `sib1`, `lost`), `at` (seconds), `pci`, `z`, `doppler`, `sfn`, `rb`, `ports`, `rb_start`, `tbs` (bits), `hex`. It reads the format of SIB1 seen over the US, not the others of `c6_live_det`.

**Not flashed yet.** Size is from the real compiler, speed from a model: [what is known](../decoders/README.md#on-the-chip).

## The C library: `lib/esp32_cell_reader`
From message bytes to operator, area code and cell. Two files, C11, no heap, no state. It starts behind the CRC and never touches a radio.
```c
ecr_status_t ecr_parse_lte_sib1(const uint8_t *buf, size_t len, ecr_lte_sib1_t *out);
ecr_status_t ecr_parse_nr_sib1(const uint8_t *buf, size_t len, ecr_nr_sib1_t *out);
ecr_status_t ecr_parse_lte_mib(const uint8_t *buf, size_t len, uint8_t ports, ecr_lte_mib_t *out);
const char  *ecr_lookup_plmn(const char *plmn);             /* "505-01" -> "Telstra", NULL if unknown */
const char  *ecr_strerror(ecr_status_t status);
```
`*out` is filled only with `ECR_OK` and is all zero after any error. All fields and errors: [`esp32_cell_reader.h`](../lib/esp32_cell_reader.h) and the [guide](../lib/README.md). Feed it the bytes that `sib1_hex`, `raw_hex` or the `hex` of `nr_decode.py` spell.

## Controls
A decoder is only worth something if it finds nothing where nothing is. These switches make each program look for something that does not exist. The result has to be empty. [`tests/check_decoders.py`](../tests/check_decoders.py) runs one or more for each program before every release.

| Program | Switch | What it does |
|---|---|---|
| `c6_live_det` | compile with `-DSI_RNTI=0xFFFEu`, `-DSIB_ID=1` or `-DSIB_FRAME=1` | wrong address, wrong cell ID, odd frames: no SIB1 |
| `tower_sib1` | `RNTI=0xFFFE`, `IDOFF=1`, `ODD=1`, `SHUFFLE=3` in the environment | the same, and every snapshot at a wrong moment |
| `nr_sync` | `NR_CTL=20` | a sequence that no cell uses |
| `sdars.py` | `--control` | random phases, same spectrum |
| `onchip/rx_host` | a third argument, any number | random start times |
