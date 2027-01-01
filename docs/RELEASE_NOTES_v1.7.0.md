# v1.7.0: The Worldwide Observatory Update

**With the new firmware about twice as many satellite cells per minute, a page that tells you what you are hearing and how sure that is, and an antenna that you can aim by ear.** All of it on the same $6 board, and it still only listens.

## Update
```bash
./scripts/update.sh
```
Your settings and your data stay as they are. On Windows, see [Updating on Windows](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/WINDOWS.md#4-updating-on-windows).
- **Does it run as a service?** The script restarts it. On a Raspberry Pi 5 the page is back after about half a minute. Then run `scripts/install-service.sh` once more, with the options that you use. Otherwise every restart still loses the last look at satellites.
- **Flash the new firmware, too. It is worth it:** up to half again as many snapshots per second, depending on the USB port of your computer (see *How we measured that* below). Update first. Then press *Pause* on the page of your observatory, under **Station**, and wait until it says "The serial port is free for other programs". That can take half a minute. Open [ListenToSpace.com/#get](https://listentospace.com/#get) in Chrome or Edge, on the computer that the board is plugged into, and press *Flash it from this page*. With our ESP32-S3 it took 8 seconds from choosing the port to "Done", nothing had to be unplugged, and the board restarts by itself. Close that tab and press *Resume*. [On the command line](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/README.md#2-flash-it-at-0x0) it works as always. Only on something like a Raspberry Pi 3 it brought nothing more in our simulation: there the computer is the limit, not the board.
- **You do not have to flash.** The old firmware goes on working, only without what is marked **(new firmware)** below.

<details>
<summary>If <code>git</code> stops the update, or you want to go back</summary>

When `git` stops, nothing has changed, and your station goes on as before.
- **`Your local changes to the following files would be overwritten by merge: .env.example`:** you have edited the template instead of `.env`. Copy your values into `.env`, type `git checkout .env.example`, and run the update again.
- **`You are not currently on a branch`:** type `git checkout main`, and run the update again.
- **Back to the version before:** [two commands](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/FIRST_STATION.md#8-leave-it-running-247-as-a-service-raspberry-pi--linux), and your settings and your data stay. We have tried it on a Raspberry Pi 5: from v1.6.23 to a test version of v1.7.0, back, and forward again.

</details>

## In numbers
| | Before | v1.7.0 | Needs the new firmware |
|---|---|---|---|
| Satellite cells read per minute, ESP32-C6 | 3.5 | **7.7** | measured with it |
| The same on an ESP32-S3, the old and the new way of listening | 3.2 | **6.7** | measured with it |
| Time that the S3 spent listening to satellites | 51 % | **83 %** | no |
| Snapshots per second on our laptop, ESP32-C6 | 28 | **42** | yes |
| The same, ESP32-S3 | 32 | **47** | yes |
| The same, ESP32-S3 on its COM socket | 5 | **11** | yes |
| Satellites are found up to this far off their frequency | 6 kHz | **10.4 kHz** | no |
| The observatory writes to the SD card of a Raspberry Pi 5, per day | 16 GB | **0.3 GB** | no |
| The open page fetches, every three seconds | 470 KB | **70 KB** | no |

**Without the new firmware** it was about 1.4 times as many in a simulation: a Raspberry Pi 5 with a computed sky, 3.3 cells per minute instead of 2.3. Under the real sky nobody has measured that yet. **And twice as many cells are not twice as many satellites:** one satellite has several. Different satellites per minute rose by about a quarter on both boards.

<details>
<summary>How we measured that, and what it does not say</summary>

- **Cells per minute on the C6:** a test version of v1.7.0 from the day before the release ([`1abaa6a`](https://github.com/Keven-Crick/esp32-space-observatory/commit/1abaa6a)), with the final firmware, and v1.6.23 with its own firmware took turns of about six minutes on one board at a window in the US: 40 pairs within 18 hours, on 31 December and 1 January. A lot decided which one began. The test version read 2.2 times as many different cells per minute (95 % interval 1.96 to 2.51), and more in 38 of the 40 pairs. The pairs differ a lot: in half of them it was about two to three times as many, and in two it was fewer. An ESP32-S3 that ran unchanged next to it showed no comparable gain: it read 5.6 cells per minute in the turns of the test version, and 6.0 in those of v1.6.23 (ratio 0.93, 95 % interval 0.82 to 1.06).
- **Cells per minute on the S3:** the old and the new way of listening in turns of five minutes, with the new firmware on both sides. More in every one of the 11 pairs. In at least 4 of them another board was sending through the same USB hub for a few minutes. Without these 4 it is 2.0 times as many cells instead of 2.1, and still more in every pair.
- **Both ran with test versions of v1.7.0** from 31 December. In real recordings the decoder of the final version reads the names of about 4 percent more cells than the one before it, and of none less often.
- **Time spent listening:** both sides had the same firmware, so the program alone did it, with a fast PC. A slower computer decodes longer and listens less. In the simulation with the old firmware it was 86 percent on a Raspberry Pi 5, 64 on something like a Pi 4, and 29 on something like a Pi 3. The C6 went from 52 to 79 percent.
- **The simulation:** a small program sent computed satellites in the place of an ESP32-C6, always the same minute of sky. v1.6.23 read 2.3 cells per minute (30 minutes), v1.7.0 3.3 at the pace of the old firmware (14 minutes) and 4.3 at that of the new one (30 minutes).
- **Snapshots per second depend on the computer.** Ours were measured on one laptop, with an Intel USB controller. On a PC with an AMD one, an ESP32-S3 sent only 13 before and 15 now. We know the cause and are working on it. A real board on a Raspberry Pi has not been measured yet. Your page shows your own number under **Station**, *All values*.
- **The COM socket of the S3:** with a CH343 bridge. Others stay at 5.
- **One C6 and one S3, both at the same place and on the same fast PC.** Other places, antennas and computers have not been compared like this. If you do, [tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose).
- **The SD card** was measured for half an hour each, with a simulated board, and projected to a day: 16.3 and 0.25 GB. The new records of your station add up to 0.07 GB, which is calculated. What the system itself writes comes on top. **The page** was measured with the log of a busy S3 station.

</details>

## What's better for you

### A page that answers your questions
The page of your observatory is made anew, for a laptop and for a phone.
- **What am I hearing right now?** The satellite that was just read stands at the top, with how sure that is. Green was read and moves like a satellite (see *A known limit* below), amber is a signal that is not proven, blue is heard by a GPS module, grey is only predicted. *How do we know?* opens the five steps from a prediction to a proof.
- **What is new since yesterday?** New satellites and phone masts, your first and your strongest satellite, and today next to the day before. It begins with what is still in your log.
- **How can I receive better?** A map of the sky shows where your antenna really hears something, and tips say what to change.
- **Your first start?** A list goes with you from "Board found" to "First satellite". If something is in the way, the page says what, and what helps.
- **It works without a mouse.** Every button can be reached and seen with the Tab key, and at a zoom of 400 percent nothing sticks out of the screen.

### Aim an antenna while you hold it
Pick a target, move the antenna, watch the number. It changes about ten times a second, and with the sound on you do not even have to look. SiriusXM, the satellite frequency and phone masts need no extra hardware, and nothing has to be flashed. On our ESP32-S3 only SiriusXM stood out from the noise, so start with that in North America. If you have a GPS module, you can aim its antenna, too: its number comes once a second. On the pins of an ESP32-S3, that needs the new firmware ([how it works](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/OPTIONAL_HARDWARE.md#aim-an-antenna)).

### Satellites that you missed before
- **The station hardly pauses any more.** The board records the next seconds while your computer decodes the last ones, and the receiver aims only at a cell whose name is still missing. That is what we compared on the S3, with a fast PC: the same firmware, twice the cells.
- **Farther off the expected frequency:** up to 10.4 kHz instead of 6. That helps when the error of your crystal is known only roughly. It is the work of [@asleugim](https://github.com/asleugim) ([#41](https://github.com/Keven-Crick/esp32-space-observatory/pull/41)), who also found a mistake of ours on the way: satellites about 7 kHz off were shown with a wrong Doppler. At 2.6 GHz it has been tried with synthetic satellites only.
- **Weak phone towers are enough for the first start.** A board first measures the error of its crystal on a phone tower. Before, one that could read none took the error for zero, and with a crystal that is far off it never found a satellite. Now all 15 complete first starts of our ESP32-S3, whose crystal is 25 ppm off, found the error. The ten with the usual settings took 25 to 64 seconds, with a fast PC. A Raspberry Pi needs longer ([how long](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/README.md#4-run-the-observatory)).
- **Fast satellites are followed better.** The decoder searches Doppler and drift together now, up to 120 Hz/s. In recordings with invented satellites it loses fewer of them before their name is read. In 12 real recordings the gain was small: the right drift in 20 of 27 cells instead of 18, and as many names as before.
- **No number is too long.** The catalogue has run out of five-digit numbers in summer 2026, and the observatory reads six digits now. So far only four navigation satellites were missing because of that. The next Starlink satellites would have stayed without a name.

### The ESP32-S3 catches up
- **It can share its satellites on [ListenToSpace.com](https://listentospace.com/),** which only an ESP32-C6 could until now.
- **One firmware file for both sockets of an ESP32-S3.** It answers on the chip's own USB socket and on a COM socket alike, so a board that has only a COM socket needs no build of its own any more. It has run on two kinds of board. Some flash chips of XMC still need [a build of their own](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/firmware/README.md#if-something-goes-wrong). **(new firmware)**
- **It proves satellite radio without an antenna switch,** by what only these satellites have: the symbol rate and the QPSK of their carriers. In North America, with `REGION=US` and NumPy.
- **On its COM socket it finds satellites at all.** It was too slow for the decoder, which skipped everything. In three recordings that gave nothing before, there are 16 cells now, 4 of them with SIB1.
- **A GPS module on five wires measures its crystal every second,** without a phone tower. On our board an error of 0.01 to 0.03 ppm was left, that is 19 to 67 Hz at 2 GHz. Without a correction it was about 49,000 Hz ([GPS_MODULE.md](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/GPS_MODULE.md)). **(new firmware)**

### Five navigation systems next to Starlink
If you have a GPS module, the page shows which GPS, Galileo, GLONASS, BeiDou and QZSS satellites it hears. Plug it in, write its port into `.env` (`GNSS_PORT`), done. **The module hears them, not the radio of the ESP32,** and the page always says so.

### Kinder to a Raspberry Pi
- **The SD card has far less to do.** Until now nearly every recording went through it. Cards wear out by writing.
- **A Raspberry Pi 5 keeps pace with the faster board.** We tried that with invented satellites and without a board: a small program sent them as fast as an ESP32-S3 does. The Pi read 4.1 cells per minute, and a fast PC 4.6.
- **An older Raspberry Pi gains, too,** even without the new firmware. In the same kind of test, something like a Pi 4 read about 2.5 times as many cells as with v1.6.23, and something like a Pi 3 about 1.9 times. On something like a Pi 3 the new firmware brought nothing more, so for that you need not flash it there. We have imitated both on a Pi 5, by making its decoders take 3 and 7 times as long. A real old one has not been measured.

### Safer to show around
- **Pictures for photo frames, the TV page and the kiosk page gave away where you live, and no longer do.** They drew every satellite exactly where your antenna sees it, and from one such picture anybody could work out the place to about a kilometre. Now they show the sky from the middle of your area (about 110 by 170 km in the central US). **If you have posted a photo of your live sky, think about taking it down.**
- **There is a picture made for sharing:** counts, the day and the kinds of signal, and no sky. Names of satellites and your area are in it only if you tick them. It is drawn on your computer and sent nowhere.
- **Look before you share:** `--preview-listentospace-public` shows letter by letter what would become public, and sends nothing.
- **A web page that you allow to read your station** gets the middle of your area as well, and no longer the place of your antenna.

### On ListenToSpace.com, if you want
- **Show more, each with an option of its own:** the navigation satellites of your GPS module (`--share-gnss-satellites`), SiriusXM carriers (`--share-siriusxm`, carrier energy, not decoded), and your days on the [reception map](https://listentospace.com/#map) (`--share-reception-history`). All of it is off until you add it.
- **Heard together:** if you share, your own page marks which of your satellites other stations have read in the same ten minutes. For that it asks the site once every ten minutes for the public list. The question has no key in it and does not name your station.
- **Coming next: 48 hours, one sky, on 9 and 10 January 2027.** Everybody who shares a station listens at the same time, and [the site](https://listentospace.com/#experiment) adds up what these stations hear. It runs from Saturday, 00:00 UTC, to the end of Sunday. In New York that is from Friday, 7 pm, to Sunday, 7 pm, and in Melbourne from Saturday, 11 am, to Monday, 11 am. [How to share your station](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/JOIN_LISTENTOSPACE.md).

The guide says plainly [what each option gives away](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/docs/JOIN_LISTENTOSPACE.md#show-gps-beidou-and-siriusxm-too-optional). You can take everything of your station off the site again, also months later, as long as you keep its key folder. Copies that visitors made cannot be recalled.

## Heard around the world
- **Australia:** [@gwgr](https://github.com/gwgr) named 106 Direct to Cell satellites in one night in Melbourne, still with v1.6.23: on both channels of Telstra, with a XIAO ESP32-C6 and the antenna on its board, indoors. For 72 of them the motion fitted, too. One came in on both channels within 7 seconds ([#39](https://github.com/Keven-Crick/esp32-space-observatory/issues/39)).
- **France:** [@wixyvir](https://github.com/wixyvir) sent the first report from there: LTE towers on three bands, 5G on two, and, as expected, no satellite on the UK frequency ([#40](https://github.com/Keven-Crick/esp32-space-observatory/issues/40)).
- **The United Kingdom, Japan and Brazil:** independent reports, each with what has been seen and what has not, in [the table of countries](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/README.md#can-i-hear-satellites-where-i-live).
- **Yours?** [Tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose), also if you heard nothing. That helps just as much.

## Also fixed
- On Linux, Chrome could not flash a board that the observatory had used before, until it was unplugged. From now on the observatory leaves the port as it found it.
- A receiver that ended with an unexpected error no longer looks alive. The page says so, and it starts again after 15 seconds.
- A station that heard a satellite in every round stopped sweeping half of its bands. Both halves take turns now.
- With an ESP32-S3, Doppler was too high, by 5 to 30 Hz in synthetic recordings, because its oscillator runs a little below its setting.
- A drive test with an ESP32-S3 took ordinary phone masts for overload, recorded them up to four times, and ended with too little gain.
- SiriusXM is one mark in the sky now, and no longer counts as eight satellites: a carrier does not tell which of them sends it.

<details>
<summary>Smaller changes</summary>

- Without a graphics chip for the browser, the 3D sky took 2.5 of the 4 cores of a Raspberry Pi 5, on the very computer that receives. The page leaves it out there now and links to the TV page, which draws the sky in two dimensions.
- If the port of the page is taken, for example because the observatory runs already, one sentence says so. Until now it was twenty lines of Python.
- A start without the decoders says so before it does anything else.
- Names of navigation satellites are no longer cut in the middle in pictures for photo frames: GPS 32, Galileo 11.
- Four more US network codes have a name in the tables of towers and satellites.
- A public report says less than before: it no longer lists which satellites were heard in its last two minutes. Nothing used that list.
- Taking your station off ListenToSpace.com also works when its key has expired.
- `/api/state` says how the board is connected, and how many snapshots per second it delivers.

</details>

## A known limit
Many satellites are heard for only one to three seconds. Their Doppler drift is then often wrong, and the drift decides whether the station says *Moves like a satellite* (`doppler_consistent`). In our recordings, chance decided that for about one in five cells. What was read stays right, because a checksum protects it: the network, the cell number, and how many cells there were. It was like this before v1.7.0, too. The repair is ready and comes with the next one.

## Not tried yet
We would rather say it than have you find out. If you try one of these, [your report](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) is worth a lot.
- **Aiming by hand.** It has run on a real ESP32-C6 and a real ESP32-S3, but all antennas stood still: nobody has seen yet how well the number follows a hand.
- **The flash button with an ESP32-C6.** It has worked on a real ESP32-S3.
- **A GPS module on USB.** Its reader has only been tried with recordings of real modules.
- **Galileo, GLONASS and QZSS.** Our own module hears GPS and BeiDou only. The other three have been tried with recordings and invented text.
- **The COM socket of an ESP32-S3 with the final firmware file.** It was tried with the build before.
- **The new page with a real screen reader.** If you use one, please tell us how it goes.

<details>
<summary>For developers</summary>

Every change, with its measurement, is in the [changelog](https://github.com/Keven-Crick/esp32-space-observatory/blob/main/CHANGELOG.md). The places to look first:
- **What may leave a station:** `observatory/guests.py` lists the fields that a screen, a picture or a foreign page may have. Everything that is not on the list stays inside, fields of later versions included.
- **Aiming:** `observatory/aim.py`, with live values as Server-Sent Events at `/api/aim/live`. They are in no file and no report.
- **Doppler and drift together:** `decoders/c6_live_det.c`. In 384 synthetic recordings of weak satellites up to 120 Hz/s the drift is within 15 Hz/s in 319, before in 264.
- **Snapshots:** the board packs the samples while the computer fetches the last ones. In 400 real snapshots from both boards, the packing costs the signal as little as before, to 0.005 dB.
- **Orbits:** `decoders/spacecraft.py` asks CelesTrak for CSV, because the old format leaves out every satellite with a number from 100000 on.
- **Tests:** all 18 steps of `scripts/test_repo.sh` have passed on a Raspberry Pi 5, too, on 31 December, before the new page came in.

</details>
