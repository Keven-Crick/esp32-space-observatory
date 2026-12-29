# Day and night, without a screen

`server.py` receives by itself, and if you share, it also sends by itself. The page is only a window into it, so nobody has to keep it open. This guide opens the page from another computer, keeps the program running, for example on a Raspberry Pi, and takes [the results along as a table](#take-the-results-along-csv-and-json).

## Open the page from another computer
By default only the computer that runs the observatory can open its page. This opens it to your whole network:
```bash
python3 observatory/server.py --host 0.0.0.0          # add --port 9000 for another port; works with --demo, too
```
Then open `http://ADDRESS-OF-THAT-COMPUTER:8080/` or `http://its-name.local:8080/` on a Windows PC, a Mac or a phone in the same network. In `.env` the same settings are `OBSERVATORY_HOST=0.0.0.0` and `OBSERVATORY_PORT`.

**The page has no login and shows where your antenna is. Keep it in a network you trust, off the internet.**

### Or only for you, over SSH
Leave the host setting out. On the computer where you sit, type this (on Windows in PowerShell, not inside a PuTTY window), then open http://127.0.0.1:8080/ there:
```bash
ssh -L 8080:127.0.0.1:8080 USER@ADDRESS
```

## Keep it running
A program that you start in an SSH or PuTTY window ends when you close the window. A `systemd` service survives that, and a restart of the computer. Paste this in the folder of this repository, with `.venv` active if you use one. **It opens the page to your network and [shares publicly](JOIN_LISTENTOSPACE.md): delete the option you do not want.**
```bash
cat <<EOF | sudo tee /etc/systemd/system/space-observatory.service
[Unit]
Description=ESP32 Space Observatory
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$(whoami)
WorkingDirectory=$(pwd)
ExecStart=$(command -v python3) -u $(pwd)/observatory/server.py --host 0.0.0.0 --share-listentospace-public
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now space-observatory
```
- Live log: `journalctl -u space-observatory -f`. `Ctrl+C` leaves the server running.
- After an update: `sudo systemctl restart space-observatory`.
- Without `systemd`: `nohup python3 -u observatory/server.py --host 0.0.0.0 > observatory.log 2>&1 &`, or run it inside `tmux`.

If the receiver has stopped because of the transmit audit, `Restart=always` does not start it again: the program stays up so that its page can say why. Read [what to do then](../SECURITY.md#permanent-receive-only-policy--what-every-release-checks).

## Take the results along: CSV and JSON
The program keeps two tables of what it has heard since it started. Open one of these addresses and the browser saves the file. It works with an ESP32-C6, an ESP32-S3, and with `--demo`.

| `http://127.0.0.1:8080` and then | One line for |
|---|---|
| `/api/export/towers.csv` or `/api/export/towers.json` | every LTE and 5G cell. LTE on the satellite frequency is left out, because it may be a satellite |
| `/api/export/passes.csv` or `/api/export/passes.json` | every pass of a satellite whose number fits a real one |

Without a screen, or for more than the time since the last start:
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
