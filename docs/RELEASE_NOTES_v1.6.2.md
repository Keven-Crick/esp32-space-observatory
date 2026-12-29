**Four pull requests from the community: two fixes for the tower search, network code that survives broken replies, and an antenna check for every region. Also more satellites in the public summary, and a repository that is easier to read.**

**To update:** `git pull && make -C decoders`, then restart the server. If you run it as a service: `sudo systemctl restart space-observatory`.

**Nothing has to be flashed.** The firmware files are byte for byte the ones you have: the C6 file is unchanged since v1.2.0, the S3 file since v1.3.0.

## Fixed
- **LTE towers that never gave their network name.** The message with the name (SIB1) was only looked for in 3, 6 or 9 resource blocks, or 4 or 8 on carriers wider than 10 MHz. Some networks use other lengths. Now every length from 2 to 9 is tried. Found, fixed and measured by [@alheir](https://github.com/alheir) with a XIAO ESP32-S3 in Argentina ([#15](https://github.com/Keven-Crick/esp32-space-observatory/pull/15)):

  | Tower | Width | SIB1 before | SIB1 now |
  |---|---|---|---|
  | 1985.0 MHz | 10 MHz | 0 of 5 recordings | 5 of 5 |
  | 2635.0 MHz | 10 MHz | 0 of 5 | 5 of 5 |
  | 1962.5 MHz | 15 MHz | 5 of 5 | 5 of 5 |
  | 2670.0 MHz | 20 MHz | 4 of 5 | 4 of 5 |

  As far as we know, these are also the first LTE towers decoded with this project on an ESP32-S3.
- **The tower search in the US skipped half of its frequencies.** As soon as one tower was known, 14 of the 28 tunings were never visited again. Now all of them get their turn. Other regions were not affected. Also by [@alheir](https://github.com/alheir) ([#16](https://github.com/Keven-Crick/esp32-space-observatory/pull/16)).
- **One broken reply from the network could stop a part of the program until the next start:** the sky view with its satellite names, the reports to a collector, or the list of its stations. And if a download of orbits was cut short, the incomplete list replaced the good one. Now the program says what went wrong, asks again later, and keeps the good copy. Found and fixed by [@LC-Linkous](https://github.com/LC-Linkous) ([#17](https://github.com/Keven-Crick/esp32-space-observatory/pull/17)).
- One network test failed when it happened to run across a 10-minute mark of UTC. It now accepts the second report that is right in that case.
- Two scripts for the printable reflector, `verify_geometry.py` and `render_views.py`, did not start with build123d 0.15, which no longer has the module `OCP`. They do now. The parts are the same.

## Added
- **The antenna check knows the other regions.** `python3 scripts/antenna_check.py PORT --region EU` (or `APAC`, `AU`) measures Wi-Fi and the cellular bands that are used there. Before, it only knew those of the US, which are still the default. By [@LC-Linkous](https://github.com/LC-Linkous) ([#18](https://github.com/Keven-Crick/esp32-space-observatory/pull/18)). It has been tried on a synthetic board only, so results from real ones are welcome.
- The C library in [`lib/`](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/lib/README.md) knows the Japanese network `440-55`, KDDI au.

## Changed
- **If you share on ListenToSpace.com, a summary can now name up to 32 satellites** per 10-minute window. Before it was 8, the latest ones. Nothing else about it has changed: still no place unless you name a map cell, and no Doppler, exact times, cell numbers or network codes. More names say a little more about where you are, so please read [what a station can give away](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/docs/JOIN_LISTENTOSPACE.md#what-it-can-give-away) again.
- [SECURITY.md](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/SECURITY.md#permanent-receive-only-policy--what-every-release-checks) is more exact about a failed transmit audit: reception stops at once, the page stays up and says why, and the server ends with exit status 7 when you stop it, not before.

## Easier to read
- **[README](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/README.md):** shorter, with the same steps. It now says at the top what the observatory cannot decode: phone calls, messages and other private traffic. Details have moved to two new guides, [day and night without a screen](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/docs/HEADLESS.md) and [regions, Band 3, the UK and Australia](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/docs/REGIONS.md).
- **[Changelog](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/CHANGELOG.md):** new, every version since v1.0.0 on one page.
- **Code:** the C decoders share their common code instead of each having a copy, and functions, build switches and debug code that nothing used are gone. On every synthetic recording the output is the same as before, byte for byte. This clean-up changes no setting, no command and nothing on the web page.
- `config.example.json` is gone; it repeated `.env.example`. A `config.json` of your own still works.

## Receive only, permanently
No release will ever add a way to transmit. [What every release checks, and what that cannot show](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/SECURITY.md#permanent-receive-only-policy--what-every-release-checks).

## Checked
`scripts/test_repo.sh`, all 15 steps passed on Linux, on ARM64 and on x86-64:

| Step | Result |
|---|---|
| Checksums and privacy audit | all 180 files in `SHA256SUMS` match, 0 hits |
| Transmit calls in the sources | none |
| C decoders, `gcc -O2 -Wall` | 0 errors |
| Decoders on synthetic recordings, with negative controls | 29 checks passed |
| Live receiver against a synthetic board | 30 checks passed |
| `lib/`, plain and with ASan and UBSan | 36 checks passed, both times |
| Page, network client and collector | 171 checks passed |
| Australia preset and antenna check; crystal calibration and satellite names; Band 3 | 21, 44 and 17 checks passed |
| Positioning, with an invented receiver | found to within 4.2 km; the control finds nothing |
| 2 MS/s over SDIO, with damaged streams | 3 of 3 parts passed |
| Add-on input and Flipper Zero bridge | 29 checks passed |
| Printable parts | 9 STL files closed, 2 3MF files intact |

Both firmware images were also built again from this version, and both pass the transmit audit. The new S3 image is the released file except for its build dates and the checksums over them.

**Not checked:** we have not run this version on a real board ourselves. The measurements above are by @alheir, on his own board.

## Files
| File | For | SHA-256 |
|---|---|---|
| `esp32c6-space-observatory-v1.2.0-rx-only-merged.bin` | Seeed XIAO ESP32-C6 | `663809aa4854e16242229a0616ee0dd37785a8f730f1b7e42b8d8e74c4fcc995` |
| `esp32s3-space-observatory-v1.3.0-rx-only-merged.bin` | ESP32-S3 with native USB | `f9f3b2d61333894d25d094f78a93b8903f7bd5beb2e503c10463dbf7c6f271be` |

Both go to address `0x0`: [step by step](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/README.md#with-a-board). Check them with `sha256sum --ignore-missing -c FIRMWARE-SHA256SUMS.txt`. Their source is `firmware/` at [v1.2.0](https://github.com/Keven-Crick/esp32-space-observatory/tree/v1.2.0/firmware) (C6) and [v1.3.0](https://github.com/Keven-Crick/esp32-space-observatory/tree/v1.3.0/firmware) (S3), with [ESP-SDR `3ab3b65b`](https://github.com/ESPARGOS/esp-sdr/tree/3ab3b65b) and ESP-IDF `25fe69f9`. They contain Espressif's binary radio library.

## Thanks
[@alheir](https://github.com/alheir) and [@LC-Linkous](https://github.com/LC-Linkous), for two careful pull requests each, every one with its own tests, and to @alheir for the measurements on real towers.

**Built on [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors** (GPL-3.0-or-later, commit `3ab3b65b`). Licence: GPL-3.0, except the parts listed in [NOTICE.md](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.2/NOTICE.md).

**Full diff:** [v1.6.1...v1.6.2](https://github.com/Keven-Crick/esp32-space-observatory/compare/v1.6.1...v1.6.2)
