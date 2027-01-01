# M5Stack Unit C6L (fixed-antenna ESP32-C6)

**Hardware investigation, GPIO3 safety finding, and field adaptation by [@Qpsk1234](https://github.com/qpsk1234) (`qpsk1234` on GitHub).**

> **Safety warning: do NOT flash the prebuilt Seeed XIAO ESP32-C6 image onto an M5Stack Unit C6L.**
> The prebuilt XIAO C6 firmware drives `GPIO3` and `GPIO14` as outputs to power and toggle the XIAO's antenna switch. On the M5Stack Unit C6L, `GPIO3` is wired to the `PI4IOE5V6408` IO-expander interrupt line (`INT`), and the 2.4 GHz RP-SMA antenna is hard-wired with no switch. Always build from source with `NO_RF_SWITCH=1` instead.

## Board differences vs Seeed XIAO ESP32-C6 (reference board)
- **Same ESP32-C6 chip and native USB:** USB Serial/JTAG is on GPIO12/13. Flash is 16 MB (XIAO has 4 MB); the default ESP-SDR partition table fits either way.
- **No antenna switch (`has_rf_switch=0`):** The 2.4 GHz RP-SMA whip is hard-wired to the Wi-Fi RF path. Building with `NO_RF_SWITCH=1` defines `FS_NO_RF_SWITCH=1` in `firmware/fs_ext.h`, so:
  - `FS_SWITCH` is `0` and `fs_antenna()` is a no-op (`GPIO3` and `GPIO14` are never configured or driven).
  - `FSID` reports `has_rf_switch=0`.
  - `ANT 0` answers `OK ANT 0 no_rf_switch`; `ANT 1` and `ANT 2` answer `ERR no_rf_switch`.
  - The host software (`observatory/receiver.py`, `decoders/bands.py`, `scripts/check_board.py`, `scripts/antenna_check.py`) already handles switchless boards cleanly: no antenna-off control sweep is claimed, and a second panorama sweep offset by `+0.5 MHz` runs instead.
- **SX1262 LoRa side stays untouched:** This firmware never touches the IO expander or the SX1262 radio; its RF switch and LNA stay unpowered.
- **Meshtastic note:** While the observatory firmware is flashed, the board does not run Meshtastic until you restore your backup.

## 1. Back up the full 16 MB flash first (mandatory)
Keep the backup private (it contains any existing keys, PSKs, settings, or caches on the device). Replace `COMx` (Windows) or `/dev/ttyACM0` (Linux/macOS) with your port:

```bash
esptool --chip esp32c6 --port /dev/ttyACM0 read-flash 0 0x1000000 c6l-full-backup.bin
```

To restore the original firmware later:

```bash
esptool --chip esp32c6 --port /dev/ttyACM0 write-flash 0 c6l-full-backup.bin
```

## 2. Build from source with `NO_RF_SWITCH=1`
Follow [Option B in `firmware/README.md`](../firmware/README.md#option-b-build-from-source) (steps 1 and 2 to install and activate the pinned ESP-IDF commit), then build with `NO_RF_SWITCH=1`:

```bash
NO_RF_SWITCH=1 firmware/build.sh
```

This leaves default Seeed XIAO ESP32-C6 builds (`FS_SWITCH=1`) completely untouched, writes the fixed-antenna build into `build/esp-sdr/build-c6-noswitch/`, runs `scripts/firmware_tx_audit.py` (must end with `PASS`), and produces a single merged image for address `0x0`:

```text
build/esp-sdr/build-c6-noswitch/esp32c6-noswitch-space-observatory-rx-only-merged.bin
```

If you build manually outside `firmware/build.sh`, pass `-DFS_NO_RF_SWITCH=1` to the C compiler so `firmware/fs_ext.h` compiles with `FS_SWITCH=0`.

## 3. Flash and check
Flash with `idf.py` (from the top folder of this repository):

```bash
idf.py -C build/esp-sdr -B build/esp-sdr/build-c6-noswitch -p /dev/ttyACM0 erase-flash flash
```

Or flash the merged image at address `0x0` with `esptool` (works from Windows PowerShell too):

```bash
esptool --chip esp32c6 --port COMx write-flash 0x0 esp32c6-noswitch-space-observatory-rx-only-merged.bin
```

Unplug and replug the board, then verify:

```bash
python3 scripts/check_board.py /dev/ttyACM0
```

`FSID` should show `has_rf_switch=0`, `ANT 2` should answer `ERR no_rf_switch` (checked as `PASS  no switch`), and `TXAUDIT` must show `after_boot_blocked=0`.

## 4. Host `.env` settings
Set `ANTENNA=0` in `.env` (never publish `.env`; it contains your location). Example for Japan multi-carrier rotation:

```ini
REGION=APAC
SAT_FREQS_MHZ=2112.5,2132.5,2167.5
ANTENNA=0
SERIAL_PORT=COMx
LAT=0.0
LON=0.0
```

## Field status
- `@Qpsk1234` flashed and ran a switchless Unit C6L build in Japan and decoded KDDI Direct to Cell (`2112.5 MHz`, `440-55`) on Windows PowerShell.
- docomo (`2132.5 MHz`, `440-26`) and SoftBank (`2167.5 MHz`, `440-25`) were not received in `@Qpsk1234`'s urban Unit C6L test; FlexGear later received both with an ESP32-C6 without an antenna switch ([#42](https://github.com/Keven-Crick/esp32-space-observatory/pull/42)) and noted docomo's 144-bit SIB1 size (no raw recordings seen yet; see [docs/REGIONS.md](REGIONS.md#japan-kddi-and-starlink-21125-mhz)).
- Our pre-merge check verified both `FS_SWITCH=1` (default) and `FS_SWITCH=0` (`-DFS_NO_RF_SWITCH=1` and `fs_board_opts.h`) via C preprocessing, syntax check, and synthetic switchless-C6 live-path replay (`0` `ANT` commands sent), without a physical Unit C6L on our bench.
