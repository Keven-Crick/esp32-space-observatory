# Day and night, without a screen

`server.py` receives by itself, and if you share, it also sends by itself. The page is only a window into it, so nobody has to keep it open. This guide opens the page from another computer and keeps the program running, for example on a Raspberry Pi.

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
