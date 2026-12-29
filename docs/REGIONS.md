# Regions, Band 3, the UK and Australia

The [table of regions](../README.md#outside-the-us-choose-your-region) is in the README. This page has the details for places outside the US. Everything here is receive only, like the rest.

**What is known:** satellites have been decoded on 1992.5 MHz over the US and, by one independent user, on 1807.6 MHz in the UK. Australia and Japan are still unverified. The bands of `EU`, `APAC` and `AU` were laid out like those of the US; apart from that UK report they were tested with synthetic signals only, and their gains were not tuned on the air. In Argentina an ESP32-S3 decoded LTE towers on 1962.5, 1985.0, 2635.0 and 2670.0 MHz ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)). Every report from there helps, also if you heard nothing: [tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose), with board, antenna and version.

## A satellite on another frequency
`REGION` chooses the cellular bands. The satellite frequency is a setting of its own:
```bash
SAT_FREQ_MHZ=1807.6 .venv/bin/python3 observatory/server.py --region EU
```
It has to be an LTE carrier 5 MHz wide: 1777 to 2924 MHz with an ESP32-C6, 1825.5 to 2794.5 MHz with an ESP32-S3. SIB1 may sit in another place of the carrier than over the US; since v1.6.3 the decoder then reads from the control message where it is ([#19](https://github.com/Keven-Crick/esp32-space-observatory/pull/19), tested with synthetic signals only). To keep the setting, **change** the lines `REGION=` and `SAT_FREQ_MHZ=` that are already in `.env`; of two equal names the last one wins. The page then says *LTE cells on the satellite frequency* with your number.

- **What counts as proof:** a decoded SIB1 together with a Doppler shift that changes as in a pass. LTE alone, or the right network code, can come from a tower on the same frequency. [The tests for a name](../README.md#how-a-satellite-gets-its-name) decide what the page calls it. Watch **Names that fit the sky** in the Receiver panel: it shows whether cell numbers follow satellite numbers in your network.
- **Leave public sharing off.** Outside the US a satellite could get a wrong name. That includes the UK for now: one station is not enough to rely on.

## Band 3 (1.8 GHz): Europe, UK, Asia-Pacific, Australia
To see the band in every round, choose **Listen first to: 1805-1880 MHz** on the page. The search for towers takes one frequency per round of about 40 s, and there are 17 in `EU` and `AU` and 35 in `APAC`: give it half an hour, in `APAC` an hour.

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
**[@denisovan222 decoded Starlink Direct to Cell in the UK](https://github.com/Keven-Crick/esp32-space-observatory/issues/8)** on 28 December 2026, with a XIAO ESP32-C6 and a wideband LTE sticker behind a window, without an amplifier. It is an independent report; we have not seen the raw data. Please add your result there, also if you heard nothing.
```bash
SAT_FREQ_MHZ=1807.6 .venv/bin/python3 observatory/server.py --region EU
```
- **What was heard:** the first six SIB1 all carried the network codes `234-02` and `234-42`. The carrier is 5 MHz wide: the MIB said `rb = 25` on all 10 decodes with a number. Later that day **Names that fit the sky** stood at 7 of 7 ([comment](https://github.com/Keven-Crick/esp32-space-observatory/issues/8#issuecomment-8162090906)). Two satellites got no name because their orbital elements were more than 72 hours old.
- **The band:** O2 Satellite [started on 26 February 2026](https://news.virginmediao2.co.uk/virgin-media-o2-becomes-the-first-uk-mobile-network-to-switch-on-direct-to-device-satellite-connectivity-with-the-launch-of-o2-satellite/) with Starlink Direct to Cell. [SI 2026/139, reg. 4(5)](https://www.legislation.gov.uk/uksi/2026/139/made#regulation-4) allows it 1805.1 to 1810.9 MHz. 1807.6 MHz is EARFCN 1226.
- **You need a C6 and v1.6.0 or newer.** The receiver has to tune to 1812 MHz, which an S3 does not reach. Older versions never got there, so hearing nothing with them says nothing about O2.
- **A mast on the ground can share the frequency.** The UK station saw a fixed LTE cell on 1807.6 MHz 14 times, about 200 Hz from zero and never with a decoded SIB1. A satellite moves in frequency, a mast does not.

## Australia, Telstra and Starlink: 2622.5 and 2627.5 MHz
**Experimental.** Nobody has reported a satellite decode in Australia with this project yet. The frequencies come from the public licence register and from a measurement by others; this receiver has met them only as synthetic signals.
```bash
SAT_FREQ_MHZ=2622.5 .venv/bin/python3 observatory/server.py --region AU          # then the second channel: SAT_FREQ_MHZ=2627.5
```
- **Why these two:** Telstra has offered [text messages over Starlink Direct to Cell](https://www.telstra.com.au/exchange/telstra-launch-satellite-messaging) since June 2025. Radio astronomers [measured that downlink](https://arxiv.org/abs/2610.14336) with the Australia Telescope Compact Array: two LTE carriers, each 5 MHz wide. Start with 2622.5: a recording is 14 MHz wide, and around 2627.5 more of it belongs to Telstra's towers, which begin at 2630 MHz (9 MHz instead of 4).
- **Towers share these frequencies around Sydney, Melbourne and Brisbane:** 549, 537 and 129 registered sites within 50 km, and 392 more elsewhere in New South Wales, Victoria and Queensland, all with one 10 MHz carrier on 2625.0 MHz, across both channels. In tests with synthetic signals such a tower is not taken for a satellite, but a real one can drown it. None is registered within 50 km of Perth, Adelaide, Hobart, Canberra or Darwin. The satellites serve places beyond Telstra's own network, so your best chance is far from towers.
- **Hardware:** an antenna for LTE Band 7 (2600 MHz) is a better bet than a 2.4 GHz sticker; neither has been tried here. An ESP32-S3 reaches both channels, but has not decoded a satellite anywhere yet. Its Band 3 begins at 1830 MHz, so outside Hobart and Darwin it cannot hear Telstra there.
- **The network code is no proof:** Telstra's towers send `505-01`, too.

`python3 decoders/carriers.py Sydney` prints who holds which downlink in one city, and the page adds the name to the network code.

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
