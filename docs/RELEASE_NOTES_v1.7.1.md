# v1.7.1: Full speed on slow USB ports, and much faster decoders

**With new firmware, computers that got only a third of the snapshots now get all of them. And without flashing anything, the decoders need only a quarter to half of the time, which helps a Raspberry Pi most, and chance hardly ever decides any more whether a satellite turns green.** The board still only listens.

## Update
```bash
./scripts/update.sh
```
Your settings and your data stay as they are. On Windows, see [Updating on Windows](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/WINDOWS.md#4-updating-on-windows).

### Should I flash my board again?
**Update first, then look at your page.** Under **Station**, *All values*, it says which firmware is on your board, how many snapshots per second arrive, and whether the new firmware can send more.

| Your page shows | Flash? |
|---|---|
| 40 or more with an ESP32-C6, or 45 or more with an ESP32-S3 | **No.** You have all there is |
| clearly less, for example 15 | **Yes.** On such a computer it was three times as many |
| anything, and you want to use an ESP32-S3 with SDR++ | **Yes** |
| about 28 or 32, with firmware from before v1.7.0 | **Yes.** On our laptop it was half again as many |
| 11 or less, on the COM socket of an ESP32-S3 with the firmware of v1.7.0 | **No.** But if your board has a socket marked `USB`, take that one: it is at least four times as fast |

**How:** press *Pause* on the page of your observatory, under **Station**, and wait until it says "The serial port is free for other programs". Open [ListenToSpace.com/#get](https://listentospace.com/#get) in Chrome or Edge, on the computer that the board is plugged into, and press *Flash it from this page*. When it says "Done", close that tab and press *Resume*. Or flash [on the command line](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/README.md#2-flash-it-at-0x0), or [over SSH](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/HEADLESS.md#new-firmware-over-ssh) if your station has no screen. Older firmware goes on working.

## What's better for you

### Three times as many snapshots where USB was slow (new firmware)
The same ESP32-S3 sent 47 snapshots per second to our laptop, and only 15 to a PC with an AMD 500 series USB controller. **Now that PC gets 47, too.** In 10.3 minutes, all of 29,000 snapshots arrived whole.

**It also works behind a USB hub:** a second ESP32-S3, next to three other boards on a USB 2.0 hub, sent 47 per second to our laptop, as it did before. All of 2,700 arrived whole. But [if another board sends through the same hub](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/firmware/README.md#flash-an-esp32-s3), it can be less.

The USB port of these chips holds a single packet. After a full one of 64 bytes, such a controller asked for the next before it was there, and then stayed away for up to half a millisecond. Now a packet has 63 bytes, and the next one is ready in time. [esp-metal](https://github.com/Keven-Crick/esp-metal/blob/main/docs/USB_THROUGHPUT.md) found that out.

The ESP32-C6 has the same change. On our laptop it is as fast as before, 42 per second. On a slow port nobody has tried it yet.

### Much faster decoders
Most satellites are heard for a few seconds only. If the computer is still decoding, they are gone before the board can aim at them. Now the decoders need only a quarter to half of the time: on a Raspberry Pi 5, a look of 8 seconds with three satellites is ready after 2 seconds instead of 7.

**One night on the air, with a real ESP32-S3 on a fast laptop.** The old and the new decoders took turns every ten minutes, for eleven hours:

| | Old decoders | New ones |
|---|---|---|
| Time for a look at satellites (median) | 3.5 s | **0.9 s** |
| The name came after the board had aimed at a satellite | 43 % | **61 %** |
| Satellite cells with a name, in the same 348 recordings | 734 | 741 |
| Different satellite cells with a name, on the air | 2,202 | 2,215 |
| Names of phone masts, in the same 415 recordings | 31, from 7 masts | **60**, from 9 masts |

**So a fast computer hears as many satellites as before, and not more.** But it reads the names of phone masts nearly twice as often. Where both read the same satellite cell in the same recording, the message was the same in all 730 cases. It was one night with one board at one place. An ESP32-C6 has not been compared like that.

**A Raspberry Pi should gain satellites, because there the time was missing.** Nobody has measured that on the air yet. With synthetic satellites and without a board, both side by side for 30 minutes, it was:

| Satellite cells with a name | Old decoders | New ones | |
|---|---|---|---|
| Raspberry Pi 5, at the pace of an ESP32-S3 | 117 | **137** | +17 % |
| Raspberry Pi 5, at the pace of an ESP32-C6 | 121 | **138** | +14 % |
| Something like a Raspberry Pi 4, at the pace of an ESP32-C6 | 142 | **241** | +70 % |
| A fast PC, at the pace of an ESP32-S3 | 135 | 151 | +12 %, which the night did not show |

The third line is two stations together, on a Raspberry Pi 5 whose decoders were made to take three times as long. A real older one has not been measured.

**Strong satellites** got their name a little less often in this test, 314 times instead of 344 on the Pi 5 and the PC. The board aims at weak ones more often now, and while it aims at one it does not hear the others. In the night on the air that did not show: of the strong cells in a look, the new decoders named 98.8 percent and the old ones 99.2, which is within chance.

### Fewer satellites turn green by chance
This was the known limit of v1.7.0. Many satellites are heard for only one to three seconds. Their drift was then often wrong, and the drift decides whether the page says *Moves like a satellite* (`doppler_consistent`). In our recordings, chance decided that for 91 of 417 cells. Now it is 12.

A satellite that was there too briefly stays amber until another look shows its motion. That usually takes one more look. In the end more of them turned green than before: 98 instead of 88 percent, with synthetic satellites.

### Phone masts
- **Weak ones get the name of their network more often:** in 1,424 of 2,400 synthetic recordings instead of 1,072, with an ESP32-C6 and one real mast in 45 looks instead of 34, and in the night with the ESP32-S3 60 times instead of 31.
- **A short silence in a recording no longer hides every mast.** On a Mac the receiver even had to start again each time, and that can happen on a Raspberry Pi with a 64-bit system, too. [@Shigerx](https://github.com/Shigerx) has found and repaired it ([#42](https://github.com/Keven-Crick/esp32-space-observatory/pull/42)). That is shown with 45 synthetic recordings that have such a gap. On 29 recordings of real masts, which have none, nothing has changed.
- **No mast near you?** The first search takes 6 minutes instead of 10 on a Raspberry Pi 5. From the second start on, your station begins with satellites at once and searches in between. Until now every start searched first.

### It says what is really wrong
*No board* now means that there is none, or that it does not answer. Until now the page also said so when a decoder took too long, the disk was full or the chip could not reach a frequency, and people looked for a fault in the cable.

### Your records survive a damaged file and a power cut
What your station has reached so far is kept in one file, `data/records.json`. A damaged entry in it could stop the program, a save that failed was forgotten, and a power cut could leave an empty file. [@muhammadrauf786](https://github.com/muhammadrauf786) has found and repaired that ([#44](https://github.com/Keven-Crick/esp32-space-observatory/pull/44)). Now only the damaged entry is left out, and the file as it was stays next to it.

### Listen with SDR++ (ESP32-S3 only, new firmware)
Your ESP32-S3 can send what it hears without a break, and [SDR++](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/SDR_PROGRAMS.md) shows it as a window of 250 kHz that you can listen to. The stream is a command of [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by ESPARGOS, on which our firmware is built. Zoltan Doczi of z2labs wrote it, and the [bridge to SDR++](https://github.com/z2labs/esp-sdr-bridge), too. We have made it work on a PC with an AMD USB controller, too: in 10 minutes all of 150 million samples arrived in our test program, where half of them were lost before.

**It is not for the satellites.** The bridge tunes only from 2204 to 2804 MHz, and your station has to pause for it. [The guide](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/SDR_PROGRAMS.md) has every step.

### On a Mac, and in Japan
- **The steps for a Mac have been run,** by [@Shigerx](https://github.com/Shigerx) on an Apple M4 Pro, and the decoders build with the `gcc` of Homebrew. If your Python is too old, the observatory says so, and how to get a newer one.
- **All three satellite networks of Japan have been received,** by one station within 6 minutes. The guides have [the three frequencies](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/REGIONS.md#japan-kddi-and-starlink-21125-mhz).

<details>
<summary>Also fixed</summary>

- After another program has streamed from an ESP32-S3, the observatory finds it in tune again. Until now every frequency could be off by as much as that program had set, and no satellite was decoded.
- Satellites of a network that fills a reserved field of its control message would hardly ever have got a name. We know of no satellite that does it, but one phone network does.
- `positioning/blind_geo.py` takes the right moment for the Doppler when it reads the log of a station.

</details>

## Not tried yet
We would rather say it than have you find out. If you try one of these, [your report](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) is worth a lot.
- **The new firmware with a real board on a Raspberry Pi,** and on Windows and macOS.
- **An ESP32-C6 on a slow USB port.** By calculation it is about 47 snapshots per second.
- **The COM socket of an ESP32-S3** with the new file.
- **How many satellites a Raspberry Pi gains on the air** with the new decoders.
- **SDR++ on Windows, on a Mac or behind a USB hub,** and other programs such as GQRX. We have tried it with one XIAO ESP32-S3 on one PC with Linux. Behind a hub, only the stream itself has run: for a minute and without a gap, into our own test program.
- **Still open from v1.7.0:** aiming by hand, the flash button with an ESP32-C6, a GPS module on USB, and the page with a real screen reader.

<details>
<summary>For developers</summary>

Every change, with its measurement, is in the [changelog](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/CHANGELOG.md). The places to look first:
- **USB:** `firmware/esp-sdr-3ab3b65b.patch` and `firmware/fs_pack.h`. The samples are packed 63 at a time, while the computer fetches the packet before.
- **Faster decoders:** one new FFT for all four, in `decoders/snapshots.h`, and a Walsh-Hadamard transform for the 36,864 possible messages of the MIB. In 1,280 synthetic looks they find 3,033 cells, as before, and 2,607 SIB1 instead of 2,608. In 450 real ones it is 1,613 cells and 1,138 SIB1, both times.
- **Drift:** `decoders/c6_live_det.c` fits only the snapshots in which the satellite is there, and tells how exactly the drift is known, as `drift_error_hz_s`. It counts as motion only if twice that error fits into the 25 Hz/s that are asked for.
- **Weak masts:** `decoders/tower_sib1.c` leaves the process number of format 1A open. Phones ignore it, and a real network sends another one nearly every time.
- **The state of the receiver:** `no board` and `error` are two different things now, in `/api/state` and in every record.

</details>
