# Day and night, without a screen

`server.py` receives by itself, and if you share, it also sends by itself. The page is only a window into it, so nobody has to keep it open. This guide opens the page from another computer, keeps the program running, for example on a Raspberry Pi, puts [new firmware on the board](#new-firmware-over-ssh), and takes [the results along as a table](#take-the-results-along-csv-and-json).

**A Raspberry Pi 5 is fast enough.** In a test with invented satellites, which a small program sent as fast as an ESP32-S3 does, it named 137 cells in half an hour, and a fast PC 151. What it misses are mostly faint satellites that the receiver has to aim at. The observatory writes about 0.3 GB a day to its SD card.

**An older one works, too, but names fewer.** In the same kind of test, at the pace of an ESP32-C6, something like a Pi 4 named about 120 cells in half an hour, and about 70 with the decoders of v1.7.0. It was imitated on a Pi 5, by making its decoders take 3 times as long. Something like a Pi 3 has only been tried with v1.7.0: 1.3 cells per minute at the pace of firmware from before, and nothing more with the faster one. A real old one has not been measured. If no phone tower can be read where you are, the first start searches for a quarter of an hour to a good half hour on such a computer. With `CLOCK_PPM` in `.env` there is no search.

**An open page costs the station little,** also on the same computer. On a Raspberry Pi 5, next to a station at full pace (synthetic signals, 42 snapshots per second), it took 0.4 of the four cores, and the decoder was about as fast as without it. Where no graphics chip is available to the browser, the page leaves the 3D sky out, because that would take more than half of such a computer.

## Open the page from another computer
By default only the computer that runs the observatory can open its page. This opens it to your whole network:
```bash
.venv/bin/python3 observatory/server.py --host 0.0.0.0          # add --port 9000 for another port
python3 observatory/server.py --demo --host 0.0.0.0             # or only the demo
```
Then open `http://ADDRESS-OF-THAT-COMPUTER:8080/` or `http://its-name.local:8080/` on a Windows PC, a Mac or a phone in the same network. In `.env` the same settings are `OBSERVATORY_HOST=0.0.0.0` and `OBSERVATORY_PORT`.

**The page has no login and shows where your antenna is. Keep it in a network you trust, off the internet.**

### Or only for you, over SSH
Leave the host setting out. On the computer where you sit, type this (on Windows in PowerShell, not inside a PuTTY window), then open http://127.0.0.1:8080/ there:
```bash
ssh -L 8080:127.0.0.1:8080 USER@ADDRESS
```

## Keep it running
A program that you start in an SSH or PuTTY window ends when you close the window. A `systemd` service survives that, and a restart of the computer. One line makes it, in the folder of this repository:
```bash
scripts/install-service.sh --host 0.0.0.0
```
**`--host 0.0.0.0` opens the page to your network.** Leave it out if only this computer needs it, or if you use SSH as above. Add `--share-listentospace-public` if you want to [share publicly](JOIN_LISTENTOSPACE.md). What is in `.env` counts, too.

The script adds `pyserial` to `.venv` if it is missing, builds the decoders, writes `/etc/systemd/system/space-observatory.service` and starts it. Only for the last two it asks for your password. Then it shows what the service says: the address of the page, or why it does not run. If the observatory is running already, started by hand, it tells you how to stop that one first.

| | |
|---|---|
| How is it? | `sudo systemctl status space-observatory` |
| Restart, stop, start | `sudo systemctl restart space-observatory`, the same with `stop` and `start` |
| Live log | `journalctl -u space-observatory -f`. `Ctrl+C` leaves the server running |
| The newest version | `scripts/update.sh`, which also restarts it. It leaves the board alone: [new firmware over SSH](#new-firmware-over-ssh) |
| An older version again | `git checkout v1.6.23 && scripts/update.sh --no-pull`. `.env` and `data/` stay. If the page stays away, the log names settings in `.env` that the older one does not know (`unknown setting`): delete these lines. Back to the newest: `git checkout main && scripts/update.sh` |
| Other options | the same line again, with the new ones. Also `--port`, `--region`, `--share-coarse-grid`, `--share-reception-history`, `--share-gnss-satellites`, `--share-siriusxm`, `--preview-listentospace-public` and `--allow-listentospace`, as for `server.py`; `--user` for another user, who has to be allowed to read this folder and to write into `data/`; `--venv` for another virtual environment |
| Only look | `--print` shows the file, `--dry-run` also the commands. Neither changes anything |
| It hears less by day than at night | [the board may be too warm](../firmware/README.md#if-something-goes-wrong) |
| Remove it | `sudo systemctl disable --now space-observatory`, then `sudo rm /etc/systemd/system/space-observatory.service` |

**Did you make the service from this guide before v1.6.3?** It may start the Python of the system, which has no `pyserial`; then the page says so, and before v1.6.3 it only said *starting* ([#14](https://github.com/Keven-Crick/esp32-space-observatory/issues/14)). Run the line above once.

Without `systemd`: `nohup .venv/bin/python3 -u observatory/server.py --host 0.0.0.0 > observatory.log 2>&1 &`, or run it inside `tmux`.

If the receiver has stopped because of the transmit audit, `Restart=always` does not start it again: the program stays up so that its page can say why. Read [what to do then](../SECURITY.md#permanent-receive-only-policy--what-every-release-checks).

## New firmware, over SSH
You need no browser for it, and normally nobody has to touch the board. Whether new firmware brings you more, [your page can tell](../README.md#1-download-the-file-for-your-chip). Then, in the folder of this repository, for an ESP32-C6:
```bash
.venv/bin/python3 -m pip install esptool
curl -fLO https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/esp32c6-space-observatory-v1.7.1-rx-only-merged.bin
sudo systemctl stop space-observatory           # it uses the port
.venv/bin/python3 -m esptool --chip esp32c6 --port /dev/ttyACM0 write-flash 0x0 esp32c6-space-observatory-v1.7.1-rx-only-merged.bin
sudo systemctl start space-observatory
```
For an ESP32-S3, write `esp32s3` instead of `esp32c6` everywhere. The port is the one in your `.env`.

**A write that stops halfway does no harm:** start it again. Only if the board does not answer at all, somebody has to press [its two buttons](../README.md#2-flash-it-at-0x0).

Our own boards get their firmware like this, from a script and with nobody next to them, on PCs with Linux. On a Raspberry Pi we have not tried it yet.

## Take the results along: CSV and JSON
The program keeps two tables of what it has heard. After a restart they go on with the newest part of the log, `data/live.jsonl`, the last hours, and so does the page. Open one of these addresses and the browser saves the file. It works with an ESP32-C6, an ESP32-S3, and with `--demo`.

| `http://127.0.0.1:8080` and then | One line for |
|---|---|
| `/api/export/towers.csv` or `/api/export/towers.json` | every LTE and 5G cell. LTE on the satellite frequency is left out, because it may be a satellite; in [Australia](REGIONS.md#australia-telstra-and-starlink-26225-and-26275-mhz) on both channels |
| `/api/export/passes.csv` or `/api/export/passes.json` | every pass of a satellite whose number fits a real one |
| `/api/export/compare.csv` or `/api/export/compare.json` | privacy-safe before/after A/B experiment comparison with 95% CIs and the change on phone masts that both runs heard (`?split=auto\|6h\|UTC`); see [docs/EXPERIMENTS.md](EXPERIMENTS.md) |

Without a screen, or for all of the log:
```bash
python3 scripts/export_survey.py towers > towers.csv                      # asks the running program. --json for JSON, --url http://127.0.0.1:9000 for another port
python3 scripts/export_survey.py passes data/live.jsonl* > passes.csv     # reads the log instead, the last one to two days. The program need not run
```

| Column | Meaning |
|---|---|
| `tech`, `freq_mhz`, `band`, `pci` | LTE or 5G NR, frequency, name of the band, physical cell ID |
| `decoded` | how far: `SIB1` names the network, `MIB` gives the width, `sync` is the cell ID at most |
| `plmns`, `network` | network codes as sent, and the names of a few well-known ones |
| `bandwidth_mhz`, `best_snr_db`, `looks` | width of the carrier, best signal to noise ratio, how often it was seen |
| `satellite`, `norad`, `proof` | name, catalogue number, and [what the name rests on](../README.md#how-a-satellite-gets-its-name) |
| `cells`, `decodes`, `best_mib_sigma` | different cells in this pass (most likely one per beam), decoded SIB1, best MIB in σ |
| `first_...`, `last_...` | UTC, rounded down to ten minutes |

**Left out on purpose:** your coordinates, area codes, cell numbers, Doppler, delays, directions and exact times. **What is left still says something about your place.** Public maps list cell IDs with their frequency, so delete the column `pci` before you post a list of towers. And the more passes you publish, the closer they lead to you.

No other web page can read these addresses, not even one that you allow to read your station with `--allow-listentospace`.
