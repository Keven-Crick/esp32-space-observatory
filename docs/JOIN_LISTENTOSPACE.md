# Share your station on ListenToSpace

[Back to ListenToSpace](https://listentospace.com/#join) · [See the public stations](https://listentospace.com/#stations)

**Contributions are public.** You do not need to share anything to browse the site or to use your own receiver.

## What it can give away
Which satellites your station heard, and when, says where you are. Even without sharing an area, somebody who reads the public page over time, or combines it with other receivers nearby, can narrow your location much more precisely than the area on the map: in our simulations to roughly 10 to 50 km within a week, or about 5 km within a day with nearby receivers. The generic label stays the same while your station keeps reporting. If that is too much for you, do not share: everything else works without it.

## Look before you share
This shows every report that your station would send, and sends none of them. You need the same as for sharing, see [Start](#start), and an [up-to-date copy](../README.md#updating):

```bash
.venv/bin/python3 observatory/server.py --preview-listentospace-public
```

Add the options that you are thinking about, for example `--share-coarse-grid FM18` or [`--share-gnss-satellites --share-siriusxm`](#show-gps-beidou-and-siriusxm-too-optional). What is in `.env` counts as well. If the observatory is running already, stop it first: the board talks to one program only. Then it runs as usual, with its page, and after every window of ten minutes the terminal says something like this:

```
02:30:04 ListenToSpace public window 02:20Z: preview, nothing was sent. This would become public:
{"v":6,"visibility":"public","rx_only":true,"slot":2997806,"dwells":25,"detections":9,"catalog_ids":[60001,60002],"gnss":{"fix":3,"used":12,"gps":[3,7,9,14,30],"beidou":[11,23,34],"galileo":[5,11,24],"glonass":[2,17]},"siriusxm":[2330,2342]}
gnss: from the GPS module, not from the radio of the ESP32
siriusxm: carrier energy on SiriusXM satellite frequencies (not decoded)
```

The line in curly brackets is the whole report, to the letter. The same code makes it that would send it, so a real report cannot say anything else. When you share, only the key of your station goes with it, which the site never shows.

| In the report | What it is |
|---|---|
| `slot` | which ten minutes, counted since 1970 |
| `dwells`, `detections` | how many scans, and how many signals on the satellite frequency. The site shows them rounded |
| `catalog_ids` | catalogue numbers of the satellites that were decoded and identified |
| `grid` and the five fields behind it | your area and [how well your station receives](#what-everybody-can-see), only with `--share-coarse-grid` |
| `history` | that you agree to [daily totals](#keep-your-days-on-the-reception-map-optional), only with `--share-reception-history` |
| `gnss`, `siriusxm` | [see below](#show-gps-beidou-and-siriusxm-too-optional), each only with its own option |

A preview does not enroll your station, makes and reads no key, and sends nothing to ListenToSpace, also if `.env` says `SHARE_LISTENTOSPACE_PUBLIC=1`. To share, start again with `--share-listentospace-public` in its place.

## Start
You need v1.6.0 or newer of this repository, and an ESP32-C6, for example a Seeed XIAO, or an ESP32-S3, that already works with the [receive-only firmware](../README.md#with-a-board). For an ESP32-S3 the copy has to be [up to date](../README.md#updating). It has no antenna switch, so its station shows no antenna indicator, and for [SiriusXM](#show-gps-beidou-and-siriusxm-too-optional) it needs NumPy; all else is the same. Public sharing is opt-in (off by default) and works anywhere: inside or outside the US, the station only sends counts (the site shows them rounded) and satellite names that pass every orbit, Doppler-drift, and multi-satellite sky check (`doppler_consistent`), holding back unverified names automatically ([regional details](REGIONS.md#a-satellite-on-another-frequency)). Then start the observatory with one more option:

```bash
.venv/bin/python3 observatory/server.py --share-listentospace-public
```

That is all: no account and no approval. The station enrolls by itself over HTTPS.

**No browser has to stay open.** `server.py` receives and sends by itself, day and night, without a screen. The page only shows what it does.

### On a headless computer
The page in your network and public sharing work at the same time, for example on a Raspberry Pi:

```bash
.venv/bin/python3 observatory/server.py --host 0.0.0.0 --share-listentospace-public
```

Then open `http://ADDRESS-OF-THE-PI:8080/` on any computer or phone in the same network. The page has no login and shows where your antenna is: keep it in a network you trust, off the internet. Sharing needs no open port, and the keys of your station are never on the page. How to keep it running after you log out: [HEADLESS.md](HEADLESS.md).

### Keep it in `.env`
Then `.venv/bin/python3 observatory/server.py` without options does both, also after a restart:

```
OBSERVATORY_HOST=0.0.0.0
SHARE_LISTENTOSPACE_PUBLIC=1
```

Change the lines that are already there; of two equal names the last one wins. `SHARE_COARSE_GRID=FM18` is the same as `--share-coarse-grid FM18`, [see below](#show-a-rough-area-optional). `AGGREGATOR_URL` is something else, a [private collector](../collector/README.md); it can run next to this.

The station shares while it runs with the option or with this line. Without both, the next start shares nothing.

### How to tell that it works
The terminal says it at the start, and again for every window of ten minutes:

```
private collector: off
ListenToSpace.com public sharing: ON (enrolled, headless background sender, no browser needed; sends every 10 min, next window at 02:20 UTC, no place)
02:30:04 ListenToSpace public window 02:20Z: accepted (204)
```

The end of the second line names all that you share besides counts and decoded satellites. Here it is `no place`; it could be `cell FM18, satellites that the GPS module hears`.

A window is sent when it is over, so the first `accepted` comes 10 to 20 minutes after the start, later if the receiver has to measure its crystal first. From then on your station can appear on the site, without waiting for other stations. Your own page shows it, too: **Public** in its header, and under **Station** the last report, letter by letter. As long as you share, your station also reads the public list of satellites that several stations reported in the same ten minutes, once per window and without its key. If one of yours is on it, your page marks it: *Also reported by others*.

### When does it appear?
| On ListenToSpace.com | When |
|---|---|
| your card, with the satellites of the last ten minutes | 10 to 20 minutes after the start, then every ten minutes |
| how well your station receives, if you [show an area](#show-a-rough-area-optional) | two to six hours after the start, at 00:00, 04:00, 08:00, 12:00, 16:00 or 20:00 UTC. Each time it is about the four hours before, and they count if your station listened in at least two of them |
| your first day on the reception map, if you [keep daily totals](#keep-your-days-on-the-reception-map-optional) | ten minutes after midnight UTC |

**After a gap your station starts anew.** If a window of ten minutes has no report, for example because you start the observatory again or the chip has to cool down, the site gives your station a new name. The numbers on how well it receives do not follow it there, so that nobody can recognise it by them. They come back at the next of these times. Your days on the reception map stay.

**Satellite names need `LAT` and `LON` in `.env`,** and orbital elements from CelesTrak. Your computer uses them to check that a decoded satellite really was above your horizon. Your coordinates are not sent. Without them, or while CelesTrak makes a new station wait (HTTP 403, 2 hours), only counts are shared.

## What everybody can see
- a random station label
- the ten-minute window, and how many scans and detections it had, rounded
- satellites your station decoded in that window
- a rough area, **only** if you ask for it, see below
- daily totals of that area on the reception map, for a year, **only** if you ask for that, too, see below
- the satellites that an optional GPS module hears, not the radio of the ESP32, **only** if you ask for it, see below
- carrier energy on SiriusXM satellite frequencies (not decoded), **only** if you ask for it, see below
- with `--share-coarse-grid`, how well your station receives: satellite signal strength in three elevation bands and per complete 4-hour UTC block, decodes per scan, an antenna signal-strength indicator (whole decibels in nearby cellular bands), and whether the clock is calibrated (4-hour UTC block labels and report expiry are visible; individual reception timestamps and Doppler are not shared)

Not shown: raw samples, precise antenna coordinates, device IDs, credentials. As with every web server, ListenToSpace sees your internet address when your station reports; the public page does not show it.

## Show a rough area (optional)
Add `--share-coarse-grid FM18`, with the four characters of your own Maidenhead cell. A cell is 1 degree of latitude by 2 degrees of longitude. It is public, and the site marks it as a reporting cell, not as the position of a receiver. Adding `--share-coarse-grid` also shares the 4-hour reception-quality metrics above, using elevations from the centre of that cell (never your antenna coordinates).

## Show GPS, BeiDou and SiriusXM, too (optional)
Two more things can stand next to your Starlink satellites. Each is off until you add its option, and each works with or without an area. Both need an [up-to-date copy](../README.md#updating):

| Option | In `.env` | What everybody can see then |
|---|---|---|
| `--share-gnss-satellites` | `SHARE_GNSS_SATELLITES=1` | the satellites that your GPS module heard for a minute or more of the ten, by their numbers: GPS and BeiDou, and also Galileo, GLONASS and QZSS if it hears them. And whether it had a position lock, in 2D or 3D, with how many satellites. A lock is not a place: **the position is not shared** |
| `--share-siriusxm` | `SHARE_SIRIUSXM=1` | carrier energy on SiriusXM satellite frequencies (not decoded): at which of 2330, 2335 and 2342 MHz your station measured it |

```bash
.venv/bin/python3 observatory/server.py --share-listentospace-public --share-gnss-satellites --share-siriusxm
```

**These satellites are heard by a GPS module that you add, not by the radio of the ESP32.** GPS is at 1575 MHz and GLONASS, the highest of them, around 1602 MHz. The ESP32-C6 begins at 1777 MHz, the ESP32-S3 at 1830 MHz. The site says so on the card, too. [What you need, and how to connect it](OPTIONAL_HARDWARE.md#gps-module).

**Which systems you can show depends on your module and its settings.** Many modules hear only GPS. The ATGM336H hears GPS and BeiDou. Others hear four or five systems. The report names Galileo, GLONASS and QZSS only if your module heard one of their satellites. Without them it does not say that there were none, because your module may not be able to hear them. GLONASS satellites have the numbers 1 to 32 and QZSS satellites 1 to 10, also if your module counts them from 65 and from 193.

**SiriusXM needs `REGION=US`.** How it is measured depends on your board:
- **With an antenna switch,** such as the XIAO ESP32-C6: the station compares the band with the antenna switched on and off. So it can tell what comes from outside from the noise of the board itself.
- **Without one,** such as an ESP32-S3: the station looks for the modulation that only these satellites have, about every 8 minutes. That needs NumPy: `.venv/bin/python3 -m pip install numpy`, then start again. It can prove the carriers at 2330 and 2335 MHz, and never looks for 2342. The card names a carrier only in a window in which it was proven, so SiriusXM can come and go.

Only the Starlink satellites are decoded and identified.

**What it gives away:**
- **The satellites of your GPS module, even without an area:** those that you hear in the same ten minutes show roughly in which region of the Earth you are. Some BeiDou satellites always stay over Asia and the Pacific, so whoever hears them is on that side of the Earth.
- **QZSS** satellites always stay over Asia, Australia and the Pacific, so whoever hears them is on that side of the Earth. Most likely that is Asia or Oceania. East Africa, eastern Europe and the west of North America are possible, too.
- **The satellites of your GPS module, with an area:** the list shows which parts of the sky your antenna sees. The orbits are public, so anybody can work out roughly **which way your window faces**. Day after day the list can also help to narrow down where you are, as the names of Starlink satellites do.
- **Galileo and GLONASS** satellites are heard everywhere. But the more satellites your list has, the more exactly it tells your region and which parts of the sky your antenna sees.
- **SiriusXM:** that you are in or near North America, and that your antenna sees the southern sky.

**What stays on your computer:** the position that the module finds, the direction and the strength of every single satellite, and all else that the module says.

**To take one of them back,** start without its option, and without its line in `.env`. The next report comes without it, and the site then drops at once what it had.

## Keep your days on the reception map (optional)
The [reception map](https://listentospace.com/#map) shows where stations measured satellites, day by day. A public summary is gone after 15 minutes, so a map of past days needs a consent of its own. It is off, whatever else you share, until you add `--share-reception-history`, or `SHARE_RECEPTION_HISTORY=1` in `.env`. It needs an [up-to-date copy](../README.md#updating) and the area that your antenna is really in: your computer compares it with `LAT` and `LON`, which stay there, because a wrong area would put reception on the map where there was none. If they do not fit, the observatory does not start and says why.

```bash
.venv/bin/python3 observatory/server.py --share-listentospace-public --share-coarse-grid FM18 --share-reception-history
```

**Keep the option once you have it,** best in `.env`: a start that shares without it means that you no longer agree, and the next report deletes your earlier days. A pause or an update deletes nothing.

**What is kept:** for each whole day (UTC) and your cell, in how many ten-minute windows your station listened, in how many it decoded a signal on the satellite frequency, and in how many it identified a satellite with the highest confidence. The map shows them summed over all stations of a cell: the windows as whole hours, rounded down, and the other two as shares of these windows, rounded to 5 %, with the number of those stations, from ten minutes after the day has ended, for a year.

**What is not kept:** names of satellites, times, signal strengths, Doppler. Those are what could lead to your station. The day that still runs is not shown, because totals that grow every ten minutes would give the windows away.

**What it still gives away:** most cells have only one station. Whoever knows that you run the one in yours can see on which days it was on, and for how long, for example that it was off while you were away. If that is too much for you, leave it off.

### How to read the map
It is not a coverage map. It shows where somebody listened, for how long, and what was decoded there:

| On the map | What it means |
|---|---|
| no cell | no station sent daily totals from there. There may be receivers all the same, and it says nothing about reception |
| dashed | a receiver took part, but listened less than 3 hours that day: too little to say that there was nothing |
| hollow | somebody listened 3 hours or more and decoded nothing |
| hollow, with a dot | signals were decoded on the satellite frequency, but none was confirmed as that of a satellite |
| filled | a broadcast was decoded over the air and confirmed as that of a satellite, by its number, orbit, time and drift. The colour is the share of the ten-minute windows in which that happened, and white means that somebody listened less than 3 hours, too little for a share |

Every share comes with the hours that these windows make, for example "55% · 24 h". A window counts as soon as the station listened once in it, so the hours are not uninterrupted listening. "under 8%" is the lowest step and also stands for a single window. A share is not a signal strength, and it tells as much about antenna, window and view as about the satellites. The same numbers as JSON: [listentospace.com/api/v1/history.json](https://listentospace.com/api/v1/history.json).

## Stop, and take back
- **Stop:** end the observatory. The last summary disappears from the public page 15 minutes after its window closed, and its satellites with it. On the server, the scheduled cleanup deletes both (including any reception-quality metrics, the satellites of your GPS module and SiriusXM) within 20 minutes of window close; non-public deduplication and withdrawal records are kept for 7 days. Days on the reception map stay.
- **Take it back sooner:** stop the observatory, then run `.venv/bin/python3 observatory/server.py --withdraw-listentospace-public`. This also clears reception-quality metrics, the satellites of your GPS module, SiriusXM and all your days on the reception map immediately. Restarting without one of the options clears its part on the next window: without `--share-coarse-grid` the reception-quality metrics and the days, without `--share-reception-history` the days, without `--share-gnss-satellites` or `--share-siriusxm` that part.
- **How your days leave the map:** the server keeps them in rows of their own, under the key of your station, which it never shows, and adds the rows of a cell up each time somebody asks. So your rows are deleted, and the next sum is without them. For up to 5 seconds the server may still give an answer that it had ready; a page that is open asks again within 5 minutes.
- **Months later:** the same command still works, as long as the key folder of your station is there. Without the folder nobody can tell which days were yours, and they stay until their year is over.

Copies that visitors already made cannot be recalled.

## If it does not start
If the site cannot be reached, the observatory runs as always and tries again with the next window. Only two things stop the start: a problem with the key folder, and daily totals for a place that does not fit. The terminal gives the reason:

| It says | What to do |
|---|---|
| `sharing works only while the page is open to this computer alone`, `unknown setting: SHARE_LISTENTOSPACE_PUBLIC` | Your copy is older than v1.6.0. [Update it](../README.md#updating) |
| `reporting to a collector: off` | The same. That line was about private collectors only; sharing was on |
| `no audited scans in the closed window`, `receiver offline or waiting for a fresh audit`, `waiting for a complete live window` | The board did not receive for the whole window. Normal in the first minutes and after a pause |
| `only an ESP32-C6 can share yet` | Your copy is older than sharing with an ESP32-S3. [Update it](../README.md#updating) |
| `accepted (204); no gnss:` and a reason | The report was accepted, but without the satellites of your GPS module: nothing was heard of the module for half of the window or more. Look at [its port in `.env`](OPTIONAL_HARDWARE.md#gps-module) or, with the module on an ESP32-S3, at [its wires and firmware](GPS_MODULE.md) |
| `accepted (204); no siriusxm:` and a reason | The report was accepted, but without SiriusXM. `no sweep`: the band was not looked at in this window, which happens while satellites pass, and always with another `REGION` than `US` or with `SKIP_BANDS=2320-2345`. `no antenna switch`: this board needs NumPy, see [above](#show-gps-beidou-and-siriusxm-too-optional), or it did not come to look in this window. `no carrier was proven`: it looked, but the signal was too weak for a proof |
| `TLS: CERTIFICATE_VERIFY_FAILED` | Mostly a wrong clock, for example on a Raspberry Pi that has not reached a time server yet: compare `date -u`. Otherwise `sudo apt install ca-certificates` |
| `Temporary failure in name resolution`, `Connection refused`, `timed out` or similar | listentospace.com cannot be reached over HTTPS: check network, DNS and firewall |
| `HTTP 429`, `HTTP 503`, `rate limited`, `network intake unavailable` | The site is busy. The next window is tried by itself; repeat a withdrawal after a few minutes |
| `HTTP 403`, or `credential expired or not enrolled` for hours | The site no longer accepts this station. [Ask us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose), without the key |
| `HTTP 401` when taking back | The site does not know this key, or it has expired. The last summary disappears by itself, see above |
| `must be private (mode 0700)`, `unsafe credential permissions` | Others can read the keys. As the user who runs the observatory: `chmod 700 ~/.config/listentospace/station; chmod 600 ~/.config/listentospace/station/*` |
| `station key folder: No such file or directory` when taking back | This user has not shared from this computer |
| `unrecognized arguments: --share-listentospace-public` | Your copy is older than v1.5.0. [Update it](../README.md#updating) |
| `unrecognized arguments: --share-reception-history`, `unknown setting: SHARE_RECEPTION_HISTORY`, and the same with `--share-gnss-satellites`, `--share-siriusxm` or `--preview-listentospace-public` | Your copy is older than this option. [Update it](../README.md#updating) |
| `daily totals for the reception map`, and a reason | The map needs the area that your antenna is really in. Correct what the reason names, for example `LAT`, `LON` or `SHARE_COARSE_GRID` in `.env`. Nothing was sent, and your earlier days are still there |
| `unrecognized arguments: --share-listentospace` | That older, private option is gone, and reports sent with it stay private. Use the new one only if you agree to public sharing |

The key of your station is in `~/.config/listentospace/station`. Keep that folder to yourself, and never post it or your logs.

Summaries of several stations together are separate from this. They name no station and need at least five independent ones.
