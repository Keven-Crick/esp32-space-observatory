# A GPS module on an ESP32-S3

The crystal of a board is off by some parts per million (ppm), and it moves with the temperature. The observatory normally measures it [on an LTE tower](RF_TECHNIQUES.md#6-the-crystal-measured-on-an-lte-tower). With a small GPS module it needs no tower: the module gives a pulse once a second (1PPS), and the board measures its own crystal against that, also while the chip warms up.

**Do you need one?** No. It helps where no strong LTE tower is in reach, or where the temperature of the board changes a lot. It works with an ESP32-S3 only. Boards without a module go on exactly as before.

## What you need
- an ESP32-S3 board on which GPIO4 and GPIO6 are free, for example an ESP32-S3-DevKitC-1 (N16R8)
- a GPS module with a pulse output (`PPS`) that sends NMEA text once a second, as nearly all do. Its speed may be 9600, 38400 or 115200 baud: the board finds out by itself. Tested with one ATGM336H at 9600 baud, which hears GPS and BeiDou. Satellites of Galileo, GLONASS and QZSS are shown as well if a module hears them, but that is tested with synthetic text only
- a place for its antenna at a window or outdoors. The pulses only count once the module knows where it is, and the first time that can take some minutes

## Wiring
Unplug the board, then connect five wires:

| GPS module | ESP32-S3 | |
|---|---|---|
| `VCC` | `3V3` | not 5 V |
| `GND` | `GND` | |
| `TX` | `GPIO4` | the text of the module |
| `PPS` | `GPIO6` | the pulse |
| `RX` | `GPIO5` | may stay open: the board never sends anything to the module |

## Firmware
The ready-made S3 file knows the module since v1.7.0. [Flash it](../firmware/README.md#flash-an-esp32-s3) at address `0x0`; it is the same file for both sockets of the board. Update the observatory as well: this firmware and the software of v1.7.0 belong together.

## Start
There is nothing to set. Start the observatory as usual, and it finds the module by itself. It needs 12 pulses in a row. After about two minutes, *Clock* on the page, under **Station** and *All values*, says `by GPS 1PPS`. Only a `CLOCK_PPM` in `.env` comes before it, so leave that empty.

When the pulses stop, the last value stays in use, and LTE towers take over as on any other board.

## How good it is
**The pulse corrects the crystal, and with it the clock that takes the samples.** That was measured on one board, with the frame timing of an LTE tower as the referee. The error that was left (rms), and the same in Hz at 2 GHz:

| | While the chip warmed up, 34 to 44 °C | Warm chip |
|---|---|---|
| No correction | 26 ppm (52 kHz) | 24.5 ppm (49 kHz) |
| GPS module, live | 0.023 ppm (47 Hz) | 0.010 ppm (19 Hz) |

That is one board in one place, two runs of 7 and 3.5 minutes. The table has the 49 of 61 recordings in which the tower itself was measured well; with all 61 the GPS row is 0.030 and 0.033 ppm (61 and 67 Hz). For comparison: a new value from a tower is only used when it is 0.5 ppm away from the old one.

**It does not correct the tuned frequency (LO) itself.** The synthesiser of the ESP32-S3 works in steps and always rounds down: between 1842 and 2209 MHz it is up to 366 Hz below its setting, every time by the same amount. No pulse shows that, so the observatory calculates it and takes it into account for satellites, with a module and without one. On synthetic recordings that removes 5 to 30 Hz of Doppler. It is not more, because the decoder goes mostly by the timing of the frames.

**With real satellites:** an S3 with this module at a window received cells of Starlink Direct to Cell 111 times in 29 minutes and read SIB1 in 82 of these receptions, of 61 different cells, while the pulse corrected its crystal (31 December 2026, still with the firmware from before v1.7.0). How exact the Doppler was, and whether the module brings more satellites than a tower does, is not measured.

**Does the module name the right satellites?** Yes, almost always. In 2.2 hours at that window it named GPS and BeiDou satellites 82,645 times, one second after the other, and by their public orbits all but 19 were above the horizon at that moment. The 19 belong to two satellites that it believed to hear for about 10 s each, although they were below. What you share publicly needs 60 different seconds within ten minutes, so such a ghost does not get there. Galileo, GLONASS and QZSS are not checked, because this module named none.

So it is a GPS-disciplined timing reference in software, as good as the table says on this one board, and no laboratory standard.

## Your position stays private
The module sends its position every second. The firmware never stores it: it reads the text one character at a time and keeps only whether there is a position, how many satellites are in it, and the numbers of the satellites that have a signal. How strong they are is kept only while a program asks for it (`CN0`), to aim the antenna of the module: that of the last second, and nothing of it 5 seconds after the last question.

Together with the time, those numbers tell the region of the world. They stay on your computer, unless you decide to share them: under `health.gps` in `/api/state`, and in `data/gnss.jsonl`, one line for every second with the kind of position and the satellites heard. That file never holds more than the last few hours. A foreign page that may read the rest of `/api/state` (`--allow-listentospace`) does not get them.
