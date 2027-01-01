# Contributing

Reports from other places, boards and antennas help most. There is a [form](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) for them. Useful to know: which chip and board, which antenna, indoors or outdoors, `REGION` and `SAT_FREQ_MHZ` if you changed them, what was decoded, and the band levels with the antenna and with the switch released. **Leave out coordinates, cell numbers, area codes and raw recordings** ([why](docs/POSITIONING.md)).

Before a pull request:
```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
scripts/test_repo.sh         # Linux with gcc and make, about 15 minutes on one core, a little over half of that on two or more, no hardware needed
```
It compares every file with `SHA256SUMS`. After a change, `git add` your new files and refresh that list:
```bash
git ls-files -z | grep -zvx SHA256SUMS | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS
```
- **Receive only.** See [SECURITY.md](SECURITY.md).
- **What users will notice** gets a line in [CHANGELOG.md](CHANGELOG.md).
- **Releases** (maintainers) are one command, `scripts/release.sh v1.2.3 docs/RELEASE_NOTES_v1.2.3.md [FILE...]`: it runs all of the above, then tags and publishes. With `--dry-run` it only checks, and prints what it would do.
- **A claim needs a control.** A decoder that finds something must also find nothing with the wrong sequence, a wrong cell ID, or the antenna switched off. Say what was measured, what was calculated and what is a guess.
- **No real recordings.** Extend `samples/make_samples.py` instead.
- Keep it small: C11 and Python, no new dependencies without a reason.
- Contributions are under the licence of the file they change ([NOTICE.md](NOTICE.md)). By contributing you confirm that you may license them so.

Wanted: a second station in the [UK](https://github.com/Keven-Crick/esp32-space-observatory/issues/8) and first ones in other countries, an ESP32-S3 at a window or outdoors, a printed and measured reflector v2, first runs of `addons/flipper/` on a real Flipper Zero and of `sdio-sdr/` on real wires, a flashed build of `decoders/onchip/`, antenna switch support for other C6 boards, and how many snapshots per second a real board sends to a Raspberry Pi (on the page under **Station**, *All values*).
