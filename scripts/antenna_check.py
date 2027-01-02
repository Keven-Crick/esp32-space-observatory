#!/usr/bin/env python3
"""antenna_check.py [PORT] [--region US|EU|APAC|AU|BR]: does the antenna on the U.FL connector of a XIAO ESP32-C6 really receive? Runs with the observatory firmware.

Each time you press Enter the firmware's antenna switch flips between ON (ANT 1, the U.FL connector) and OFF (ANT 2, switch released), and the script
measures Wi-Fi and the cellular bands of the region (default US; the same names as REGION of the observatory, but .env is not read). Leave the antenna plugged in: the switch does the swapping. Signals from outside must rise with ON and fall with OFF.
    Enter  flip the switch and measure        b  measure the small antenna on the board (ANT 0)        q  finish and show the result
Only for boards with an antenna switch, so not for the ESP32-S3. Default port: /dev/ttyACM0. Needs pyserial. Receive only. At the end the switch is back on the board antenna, as after power-up.
Levels are dB on the receiver's own scale, not dBm. The 3 dB and 1.5 dB limits are rules of thumb, not measured ones.
Exit code: 0 the antenna works, 1 it does not or is not clear, 2 no usable board.
Reads the panorama format of firmware/p3a_ext.h; bands and gains are those of decoders/bands.py by Keven Crick (GPL-3.0). SPDX-License-Identifier: GPL-3.0-only"""
import argparse, re, struct, sys, time, zlib
from math import log10

HEAD = struct.Struct("<IIIHHHHhhBBBB"); BIN = 40 / 512      # MHz per bin at 40 MS/s
# name, tuning to set the gain at, gain, first LO kHz, step kHz, tunings, sweeps, first MHz, last MHz
WIFI = ("Wi-Fi / Bluetooth", 2440, 40, 2402000, 2000, 41, 6, 2400, 2484)
B3 = ("Cellular 1.8 GHz", 1842, 75, 1800000, 4000, 22, 2, 1805, 1880)
B1 = ("Cellular 2.1 GHz", 2140, 75, 2106000, 4000, 18, 2, 2110, 2170)
B7 = ("Cellular 2.6 GHz", 2655, 70, 2616000, 4000, 20, 2, 2620, 2690)
B40 = ("Cellular 2.3 GHz", 2350, 65, 2296000, 4000, 28, 2, 2300, 2400)
REGIONS = dict(US=(WIFI, ("Cellular 1.9 GHz", 1960, 75, 1924000, 4000, 19, 2, 1930, 1990), ("Cellular 2.1 GHz", 2145, 75, 2106000, 4000, 20, 2, 2110, 2180)),
               EU=(WIFI, B3, B1, B7), AU=(WIFI, B3, B1, B7), BR=(WIFI, B3, B1, B40, B7),
               APAC=(WIFI, B3, B1, B40, ("Cellular 2.5 GHz", 2590, 70, 2496000, 4000, 49, 2, 2496, 2690)))      # their gains have not been tried on the air
ANT = {"ON": 1, "OFF": 2, "BOARD": 0}; CLEAR, WEAK = 3.0, 1.5
USE = [(i, -(i if i < 256 else i - 512) * BIN) for i in range(512)]; USE = [(i, d) for i, d in USE if 0.45 < abs(d) < 17]
LIN = [10 ** (c / 20) for c in range(256)]                  # code (half decibels) -> power
db = lambda p: 10 * log10(p)


class Stop(Exception): pass


class Board:
    def __init__(self, port):
        from serial import Serial
        p = Serial(); p.port, p.baudrate, p.timeout, p.rts, p.exclusive = port, 921600, 0.1, False, True
        if sys.platform != "win32": p.inter_byte_timeout = 0.05          # leaves the port as it was, for Chrome: see Board in observatory/receiver.py
        p.open()
        try: p.dtr = False
        except OSError: pass
        self.p = p; time.sleep(0.5)

    def ask(self, cmd, want, timeout=3.0):
        self.p.reset_input_buffer(); self.p.write(cmd.encode() + b"\n"); buf = b""; end = time.time() + timeout
        while time.time() < end:
            buf += self.p.read(max(1, self.p.in_waiting)); *lines, buf = buf.split(b"\n")
            for l in lines:
                l = l.decode("latin1").strip()
                if l.startswith((want, "ERR")): return l
        return ""

    def must(self, cmd):
        r = self.ask(cmd, "OK")
        if not r.startswith("OK"): raise Stop("%s: %s" % (cmd, r or "no answer"))

    def sweep(self, lo, step, count):
        """one panorama -> [(LO in MHz, 512 codes)]"""
        self.p.reset_input_buffer(); self.p.write(b"PN %d %d %d 512 16 1 300 0\n" % (lo, step, count)); b = b""; end = time.time() + 12; i = -1
        while i < 0 or b.find(b"\n", i + 1) < 0:
            b += self.p.read(max(1, self.p.in_waiting)); i = b.rfind(b"\nPNEND ")
            if b[:3] == b"ERR": raise Stop("panorama refused: " + b[:60].decode("latin1").strip())
            if time.time() > end: raise Stop("the panorama did not finish")
        m = re.search(rb"tones_after=(\d+)", b[i:])
        if not m or int(m[1]): raise Stop("UNPLUG THE BOARD: the firmware counted a transmit attempt")
        out, j = [], b.find(b"P3N1")
        while 0 <= j and j + HEAD.size + 516 <= len(b):
            k = j + HEAD.size + 512
            if zlib.crc32(b[j:k]) == struct.unpack_from("<I", b, k)[0]: out.append((HEAD.unpack_from(b, j)[1] / 1000, b[j + HEAD.size:k])); k += 4
            else: k = j + 4
            j = b.find(b"P3N1", k)
        if len(out) != count: raise Stop("panorama: only %d of %d tunings arrived" % (len(out), count))
        return out


def measure(board, state, bands):
    """-> per band, the mean power in each 1 MHz step"""
    res = []
    for name, mid, gain, lo, step, count, sweeps, a, z in bands:
        for c in ("BANDWIDTH 40", "FREQ %d" % mid, "GAIN MANUAL %d" % gain, "ANT %d" % ANT[state]): board.must(c)
        s, n = [0.0] * (z - a + 1), [0] * (z - a + 1)
        for _ in range(sweeps):
            for f, codes in board.sweep(lo, step, count):
                for i, d in USE:
                    k = round(f + d - a)
                    if 0 <= k < len(s): s[k] += LIN[codes[i]]; n[k] += 1
        res.append([x / max(1, y) for x, y in zip(s, n)])
    return res


def mean(L): return [sum(x) / len(L) for x in zip(*L)]


def compare(on, off):
    """rounds of one band -> (MHz index, dB) where ON stands out most over OFF"""
    d = [db(x) - db(y) for x, y in zip(mean(on), mean(off))]; k = max(range(len(d)), key=d.__getitem__); return k, d[k]


def line(name, x): return "  %-18s %s %5.1f dB" % (name, ("#" * max(0, min(30, round(x)))).ljust(30, "."), x)


def verdict(R, bands):
    """-> text lines and whether the antenna works"""
    if not R["ON"] or not R["OFF"]: return ["Not enough readings: it needs at least one with ON and one with OFF."], False
    out, good, weak = ["", "Strongest rise of ON over OFF, %d + %d readings:" % (len(R["ON"]), len(R["OFF"]))], 0, 0
    for b, B in enumerate(bands):
        on, off = [r[b] for r in R["ON"]], [r[b] for r in R["OFF"]]; k, x = compare(on, off)
        steady = min(r[k] for r in on) > max(r[k] for r in off)                     # every ON reading above every OFF reading, at the same frequency
        w = "clear" if x >= CLEAR and steady else "weak" if x >= WEAK and steady else "comes and goes" if x >= WEAK else "nothing"
        good += w == "clear"; weak += w == "weak"; out.append(line(B[0], x) + "  %s, at %d MHz" % (w, B[7] + k))
        if R["BOARD"]: j, y = compare([r[b] for r in R["BOARD"]], off); out.append(line("  board antenna", y) + "  at %d MHz" % (B[7] + j))
    few = min(len(R["ON"]), len(R["OFF"])) < 2
    if good: out += ["", "PASS: signals follow the switch, so the antenna is receiving." + (" Two readings of each would make it surer." if few else "")]
    elif weak: out += ["", "UNCLEAR: only a weak change. Move the antenna to a window or nearer to a Wi-Fi router and try again."]
    else: out += ["", "FAIL: no signal follows the switch. Unplug the board, check that the U.FL plug is pressed fully home, and try again near a Wi-Fi router."]
    return out, bool(good)


def session(board, region="US"):
    bands = REGIONS[region]
    n = "SYNC %d" % (int(time.time() * 1000) % 10 ** 9); board.p.write(b"\n")
    if board.ask(n, n) != n and board.ask(n, n) != n: raise Stop("the board does not answer")
    r = board.ask("FSID", "FSID")
    if "has_rf_switch=0" in r: raise Stop("this board has no antenna switch, so this test cannot work. Watch the Spectrum panel of the observatory instead while you cover or move the antenna")
    if "chip=esp32c6" not in r: raise Stop("this is not the observatory firmware on an ESP32-C6 (%s)" % (r or "no answer"))
    R = {s: [] for s in ANT}; state = "OFF"
    print("Region %s: %s.%s" % (region, ", ".join(B[0] for B in bands), " Elsewhere? --region EU, APAC, AU or BR" if region == "US" else ""))
    print("Leave the antenna plugged in. Enter: flip the switch and measure.  b: board antenna.  q: finish.\nFlip it at least four times, so that there are two readings of each.\n")
    while True:
        try: k = input("[next: %s] > " % ("ON" if state == "OFF" else "OFF")).strip().lower()
        except (EOFError, KeyboardInterrupt): print(); break
        if k == "q": break
        if k not in ("", "b"): print("Enter, b or q"); continue
        if k == "b": s = "BOARD"
        else: s = state = "ON" if state == "OFF" else "OFF"
        print("antenna %s, measuring..." % s, flush=True); R[s].append(measure(board, s, bands)); ref = R["OFF"]
        if s != "OFF" and ref:
            for b, B in enumerate(bands): print(line(B[0], compare([R[s][-1][b]], [r[b] for r in ref])[1]) + " over OFF")
        elif s == "OFF" and R["ON"]:
            for b, B in enumerate(bands): print(line(B[0], compare([R["ON"][-1][b]], [R[s][-1][b]])[1]) + " lost against the last ON")
        else: print("  kept, there is nothing to compare it with yet")
    text, ok = verdict(R, bands); print("\n".join(text)); return 0 if ok else 1


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False); a.add_argument("port", nargs="?", default="/dev/ttyACM0")
    a.add_argument("--region", type=str.upper, choices=REGIONS, default="US", help="cellular bands to measure"); a = a.parse_args(); port = a.port
    try: board = Board(port)
    except ImportError: print("pyserial is missing in this Python: use .venv/bin/python3, which scripts/update.sh makes, or activate ESP-IDF first"); return 2
    except OSError as e: print("cannot open %s: %s\nIs the board plugged in, and are the browser page and server.py disconnected from it?" % (port, e)); return 2
    try: return session(board, a.region)
    except (Stop, OSError) as e: print("STOPPED: %s" % e); return 2
    except KeyboardInterrupt: print("\nstopped"); return 1
    finally:
        try:
            if [board.ask(c, "OK") for c in ("GAIN HARDWARE", "ANT 0")][1] == "OK ANT 0": print("Antenna switch: board antenna (ANT 0), as after power-up.")
        except OSError: pass
        board.p.close()


if __name__ == "__main__": sys.exit(main())
