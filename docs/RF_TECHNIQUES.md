# How the receiver is driven

Seven techniques that turn an ESP32-C6 or ESP32-S3 into a measuring receiver, for people who build their own firmware or host program. Each section says what it does, how, what it cannot do, and where the code is. What comes out of the samples is in [DECODERS.md](DECODERS.md).

**The foundation is not ours.** The path that hands the raw samples of the radio to the CPU, the receive-only firmware around it, and the 5/6 divider come from [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors, commit `3ab3b65b`. Their [How the capture works](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65b/docs/how-it-works.md) comes before this page. What is added here is in [`firmware/`](../firmware/README.md): seven headers and one patch, GPL-3.0.

| Technique | Command | Source |
|---|---|---|
| [Snapshots on an exact CPU cycle](#1-snapshots-that-start-on-an-exact-cycle) | `TB` | `fs_ext.h`, `fs_time.h` |
| [Waiting for one message: the 40 ms lock](#2-waiting-for-one-message-the-40-ms-lock) | `TB` | `decoders/sched_sib1.py` |
| [Fast retuning from cached registers](#3-fast-retuning-from-cached-registers) | `PN` | `p3a_ext.h` |
| [Tuning below 1842 MHz](#4-tuning-below-1842-mhz-the-56-divider) | `FREQ`, then `SY` | `p3a_ext.h`, `observatory/receiver.py` |
| [Telling the sky from the board](#5-telling-the-sky-from-the-board) | `ANT`, `PN` | `fs_ext.h`, `decoders/bands.py` |
| [The crystal, measured on an LTE tower](#6-the-crystal-measured-on-an-lte-tower) | `TB` | `observatory/receiver.py` |
| [Receive only, and how to check it](#7-receive-only-and-how-to-check-it) | `TXAUDIT` | `fs_ext.h`, `scripts/firmware_tx_audit.py` |

Commands are lines of text over USB. The [firmware guide](../firmware/README.md#commands) lists all of them. In every recording the samples are **(I, -Q)**: negate Q first, or a signal above the tuning appears below it. [That is so on both chips.](../firmware/README.md#iq-orientation-the-same-on-both-chips)

## 1. Snapshots that start on an exact cycle
CPU, sample clock and oscillator all run from the one crystal of the board. So a count of CPU cycles is exact sample time, and two snapshots seconds apart line up as exactly as if the recording had never stopped.

```
TB count n rate fmt shift T_int T_frac phi0 W
TB 1000 16380 6 4 15 400000 0 0 197920         # what the observatory sends to a C6 to listen blindly. When it has enough, it ends the run
```
- **When:** snapshot `i` starts at the first cycle `k*T + ((phi0 + i*W) mod T)` that can still be met. `T` is in cycles, with 16 bits behind the point (`T_frac`). In the example `T` is 2.5 ms, half the period of the LTE synchronisation signals, and `W` moves each snapshot on by 1.24 ms, so that every part of the 5 ms gets its turn, however fast the board is.
- **How:** the firmware arms the capture engine, masks interrupts, polls the cycle counter until the moment has come, and pulls the trigger. The poll loop can be a few cycles late. That does no harm, because the header carries the count from right before the trigger (`t0`), and the decoders use that. `PN` and `PL` come closer: `p3_align()` jumps into a run of one-cycle instructions and is right to about one cycle.
- **What arrives:** one `FSB1` frame per snapshot, a header of 52 bytes, the samples, and a CRC-32: [the format](DECODERS.md#the-recording-format). 16,380 samples at 16 MS/s are 1.02 ms. With `fmt` 4 each is one byte: the firmware removes the DC offset, and `shift` 15 picks the scale from the quiet part of the snapshot, so that a burst of Wi-Fi cannot make it coarse.
- **Checked on the chip:** the end of the buffer is filled with a marker before each capture. If it is still there afterwards, or the capture was too short, the snapshot counts as `bad` and is not sent. Any byte from the host stops a run, and so does a chip temperature of 73 C.
- **The limit is USB:** 42 such snapshots per second from the C6 and 47 from the S3, on one computer. Between them the receiver hears nothing. Of the 21 to 24 ms that each takes, about 20 are the 258 packets on their way. The rest is the capture, and a look at every 7th sample for DC offset and scale. The samples themselves are packed while the computer fetches the packet before (`fs_pack.h`), so that takes no time of its own. Firmware from before v1.7.0 sends 28 and 32. Over the COM socket of an S3 it is 11 with a CH343 bridge, and 5 with others. The computer counts as well: these numbers are from a laptop with an Intel USB controller. To a PC with an AMD one an S3 sent 15, and 13 with the firmware from before.

**Two clocks:** the C6 counts at 160 MHz, the S3 at 240 MHz. `FSID` says which (`cpu_mhz`). `receiver.py` converts, so that recordings are in cycles of 160 MHz from either chip. The 64-bit count needs a look at the counter at least once per wrap (17.9 s at 240 MHz), so the main loop never sleeps.

## 2. Waiting for one message: the 40 ms lock
SIB1 is on the air for 1 ms in every 20 ms. A blind recording holds few complete ones. So when it shows a cell whose SIB1 is still missing, the receiver calculates when the next one arrives. From then on it asks for one snapshot every 40 ms (over a slower link the firmware leaves out the places that it cannot meet):

`T = 40 ms × (1 - Doppler / carrier) × 160 MHz × (1 + crystal error)`, to 1/65536 of a cycle, and `phi0` puts the first one in its place.

The Doppler of the satellite and the error of the crystal both move the arrival, so both are in `T`. After the recording, `verify_hits()` compares the time of every snapshot with the prediction and counts those that hold all 11 data symbols. On the synthetic satellite recording that is 200 of 200, also by the generator's own clock ([`tests/check_decoders.py`](../tests/check_decoders.py)). In the first seven dwells on the air it was all 1,680. Calculated gain in collected signal: 19 times, or 12.8 dB.

**It needs** a cell that was found in the blind part, and it follows only that one. Other cells are heard if their SIB1 happens to fall into the same windows. The cell must be 5 MHz wide with one antenna port, because `c6_live_det` reads SIB1 only of those. Any other cell, such as a wider one of a mast on the same frequency, is not aimed at.

**When it is used.** The receiver listens blindly for 8 s, over a slow link until it has 160 snapshots, and decodes that while it already records the next look. If a cell in there is still on the air and has no SIB1, it interrupts and aims at it: for 2 s, which is enough for most, and if the SIB1 is still missing then, for 9 s more, 280 snapshots together. The look is reported as `blind, then locked 40 ms`. A cell that was named within the last minute, or aimed at in vain, is left alone.

Between the blind part and the aimed one lie the seconds that the computer needs to decode. The receiver allows for them when it aims, and the decoder looks for the cell again after that pause. On a computer that needs more than 8 s it does not aim at all: most cells would be gone by then.

**Why not more often:** the cells do not wait. In two recordings without a gap, 161 s each, one from a C6 and one from an S3, 35 to 41 % of the cells heard at any moment were still there 5 s later, and 18 to 22 % after 10 s. So a station hears more different ones if it never stops listening than if it stays with one of them.

## 3. Fast retuning from cached registers
`PN` sweeps a band on the chip: tune, wait, take a snapshot, integer FFT of 256 to 4096 points, and send the power of each bin in half decibels.

```
PN lo0 step count nfft navg rate settle mode          # kHz, kHz, up to 128 tunings; settle in us
PN 1924000 4000 19 512 16 1 300 0                     # 1930 to 1990 MHz as the observatory sweeps it
```
Normally each tuning goes through Espressif's radio library. With `mode` 1 the firmware does that once for every tuning of the list, waits 150 us, and reads back the 28 registers of the synthesiser (20 of block `0x62`, 8 of `0x63`). After that a hop only writes the registers that differ from those of the last tuning. That takes about 76 us.

| `mode`, add up | Meaning |
|---|---|
| 1 | hop with cached registers |
| 2 | record the whole band first and transform afterwards, one snapshot per tuning |
| 4 | with 1: use the cache of the last `PN` again |

- Every tuning arrives with its own header: oscillator frequency, time, how long the hop took (`hop_us`), how many registers were written, clipped samples, removed DC. So you can measure this on your own board.
- **`settle` is on top of the hop.** The observatory is not in a hurry: it uses mode 0 and 300 us.
- **Not measured here:** how long a cache stays good while the chip warms up. Without the 4 it is made anew.
- `SY` prints the same 28 registers after a tuning, and `RR` reads any of them. `RW` writes only to the blocks of the synthesiser and the clock (`0x62`, `0x63`, `0x65`).

The reader for `PN` frames is `pn()` in [`decoders/bands.py`](../decoders/bands.py), and `stitch()` puts the tunings together.

## 4. Tuning below 1842 MHz: the 5/6 divider
The oscillator does not reach down to 1.8 GHz by itself. Below 2210 MHz it runs at 6/5 of the wanted frequency, and a divider brings it back: 2202 MHz in the oscillator make 1835 MHz in the mixer.

ESP-SDR's `FREQ` switches the divider on from 1842 to 2209 MHz. Below that it still answers `OK`, but the receiver stands somewhere else. Set oscillator and divider yourself, right after `FREQ`:
```
FREQ 1835
SY 2202000 1          # 1200 x MHz, in kHz, and 1 for the divider
```
That holds for every `TB` until the next `FREQ` or `PN`. `PN` does it by itself for every tuning below 2210 MHz. In Python this is the function `tuning()` in [`observatory/receiver.py`](../observatory/receiver.py).

| | Lowest tuning, measured | Highest | Band 3 (1805 to 1880 MHz) |
|---|---|---|---|
| ESP32-C6 | 1777 MHz | 2929 MHz | all of it |
| ESP32-S3 | 1830 MHz | 2799 MHz | from 1830 MHz |

**How it was checked, and what is open:** [Below 1842 MHz](../firmware/README.md#below-1842-mhz) in the firmware guide. [There is no reliable sign](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65b/docs/rx-controls.md#rates-and-extended-tuning) that the oscillator has locked. `vwin` in the reply of `SY` is a hint, no more.

## 5. Telling the sky from the board
A cheap receiver makes lines of its own. A peak in a spectrum is not a signal until something shows that it came through the antenna.

**With an antenna switch (Seeed XIAO ESP32-C6): take the antenna away.** `ANT 0` is the antenna on the board, `ANT 1` the connector, and `ANT 2` releases the switch, so that neither is connected. The observatory sweeps every band once like that and then with the antenna. A line counts as external only if the antenna trace has it and the control does not. The control also gives the shape of the filter, which is taken off both. *Limit:* something very strong, such as Bluetooth nearby, still gets through the open switch.

**Without a switch (any ESP32-S3): tune twice, half a megahertz apart.** There is no control then, and the program never claims one. The time goes into a second sweep, 500 kHz higher. A strong Wi-Fi access point puts a comb of false lines on every whole MHz *from the tuning*: its 1 Mb/s beacons repeat their code every microsecond, and the mixer rectifies them. If all tunings are whole MHz, the teeth of all of them fall on the same places. With the second sweep they do not. On one S3, in 16 rounds over six bands, 91 unexplained lines were left; with two sweeps on the same tunings, 444. **Reduced, not gone.** Without a control only multiples of 8 MHz are called internal, as clock harmonics of the board; every other line is *source unknown*.

**Satellite radio needs no control: it is known by its modulation.** The SiriusXM satellites send 3.7584 million symbols a second at 2330.207 MHz, and 1.64 million at 2335.305 MHz. That leaves a line at exactly this rate in the envelope of the signal, and one in its fourth power, because it is QPSK. Noise, Wi-Fi, LTE and 5G have no line at that rate. So in the US a board without a switch tunes to 2333 MHz about every 8 minutes, where both fit in, takes 64 snapshots (1 to 5 seconds over the USB of the chip itself, 6 to 12 over a serial adapter) and lets [`sdars.py`](DECODERS.md#sdarspy-is-there-a-satellite-radio-carrier) look for both lines. Checked with real recordings, cut into pieces of 64 snapshots that overlap by half: an ESP32-S3 proved the carrier at 2330.207 MHz in 8 of 8, an ESP32-C6 both carriers in 8 of 8. None of 94 pieces without them was taken for one: antenna off, LTE and 5G towers, other frequencies, an ESP32-S3 indoors, random phases. *Limits:* on the first S3 the carrier at 2335.305 MHz was too weak. With noise added until the other one stood 1 dB lower, 40 of 40 pieces still proved it, at 2 dB lower 22 of 40 (calculated for 32 snapshots a second). Not proven does not mean not there.

**The best proof on either chip is a decoded message.** Its checksum cannot come from a clock harmonic. Every decoder here also has [a control that must find nothing](DECODERS.md#controls).

## 6. The crystal, measured on an LTE tower
The crystal of a board is off by some parts per million (ppm). At 2 GHz 1 ppm is 2 kHz, and the satellite search covers only 10.4 kHz to both sides. LTE towers keep their frequency far better than the board does, so the receiver measures itself against one:

1. Record 60 snapshots on a frequency where towers are likely. That takes 1 to 2 s, or 5 to 11 s with an ESP32-S3 on its COM socket. Most of Bands 40 and 41 is left out, because LTE without an uplink of its own is not decoded here. Only the parts that they share with Bands 7 and 30 stay. If a tower next door overloads the receiver, which more than 10 clipped values in 100 samples show, record again with a lower gain.
2. Look for a MIB in it at crystal errors 4 ppm apart, each time up to 2 ppm to both sides: 0, -4, 4, -8, 8 and so on up to 40, until there is one. One S3 was 26 to 30 ppm off, one C6 31. The decoder itself refines the value (`clock_ppm`).
3. A weak tower shows its synchronisation signal (PSS) in 60 snapshots, but not its MIB. So if the strongest PSS stands 11 σ above noise or more, record 200 snapshots and try the three errors at which it was strongest, the best one first. Noise alone mostly stays below that. A MIB below 12 σ needs the 200 snapshots as well: it shows that a tower is there, but not exactly how far the crystal is off. A fast board sends 60 snapshots in 1.3 s, and in recordings of one S3 the value from those was up to 0.5 ppm off, with a MIB of 12 σ or more at most 0.16. From 200 snapshots it was at most 0.11 ppm off.
4. If several cells answer, take the one with the strongest MIB. Towers stand on a raster of 100 kHz, which is 54 ppm at 1850 MHz and 37 at 2690: with an error that far away a strong tower can decode as its neighbour, with a weaker MIB. On the C6 with -31 ppm three recordings gave a MIB at both: 26 to 31 σ at -30.4 ppm, and 11 to 16 σ at about +24. So the errors one step to both sides are tried, too. If no cell answers, go to the next frequency.

**How a weak tower is found at an unknown crystal error** (`decoders/lte_cells.h`): the PSS comes every 5 ms. Its power is added up over the whole recording, always at the same place within the 5 ms, until it stands out. Two things can hide it:
- **Steps that are too coarse.** With a wrong crystal error that place moves, by 1 µs per second and ppm, and the PSS is only 1 µs wide. In a recording of 6.6 s, 0.5 ppm are already 3 µs. So the errors that are tried lie so close together that from one to the next the end of the recording moves by 1 µs. The expensive part, the correlation with the PSS, is done once for many of them. In the end a straight line through the single looks at the PSS gives the error to a fraction of a step.
- **A stronger signal nearby that comes and goes,** like that of a cordless phone: 0.4 ms every 10 ms. Added up, it looks like a synchronisation signal, too, on one S3 with up to 50 σ. So the power at every moment is divided by the mean within 33 µs around it. A pulse then counts no more than noise.

On 61 recordings of one weak tower next to such a signal (60 snapshots in 6.6 s each, by an S3) the tower was the strongest of all in none without these two, in 4 with the fine steps alone, in 6 with the division alone, and in 32 with both.

**Afterwards the towers of the normal rounds keep it right:** the median of the last five with a MIB of 12 σ or more. A new value is used only when it is 0.5 ppm or more away, because every change moves all Doppler readings. Without such a tower the receiver searches again after 6 hours, when the chip is 10 degrees warmer or colder than at the last measurement, or when six looks at towers in a row had no MIB. It then tries the errors close to the old value first. The last rule is for boards outdoors, where the crystal follows the temperature: a normal look finds a weak tower up to 0.6 ppm away from the value in use, and none beyond about 1.5. A `CLOCK_PPM` in `.env` switches all of this off.

**Each board has a crystal of its own.** One C6 was at -31 ppm and one S3 at +25. So `data/clock.json`, which keeps the value for the next start, also says which board it was: the chip and, if the board is plugged in with the chip's own USB socket, four digits made from the number of the chip. They tell your boards apart, but not which chip it is; the number itself is an address and is not kept. With another board the value is dropped, and its crystal is measured as at a first start, after a restart as well as while the program runs. Two boards with the same chip are told apart only if both were plugged in with that socket, not behind a bridge (COM). For others, delete `data/clock.json` when you swap them, or give each a `DATA_DIR` of its own.

**What is never used as a clock:** a cell on the satellite frequency, because its Doppler would be taken for an error of the crystal, and a value beyond 60 ppm, which no crystal here has shown. The Doppler of a satellite is only as good as this number; its *drift* does not depend on it, which is why [the name of a satellite](../README.md#how-a-satellite-gets-its-name) rests on the drift.

**With a GPS module on an ESP32-S3 no tower is needed.** `PPS` (`fs_gps.h`) gives the times of its last pulses, latched in hardware by a counter that runs on the same crystal as samples and oscillator. A parabola through the 30 pulses around a moment gives the error of the crystal and its drift (`observatory/gps_clock.py`), and both are taken off what a satellite shows. That is the crystal and all that is clocked by it. The synthesiser of the S3 also rounds its setting down, by up to 366 Hz between 1842 and 2209 MHz, and no pulse shows that. It is always the same for the same setting, so the receiver calculates it, with a module or without, and tells the satellite decoder where a signal really appears (`below()` in `observatory/receiver.py`). [Wiring and measured accuracy](GPS_MODULE.md).

## 7. Receive only, and how to check it
**There is no command that transmits, and there never will be:** [the policy](../SECURITY.md#permanent-receive-only-policy--what-every-release-checks). The one thing in the image that can make a tone is Espressif's closed radio library, which calibrates itself at every boot. On the C6 and the S3 all its tones start in one function. A wrapper around it counts the calls during boot, and refuses and counts every call after it.

```
TXAUDIT
TXAUDIT rx_only=1 boot_cal_tones=54 after_boot_blocked=0 slots=1
```
**If you write your own host program, please do what the observatory does:**
- Ask when you connect and between recordings. Go on only with `rx_only=1` and `after_boot_blocked=0`.
- Remember `boot_cal_tones`. Another number on the same connection means that the board has restarted unasked.
- Read the last line of every run. `TBEND`, `PNEND` and `PLEND` end with `tones_after=`, which has to be 0.
- If one of these fails, stop for good and say so.

**If you build your own firmware,** run `python3 scripts/firmware_tx_audit.py IMAGE.elf` on it. It disassembles an image for the C6 or the S3 and fails if a function that sends frames is in it, or if anything but the wrapper calls the tone generator. `firmware/build.sh` does that at every build.

**What this cannot show:** what an indirect call inside the closed library does, and what leaves the antenna. It is a statement about code, not a measurement in a chamber.
