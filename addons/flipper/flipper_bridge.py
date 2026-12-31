#!/usr/bin/env python3
"""flipper_bridge.py: what a Flipper Zero hears below 1 GHz, as JSON lines for the page. Receive only.

  python3 addons/flipper/flipper_bridge.py | python3 observatory/addon_pipe.py flipper          then ADDONS=flipper python3 observatory/server.py

It talks to the command line that the Flipper's own firmware offers over USB; nothing is installed on it. The only lines that can leave this program are the four in ALLOWED, all of them
receive or information commands. The name and the serial number of the Flipper, and the codes of remote controls it hears, are dropped where they are read: they reach neither the output nor
the messages. When the app ListenToSpace RX (fap/) runs on the Flipper, its sweeps are read instead and no command is sent. How well this can work: README.md.
Needs pyserial. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, collections, datetime, json, os, re, signal, statistics, sys, time

# what the stock firmware tunes to, MHz. All of it lies inside the ranges where the CC1101 really receives what it is set to; outside them it may lock on a multiple
TUNES = ((300.0, 348.0), (387.0, 464.0), (779.0, 928.0))
PLAN = {"sonde": tuple(400 + i / 2 for i in range(13)),                          # weather balloons
        "cubesat": (435.0, 435.5, 436.0, 436.5, 437.0, 437.5, 437.8, 438.0),     # amateur satellites; 437.800 is the repeater of the ISS
        "ism": (315.0, 433.92, 868.35, 915.0)}                                   # sensors and remote controls
ISM = {"US": PLAN["ism"], "EU": (433.92, 868.35), "APAC": PLAN["ism"]}                # --region: in Europe these sensors are on 433.92 and 868 MHz
ALLOWED = (r"device_info", r"subghz rx_carrier (\d{9})", r"subghz rx (\d{9}) 0", r"subghz rx_raw (\d{9})")
STOP = b"\x03"                                                                   # Ctrl+C ends a receive command
# names of the stock decoders. Only these are ever repeated; the lines with key, serial number and button are not
KNOWN = ("Alutech AT-4N|Ansonic|BETT|CAME|CAME Atomo|CAME TWEE|Cham_Code|Clemsa|Dickert_MAHS|Doitrand|Dooya|Elplast|Faac SLH|Feron|GangQi|GateTX|Hay21|Hollarm|Holtek|Holtek_HT12X|Honeywell|Hormann HSM|Intertechno_V3|KIA Seed|KeeLoq|KingGates Stylo4k|"
         "Legrand|Linear|LinearDelta3|Magellan|Marantec|Marantec24|Mastercode|MegaCode|Nero Radio|Nero Sketch|Nice FLO|Nice FloR-S|Phoenix_V2|Power Smart|Princeton|Revers_RB2|Roger|SMC5326|Scher-Khan|Security+ 1.0|Security+ 2.0|Somfy Keytis|Somfy Telis|Star Line|iDo 117/111").split("|")


class Refused(ValueError): pass
class Busy(RuntimeError): pass


def tunes(mhz): return any(a <= mhz <= b for a, b in TUNES)


def gate(line):
    """-> the bytes to send. Everything that is not a known receive command is refused, whoever asks"""
    m = next((m for m in (re.fullmatch(p, line, re.A) for p in ALLOWED) if m), None) if isinstance(line, str) else None
    if not m: raise Refused("not a receive command")
    if m.groups() and not tunes(int(m[1]) / 1e6): raise Refused("%s MHz is outside the receiver's range" % (int(m[1]) / 1e6))
    return line.encode() + b"\r"


# ---------- the Flipper ----------
def is_flipper(p): return p.vid == 0x0483 and p.pid == 0x5740 and ((p.serial_number or "").lower().startswith("flip_") or "flipper" in (p.manufacturer or "").lower())
def masked(path): return re.sub(r"(?i)(flip_)\w+", r"\1***", path)              # on a Mac the name of the port contains the name of the Flipper


def ports():
    from serial.tools import list_ports
    return sorted(p.device for p in list_ports.comports() if is_flipper(p) and not p.device.startswith("/dev/tty.usb"))      # a Mac shows every port twice


def choose(want, again=False):
    """--port: a path, a number of --list-ports, or nothing -> path"""
    if want and not want.isdigit(): return want
    L = ports()
    if again and not L: raise Busy("waiting for the Flipper")
    if want and 0 < int(want) <= len(L): return L[int(want) - 1]
    if want or not L: raise SystemExit("No such Flipper." if want else "No Flipper Zero found. Is the cable a data cable, and the Flipper unlocked? See also --list-ports.")
    if len(L) > 1: raise SystemExit("%d Flippers found. Choose one: --list-ports, then --port NUMBER" % len(L))
    return L[0]


class Flipper:
    """one session on the USB command line. s.app is True when the app sends sweeps instead"""
    def __init__(s, port):
        import serial
        s.p = serial.Serial(port, 230400, timeout=.05, write_timeout=5, exclusive=True, inter_byte_timeout=None if sys.platform == "win32" else .05)      # the last one leaves the port as it was, for a browser: see Board in observatory/receiver.py
        s.b = b""; s.app = False; s.levels = True; s.firmware = "unknown"
        try:
            for wait in (4, 4):                                                  # the second try ends a command that an interrupted program has left running
                s.read(lambda b: b.rstrip(b" ").endswith(b">:") or b'{"lts":' in b, wait)
                if b'{"lts":' in s.b: s.app = True; return
                if s.b.rstrip(b" ").endswith(b">:"): break
                s.p.write(STOP)
            else: raise Busy("the command line does not answer")
            t = s.ask("device_info", lambda b: False, 5); D = dict(re.findall(r"^(firmware_version|hardware_model)\s*: (.+?)\s*$", t, re.M))      # the other lines hold the name and the serial number
            if "Flipper" not in D.get("hardware_model", ""): raise Busy("this is not a Flipper Zero")
            s.firmware = re.sub(r"[^\w.+-]", "", D.get("firmware_version", ""), flags=re.A)[:20] or "unknown"
        except BaseException: s.p.close(); raise

    def read(s, done, seconds):
        """reads into s.b until done(s.b) or the time is over"""
        end = time.monotonic() + seconds
        while not done(s.b) and time.monotonic() < end: s.b += s.p.read(s.p.in_waiting or 1)

    def ask(s, line, enough, seconds):
        """one command -> its output. Ends by itself, or with Ctrl+C when enough(output) or the time is over"""
        q = gate(line)
        while s.p.in_waiting: s.p.read(s.p.in_waiting)
        s.b = b""; s.p.write(q); body = lambda b: b.partition(q[:-1])[2]; over = lambda b: body(b).endswith(b"\r\n>: ")
        s.read(lambda b: over(b) or enough(body(b)), seconds)
        if not over(s.b):
            s.p.write(STOP); s.read(over, 5)
            if not over(s.b): raise Busy("a command does not end")
        t = body(s.b)[:-5].decode("latin1")
        if "application is open" in t: raise Busy("an app is open on the Flipper. Close it, or start ListenToSpace RX")
        if "could not find command" in t or "failed to load" in t: raise Busy("the Flipper does not know its subghz command. Is the SD card in, and the firmware installed completely?")
        return t

    def level(s, mhz, n):
        """-> n levels in dBm, a quarter of a second apart; None when the firmware offers no levels, because its setting Debug is off"""
        t = s.ask("subghz rx_carrier %d" % round(mhz * 1e6), lambda b: len(re.findall(rb"RSSI: *-?[\d.]+ *dbm", b)) >= n, .25 * n + 2); V = [float(v) for v in re.findall(r"RSSI: *(-?\d+(?:\.\d+)?) *dbm", t)]
        if "Usage:" in t: s.levels = False; return None
        if not V: raise Busy("no level was read")
        return V[:n]

    def packets(s, mhz, seconds):
        """-> how often each known kind of remote control or sensor was decoded. Codes stay here"""
        t = s.ask("subghz rx %d 0" % round(mhz * 1e6), lambda b: False, seconds); C = collections.Counter(m for m in re.findall(r"^(.+?)(?: -)? \d+ ?(?:b|bit)?\s*$", t, re.M) if m in KNOWN)
        m = re.search(r"Packets received (\d+)", t); other = (int(m[1]) if m else 0) - sum(C.values())
        if other > 0: C["other kinds"] = other
        return C

    def edges(s, mhz, seconds):
        """-> how often per second the on/off receiver changed its mind. Noise does that as well"""
        return len(re.findall(r"[+-]\d+ ", s.ask("subghz rx_raw %d" % round(mhz * 1e6), lambda b: False, seconds))) / seconds

    def sweeps(s, seconds=5):
        """app: -> (band, {MHz: dBm}, width of the filter in kHz) of the next good line, or None"""
        s.read(lambda b: b.count(b"\n") >= 1, seconds); line, _, s.b = s.b.partition(b"\n")
        try:
            r = json.loads(line[line.index(b'{"lts":'):]); V = r["half_dbm"]; F = [(r["start_khz"] + i * r["step_khz"]) / 1000 for i in range(len(V))]
            if r["lts"] == 1 and re.fullmatch(r"[a-z0-9]{1,12}", r["band"]) and 4 < len(V) <= 256 and r["step_khz"] > 0 and tunes(F[0]) and tunes(F[-1]) and all(type(v) is int and -300 <= v <= 40 for v in V): return r["band"], dict(zip(F, (v / 2 for v in V))), int(r["bw_khz"])
        except (ValueError, KeyError, TypeError): pass
        return None

    def close(s):
        try: s.app or s.p.write(STOP)
        except OSError: pass
        s.p.close()


# ---------- what it means ----------
def event(title, detail, mhz=None, value=None, tier=None):
    """value and tier also bring the line into the pictures for photo frames"""
    r = dict(ts_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), title=title, detail=detail, freq_mhz=mhz, value=value, tier=tier); return {k: v for k, v in r.items() if v is not None}


class Scan:
    """neighbouring channels, compared with each other. A line stands more than `over` dB above the median of the sweep, twice in a row"""
    NOTE = {"sonde": "A weather balloon is one possible source", "cubesat": "Compare with a pass prediction. A satellite is gone after some minutes; what stays is local"}

    def __init__(s, band, over, every): s.band, s.over, s.every, s.n, s.told, s.lines, s.before = band, over, every, 0, -1e9, [], []

    def add(s, L, how):
        """L: {MHz: dBm} -> events"""
        now = time.monotonic(); F = sorted(L); floor = statistics.median(L.values()); out = []; s.n += 1; high = max(F, key=L.get); near = lambda a, b: abs(a - b) <= 1.5 * (F[1] - F[0])
        P = [f for f in F if L[f] >= floor + s.over and L[f] == max(L[g] for g in F if near(f, g))]
        for f in P:
            q = next((q for q in s.lines if q["seen"] < s.n and near(q["f"], f)), None)
            if q is None:
                if not any(near(f, g) for g in s.before) or any(near(q["f"], f) for q in s.lines): continue
                q = dict(old=s.n <= 3, told=-1e9); s.lines.append(q)
            q.update(f=f, seen=s.n)                                              # a line may drift: local ones do
            if now - q["told"] >= s.every: q["told"] = now; out.append(event("Carrier near %.3f MHz" % f, "%.0f dB above the band, %s. %s. Not decoded" % (L[f] - floor, how, "There since the start, so probably local" if q["old"] else s.NOTE.get(s.band, "Source unknown")), f, "+%.0f dB" % (L[f] - floor), "carrier"))
        for q in [q for q in s.lines if s.n - q["seen"] >= 3]: s.lines.remove(q); out.append(event("Carrier gone", "nothing above the band here in three sweeps", q["f"]))
        s.before = P
        if now - s.told >= s.every: s.told = now; out.append(event("Sub-GHz floor %.0f-%.0f MHz" % (F[0], F[-1]), "median of %d channels; highest %.1f dBm at %.3f MHz; %s" % (len(F), L[high], high, how), None, "%.0f dBm" % floor))
        return out


class Spots:
    """single channels far apart: each is compared with its own past"""
    def __init__(s, over, every): s.over, s.every, s.past, s.told = over, every, collections.defaultdict(lambda: collections.deque(maxlen=60)), {}

    def add(s, f, V, how):
        P = s.past[f]; out = []; floor = statistics.median(P) if len(P) >= 4 else None; P.extend(V); now = time.monotonic()
        if floor is not None and max(V) >= floor + s.over: out.append(event("Signal at %.3f MHz" % f, "%.0f dB above the usual level here, %s. Not decoded" % (max(V) - floor, how), f, "+%.0f dB" % (max(V) - floor), "carrier"))
        if now - s.told.get(f, -1e9) >= s.every: s.told[f] = now; out.append(event("Sub-GHz level %.3f MHz" % f, "median of %d readings; highest %.1f dBm; %s" % (len(P), max(V), how), f, "%.0f dBm" % statistics.median(P)))
        return out


OOK = "on/off-keying mode, 650 kHz filter: compare, do not take as calibrated dBm"


def app_rounds(f, A, say):
    """the app does the tuning, this only listens"""
    S, n, quiet = {}, 0, 0
    while not A.rounds or n < A.rounds:
        r = f.sweeps(); quiet = 0 if r else quiet + 1
        if quiet >= 3: raise Busy("the app has stopped")
        if r: n += 1; band, L, bw = r; [say(e) for e in S.setdefault(band, Scan(band, A.threshold, A.every)).add(L, "FSK mode, %d kHz filter" % bw)]


def rounds(f, A, say):
    S = {b: Scan(b, A.threshold, A.every) for b in A.band_plan}; spots = Spots(A.threshold, A.every); n = 0; told = {}
    while not A.rounds or n < A.rounds:
        n += 1
        for b in A.band_plan:
            L = {}
            for mhz in A.plan[b]:
                V = f.level(mhz, A.readings) if f.levels else None
                if b == "ism":
                    if V: [say(e) for e in spots.add(mhz, V, OOK)]
                    for name, k in f.packets(mhz, A.dwell).items() if A.dwell else (): say(event("%s, %.2f MHz" % (name, mhz), "decoded %d times in %g s by the Flipper. Codes are not passed on" % (k, A.dwell), mhz, "%d pkt" % k, "decoded"))
                elif V: L[mhz] = max(V)
                elif not f.levels: L[mhz] = f.edges(mhz, 1)
            if L and f.levels: [say(e) for e in S[b].add(L, OOK)]
            elif L and time.monotonic() - told.get(b, -1e9) >= A.every: told[b] = time.monotonic(); say(event("Raw edges %.0f-%.0f MHz" % (min(L), max(L)), "median %.0f per second, highest %.0f at %.3f MHz. This is no level and no detection: switch on Debug in the settings of the Flipper for levels" % (statistics.median(L.values()), max(L.values()), max(L, key=L.get))))


def dry(A):
    """what would be sent; no port is opened"""
    print("device_info")
    for b in A.band_plan:
        for mhz in A.plan[b]:
            for l in ["subghz rx_carrier %d" % round(mhz * 1e6)] + ["subghz rx %d 0" % round(mhz * 1e6)] * (b == "ism" and A.dwell > 0): print(gate(l).decode().strip())
    return 0


def main(argv=None):
    a = argparse.ArgumentParser(description="A Flipper Zero as a receive-only add-on: levels and packets below 1 GHz, as JSON lines.", epilog="Usual: flipper_bridge.py | python3 observatory/addon_pipe.py flipper")
    a.add_argument("--band-plan", default="sonde,cubesat,ism", help="one or more of sonde, cubesat, ism, with commas; default all"); a.add_argument("--region", type=str.upper, choices=list(ISM), default="US", help="EU: ism is 433.92 and 868.35 MHz only; default US, all four channels. The app on the Flipper has its own list"); a.add_argument("--port", help="path, or a number of --list-ports; default: the only Flipper there is"); a.add_argument("--list-ports", action="store_true", help="show the Flippers, without their names")
    a.add_argument("--dry-run", action="store_true", help="print every command of one round and send nothing"); a.add_argument("--every", type=float, default=60, metavar="S", help="repeat floors and standing carriers every S seconds; default 60"); a.add_argument("--threshold", type=float, default=8, metavar="DB", help="default 8")
    a.add_argument("--readings", type=int, default=2, metavar="N", help="levels per channel, 1/4 s each; default 2"); a.add_argument("--dwell", type=float, default=5, metavar="S", help="ism: seconds of listening for packets on each channel, 0 = none; default 5"); a.add_argument("--rounds", type=int, default=0, metavar="N", help="stop after N rounds; default 0 = never")
    A = a.parse_args(argv); A.band_plan = list(dict.fromkeys(A.band_plan.split(","))); A.plan = {**PLAN, "ism": ISM[A.region]}
    if set(A.band_plan) - set(PLAN): a.error("--band-plan: " + ", ".join(PLAN))
    if A.readings < 1 or not 3 <= A.threshold <= 60 or not 0 <= A.dwell <= 600 or A.every < 0 or A.rounds < 0: a.error("a number is out of range")
    if A.dry_run: return dry(A)
    try: import serial                                                           # noqa: F401
    except ImportError: raise SystemExit("pyserial is missing: pip install pyserial") from None
    if A.list_ports:
        for i, p in enumerate(ports(), 1): print("%d  %s  Flipper Zero" % (i, masked(p)))
        return 0

    def say(r): print(json.dumps(r), flush=True)
    note = lambda t: print("flipper_bridge: " + t, file=sys.stderr, flush=True)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt())); f = None; again = False
    while True:
        try:
            f = Flipper(choose(A.port, again)); again = True; note("connected, " + ("the app sends sweeps" if f.app else "firmware " + f.firmware)); f.app or f.level(A.plan[A.band_plan[0]][0], 1)
            f.levels or note("the firmware shows levels only with Settings > System > Debug switched on. Without it: packets and raw edges"); (app_rounds if f.app else rounds)(f, A, say); return 0
        except BrokenPipeError: os.dup2(os.open(os.devnull, os.O_WRONLY), 1); return 0       # the program behind the pipe has ended
        except KeyboardInterrupt: return 0
        except (OSError, Busy) as e:                                             # the text of a serial error holds the name of the port, so it is not shown
            note(str(e) if isinstance(e, Busy) else "no access to the port. Is qFlipper, a browser tab or another program using it?")
            if A.rounds: return 1
        finally:
            if f: f.close(); f = None
        try: time.sleep(5)
        except KeyboardInterrupt: return 0


if __name__ == "__main__": sys.exit(main())
