# Your first Space Observatory station (plain-words guide)

This guide takes you from a parcel of parts to your first decoded satellite, even if you have never opened a terminal before. It starts with a **Raspberry Pi in the UK** (O2 Satellite / Starlink Direct to Cell on 1807.6 MHz), and also shows the settings for a Linux computer, a Mac, and the US or other countries.

**Receive only, permanently.** Nothing here ever transmits radio signals. Everything stays private on your own computer unless you choose to share later.

**One command at a time.** Every grey box below has a single line to copy and paste, followed by pressing **Enter**. Do not paste two boxes at once.

---

## 1. What you need

- **A Seeed XIAO ESP32-C6 board** (about £5 / $6). For UK satellites on 1807.6 MHz you need the **ESP32-C6** (an ESP32-S3 cannot tune down to 1807.6 MHz). Look at the small silver chip on the board to be sure it says `ESP32-C6`.
- **An external U.FL sticker antenna that covers 1.8 GHz.**
  - **In the UK and Europe:** any U.FL (also called IPEX) sticker antenna whose specification lists the **1800 MHz** band (1710 to 1880 MHz) is fine to try. For example, a **wideband LTE sticker (700 to 2700 MHz)** was used in the first UK report, and a **quad-band cellular sticker (850/900/1800/1900/2100 MHz)** also covers 1800 MHz. A plain 2.4 GHz Wi-Fi sticker is tuned for the wrong band for the UK.
  - **In the US (1992.5 MHz):** a flat 2.4 GHz U.FL sticker antenna works well (or a wideband LTE 700 to 2700 MHz U.FL sticker).
- **A USB-C cable that carries data.** Many cheap phone-charging cables only carry power and will not show up on your computer. If nothing appears when you plug the board in, try a different cable first.
- **A Raspberry Pi, a Linux computer, or a Mac.** A Raspberry Pi (any model running 64-bit Raspberry Pi OS) is ideal because it uses very little power and can sit quietly near a window 24/7.
  - **Windows works with MSYS2/MinGW-w64** (see [docs/WINDOWS.md](WINDOWS.md); decoder builds, demo mode, and NTFS credential checks are verified on clean Windows 11 x64, while live reception on Windows has only been tried by `@Qpsk1234`). For a first station, a Raspberry Pi, Linux, or a Mac is still the simplest path; you can also use Chrome or Edge on a Windows PC to flash the board in step 4.
- **A window with a view of the sky** (and a shady spot on the sill for the board itself).

Start without an amplifier or extra hardware. You do not need to solder anything.

---

## 2. Before your parts arrive: prepare the computer and try the demo

You can set up your Raspberry Pi, Linux PC, or Mac right now while waiting for the post, and preview the live sky map in demo mode.

### Open a terminal
- **Raspberry Pi (with screen):** click the black `>_` icon at the top left of the screen. All commands below run on the Pi.
- **Raspberry Pi (no screen, over SSH):** open a terminal **on your laptop** (on Windows, use PowerShell, not inside a PuTTY window) and connect with SSH port forwarding (replace `USER` with your Pi username and `ADDRESS` with its IP address or local hostname, such as `raspberrypi.local`):

```bash
ssh -L 8080:127.0.0.1:8080 USER@ADDRESS
```

Keep that SSH window open. Everything after this line runs **on the Pi** inside that window, while the `-L 8080:127.0.0.1:8080` tunnel lets your **laptop's browser** open `http://127.0.0.1:8080/` safely without exposing the Pi on your network ([docs/HEADLESS.md](HEADLESS.md)).
- **Mac:** press `Command + Space`, type `Terminal`, and press **Return**.

### Install the small build tools (once)
On a **Raspberry Pi or Linux (Debian/Ubuntu)**, run these two commands one at a time (type your password if asked; nothing appears on screen while you type a password, just press **Enter**):

```bash
sudo apt update
```

```bash
sudo apt install -y git gcc make python3-venv
```

On a **Mac**, install Apple's command-line tools, and `gcc` and a newer Python via Homebrew instead (the observatory needs 3.11 or newer, Apple's may be older):

```bash
xcode-select --install
```

```bash
brew install gcc python
```

### Allow USB serial access (Raspberry Pi and Linux only)
Run this once so your account is allowed to talk to the USB board without errors later:

```bash
sudo usermod -aG dialout $USER
```

Log out and back in (or reboot the Pi once) for that permission to take effect. Mac users can skip this step.

### Download the Space Observatory and build the decoders
Run each line one at a time:

```bash
git clone https://github.com/Keven-Crick/esp32-space-observatory.git
```

```bash
cd esp32-space-observatory
```

Now run the setup script. On a **Raspberry Pi or Linux**:

```bash
scripts/update.sh
```

On a **Mac**, check which `gcc` number Homebrew installed:

```bash
brew list gcc
```

Then run the setup script with that number (for example `gcc-16`):

```bash
CC=gcc-16 NATIVE=-mcpu=native scripts/update.sh
```

### Try demo mode (no board needed)
Run this **on the Pi** (or your Linux PC or Mac):

```bash
python3 observatory/server.py --demo
```

Now open **http://127.0.0.1:8080/** in your web browser:
- **Pi with a screen (or Linux PC / Mac):** open **http://127.0.0.1:8080/** in the browser on that same computer.
- **Screenless Pi over SSH:** `--demo` listens only on `127.0.0.1` on the Pi itself, so a direct connection from another computer is refused. If you connected **from your laptop** with `ssh -L 8080:127.0.0.1:8080 USER@ADDRESS` above, open **http://127.0.0.1:8080/** in your **laptop's browser** while that SSH window stays open. (Or, on trusted home Wi-Fi only, run `python3 observatory/server.py --demo --host 0.0.0.0` on the Pi and open `http://ADDRESS:8080/` on your laptop; see [docs/HEADLESS.md](HEADLESS.md).)

You will see the live 3D sky view running on synthetic demo data. When you have had a look around, go back to the terminal on the Pi and press **Ctrl + C** to stop the demo.

---

## 3. Put the hardware together (pressing on the tiny antenna plug)

Wait until the board is **unplugged from USB** before attaching the antenna.

The tiny round brass connector on the XIAO ESP32-C6 is a **U.FL (IPEX)** socket, about 2 mm across. It is easy to seat if you go gently, and easy to bend if you push sideways:

1. Lay the XIAO ESP32-C6 flat on a solid table.
2. Hold the round brass plug at the end of the antenna wire **completely flat and parallel** right over the round socket on the board. Do not tilt it at an angle.
3. Press **straight down** gently with the flat pad of a finger, a fingernail, or the rubber eraser end of a pencil until you feel a soft click.
4. Check that it sits level and does not rock when you gently wiggle the thin wire. Avoid unplugging and re-plugging it repeatedly, as U.FL sockets are only designed for a handful of connections.
5. Stick or tape the flat antenna to the window glass (vertical or flat against the pane), and keep the little XIAO board itself shaded behind the window frame or on the sill so direct sunlight does not overheat it.

---

## 4. Put the receive-only firmware on the board

Plug your XIAO ESP32-C6 into the computer with your data USB-C cable. You only need to flash the firmware once; future software updates do not require flashing again.

### Option A: In Chrome or Edge (easiest, no terminal needed)
1. Open **[ListenToSpace.com/#get](https://listentospace.com/#get)** in **Google Chrome** or **Microsoft Edge** (Firefox and Safari do not support WebSerial).
2. Choose **ESP32-C6**.
3. Click **Flash it from this page** and pick the port named **`USB JTAG/serial debug unit`**.
4. Wait until it says **Done**. That takes less than half a minute, and the board then restarts by itself.
5. **Close that browser tab,** because only one program can talk to the board at a time. If the board does not answer in the next steps, unplug the USB cable and plug it back in.

*(Browser flashing uses the exact same verified firmware file as Option B; if you try it, please [let us know](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose) how it went.)*

### Option B: On the command line (the tested way)
Make sure you are inside the `esp32-space-observatory` folder:

```bash
cd ~/esp32-space-observatory
```

Find the USB port name of your board. On a **Raspberry Pi or Linux** (usually `/dev/ttyACM0`):

```bash
ls /dev/ttyACM*
```

On a **Mac** (looks like `/dev/cu.usbmodem1101`):

```bash
ls /dev/cu.usbmodem*
```

Download the ready-made ESP32-C6 receive-only firmware file:

```bash
curl -fLO https://github.com/Keven-Crick/esp32-space-observatory/releases/latest/download/esp32c6-space-observatory-v1.7.0-rx-only-merged.bin
```

Install the small flashing tool inside `.venv`:

```bash
.venv/bin/python3 -m pip install esptool
```

Write the firmware to address `0x0` (replace `/dev/ttyACM0` if your port name was different):

```bash
.venv/bin/python3 -m esptool --chip esp32c6 --port /dev/ttyACM0 write-flash 0x0 esp32c6-space-observatory-v1.7.0-rx-only-merged.bin
```

**If the board does not answer while flashing:** hold down the tiny **BOOT** button on the XIAO, tap **RESET**, release **BOOT**, and run the flash command again.

When flashing finishes, the board restarts by itself. If it does not answer in the next steps, unplug the USB cable and plug it back in.

### Check that the board answers (10 seconds)
Run this single check (replace `/dev/ttyACM0` with your port if different):

```bash
.venv/bin/python3 scripts/check_board.py /dev/ttyACM0
```

You should see `PASS: 11 passed, 0 warnings, 0 failed` on the last line, and `after_boot_blocked=0` in the `TXAUDIT` line. If no port shows up at all, try a different USB-C cable (many carry power only).

---

## 5. Settings for the UK (all in one file)

Copy the example settings file to `.env`:

```bash
cp .env.example .env
```

Open `.env` in a simple text editor:

```bash
nano .env
```

Use the arrow keys to find and **edit** these six existing lines (change the lines already in the file instead of adding second copies):

```text
LAT=51.50
LON=-0.12
SERIAL_PORT=/dev/ttyACM0
ANTENNA=1
REGION=EU
SAT_FREQ_MHZ=1807.6
```

What each line means:
- **`LAT` and `LON`:** your rough latitude and longitude so the sky map knows which satellites are overhead. Right-click near your town in Google Maps or OpenStreetMap to read the two numbers (a nearby town is accurate enough; keep `.env` private and never upload it). **Do not leave them as `0.0`**, or satellites will not get names.
- **`SERIAL_PORT`:** `/dev/ttyACM0` on most Raspberry Pis and Linux PCs, or your `/dev/cu.usbmodem...` port on a Mac.
- **`ANTENNA=1`:** tells the XIAO ESP32-C6 to use the external U.FL antenna socket (`0` uses the tiny built-in ceramic antenna).
- **`REGION=EU`:** scans UK and European mobile bands (Band 3 at 1805 to 1880 MHz, Band 1 at 2110 to 2170 MHz, Band 7 at 2620 to 2690 MHz).
- **`SAT_FREQ_MHZ=1807.6`:** Virgin Media O2's Starlink Direct to Cell channel in the UK.
- **Viewing from another device on a screenless Pi?** Keep `OBSERVATORY_HOST=127.0.0.1` and use the SSH tunnel from Step 2 (`ssh -L 8080:127.0.0.1:8080 USER@ADDRESS` on your laptop, then open `http://127.0.0.1:8080/` on your laptop). Or, **only on trusted home Wi-Fi**, you can change `OBSERVATORY_HOST=127.0.0.1` to `OBSERVATORY_HOST=0.0.0.0`: **the page has no login and exposes your configured `LAT` and `LON` antenna location (including via `/api/state`) to anyone who can reach it.** Never expose port 8080 to the internet. Using `0.0.0.0` on your home Wi-Fi still keeps public ListenToSpace sharing off unless you explicitly turn it on.

**Not in the UK?** Use your country's settings instead (full details in [docs/REGIONS.md](REGIONS.md)):
- **United States (T-Mobile):** `REGION=US` and `SAT_FREQ_MHZ=1992.5`
- **Australia (Telstra, 106 satellites named by one independent user in one night, without raw recordings):** `REGION=AU` and `SAT_FREQ_MHZ=2622.5` ([details](REGIONS.md#australia-telstra-and-starlink-26225-and-26275-mhz))
- **Japan (KDDI au, NTT docomo and SoftBank, user reports without raw recordings):** `REGION=APAC` and `SAT_FREQS_MHZ=2112.5,2132.5,2167.5`, which takes the three in turn ([details](REGIONS.md#japan-kddi-and-starlink-21125-mhz))
- **Brazil (Vivo, decoded in public picture reports without raw recordings):** `REGION=EU` and `SAT_FREQ_MHZ=2687.5` ([details](REGIONS.md#brazil-vivo-and-starlink-26875-mhz))

To save and close `nano`: press **Ctrl + O**, press **Enter**, then press **Ctrl + X**.

---

## 6. Start it, and what is normal to see

Start the observatory from the `esp32-space-observatory` folder:

```bash
.venv/bin/python3 observatory/server.py
```

Open **http://127.0.0.1:8080/** in your browser (on the same computer, or in your laptop's browser through the `ssh -L 8080:127.0.0.1:8080 USER@ADDRESS` tunnel from Step 2). If you chose `OBSERVATORY_HOST=0.0.0.0` on trusted home Wi-Fi, open `http://ADDRESS:8080/` (for example `http://raspberrypi.local:8080/`) from another device on that same home network.

**The page shows a list of the steps to your first satellite,** from "Board found" on, and says what to do if one of them does not work.

**Give it patience. Here is what is completely normal:**
- **First minutes:** The board first listens to a local mobile phone mast to measure and correct its tiny crystal clock error (`CLOCK_PPM`). Near a strong mast that takes about a minute. Where none can be read, it took 6 minutes on a Raspberry Pi 5, and on older ones it should take a quarter of an hour to over half an hour. While it calibrates, no satellites appear yet. That is normal. If it finds no mast, the next start begins with satellites at once and searches in between.
- **After 5 to 15 minutes:** Scanning rounds begin (each round takes less than a minute). You should see live spectrum lines, Bluetooth counts, and local UK LTE/5G phone masts appearing. In the UK, a local ground mast can sometimes sit on `1807.6 MHz` without decoding a satellite name; the software checks Doppler frequency drift to tell moving satellites apart from fixed masts.
- **After an hour (and overnight):** As Starlink Direct to Cell satellites pass over your window, decoded UK satellite frames show up (`234-02` / `234-42` for O2 Satellite, and `STARLINK-n` once Doppler drift and sky checks pass). Let a new station run for a few hours or overnight before judging your window spot.
- **Watch the temperature of the chip,** on the page under **Station**, *All values*: If the page says `Too warm, so it rests`, the board has **paused listening** because the chip got warm (default limit `65 °C` on an ESP32-C6, `68 °C` on an ESP32-S3; the firmware stops a recording at `73 °C`). Give the board a little open airflow or shade out of direct sun, and it resumes automatically as soon as it cools below the limit (or raise `MAX_DIE_C` in `.env`).

---

## 7. If you see nothing: three things to check first

If after an hour you see almost no local masts and no satellites, stop the observatory with **Ctrl + C** and check these three things in order:

### A. Test your antenna and U.FL plug
Run the built-in antenna check (for the US, leave off `--region EU`):

```bash
.venv/bin/python3 scripts/antenna_check.py /dev/ttyACM0 --region EU
```

Leave the antenna plugged in. Press **Enter** four times, then type **`q`** and press **Enter**. The script flips the board's internal antenna switch ON and OFF and compares signal levels.
- **`PASS: signals follow the switch`:** your U.FL plug and antenna are receiving.
- **Almost no change between ON and OFF:** unplug USB, check that the U.FL plug is clicked flat onto the socket, confirm `ANTENNA=1` is in `.env`, and check that your antenna lists the 1800 MHz band (such as a wideband LTE or quad-band 850/900/1800/1900/2100 MHz sticker, not 2.4 GHz only).

### B. Modern double glazing
Many modern UK double-glazed windows have an invisible thin metal (Low-E) heat coating that heavily blocks 1.8 GHz radio signals. Try cracking the window open a few centimetres, moving to an older uncoated pane, or testing briefly outside the frame to see if tower and satellite counts jump.

### C. Direct sunlight and chip temperature
Check **Chip temperature** on the page, under **Station** and *All values*. At **65 °C**, an ESP32-C6 automatically pauses listening (the page says `Too warm, so it rests`) until it cools down (the firmware itself stops a recording at 73 °C), which can make a sunny window or warm enclosure hear much less during the day than at night. Keep the XIAO board shaded out of direct sun (the flat antenna can sit on the glass while the board tucks behind the frame).

For any other error message, see [If something goes wrong](../firmware/README.md#if-something-goes-wrong) or [open an issue](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose).

---

## 8. Leave it running 24/7 as a service (Raspberry Pi / Linux)

Once you have seen the station working in your browser, you can turn it into a background service that starts automatically when the Raspberry Pi boots and keeps running after you close the terminal.

First, if the observatory is still running in your terminal, press **Ctrl + C** to stop it. To keep the page private on the Pi itself, run one command:

```bash
scripts/install-service.sh --host 127.0.0.1
```

`--host 127.0.0.1` keeps the page on the Pi itself even if you set `OBSERVATORY_HOST=0.0.0.0` in `.env` during Step 5 (use `ssh -L 8080:127.0.0.1:8080 USER@ADDRESS` from your laptop to view it privately). Without `--host`, the service uses whatever `OBSERVATORY_HOST` address is in `.env`. Or, to reach the page directly from a phone or laptop on **trusted home Wi-Fi only**:

```bash
scripts/install-service.sh --host 0.0.0.0
```

**Privacy note for `--host 0.0.0.0`:** the page has **no login** and exposes your configured `LAT` and `LON` antenna location (including via `/api/state`) to anyone who can reach it. Use `--host 0.0.0.0` only on a trusted home network and never expose port 8080 to the internet (do not port-forward it on your router). Opening the page on your home Wi-Fi does not enable public ListenToSpace sharing, which is off by default unless you explicitly turn it on.

Useful single commands afterwards:

Check that the service is running:
```bash
sudo systemctl status space-observatory
```

Watch live messages (press **Ctrl + C** to stop watching; the station keeps running):
```bash
journalctl -u space-observatory -f
```

Update to the newest version later (keeps your `.env`, `data/`, and board firmware untouched):
```bash
scripts/update.sh
```

**Back to an older version,** should the new one give you trouble. `v1.6.23` stands for the version that you had. Your `.env` and `data/` stay, and the older version goes on with them:
```bash
git checkout v1.6.23
```

Now `git` shows a long note about a "detached HEAD". That is as it should be. Then:
```bash
scripts/update.sh --no-pull
```
If the page does not come back, the older version has found settings in `.env` that only the newer one knows. `journalctl -u space-observatory -n 5` names them after `unknown setting`. Delete the lines with these names, and the service starts again by itself within seconds.

To the newest version again, whenever you like: `git checkout main`, then `scripts/update.sh`.

---

## 9. Public sharing is off by default

By default, **nothing is shared publicly**: your page stays on your own computer and `SHARE_LISTENTOSPACE_PUBLIC=` stays blank in `.env`.

If you choose to opt in later (`--share-listentospace-public`, see [docs/JOIN_LISTENTOSPACE.md](JOIN_LISTENTOSPACE.md)), the station only sends counts (the site shows them rounded) and satellite names that pass every orbit, Doppler-drift, and multi-satellite sky check (`doppler_consistent`), holding back doubtful names automatically. Satellite naming on `1807.6 MHz` in the UK has been verified by one independent station so far ([#8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8)), so check **Names that fit the sky** first if you turn sharing on, on the page under **Station** and *All values*.

Once your station has run for a few hours, we would love to hear how it went (even if you heard nothing yet) on [UK issue #8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8). Just remember **never to share your `.env` file or `data/` folder**, as they contain your location.
