# Listen with SDR++, on an ESP32-S3

**First, what it is not for: the satellites of this project.** The bridge between board and program tunes only from 2204 to 2804 MHz, and over the US the satellites send at 1992.5 MHz. Where satellites are in range, as in Australia or with SiriusXM, their signal is 7 to 20 times as wide as the window of SDR++, so there is nothing to listen to. The phone masts at 1.9 and 2.1 GHz are out of range, too. What you find between 2204 and 2804 MHz is Wi-Fi, Bluetooth and the 13 cm band of radio amateurs, for example.

**What it does:** the observatory takes 47 short recordings per second. That is right for satellites, but nobody can listen to it. Here the board receives without a break instead. [SDR++](https://www.sdrpp.org/) shows a window of 250 kHz, and you can listen to what is in it. The board still only receives.

**You need**
- **An ESP32-S3,** plugged in at the socket marked `USB`. An ESP32-C6 does not have the command, and it does not work at a socket marked `COM` or `UART`.
- **The firmware of v1.7.1** ([flash it](../README.md#2-flash-it-at-0x0)). With that of v1.7.0 samples were lost on our PC at [every rate of the bridge](#which-rates-arrive-whole).
- **Linux** with Python 3 and `git`. On Ubuntu and Debian: `sudo apt install python3-venv git`. We have not tried it on Windows or a Mac. For both, the author of the bridge offers [ready-made programs](https://github.com/z2labs/esp-sdr-bridge/releases/latest), and his own test of 87 minutes ran on a Windows PC, with firmware of his own.
- **A pause of your station.** The board can do one or the other.

**Thanks to Zoltan Doczi of [z2labs](https://www.z2labs.io).** He wrote both parts that make this possible, and both are GPL-3.0: the stream in the board, which is the command `IQS` in [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by ESPARGOS, and the [bridge to SDR++](https://github.com/z2labs/esp-sdr-bridge), which we use unchanged. From us come smaller USB packets, so that it also works on a PC with an AMD USB controller, an answer at once after a long stream, and a stop when the chip gets too hot.

## Once: install two programs
1. **The bridge:**
   ```bash
   python3 -m venv ~/esp-sdr-bridge
   ~/esp-sdr-bridge/bin/pip install "git+https://github.com/z2labs/esp-sdr-bridge"
   ```
   This installs the newest version. We have tried that of 2 October 2026 (`7da8aea`).
2. **SDR++,** from its [release page](https://github.com/AlexandreRouma/SDRPlusPlus/releases/tag/nightly). For Ubuntu 26.04 that is `sdrpp_ubuntu_resolute_amd64.deb`, for 24.04 the one with `noble`, and for 22.04 the one with `jammy`. We have tried the first one. In the folder with the download:
   ```bash
   sudo apt install ./sdrpp_ubuntu_resolute_amd64.deb
   ```

## Listen
1. **Pause the station.** Press *Pause* on its page, under **Station**, and wait until it says "The serial port is free for other programs".
2. **Start the bridge,** and leave its window open. Put your own port in place of `/dev/ttyACM0`:
   ```bash
   ~/esp-sdr-bridge/bin/esp-sdr-bridge --port /dev/ttyACM0 --spyserver 127.0.0.1:5555 --rtltcp 127.0.0.1:1234
   ```
   **Keep both addresses.** Without them, every device in your network can connect to the bridge.
3. **Connect SDR++.** At the top left, under **Source**, choose *SpyServer*. `localhost` and `5555` are there already. Press *Connect*. The status says `Connected (RTL-SDR)`, because the bridge says that it is such a stick.
4. **Tune.** In the big frequency at the top, point at the digit just before the first dot. At the first start that is the last of three grey zeros. Then type `2255960000`.
5. **Press the play button** at the top left.
6. **Turn the gain up.** It is the slider below *Sample bit depth*, and it starts at 0. Take about 64.

**Now a yellow line stands at 2256 MHz, and for that you need no antenna:** it comes from the crystal of the board itself, and both of our ESP32-S3 boards have it. So you see at once that everything works.

![SDR++ at the first start: spectrum and waterfall around 2256 MHz, with the yellow line of the board's own crystal](sdrpp-first-start.png)

### Hear it
1. Under **Radio** choose *CW*.
2. Click on the yellow line.
3. Push the *Zoom* slider at the right all the way up. The line is a broad yellow stripe now, a little beside the grey area.
4. **Click once more, on the middle of the stripe.** Now you hear a steady tone of 800 Hz. More than 100 Hz beside the line there is only noise, so this second click matters.

![The same line with the zoom all the way up: a broad yellow stripe in the middle of the grey area](sdrpp-tone.png)

### See something from outside
Push *Zoom* down again, and tune to `2437000000`, the middle of Wi-Fi channel 6. The bright stripes across the picture are the Wi-Fi around you.

![Wi-Fi channel 6 in SDR++: bright stripes across the whole waterfall](sdrpp-wifi.png)

**If you type a frequency below 2204 MHz,** the bridge stays at 2204 MHz. Only its window says so: `[dev] tune 2204.000 MHz`.

## Back to your station
1. In SDR++ press stop, then *Disconnect*.
2. End the bridge with Ctrl+C in its window. It prints a few lines that end with `KeyboardInterrupt`. That is normal.
3. Press *Resume* on the page of the station.

It does no harm if one of the programs was killed in the middle. The board answers at once, and the station tunes it right again.

## Other programs
In SDR++ you can also choose *RTL-TCP* as the source, with `localhost` and `1234`. **Change the rate from 2.4 MHz to 250 kHz,** the only one in that list that the board can send. Then press play and turn up the gain. Programs for RTL-SDR sticks that speak `rtl_tcp` use the same address. We have tried it with SDR++ only.

## Which rates arrive whole
One minute each, from one XIAO ESP32-S3 to one PC with an AMD 500 series USB controller. The bridge offers these three:

| Samples per second | v1.7.0 | v1.7.1 |
|---|---|---|
| 250,000, which SDR++ takes | half is lost | **whole,** also in 10 minutes |
| 125,000 | half is lost | **whole** |
| 62,500 | 1.2 % is lost | **whole** |

Other computers have not been measured. You notice a loss in the window of the bridge: it writes lines that begin with `[dev] gap`.

**If the computer is very busy,** something can still be lost: the board bridges about 30 ms. With SDR++ there was one hole of 4 ms in about 15 minutes, while the PC was overloaded with other work.

## Good to know
- **Frequencies are up to 1 kHz off,** because the bridge tunes in whole kHz and the chip in steps of 458 Hz. For signals from outside, the error of the crystal comes on top: 10 ppm are 24 kHz at 2.4 GHz.
- **In the middle of the window there is a weak hump that flickers.** It comes from the Wi-Fi around you. So tune a little beside what you want to hear.
- **Wi-Fi also makes a steady tone waver:** about ten times a second it gets weaker for about 2 ms.
- **Strong signals show up again elsewhere:** 8 MHz away, 37 dB weaker, and 16 MHz away, 25 to 36 dB weaker. Near 2200 MHz a strong one also has faint lines beside it, every 1.3 kHz and 45 dB weaker. Those come from the stream itself.
- **The chip gets warm,** 53 to 58 °C after 10 minutes on a desk. At 73 °C it ends the stream by itself.

## Not tried yet
SDR++ with other boards than our XIAO ESP32-S3, or behind a USB hub. Windows and macOS. GQRX, SDR# and GNU Radio. Other USB controllers. Any station from outside other than Wi-Fi. A loudspeaker: we have recorded the tone in SDR++ and measured it. If you try one of these, [please tell us](https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose).

**The stream itself has also run on a second ESP32-S3 behind a USB hub,** for a minute and into our own test program: 15,000,151 of 15,000,151 samples arrived. The [GPS module on that board](GPS_MODULE.md) went on meanwhile, with 64 pulses and 64 seconds of text in 64 s.
