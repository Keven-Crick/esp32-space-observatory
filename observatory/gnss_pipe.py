#!/usr/bin/env python3
"""gnss_pipe.py PORT [--baud N]: which satellites an ordinary GPS module hears, a line every second in DATA_DIR/gnss.jsonl. A minus sign instead of the port: from standard input.

For a module on this computer nobody has to start it: with GNSS_PORT in .env the observatory does the same in a thread of its own, and can aim its antenna as well (aim.py). This program is for a module that another program or computer has.

They are those of GPS, BeiDou, Galileo, GLONASS and QZSS, as far as the module can hear them and is set to. It has a receiver of its own for that: the radio of an ESP32 does not reach down to their frequencies. Two examples:
  .venv/bin/python3 observatory/gnss_pipe.py /dev/ttyUSB0 --baud 38400        on Windows COM5
  your_program | python3 observatory/gnss_pipe.py -                           any program that passes on the NMEA of the module as it arrives
A line has the time of this computer, whether there is a position (not which), in 2D or 3D, how many satellites it was worked out from, and the numbers of those with a signal:
  {"h":1893456000.56,"valid":1,"mode":3,"used":12,"prn":{"GP":[3,7,9],"BD":[11,23],"GA":[5,11,24],"GL":[2,17],"GQ":[2,3]}}
GP is GPS, BD BeiDou, GA Galileo, GL GLONASS by the slot in its orbit, and GQ QZSS. A system without a signal is left out.
The module also says where it is and in which direction each satellite stands. Those fields are never looked at. How strong a satellite is stays in memory, for aiming. None of it is written, and nothing is sent to the module.
The lines stay on this computer. Only with --share-gnss-satellites a summary of every ten minutes becomes public (docs/JOIN_LISTENTOSPACE.md). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, json, os, pathlib, re, sys, threading, time
import settings
# The systems, here and in member_sender.py: name in a report; letters in gnss.jsonl, of which the first are written and all are read; highest number of a satellite; letters before GSV in the NMEA, each with what modules add to the number
GNSS = (("gps",     ("GP",),      32, {"GP": (0,)}),                     # GP 33 to 64 is SBAS. GP with a higher number: gpsd, when it reads the module in binary, sends all systems like that
        ("beidou",  ("BD", "GB"), 63, {"BD": (0, 200, 400), "GB": (0, 200, 400), "PQ4": (0,), "GP": (400,)}),      # PQ: some LTE modems. The last field of the sentence is 4 for BeiDou, 5 for QZSS
        ("galileo", ("GA",),      36, {"GA": (0, 100, 300), "GP": (300,)}),
        ("glonass", ("GL",),      32, {"GL": (0, 64), "GP": (64,)}),
        ("qzss",    ("GQ",),      10, {"GQ": (0, 192), "QZ": (0, 192), "PQ5": (0,), "GP": (192,)}))
SATELLITE = {(sent, more + n): (letters[0], n) for _, letters, highest, how in GNSS for sent, added in how.items() for more in added for n in range(1, highest + 1)}      # letters and number in the NMEA -> in gnss.jsonl
say = lambda text: print("gnss_pipe:", text, file=sys.stderr, flush=True)
number = lambda text, highest: int(text) if text.isdigit() and len(text) < 4 and int(text) <= highest else 0


def fields(line):
    """the fields of an NMEA sentence, none if its checksum is wrong"""
    body, _, given = line.rpartition(b"$")[2].strip().partition(b"*"); x = 0
    for c in body: x ^= c
    return body.decode("ascii", "replace").split(",") if given.upper() == b"%02X" % x else []


def records(lines, clock=time.time, fresh=lambda q: None):
    """sentences -> one record a second. GGA begins it: 6 says whether there is a position, 7 is the number of satellites in use, 8 the HDOP. GSA: 2 is 1, 2D or 3D. GSV has four fields for each satellite, the first is its number and the last its signal in dB-Hz.
    fresh(record): called when the module has said all of a second. An empty line, which is silence, tells that up to a second before the next one begins"""
    q, news = None, False
    for line in lines:
        f = fields(line); talker, kind = (f[0][:2], f[0][2:]) if f else ("", "")
        if news and not line: fresh(q); news = False
        if kind == "GGA" and len(f) > 7:
            now = clock()
            if q and abs(now - q["h"]) >= .5:                             # a module that says it ten times a second does not get ten lines
                if news: fresh(q)
                yield q; q = None
            q = q or dict(h=round(now, 2), valid=0, mode=1, used=0, gsv=False, prn={letters[0]: {} for _, letters, *_ in GNSS})
            q["valid"], q["used"], news = int(f[6] in ("1", "2", "3", "4", "5")), number(f[7], 99), True      # 6 to 8 are estimated, typed in and simulated
            q["hdop"] = float(f[8]) if q["valid"] and re.fullmatch(r"\d\d?(\.\d+)?", "".join(f[8:9]), re.A) else None      # without a position modules send 25.5 or 99.99
        elif q and kind == "GSA" and len(f) > 2: q["mode"], news = max(q["mode"], number(f[2], 3)), True
        elif q and kind == "GSV":
            sent, news, q["gsv"] = talker + f[-1] * (talker == "PQ"), True, True
            for k in range(4, len(f) - 3, 4):
                strength, known = number(f[k + 3], 99), SATELLITE.get((sent, number(f[k], 999)))
                if strength and known: q["prn"][known[0]][known[1]] = max(strength, q["prn"][known[0]].get(known[1], 0))      # one with signals on two frequencies is said twice
    if q: yield q


def add(f, q, most=5 << 20, keep=1 << 19):
    """one more line, in a file for this user only. When it is full it begins anew with its last part, half an hour or more, so that the report of a running window misses nothing"""
    if f.exists() and f.stat().st_size > most:
        with open(f, "rb") as o: o.seek(-keep, os.SEEK_END); end = o.read().partition(b"\n")[2]
        new = f.with_name(f.name + ".new")
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as o: o.write(end)
        os.replace(new, f)
    with open(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as o: o.write(json.dumps({**{k: q[k] for k in ("h", "valid", "mode", "used")}, "prn": {k: sorted(v) for k, v in q["prn"].items() if v}}, separators=(",", ":")) + "\n")      # the numbers, not how strong they are


def keep(records, f):
    """every record as a line in the file f. A disk that is full stops nothing else"""
    first, bad = True, None
    for q in records:
        try: add(f, q); bad = None
        except OSError as e: bad == str(e) or say("cannot write: %s" % e); bad = str(e)
        if first: first = False; say("the module answers. Every second one line goes to gnss.jsonl in DATA_DIR, without the position")


def listen(port, baud, stop=None):
    """what the module says, line by line, also after it was unplugged for a while, and an empty line when it is silent for a moment. Nothing is ever written to it"""
    try: from serial import Serial
    except ImportError: say("pyserial is missing in this Python. Run scripts/update.sh, then start with .venv/bin/python3 instead of python3"); raise SystemExit(1) from None      # said here: in a thread of the observatory nobody would hear of a SystemExit
    stop, bad = stop or threading.Event(), None
    while not stop.is_set():
        try:
            with Serial(port, baud, timeout=.3, exclusive=True, inter_byte_timeout=None if sys.platform == "win32" else .05) as p:      # the last one leaves the port as it was: see Board in receiver.py
                late = time.time() + 10
                while not stop.is_set():
                    line = p.readline(200); yield line                   # no sentence is that long, and at a wrong speed the end of a line may never come
                    if late and fields(line): late = bad = None
                    if late and time.time() > late: late = None; say("nothing readable from %s in 10 s. Another speed (--baud, or GNSS_BAUD in .env)? 9600, 38400 and 115200 are usual" % port)
        except Exception as e: bad == str(e) or say("%s. It tries again every 15 s" % e); bad = str(e); stop.wait(15)      # not only OSError: pulling out the plug can end in a termios.error, which is none


if __name__ == "__main__":
    a = argparse.ArgumentParser(allow_abbrev=False, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("port", help="serial port of the GPS module, or - for standard input"); a.add_argument("--baud", type=int, default=9600, help="speed of the port, default 9600"); A = a.parse_args()
    d = pathlib.Path(settings.load()["DATA_DIR"]); d.mkdir(mode=0o700, parents=True, exist_ok=True)
    try: keep(records(sys.stdin.buffer if A.port == "-" else listen(A.port, A.baud)), d / "gnss.jsonl")
    except KeyboardInterrupt: pass
