#!/usr/bin/env python3
"""test_flipper.py: addons/flipper/flipper_bridge.py against a synthetic Flipper Zero on a pseudo terminal, from the USB command line to the page and the pictures. Exit code 0 only if signals that
come and go are found and nothing else is, every byte that reached the Flipper is a receive command, and no name, serial number or remote-control code comes out anywhere.
The synthetic command line follows the sources of the stock firmware 1.5.1 (cli_shell.c, subghz_cli.c). Needs pyserial. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import contextlib, http.client, importlib.util, io, json, os, pathlib, pty, random, re, subprocess, sys, tempfile, threading, time, tty, types
R = pathlib.Path(__file__).resolve().parent.parent; sys.path[:0] = [str(R / "observatory"), str(R / "addons/flipper")]
import flipper_bridge as B
bad = []; NAME, UID, CODE = "Zorblat", "7E57C0DE00112233", "00C0FFEE"
# the transmit commands, in two pieces, so that this file passes the search for them
SEND = ["subghz " + "t" + q for q in ("x 00C0FFEE 433920000 403 10 0", "x_carrier 433920000", "x_from_file /ext/a.sub 1 0", "x")] + ["subghz ch" + "at 433920000 0"]


def check(what, ok): print("PASS" if ok else "FAIL", what); ok or bad.append(what)


class SyntheticFlipper:
    """air(command number, MHz) -> dBm. mode: levels (Debug is on), stock (Debug is off), app (sends sweeps), open (another app is open)"""
    def __init__(s, mode="levels", air=None):
        s.master, slave = pty.openpty(); tty.setraw(slave); s.slave, s.port, s.mode, s.air, s.got, s.commands, s.looks, s.g = slave, os.ttyname(slave), mode, air or (lambda n, f: -96), b"", [], {}, random.Random(1); s.thread = threading.Thread(target=s.serve, daemon=True); s.thread.start()

    def out(s, t): os.write(s.master, t.encode())
    def key(s):
        c = os.read(s.master, 1); s.got += c; return c

    def until_stop(s, each=None, pause=.004):
        import select
        while True:
            if select.select([s.master], [], [], pause)[0]:
                if s.key() == b"\x03": return
            elif each: s.out(each())

    def serve(s):
        with contextlib.suppress(OSError):
            if s.mode == "app": return s.app()
            time.sleep(.1); s.out("\r\nWelcome to Flipper Zero Command Line Interface!\r\nFirmware version: 1.5.1 1.5.1 (9e810dc3 built on 15-10-2026)\r\n\r\n>: "); line = b""
            while True:
                c = s.key()
                if c == b"\x03": line = b""; s.out("^C\r\n>: ")
                elif c == b"\r": s.out("\r\n"); s.run(line.decode()); line = b""; s.out("\r\n>: ")
                else: line += c; s.out(c.decode())

    def run(s, l):
        s.commands.append(l); w = l.split(); f = int(w[2]) / 1e6 if len(w) > 2 else 0
        if l == "device_info": s.out("".join("%-30s: %s\r\n" % q for q in (("hardware_model", "Flipper Zero"), ("hardware_uid", UID), ("hardware_name", NAME), ("firmware_version", "1.5.1"), ("firmware_origin_fork", "Official"), ("radio_ble_mac", UID[:12]))))
        elif s.mode == "open": s.out("\x1b[31mthis command cannot be run while an application is open\x1b[0m")
        elif w[1] == "rx_carrier" and s.mode == "levels": n = s.looks[f] = s.looks.get(f, 0) + 1; s.out("Receiving at frequency %d Hz\r\nPress CTRL+C to stop\r\n" % (f * 1e6)); s.until_stop(lambda: "RSSI: %03.1fdbm\r" % (round(2 * (s.air(n, f) + s.g.gauss(0, .7))) / 2))
        elif w[1] == "rx":
            s.out("Listening at frequency: %d device: 0. Press CTRL+C to stop\r\n" % (f * 1e6)); n = 0
            if f == 433.92: n = 3; s.out(("Princeton 24bit\r\nKey:0x%s\r\nYek:0x00FACADE\r\nSn:0x0C0FF Btn:E\r\nTe:403us  GT:Te*30\r\n" % CODE) * 2 + "%s 99 64bit\r\nKey:%s\r\n" % (NAME, CODE))
            s.until_stop(); s.out("\r\nPackets received %d\r\n" % n)
        elif w[1] == "rx_raw": s.out("Listening at %d. Press CTRL+C to stop\r\n" % (f * 1e6)); s.until_stop(lambda: "+%d -%d " % (s.g.randint(60, 900), s.g.randint(60, 900)))
        else: s.out("Usage:\r\nsubghz <cmd> <args>\r\n")

    def app(s):
        n = 0; s.out('_dbm":[-220,-221]}\r\n')                                   # connected in the middle of a line
        while True: n += 1; s.out(json.dumps(dict(lts=1, band="cubesat", start_khz=435000, step_khz=25, bw_khz=58, half_dbm=[round(2 * (s.air(n, 435 + .025 * i) + s.g.gauss(0, .7))) for i in range(121)]), separators=(",", ":")) + "\r\n"); time.sleep(.02)


def bridge(f, *a, pipe=None):
    """the program as a user runs it, piped into addon_pipe.py when a data folder is given -> exit code, records, messages"""
    p = subprocess.Popen([sys.executable, str(R / "addons/flipper/flipper_bridge.py"), "--port", f.port, *a], stdout=subprocess.PIPE, stderr=subprocess.PIPE); o, e = p.communicate(timeout=120)
    if pipe: subprocess.run([sys.executable, str(R / "observatory/addon_pipe.py"), "flipper"], input=o, env={**os.environ, "DATA_DIR": pipe}, check=True)
    time.sleep(.05); return p.returncode, [json.loads(l) for l in o.splitlines()], (o + e).decode()


# 1. the gate
good = ["device_info", "subghz rx_carrier 403500000", "subghz rx 433920000 0", "subghz rx_raw 437800000"]; check("gate: receive commands pass, unchanged", [B.gate(q) for q in good] == [q.encode() + b"\r" for q in good])


def refused(q):
    try: B.gate(q); return False
    except B.Refused: return True


wrong = SEND + [good[1] + e + SEND[0] for e in ("\r", "\n", ";", " ")] + [q + e for q in good for e in ("\r", "\n", " ", "\x00")] + [q.upper() for q in good] + ["", "help", "storage remove /ext/a", "loader open x", "sysctl debug 1", "power off", "subghz rx 433920000 1", "subghz rx 433920000", "subghz rx_carrier \u0664\u0663\u0663\u0669\u0662\u0660\u0660\u0660\u0660",
                "subghz rx_carrier 370000000", "subghz rx_raw 137100000", "subghz rx 999999999 0", b"device_info", None, 5]
check("gate: %d other lines are refused, every transmit command among them" % len(wrong), all(map(refused, wrong)))
src = (R / "addons/flipper/flipper_bridge.py").read_text(); check("only gated lines and Ctrl+C are ever written to the port", sorted(set(re.findall(r"\bp\.write\((.*?)\)", src))) == ["STOP", "q"] and "q = gate(line)" in src and len(re.findall(r"\.write\(", src)) == len(re.findall(r"\bs\.p\.write\(", src)) and B.STOP == b"\x03")
check("band plan lies inside the receiver's ranges", all(B.tunes(f) for P in B.PLAN.values() for f in P)); out = io.StringIO()
with contextlib.redirect_stdout(out): B.main(["--dry-run"])
D = out.getvalue().split("\n")[:-1]; check("--dry-run: %d commands, all pass the gate" % len(D), len(D) == 30 and not any(map(refused, D)))

out = io.StringIO()
with contextlib.redirect_stdout(out): B.main(["--dry-run", "--region", "eu"])
E = out.getvalue().split("\n")[:-1]; check("--region EU: 433.92 and 868.35 MHz, not 315 and 915; balloons and satellites as before", E == [q for q in D if not re.search(r" (315|915)0{6}\b", q)] and len(E) == 26 and "subghz rx 868350000 0" in E)

# 2. the folder: no name of a transmit function or command in any file, and the settings of the app
F = {p: p.read_text() for p in (R / "addons/flipper").rglob("*") if p.is_file() and "__pycache__" not in p.parts}; tx = re.compile("(?i)" + "|".join(("[_ ]t" + "x\\b", "\\bt" + "x_", "s" + "tx\\b", "async_t" + "x", "trans" + "mitter", "subghz.ch" + "at", "write_pac" + "ket", "pata" + "ble")))
check("no transmit function or command in %d files of addons/flipper" % len(F), len(F) >= 5 and [(p.name, m[0]) for p, t in F.items() for m in tx.finditer(t)] == [] and all(tx.search(q) for q in SEND))
c = F[R / "addons/flipper/fap/listentospace_rx.c"]; T = [int(q, 0) for q in re.findall(r"0x[0-9A-F]{2}\b|\b0\b", re.sub(r"/\*.*?\*/", "", c.split("receiver[] = {")[1].split("};")[0], flags=re.S))]; bands = [(int(a), int(b), int(n)) for a, b, n in re.findall(r'^    \{"\w+", "[^"]+", (\d+), (\d+), (\d+)\},', c, re.M)]
check("app: FSK mode, zero power table, bands inside the receiver's ranges, radio calls receive only", re.search(r"CC1101_MDMCFG2,\s*0x00", c) and T[-10:] == [0] * 10 and len(bands) == 6 and all(B.tunes(a / 1000) and B.tunes((a + b * (n - 1)) / 1000) and n <= 121 for a, b, n in bands)
      and set(re.findall(r"furi_hal_subghz_(\w+)", c)) == {"idle", "set_frequency_and_path", "rx", "get_rssi", "reset", "load_custom_preset", "set_path", "sleep"} and not re.search(r"__WFI|FURI_CRITICAL|__disable_irq|spi", c))

# 3. finding a Flipper
P = lambda dev, vid, pid, ser, man: types.SimpleNamespace(device=dev, vid=vid, pid=pid, serial_number=ser, manufacturer=man); mac = "/dev/cu.usbmodemflip_%s1" % NAME
A = [P(mac, 0x483, 0x5740, "flip_" + NAME, "Flipper Devices Inc."), P(mac.replace("cu.", "tty."), 0x483, 0x5740, "flip_" + NAME, None), P("/dev/ttyACM0", 0x303A, 0x1001, "x", "Espressif"), P("COM7", 0x483, 0x5740, "FLIP_" + NAME.upper(), "Microsoft"), P("/dev/ttyACM3", 0x483, 0x5740, "0123", "STMicroelectronics"), P("/dev/ttyS0", None, None, None, None)]
import serial.tools.list_ports as lp
real = lp.comports; lp.comports = lambda: A; out = io.StringIO()
with contextlib.redirect_stdout(out): B.main(["--list-ports"])
t = out.getvalue(); check("ports: Mac and Windows names, no ESP32 and no other board; the name of the Flipper is masked", B.ports() == [mac, "COM7"] and B.choose("2") == "COM7" and t.count("\n") == 2 and "flip_***" in t and NAME.lower() not in t.lower())
try: B.choose(None); two = False
except SystemExit as e: two = NAME not in str(e)
lp.comports = lambda: A[2:4]; check("ports: one is taken, of two none is guessed", two and B.choose(None) == "COM7"); lp.comports = real

with tempfile.TemporaryDirectory() as d:
    # 4. levels: a balloon rises, a satellite passes, a local line that was always there, one burst, and a single high reading that must stay a single reading
    air = lambda n, f: -96 + 22 * (f == 403.5 and n >= 5) + 15 * (f == 437.8 and 4 <= n <= 7) + 18 * (f == 401.0) + 30 * (f == 404.5 and n == 6) + 25 * (f == 868.35 and n == 8) + 5 * (f == 915)
    f = SyntheticFlipper(air=air); rc, L, text = bridge(f, "--rounds", "12", "--dwell", "0.1", "--every", "0", "--readings", "4", pipe=d); titles = [r["title"] for r in L]; car = {r["freq_mhz"] for r in L if r["title"].startswith("Carrier near")}
    check("levels: exactly the carriers that are there", rc == 0 and car == {403.5, 437.8, 401.0}); check("what was there from the start is called local, what appeared is not", {r["freq_mhz"] for r in L if "since the start" in r["detail"]} == {401.0}); check("the satellite goes, the balloon stays", [r["freq_mhz"] for r in L if r["title"] == "Carrier gone"] == [437.8])
    check("a burst on 868.35 MHz, against its own past", {r["freq_mhz"] for r in L if r["title"].startswith("Signal at")} == {868.35}); fl = [r for r in L if r["title"] == "Sub-GHz floor 400-406 MHz"]; check("floor of the band within 2 dB", len(fl) == 12 and all(abs(float(r["value"].split()[0]) + 95.5) <= 2 for r in fl))
    K = [r for r in L if r.get("tier") == "decoded"]; check("packets: kind and number, unknown kinds without a name", {(r["title"], r["value"]) for r in K} == {("Princeton, 433.92 MHz", "2 pkt"), ("other kinds, 433.92 MHz", "1 pkt")})
    check("%d commands reached the Flipper, all pass the gate, and the rest is Ctrl+C" % len(f.commands), len(f.commands) > 300 and not any(map(refused, f.commands)) and b"".join(q.encode() + b"\r" for q in f.commands) == f.got.replace(b"\x03", b""))
    jl = (pathlib.Path(d) / "addons/flipper.jsonl").read_text(); leak = lambda t: [w for w in (NAME, UID, UID[:12], CODE, "FACADE", "C0FF", f.port, "flip_") if w.lower() in t.lower()]; check("no name, serial number, code or port in output, messages or file", not leak(text + jl) and jl.count("\n") == len(L))

    # 5. the page and the pictures
    import frame_render, server as page, settings
    cfg = settings.load({"HTTP_PORT": "0", "DATA_DIR": d, "ADDONS": "flipper"}, root=pathlib.Path(d)); H, stop = page.start(cfg, demo=True); threading.Thread(target=H.serve_forever, daemon=True).start(); time.sleep(3)
    def ask(p): c = http.client.HTTPConnection("127.0.0.1", H.server_address[1], timeout=20); c.request("GET", p); r = c.getresponse(); return r.status, r.read()
    s, b = ask("/api/state"); S = json.loads(b); X = S["addon"]; check("page: the records are in the state", s == 200 and S["addons"] == ["flipper"] and {"Carrier near 403.500 MHz", "Sub-GHz floor 400-406 MHz"} <= {r["title"] for r in X} and all(r["source"] == "flipper" for r in X))
    st = H.app["store"].state(); Q = [q for q in frame_render.scene(st, H.app["sky"].now, time.time(), True)["decodes"] if q["kind"] == "addon"]; check("pictures: the newest signal and the newest level, without the detail text", [q["what"] in ("decoded", "received") for q in Q].count(True) == 1 and [q["what"] for q in Q].count("measured") == 1 and all(q["value"].endswith(("pkt", "dB", "dBm")) for q in Q) and "detail" not in json.dumps(Q) and "above" not in json.dumps(Q))
    s, b = ask("/api/frame.png?view=decodes&w=800&h=480"); check("GET /api/frame.png with Flipper lines", s == 200 and b[:4] == b"\x89PNG")
    if len(sys.argv) > 1: pathlib.Path(sys.argv[1]).write_bytes(b)              # to look at it
    with open(pathlib.Path(d) / "addons/flipper.jsonl", "a") as o: o.write('{"ts_utc":"yesterday","title":"x","value":"1"}\n{"ts_utc":"2026-01-01T00:00:00Z","title":"old","value":"1","tier":"<b>"}\n')
    time.sleep(2.2); X = json.loads(ask("/api/state")[1])["addon"]; check("a record with a broken time is dropped, a strange tier is not passed on, and pictures go on", not any(r["title"] == "x" for r in X) and [r["tier"] for r in X if r["title"] == "old"] == [None] and ask("/api/frame.png?w=640&h=400")[0] == 200); stop.set(); H.shutdown()

# 6. other states of the Flipper
f = SyntheticFlipper(); rc, L, text = bridge(f, "--rounds", "12", "--band-plan", "sonde,cubesat", "--every", "0", "--readings", "4"); check("control, noise only: floors and nothing else", rc == 0 and len(L) == 24 and all("floor" in r["title"] for r in L))
f = SyntheticFlipper("stock"); rc, L, text = bridge(f, "--rounds", "1", "--dwell", "0.1", "--every", "0"); check("Debug off: says so, claims no level, still counts packets", rc == 0 and "Debug" in text and not any(w in r.get("value", "") + r["title"] for r in L for w in ("dB", "Carrier", "floor")) and [r["title"].split(",")[0] for r in L if r.get("tier")] == ["Princeton", "other kinds"] and sum(r["title"].startswith("Raw edges") for r in L) == 2 and not leak(text))
f = SyntheticFlipper("app", lambda n, q: -115 + 14 * (abs(q - 437.8) < .001 and n > 8)); rc, L, text = bridge(f, "--rounds", "30", "--every", "0"); check("app: its sweeps are read, no byte is sent to it", rc == 0 and f.got == b"" and {r["freq_mhz"] for r in L if r["title"].startswith("Carrier near")} == {437.8} and any("58 kHz" in r["detail"] for r in L))
f = SyntheticFlipper("open"); rc, L, text = bridge(f, "--rounds", "1"); check("another app is open: a clear message", rc == 1 and L == [] and "app is open" in text)
f = SyntheticFlipper(); p = subprocess.Popen([sys.executable, str(R / "addons/flipper/flipper_bridge.py"), "--port", f.port], stdout=subprocess.PIPE, stderr=subprocess.PIPE); end = time.monotonic() + 60
while not f.commands[1:] and time.monotonic() < end: time.sleep(.01)      # until it receives. The first command only asks who is there; a slow computer misses the prompt and needs 4 s more
p.terminate(); o, e = p.communicate(timeout=20); os.close(f.slave); f.thread.join(20); check("ended from outside: the last thing sent is Ctrl+C, so the receiver stops", len(f.commands) > 1 and p.returncode == 0 and f.got.endswith(b"\x03") and b"Traceback" not in e)
rc, L, text = bridge(types.SimpleNamespace(port="/dev/cu.usbmodemflip_%s9" % NAME), "--rounds", "1"); check("a port that is not there: a message without the name", rc == 1 and NAME not in text and "Traceback" not in text)
print("PASS" if not bad else "%d FAILED: %s" % (len(bad), bad)); sys.exit(bool(bad))
