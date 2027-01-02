# Regions, Band 3, the UK, France, Australia, Japan and Brazil

The [table of regions](../README.md#outside-the-us-choose-your-region) is in the README. This page has the details for places outside the US. Everything here is receive only, like the rest.

**What is known:** satellites have been decoded on 1992.5 MHz over the US and, by one independent user, on 1807.6 MHz in the UK. In [Australia](#australia-telstra-and-starlink-26225-and-26275-mhz) an ESP32-S3 with another program has read SIB1 on both satellite channels of Telstra, and an ESP32-C6 with this program has decoded it on both, too: one user, and 106 different satellites with a name in a night of 14 hours. The page marked 72 of them `doppler_consistent` (no raw recordings seen). From [Japan](#japan-kddi-and-starlink-21125-mhz) there are reports of all three networks, by one station within 6 minutes ([#42](https://github.com/Keven-Crick/esp32-space-observatory/pull/42)), and one where the page marked a decoded satellite `doppler_consistent` on an ESP32-C6's built-in antenna (no raw recordings seen). From [Brazil](#brazil-vivo-and-starlink-26875-mhz) there are public X picture reports on 2687.5 MHz with SIB1 decoded (`724-35`), including three distinct satellites marked `doppler_consistent` on a XIAO ESP32-C6 running v1.6.11 (no raw recordings seen). The reports above are independent field observations. We modeled the `EU`, `APAC` and `AU` band plans on the US plan, used only synthetic signals in bench tests and did not tune gains on the air. [In France](#france-towers-on-three-bands-no-satellite) an ESP32-C6 decoded LTE towers on all three `EU` bands. In Argentina an ESP32-S3 decoded LTE towers on 1962.5, 1985.0, 2635.0 and 2670.0 MHz ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)). Every report from there helps, also if you heard nothing: [tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose), with board, antenna and version.

## A satellite on another frequency
Starlink Direct to Cell satellites only broadcast over countries where a local mobile carrier offers the service on its licensed spectrum; where no carrier offers it, there are no Starlink Direct to Cell downlinks to decode yet, only terrestrial towers and the other bands (such as 2.33 GHz satellite radio in North America). Where a carrier does offer it, `REGION` chooses the cellular bands and `SAT_FREQ_MHZ` sets the satellite frequency:
```bash
SAT_FREQ_MHZ=1807.6 .venv/bin/python3 observatory/server.py --region EU
```
The downlink has to be an LTE carrier 5 MHz wide: 1777 to 2924 MHz with an ESP32-C6, 1825.5 to 2794.5 MHz with an ESP32-S3. SIB1 may sit in another place of the carrier than over the US; since v1.6.3 the decoder then reads from the control message where it is ([#19](https://github.com/Keven-Crick/esp32-space-observatory/pull/19), tested with synthetic signals only). To keep the setting, **change** the lines `REGION=` and `SAT_FREQ_MHZ=` that are already in `.env`; of two equal names the last one wins. The page then says *listening for satellites on* and your number.

Where more than one carrier or channel broadcasts Direct to Cell on frequencies too far apart for one capture (for example Japan's three Band 1 carriers, or Australia's two Telstra channels), set `SAT_FREQS_MHZ` to a comma-separated list (or pass a comma-separated list in `SAT_FREQ_MHZ`), contributed by [@Qpsk1234](https://github.com/qpsk1234):
```bash
SAT_FREQS_MHZ=2112.5,2132.5,2167.5 .venv/bin/python3 observatory/server.py --region APAC
```
The receiver takes one look of 8 to 16 s at every listed frequency in turn, rotates the starting frequency from round to round, stays longer only with a cell whose SIB1 is still missing, stamps each detection with its own `fc_mhz`, and excludes all listed frequencies from LTE clock calibration and exported terrestrial tower tables. Leave `SAT_FREQS_MHZ` empty for standard single-frequency mode.

- **What counts as proof:** a decoded SIB1 together with a Doppler shift that changes as in a pass. LTE alone can come from a tower on the same frequency. A network code that so far only satellites were heard with, such as `505-11` in [Australia](#australia-telstra-and-starlink-26225-and-26275-mhz), is a strong hint, but it says who sends, not from where. [The tests for a name](../README.md#how-a-satellite-gets-its-name) decide what the page calls it. Watch **Names that fit the sky**, under **Station** and *All values*: it shows whether cell numbers follow satellite numbers in your network.
- **Public sharing is optional everywhere (off by default).** Outside the US too, the station only sends counts (the site shows them rounded) and satellite names that pass every orbit, horizon, Doppler-drift (`>= 25 Hz/s`), and multi-satellite agreement (`>= 3` matching craft) check (`doppler_consistent`); doubtful or unverified names stay local. Non-US frequencies are still newer, so check **Names that fit the sky** first if you opt in.

## Band 3 (1.8 GHz): Europe, UK, Asia-Pacific, Australia
To see the band in every round, choose **Listen first to: Phone masts, 1805-1880 MHz** on the page, under **Station**. The search for towers takes one frequency about every 50 s, half as often while satellites are heard, and there are 17 in `EU` and `AU` and 35 in `APAC`: give it half an hour, in `APAC` an hour.

| Board | Panorama | Towers searched |
|---|---|---|
| ESP32-C6 | 1805 to 1880 MHz | all carriers 5 MHz wide or wider |
| ESP32-S3 | 1830 to 1880 MHz | from 1828.1 MHz on |

**Heard nothing with v1.5.0 or older? Please look again.** Those versions never tuned below 1842 MHz for their recordings, whatever the page said. Fixed in v1.6.0; nothing has to be flashed. [What was wrong](../firmware/README.md#below-1842-mhz)

**Phones and cell maps show an EARFCN, not MHz.** In Band 3 it is 1200 to 1949, and MHz = 1805 + 0.1 × (EARFCN - 1200):
```bash
python3 decoders/bands.py 1226          # EARFCN 1226 = 1807.6 MHz, and which chips reach it. With a point it takes MHz: 1842.5
```

**Antenna:** a 2.4 GHz sticker is not made for 1.8 GHz. Look for one with a U.FL plug whose data sheet names 1710 to 1880 MHz, usually sold as LTE or wideband LTE. Many S3 boards have only a 2.4 GHz antenna on the board: take one with a U.FL socket. The UK report below used a wideband LTE sticker for 700 to 2700 MHz. On a C6, `python3 scripts/antenna_check.py PORT --region EU` (or `APAC`, `AU`) shows whether yours hears these bands: [antenna check](../firmware/README.md#5-check-the-board-optional).

**How well does it work?** On one ESP32-S3 here the tuning was checked from 1830 to 1871 MHz, and the noise stays within 1 dB from 1830 to 1884 MHz. No tower uses Band 3 in the US, so that is not reception. The synthetic test ([`tests/test_band3.py`](../tests/test_band3.py)) decodes towers from 1807.5 to 1855 MHz and satellites on 1807.6 MHz. On the air, `@olimooli` on X reported LTE from 1835 to 1865 MHz with "full MIB/SIB1" (26 December 2026; the board was not named, and we have not seen the data). In a [test by ESP-SDR](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65b/docs/rx-controls.md#measured-reception-range) an S3 received a tone near 1850 MHz and a C6 did not. A C6 in the UK has since decoded LTE on 1807.6 and 1821.3 MHz, so it can hear this band. How well it does across all of it is still open.

## UK, O2 Satellite: 1807.6 MHz (ESP32-C6)
*Setting up your first station or new to the terminal? Follow the step-by-step [First station guide](FIRST_STATION.md) (written for the UK on a Raspberry Pi, Linux or Mac).*

**[@denisovan222 decoded Starlink Direct to Cell in the UK](https://github.com/Keven-Crick/esp32-space-observatory/issues/8)** on 28 December 2026, with a XIAO ESP32-C6 and a wideband LTE sticker behind a window, without an amplifier. It is an independent report; we have not seen the raw data. Please add your result there, also if you heard nothing.
```bash
SAT_FREQ_MHZ=1807.6 .venv/bin/python3 observatory/server.py --region EU
```
- **What was heard:** the first six SIB1 all carried the network codes `234-02` and `234-42`. Every numbered decode showed `rb = 25` (5 MHz).
- **Overnight on 1807.6 MHz:** in 15 hours @denisovan222 counted 62 distinct satellites, 39 marked `doppler_consistent`. **Names that fit the sky**: 58 of 58, no misfits. Four were skipped because the orbital elements were over 72 hours old. In all four close pairs both decodes pointed to the same satellite. The fixed cell faded overnight. A second independent UK station is still welcome to confirm 1807.6 MHz naming; public sharing remains off by default and opt-in as noted [above](#a-satellite-on-another-frequency).
- **The band:** O2 Satellite [started on 26 February 2026](https://news.virginmediao2.co.uk/virgin-media-o2-becomes-the-first-uk-mobile-network-to-switch-on-direct-to-device-satellite-connectivity-with-the-launch-of-o2-satellite/) with Starlink Direct to Cell. [SI 2026/139, reg. 4(5)](https://www.legislation.gov.uk/uksi/2026/139/made#regulation-4) allows it 1805.1 to 1810.9 MHz. 1807.6 MHz is EARFCN 1226.
- **You need a C6 and v1.6.0 or newer.** The receiver has to tune to 1812 MHz, which an S3 does not reach. Older versions never got there, so hearing nothing with them says nothing about O2.
- **A mast on the ground can share the frequency.** The UK station saw a fixed LTE cell on 1807.6 MHz 14 times, about 200 Hz from zero and never with a decoded SIB1. A satellite moves in frequency, a mast does not.

## France: towers on three bands, no satellite
[@wixyvir](https://github.com/wixyvir) sent the first report from France ([#40](https://github.com/Keven-Crick/esp32-space-observatory/issues/40)): a XIAO ESP32-C6 with a flat sticker antenna, indoors at a window in a city, with `--region EU`, for 80 minutes on 31 December 2026.

| | Detections |
|---|---|
| LTE towers in Band 3, 1815.0 to 1870.0 MHz | 32, on 5 frequencies |
| LTE towers in Band 1, 2117.8 to 2162.4 MHz | 33, on 5 frequencies |
| LTE towers in Band 7, 2627.5 to 2680.0 MHz | 18, on 3 frequencies |
| 5G towers in Bands 1 and 3 | 11, without SIB1 |
| Satellites on 1807.6 MHz | none in 93 looks |

For 18 of the LTE detections SIB1 was decoded, which names the network. All these carriers were 15 or 20 MHz wide.

**No satellite was to be expected.** 1807.6 MHz is the channel of O2 in the UK, and Direct to Cell is sent only where a carrier offers it. The board itself heard well: in all five bands that it swept, the antenna brought in 4 to 9 dB more than the control with the switch released. So an empty list on the satellite frequency can be the right result, and a report about it helps as much as a satellite: [tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose).

## Australia, Telstra and Starlink: 2622.5 and 2627.5 MHz
**[@justinmclean has read SIB1 on both channels](https://github.com/Keven-Crick/esp32-space-observatory/issues/20),** in Hobart and in Sydney, with an ESP32-S3 (M5Stack CoreS3 SE) and the antenna on its board. **That was not this program** but his own, [ESP32 Tower Compare](https://github.com/justinmclean/esp32-tower-compare), which borrows the turbo decoder and the table of message sizes from here. It is an independent report of 29 December 2026; we have not seen the raw data.

**With this program, [@gwgr has decoded SIB1 on both channels](https://github.com/Keven-Crick/esp32-space-observatory/issues/39)** in Melbourne, with a XIAO ESP32-C6 and the ceramic antenna on the board (`ANTENNA=0`), indoors, away from a window and without an amplifier, first with v1.6.1, then with `main` just after v1.6.23. It is an independent report of 31 December 2026 from one user, about one evening and then about a whole night, and the first from Australia with this program that we know of. The recordings stay private, and we have not seen them. [Tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) what you find, also if you heard nothing:
```bash
SAT_FREQ_MHZ=2622.5 .venv/bin/python3 observatory/server.py --region AU          # or both channels in turn: SAT_FREQS_MHZ=2622.5,2627.5
```
- **What @gwgr measured:** on 2622.5 MHz SIB1 of five different cells within 33 minutes, all with the network code `505-11`, the first of them 5 MHz wide. The MIB was at 14.7 to 32.1 sigma. With the clock calibrated on LTE towers (-3.7 ppm, later -3.1) the shifts were between -6240 and -750 Hz. Within the recording the shift changed by 105 Hz/s in the first cell and by 40 Hz/s in the second, but by 10 Hz/s or less in the other three. The first was found again 27 s later; two weaker ones before it gave the MIB only. As controls, a search near 2626 MHz at the time of the first cell decoded no tower, and the same board decoded LTE towers of all three Australian carriers up to SIB1, in Bands 3 and 7, with `505-01`, `505-02` and `505-03`. Then, with both channels in turn, SIB1 of a cell on 2627.5 MHz, in one of the first five dwells there. Its MIB was at 9.4 sigma, and its shift changed by 30 Hz/s. Towers on 2659.8 and 2680 MHz, decoded in the same session, did not get in the way.
- **One satellite on both channels:** at 08:22 UTC two cells with the number of the same satellite, 7 seconds apart. On 2627.5 MHz the MIB was at 30.1 sigma and the shift rose by 155 Hz/s, on 2622.5 MHz it was at 15.3 sigma and the shift fell by 40 Hz/s. The two have different cell numbers and area codes.
- **What the program attributed them to on the first evening:** ten different Direct to Cell satellites in a little more than an hour, each with the number that its cell sent, and each above the horizon at that moment (names and cell numbers omitted here). No number was decoded that did not fit. **Two of them reached `doppler_consistent`:** the one at 9.4 sigma, and the one on both channels. That takes a shift that changes by at least 25 Hz/s, and at least three satellites that fit. The others are `pass_time_consistent`, *Number fits a satellite* on the page. The first two of these changed fast enough, but at that time only one and then two satellites fit. The next three changed too slowly, and for them the program notes that a ground station is not excluded.
- **A whole night:** in a run of 14 hours the same station had 321 detections and named **106 different satellites.** 72 of them reached `doppler_consistent`. Of the detections, 146 were `doppler_consistent` and 72 `pass_time_consistent`. The other 103 had no name, or gave the MIB only. Both channels did about equally well: 164 detections on 2622.5 MHz, and 157 on 2627.5. In the same night it read SIB1 of 16 cells of all three Australian carriers, in Bands 1, 3 and 7.
- **What is not known:** how the shift changed over a whole pass, how well this works in other places, and how an ESP32-S3 does with this program. `505-11` says who sends, not from where. So far it is one station, on one evening and in one night.
- **Here the network code tells the two apart.** On these two channels it was `505-11` wherever it could be read; Telstra's towers send `505-01`. Both codes are Telstra's ([ITU, 505-11](https://www.itu.int/dms_pub/itu-t/opb/sp/T-SP-OB.1321-2025-OAS-PDF-E.pdf)). No message says *satellite*, as @justinmclean [points out himself](https://github.com/justinmclean/esp32-tower-compare#what-it-cant-tell-you): he takes these cells for satellites because they send that code on carriers 5 MHz wide, and because they come and go with a shift that changes. The shift over a whole pass, compared with the orbits, would settle it.
- **What @justinmclean measured:**

  | | Hobart, indoors, under a tiled roof, away from a window | Sydney, outdoors |
  |---|---|---|
  | Heard | on several occasions, different cells, which came and went within minutes | 8 passes of 6 cells in about 5 minutes |
  | Network code | `505-11` | `505-11` wherever it had been read |
  | Width | 5 MHz, read once | 5 MHz, all of them |
  | Above the noise | about 2 dB | 0 to 5 dB |
  | Shift | not reported | two cells were logged twice: first -3.4, then -1.1 kHz; first -1.1, then -2.3 kHz |
  | Towers on these channels | none registered | registered, but no 10 MHz cell and no `505-01` was logged there |

- **Orbital visibility consistency and beam Doppler pre-compensation on `505-11` (30 December 2026 follow-ups, [#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)):** in a Sydney outdoor walk (Surry Hills near the CBD, about 18 minutes in overcast weather, same M5Stack CoreS3 SE and `esp32-tower-compare` with [`starlink_orbits.py`](https://github.com/justinmclean/esp32-tower-compare/blob/main/tools/starlink_orbits.py)), @justinmclean reported 25/25 orbital visibility-consistency checks across 10 distinct satellites on `505-11`: every decoded 20-bit eNodeB ID corresponded to a CelesTrak `[DTC]` satellite standing between 23 and 63 degrees above the horizon during the pass (urban buildings and trees blocking lower elevations; `starlink_orbits.py` checks above-horizon visibility without randomized-ID or time-shift negative controls, so it confirms visibility consistency rather than unique attribution on its own), with the lower 8 bits switching across multiple beams per pass (up to 6 beams in 95 s). Signal strength showed weak correlation with elevation (`r = -0.09`) and slant distance (`r = 0.04`) while swinging 0 to 16 dB within a single pass, consistent with moving spot-beam illumination. In a subsequent 4G-tower-calibrated check (`-1.17 ppm`, 30 to 55 degrees elevation), two further ID-matched satellites stayed within roughly +/-2 kHz of zero against +/-50 kHz of raw geometric orbital Doppler, independently confirming beam-center Doppler pre-compensation at 2.62 GHz in Australia. These are independent field reports without raw recordings seen yet.

- **Why these two:** Telstra has offered [text messages over Starlink Direct to Cell](https://www.telstra.com.au/exchange/telstra-launch-satellite-messaging) since June 2025. Radio astronomers [measured that downlink](https://arxiv.org/abs/2610.14336) with the Australia Telescope Compact Array: two LTE carriers, each 5 MHz wide. Start with 2622.5: a recording is 14 MHz wide, and around 2627.5 more of it belongs to Telstra's towers, which begin at 2630 MHz (9 MHz instead of 4).
- **Towers share these frequencies around Sydney, Melbourne and Brisbane:** 549, 537 and 129 registered sites within 50 km, and 392 more elsewhere in New South Wales, Victoria and Queensland, all with one 10 MHz carrier on 2625.0 MHz, across both channels. In tests with synthetic signals such a tower is not taken for a satellite, but a real one can drown it. None is registered within 50 km of Perth, Adelaide, Hobart, Canberra or Darwin. The satellites serve places beyond Telstra's own network, so your best chance is far from towers. But the eight passes above were heard in Sydney, and those with this program in Melbourne.
- **Hardware:** both reports above used the antenna on the board. An antenna for LTE Band 7 (2600 MHz) is a better bet than a 2.4 GHz sticker; neither has been reported from Australia yet. An ESP32-S3 reaches both channels, too. Its Band 3 begins at 1830 MHz, so outside Hobart and Darwin it cannot hear Telstra there.
- **The table of towers** that you can [take along](HEADLESS.md#take-the-results-along-csv-and-json) leaves out LTE on both channels as soon as `SAT_FREQ_MHZ` is one of them.

`python3 decoders/carriers.py Sydney` prints who holds which downlink in one city, and the page adds the name to these three network codes. `505-11` has its name, *Telstra (Direct to Cell code)*, in the tables only.

<details>
<summary>The table for all eight cities, in MHz</summary>

| | Telstra `505-01` | Optus `505-02` | Vodafone `505-03` |
|---|---|---|---|
| **Band 7:** all eight cities | 2620 to 2670 | 2670 to 2690 | none |
| **Band 1:** Sydney, Melbourne | 2125 to 2130, 2150 to 2160 | 2130 to 2150 | 2110 to 2125, 2160 to 2170 |
| Canberra | 2110 to 2130, 2150 to 2160 | 2130 to 2150 | 2160 to 2170 |
| Brisbane, Perth, Adelaide, Hobart, Darwin | 2110 to 2130 | 2130 to 2150 | 2150 to 2170 |
| **Band 3:** Sydney, Melbourne | 1805 to 1820 | 1850 to 1865 | 1820 to 1850 |
| Brisbane, Perth | 1805 to 1825 | 1850 to 1865 | 1825 to 1850 |
| Adelaide | 1805 to 1825 | 1850 to 1865 | 1825 to 1850, 1865 to 1870 |
| Canberra | 1805 to 1825 | 1855 to 1875 | 1825 to 1855, 1875 to 1880 |
| Hobart | 1805 to 1840 | 1860 to 1880 | 1840 to 1860 |
| Darwin | 1805 to 1840 | 1845 to 1870 | 1840 to 1845, 1870 to 1880 |

These are licences, not towers on the air. Source: [Register of Radiocommunications Licences](https://www.acma.gov.au/radiocomms-licence-data), complete download of 23 December 2026. Based on Australian Communications and Media Authority information. Telstra includes Delta Networks (2620 to 2630 MHz, same postal address), Vodafone includes TPG Internet.

</details>

## Japan, KDDI and Starlink: 2112.5 MHz
**Users have read SIB1 of all three networks: KDDI on `2112.5 MHz` in three independent reports, docomo on `2132.5 MHz` and SoftBank on `2167.5 MHz` in two reports of one user. No raw recordings seen yet.** Public sharing is off by default; if enabled, only counts (the site shows them rounded) and `doppler_consistent` names passing all sky and motion checks leave the station. [Tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) what you find.
```bash
SAT_FREQ_MHZ=2112.5 .venv/bin/python3 observatory/server.py --region APAC
```
To rotate across all three Japanese Band 1 Direct to Cell carriers in time division (contributed by [@Qpsk1234](https://github.com/qpsk1234)):
```bash
SAT_FREQS_MHZ=2112.5,2132.5,2167.5 .venv/bin/python3 observatory/server.py --region APAC
```

| Carrier | EARFCN | Downlink centre | PLMN | Field status |
|---|---|---|---|---|
| KDDI au | 25 | 2112.5 MHz | `440-55` | Confirmed locally by `@Qpsk1234` (Unit C6L), in independent public X reports and in [#42](https://github.com/Keven-Crick/esp32-space-observatory/pull/42) (no raw recordings seen) |
| NTT docomo | 225 | 2132.5 MHz | `440-26` | FlexGear, ESP32-C6: 3 SIB1s in a text-only X report (144-bit SIB1), and again in [#42](https://github.com/Keven-Crick/esp32-space-observatory/pull/42) (no raw recordings seen; not yet received in `@Qpsk1234`'s urban test) |
| SoftBank | 575 | 2167.5 MHz | `440-25` | FlexGear, ESP32-C6: 113 SIB1s in a text-only X report, and again in [#42](https://github.com/Keven-Crick/esp32-space-observatory/pull/42) (no raw recordings seen; not yet received in `@Qpsk1234`'s urban test) |

- **Three reports on `2112.5 MHz`:**
  - [@ZICO2009](https://x.com/ZICO2009/status/2137923865359880632) (29 December 2026) posted two pictures of the page running on an ESP32-C6 using only its built-in ceramic antenna: 7 detections on 2112.5 MHz, 4 with SIB1 decoded (`440-55`, KDDI au), Doppler from about -5.7 to +1.3 kHz, 0 transmit attempts, **Names that fit the sky:** 3 of 3, three detections marked with a question mark (`pass_time_consistent`) and one marked green (`doppler_consistent`, passing every test of the program). The pictures carry no timestamps and we have not seen the raw data or version details.
  - [@Qpsk1234](https://x.com/Qpsk1234/status/2137549245003739340) (28 December 2026) with an M5Stack Unit C6L shows a picture of this page, set to `APAC`, with four cells on 2112.5 MHz and one SIB1 with the network code `440-55`, KDDI au, and later contributed the `SAT_FREQS_MHZ` multi-band rotation, Unit C6L no-switch build option ([docs/UNIT_C6L.md](UNIT_C6L.md)), and Windows PowerShell support ([docs/WINDOWS.md](WINDOWS.md)). In that test in a city only KDDI `440-55` was received, and not docomo `2132.5 MHz` (`440-26`) or SoftBank `2167.5 MHz` (`440-25`).
  - [@FlexGear_AI](https://x.com/FlexGear_AI/status/2137536867969204313) (28 December 2026) had an ESP32-C6 and a modified copy of this program, names the same frequency and code, and writes that all nine receptions fit a satellite overhead.
- **First text-only report on docomo (`2132.5 MHz`) and SoftBank (`2167.5 MHz`):**
  - [@FlexGear_AI](https://x.com/FlexGear_AI/status/2138414342278455435) (30 December 2026) reported decoding 113 SIB1s on SoftBank (`2167.5 MHz`, `440-25`) and 3 SIB1s on NTT docomo (`2132.5 MHz`, `440-26`) with an ESP32-C6 on 28-29 December 2026 (text-only report; no pictures or raw recordings seen yet). He also caught that docomo's SIB1 is **144 bits**, which was missing from `TB[]` in `decoders/c6_live_det.c` (now added to both `c6_live_det.c` and `decoders/onchip/rx.c`).
- **All three networks on one station ([#42](https://github.com/Keven-Crick/esp32-space-observatory/pull/42), 1 January 2027):** [Shigerx](https://github.com/Shigerx) of FlexGear ran v1.7.0 with this fix on a Mac mini. The ESP32-C6 had no antenna switch, used the antenna on its board, and ran their own build of our firmware from before v1.7.0 (`NO_RF_SWITCH=1`). With `SAT_FREQS_MHZ=2112.5,2132.5,2167.5` it read SIB1 of KDDI (`440-55`), SoftBank (`440-25`) and docomo (`440-26`) within 6 minutes, and of all three again in a run of 24 minutes. With 2112.5 MHz alone, the first SIB1 took 46 minutes. These are single runs, and it depends on which satellites are overhead. The raw recordings are not public, because they could help to locate the station.
- **What we could check** of the report by @Qpsk1234: the picture names a satellite and a time. By its public orbit, that satellite stood high over Japan at that minute.
- **Why 2112.5:** it is the middle of 2110 to 2115 MHz, where a plan of Japan's communications ministry shows these satellites in the mountains, and towers in the cities ([slide 3, in Japanese](https://www.soumu.go.jp/main_content/000998738.pdf)).
- **What else `APAC` listens to:** Band 1 (2110 to 2170 MHz), Band 3 (1805 to 1880), Band 40 (2300 to 2400) and Band 41 (2496 to 2690). Not Japan's Bands 18, 19, 26 and 28, between 700 and 900 MHz: directly, a C6 tunes no lower than 1777 MHz. Through a harmonic of its mixer it can hear lower, and in our lab in the US it has read a tower at 751 MHz. That is [planned for v1.8.0](../README.md#towers-at-700-and-850-mhz), for US bands first.
- **LTE-M terrestrial towers in Japan (`v1.6.11`, [#23](https://github.com/Keven-Crick/esp32-space-observatory/issues/23)):** @400msstack confirmed that `tower_sib1` in `v1.6.11` (searching the 6 Rel-13/15 LTE-M MIB bits via Walsh-Hadamard transform) decodes SIB1 on fresh Japanese HackRF recordings converted to 4-bit snapshots at 867.5, 955.0 and 2160.0 MHz where `v1.6.10` found no cell (live ESP32-C6 tower test in Japan still pending).

## Brazil, Vivo and Starlink: 2687.5 MHz
**Confirmed by one independent station's live page (`doppler_consistent` on 2687.5 MHz; public X pictures only, no raw data seen yet).** Public sharing is off by default; if enabled, only counts (the site shows them rounded) and `doppler_consistent` names passing all sky and motion checks leave the station. [Tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) what you find, also if you heard nothing.

Brazil is in the Americas, so leaving the default `US` region skips Band 3 (1805 to 1880 MHz). Brazil's LTE bands inside the board's tuning range are **Band 3 (1805 to 1880 MHz), Band 1 (2110 to 2170 MHz) and Band 7 (2620 to 2690 MHz)**, which is the exact `EU` band plan. For Vivo's satellite channel, set `SAT_FREQ_MHZ=2687.5` with `--region EU`:
```bash
SAT_FREQ_MHZ=2687.5 .venv/bin/python3 observatory/server.py --region EU
```
- **First terrestrial report:** [@tercio_miranda](https://x.com/tercio_miranda/status/2138071989747159064) (30 December 2026) posted a picture of the page running on a XIAO ESP32-C6 with `--region EU` and a 2.4 GHz Wi-Fi rod antenna on the U.FL socket showing 4 Band 3 LTE cells: one 10 MHz cell at 1855.00 MHz (1.0 dB SNR) with SIB1 decoded (`724-03`, TIM Brazil) and three 15 MHz cells at 1842.50 MHz (MIB only). This is a picture only and nobody has seen the raw data; it confirms `--region EU` on Brazilian Band 3.
- **Possible satellite sighting (unconfirmed) and Band 7 tower overlap:** in a follow-up picture from [@tercio_miranda](https://x.com/tercio_miranda/status/2138086300183867523) (30 December 2026, 01:34 UTC), the tower search showed 31 cells including terrestrial SIB1 decodes for Vivo (`724-10`, 20 MHz at 2680.00 MHz), Claro (`724-05`, 10 MHz at 1825.00 MHz) and TIM (`724-03`, 15 MHz at 1812.60 MHz), plus **two separate 5 MHz cells at 2687.50 MHz** (-4.7 dB and -6.6 dB SNR, MIB only, about 11 minutes apart, different cell IDs). Because Vivo's 20 MHz Band 7 terrestrial carrier at 2680.00 MHz (2670 to 2690 MHz) already sits directly on top of 2687.5 MHz, two narrower 5 MHz cells on the exact Anatel Act 11.334 channel are a candidate satellite sighting, **not proof**: they had MIB only, no SIB1, no Doppler check, and nobody has seen the raw data. Setting `SAT_FREQ_MHZ=2687.5` lets the receiver check Doppler drift and SIB1 on that channel.
- **First satellite SIB1 report (`pass_time_consistent`, not full proof yet):** after setting `SAT_FREQ_MHZ=2687.5`, [@tercio_miranda](https://x.com/tercio_miranda/status/2138094438199005501) (30 December 2026) posted a picture of the table *LTE cells on the satellite frequency, 2687.5 MHz* showing 3 detections (280 of 280 snapshots on SIB1): one SIB1 decode at 19.4 sigma and -90 Hz Doppler with network code `724-35`, named by the page with a question mark (`pass_time_consistent`), plus two MIB-only detections at 13.2 sigma (+500 Hz) and 19.4 sigma (+680 Hz). By public CelesTrak orbital elements, the satellite named in the picture passed along the Brazilian coast in the minutes before the post (satellite name and cell IDs omitted here). Because there is only one named decode so far, no multi-look Doppler drift has been measured yet (`doppler_consistent` not reached), and this is a picture only with no raw data seen. The network code `724-35` is kept numeric (older public lists assigned it to Telcom Telecomunicações, and no official ITU/Anatel listing confirms who operates it today).
- **Three satellites marked `doppler_consistent` (v1.6.11):** in a follow-up picture ([30 December 2026, 12:09 UTC](https://x.com/tercio_miranda/status/2138246131251302490)), @tercio_miranda showed 25 detections on 2687.5 MHz with six visible SIB1 decodes, all carrying `724-35`: three distinct satellites marked green without a question mark (`doppler_consistent`, passing number, orbit, Doppler drift, and at least three agreeing craft; one satellite decoded three times across one pass) plus one newer pass marked yellow (`pass_time_consistent`). By public CelesTrak `[DTC]` orbital elements, all four stood at least 10 degrees above Brazil in the 12:06 to 12:09 UTC window matching the ages shown in the picture (satellite names and cell IDs omitted here). In the same picture Vivo's terrestrial towers send `724-10` while `724-35` appears only on 2687.5 MHz, matching the dedicated Direct to Cell code pattern seen with `505-11` in Australia; `724-35` stays numeric until an official ITU/Anatel listing confirms its holder. This is a picture report only and nobody has seen the raw recordings yet.
- **Why 2687.5 MHz:** Anatel's [Act 11.334 of 2 September 2026](https://www.in.gov.br/web/dou/-/ato-n-11.334-de-2-de-setembro-de-2026-732109007) (published in the official gazette on 16 September 2026) authorizes Telefônica Brasil (Vivo) to operate direct-to-device satellite service across Brazil on 2567.5 and 2687.5 MHz (5 MHz wide) through 22 April 2029. In LTE Band 7 the upper channel, **2687.5 MHz** (EARFCN 3425), is the downlink. Vivo offers the service with Starlink as [Vivo Satélite](https://vivo.com.br/para-voce/produtos-e-servicos/para-o-celular/vivo-satelite).
- **Towers share this frequency in every state capital:** unlike Australia (where five of eight capitals have no registered sites on Telstra's satellite channels), Anatel's licensed SMP station register ([Estacoes do SMP](https://informacoes.anatel.gov.br/paineis/outorga-e-licenciamento/estacoes-do-smp), complete download `estacoes_smp.zip` of 1 January 2027) lists **21,340 primary Vivo Band 7 tower sites nationwide (22,493 including secondary TIM RAN sharing)** whose 2670 to 2690 MHz Sub-band X carrier overlaps 2685 to 2690 MHz. Every one of Brazil's 27 state capitals has registered sites within 50 km, from 45 (Palmas) and 47 (Porto Velho) to 639 (Brasilia), 688 (Belo Horizonte), 1,610 (Rio de Janeiro) and 2,700 (Sao Paulo). In a city a nearby Vivo Band 7 mast can drown out the satellite downlink, though the independent picture reports above still decoded `724-35` satellites on 2687.5 MHz.
- **Named terrestrial networks:** decoded SIB1 broadcasts for TIM (`724-02`, `724-03`, `724-04`), Claro (`724-05`, `724-38`, `724-39`), Vivo (`724-06`, `724-10`, `724-11`, `724-23`), Algar (`724-32`, `724-33`, `724-34`) and Ligue (`724-21`) show up by name on both the live page and the exported CSV/JSON tables.
- **Antenna:** a wideband LTE antenna with a U.FL connector (700 to 2700 MHz) hears 1800 to 2690 MHz towers and Band 7 much better than an empty U.FL socket.

`python3 decoders/carriers_br.py "Sao Paulo"` prints who holds which downlink in twelve capitals across all five regions and how many Band 7 sites within 50 km overlap 2685 to 2690 MHz.

<details>
<summary>The table for twelve Brazilian capitals, in MHz</summary>

| Capital (sites within 50 km on 2685 to 2690 MHz: primary Vivo / total) | Band 7 (2620 to 2690) | Band 40 (2300 to 2400) | Band 1 (2110 to 2170) | Band 3 (1805 to 1880) |
|---|---|---|---|---|
| **Sao Paulo** (2,700 / 2,774) | Vivo 2620-2630, 2670-2690; Claro 2630-2650; TIM 2650-2670 | Claro 2300-2350; Vivo 2350-2390 | TIM 2110-2125; Claro 2125-2145; Vivo 2145-2170 | TIM 1805-1820, 1830-1835, 1850-1860; Claro 1820-1830, 1835-1850; Vivo 1860-1880 |
| **Rio de Janeiro** (1,610 / 1,611) | Vivo 2620-2630, 2670-2690; Claro 2630-2650; TIM 2650-2670 | Vivo 2300-2350; TIM 2350-2390 | TIM 2110-2135; Claro 2135-2155; Vivo 2155-2170 | Vivo 1805-1825, 1860-1870; Claro 1827.5-1830, 1850-1860, 1870-1880; TIM 1830-1850 |
| **Belo Horizonte** (688 / 694) | Claro 2630-2650; TIM 2650-2670; Vivo 2670-2690 | Vivo 2300-2350; TIM 2350-2390 | Claro 2110-2125, 2135-2145; TIM 2125-2135, 2145-2150; Vivo 2150-2165 | Vivo 1807.5-1817.5, 1870-1880; TIM 1820-1835, 1865-1870; Claro 1835-1865 |
| **Brasilia** (639 / 639) | Claro 2630-2650; TIM 2650-2670; Vivo 2670-2690 | Claro 2300-2350; Vivo 2350-2390 | TIM 2110-2115, 2145-2155; Vivo 2117.5-2122.5, 2155-2170; Claro 2125-2145 | TIM 1805-1820, 1825-1845; Claro 1820-1825, 1870-1880; Vivo 1850-1860 |
| **Recife** (508 / 523) | TIM 2620-2630, 2650-2670; Claro 2630-2650; Vivo 2670-2690 | Brisanet 2310-2340 | Claro 2110-2125, 2135-2145; TIM 2125-2135; Vivo 2145-2170 | TIM 1805-1820, 1825-1835; Vivo 1820-1825, 1835-1850, 1860-1870; Claro 1850-1860, 1870-1880 |
| **Curitiba** (440 / 440) | TIM 2620-2630, 2650-2670; Claro 2630-2650; Vivo 2670-2690 | Claro 2300-2350; TIM 2365-2375 | Claro 2125-2145; TIM 2145-2155; Vivo 2155-2165 | Claro 1805-1820, 1870-1880; TIM 1820-1850; Vivo 1850-1860 |
| **Manaus** (433 / 433) | Claro 2630-2650; TIM 2650-2670; Vivo 2670-2690 | Claro 2300-2350 | TIM 2110-2125; Claro 2125-2145, 2165-2170; Vivo 2155-2165 | TIM 1825-1830, 1835-1850; Claro 1832.5-1835, 1850-1860, 1870-1880; Vivo 1860-1870 |
| **Fortaleza** (425 / 429) | Claro 2630-2650; TIM 2650-2670; Vivo 2670-2690 | Brisanet 2300-2350 | Claro 2110-2125, 2135-2145; TIM 2125-2135; Vivo 2145-2170 | TIM 1805-1820, 1825-1835; Vivo 1820-1825, 1835-1850, 1860-1870; Claro 1850-1860, 1870-1880 |
| **Porto Alegre** (416 / 447) | Vivo 2620-2630, 2670-2690; Claro 2630-2650; TIM 2650-2670 | Claro 2300-2350 | Claro 2125-2145; TIM 2145-2155; Vivo 2155-2170 | TIM 1805-1820, 1825-1835, 1860-1865; Claro 1820-1825, 1870-1880; Vivo 1850-1860 |
| **Salvador** (400 / 402) | Claro 2630-2650; TIM 2650-2670; Vivo 2670-2690 | Brisanet 2305-2345 | TIM 2110-2135; Claro 2135-2155; Vivo 2155-2170 | Vivo 1805-1825, 1860-1870; TIM 1825-1835; Claro 1835-1860, 1872.5-1880 |
| **Goiania** (347 / 351) | Claro 2630-2650; TIM 2650-2670; Vivo 2670-2690 | Claro 2300-2350; Vivo 2350-2390 | TIM 2110-2115, 2145-2155; Claro 2125-2145; Vivo 2155-2170 | TIM 1805-1820, 1825-1845; Claro 1820-1825, 1870-1880; Vivo 1850-1860 |
| **Belem** (244 / 244) | Claro 2630-2650; TIM 2650-2670; Vivo 2670-2690 | Claro 2300-2350; Vivo 2365-2375 | TIM 2110-2125; Claro 2125-2145, 2165-2170; Vivo 2155-2165 | TIM 1815-1830, 1835-1850; Claro 1832.5-1835, 1850-1860, 1870-1880; Vivo 1860-1870 |

These are primary valid station licences (`Carater = Primario`, `Data Validade >= 2027-01-01`, carrier width at least 1 MHz, at least 10 stations within 25 km of each city centre), not proof that a tower is on the air. Narrow 200 kHz GSM licences do not state the block width and are left out; in Manaus and Belem, Vivo holds only GSM in the 1830 to 1832.5 MHz gap. Source: [Anatel Estacoes do SMP](https://informacoes.anatel.gov.br/paineis/outorga-e-licenciamento/estacoes-do-smp) (`estacoes_smp.zip`, complete download of 1 January 2027, 3,332,562 rows).

</details>
