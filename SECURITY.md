# Security and radio safety

## Never transmit
This project receives. **Do not add, flash or send anything here that transmits outside the bands and limits your country allows for the device.** The frequencies this receiver tunes to belong to licensed cellular, satellite and navigation services. A cheap chip can disturb them, and emergency calls run over them.

- Pull requests with transmit code, backscatter, jamming, replay or decryption are closed without discussion.
- [`firmware/README.md`](firmware/README.md#what-receive-only-means-here) explains the interlock, how to audit an image, and its limit: the vendor's radio library makes a few short calibration tones at every boot.
- If `TXAUDIT` ever shows `after_boot_blocked` above 0, unplug the board and report it.

### Permanent receive-only policy & what every release checks
**Receive-only is permanent.** No release, now or later, will contain a way to transmit, to modulate a reflection (backscatter), to jam, to replay or to decrypt. Three checks stand behind that. If one fails, there is no release, no finished image, or no reception:

1. **The source, before every release.** [`scripts/test_repo.sh`](scripts/test_repo.sh) searches all C, assembler, Python and patch files (except the audit script, which has the list of names) for the known calls that send a frame, join a network, advertise, or switch on a carrier or test tone. [`scripts/release.sh`](scripts/release.sh) publishes nothing unless that run passes.
2. **The finished image, at every firmware build.** [`firmware/build.sh`](firmware/build.sh) runs [`scripts/firmware_tx_audit.py`](scripts/firmware_tx_audit.py) on the ELF file for the C6 (RISC-V) and the S3 (Xtensa). Symbol table and disassembly must show none of the listed functions that send frames or test tones, and only one direct caller of the radio library's tone generator: the wrapper that refuses it after boot. On the S3 the audit also looks for the address of the tone generator in literals and tables, where a call through a pointer would find it.
3. **The running board.** [`observatory/receiver.py`](observatory/receiver.py) asks for `TXAUDIT` when it connects, at the start and end of every round, and after each panorama and each look at cells. While you [aim an antenna](docs/OPTIONAL_HARDWARE.md#aim-an-antenna) it asks every 15 seconds, and when the last line of a panorama arrives damaged, it takes another panorama to see the count: the count never goes back. The answer must say `rx_only=1` and `after_boot_blocked=0`, and `boot_cal_tones` must stay the same for as long as the connection is open: another number means that the board has restarted unasked. Every timed capture (`TBEND`) and panorama (`PNEND`) also ends with the same blocked count (`tones_after`), which must be 0, too.

If the third check fails, the receiver stops for good, ListenToSpace.com gets nothing more, and the local dashboard stays up and says why; `observatory/server.py` returns exit status 7 when it later shuts down (not immediately). If only `boot_cal_tones` changed, run `python3 scripts/check_board.py` before you unplug anything: it names the cause if it was a crash or a brownout. Look at the cable and the power supply, then start the server again.

**What these checks cannot show:**
- **Other builds.** The image audit knows the C6 and the S3. The classic ESP32 has a guard of its own, a replaced entry in a table of the radio library, and no image audit. [`sdio-sdr/`](sdio-sdr/README.md#transmit-check) links Espressif's Wi-Fi library as a listener and is audited with `--allow-wifi-lib`, which lets one send function (`esp_wifi_internal_tx`) stay in the image, with one known caller inside that library.
- **Everything inside the closed radio library.** The audit compares names and follows direct calls. It does not understand what an indirect call inside Espressif's binary code does, and it would not notice code that writes to the registers of the power amplifier directly.
- **Every restart.** One board made 54 tones at one start and 55 at another, so a restart can also end with the same number.
- **What leaves the antenna.** Counters and audits are statements about code, not a measurement of emissions in an RF chamber.

## What may be received
The decoders read public broadcast messages that networks send to every phone: synchronisation, system information. They do not read calls, messages, data or identities of people, and contributions that would are not accepted. Receiving, and publishing what you received, is regulated differently in every country. Check your rules.

## Your privacy
- **Raw recordings and logs show where you live.** So do pictures of the main page, `/tv` and `/kiosk` with a live sky, because the heights and sides of a few satellites tell the place to less than a kilometre, lists of cells (less so the [exported ones](docs/HEADLESS.md#take-the-results-along-csv-and-json)), and Doppler tables. Keep `data/`, `.env` and `config.json` private; git ignores them.
- The page listens on 127.0.0.1 and has no login. `--host 0.0.0.0` opens it to your local network: do that only where you trust everybody. Do not put it on the internet.
- `ALLOW_WEB_ORIGIN`, or `--allow-listentospace`, lets one other HTTPS web page read this station in your browser. Off by default. It gets the middle of your area (four characters, about 110 by 140 km) with the sky as seen from there, and nothing measured that would tell more: no Doppler, no delays, no cell numbers of phone masts. That page can only read; orders are refused from every page but the receiver's own.
- Nothing about your station is sent anywhere unless you switch it on. There are two ways, both off by default: `--share-listentospace-public`, or `SHARE_LISTENTOSPACE_PUBLIC=1` in `.env`, makes counts and decoded satellites **public** on ListenToSpace.com, and your area, daily totals, the satellites that a GPS module hears, or SiriusXM only with one more option for each ([what that gives away](docs/JOIN_LISTENTOSPACE.md#what-it-can-give-away)), and `AGGREGATOR_URL` reports to a collector ([what is sent](collector/README.md#what-a-station-sends-every-10-minutes)).
- Before you publish a fork: `python3 scripts/privacy_audit.py --words FILE`, with your own list of words kept **outside** the repository.

## Reporting a problem
Please use a [private vulnerability report](https://github.com/Keven-Crick/esp32-space-observatory/security/advisories/new) on GitHub, not a public issue. Do not attach raw recordings.
