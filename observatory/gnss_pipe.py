#!/usr/bin/env python3
"""gnss_pipe.py PORT [--baud N]: which GPS and BeiDou satellites an ordinary GPS module hears, a line every second in DATA_DIR/gnss.jsonl. A minus sign instead of the port: from standard input.

The module hears them with a receiver of its own. The radio of an ESP32 does not reach down to 1575 MHz. Two examples:
  .venv/bin/python3 observatory/gnss_pipe.py /dev/ttyUSB0 --baud 38400        on Windows COM5
  your_program | python3 observatory/gnss_pipe.py -                           any program that passes on the NMEA of the module as it arrives
A line has the time of this computer, whether there is a position (not which), in 2D or 3D, how many satellites it was worked out from, and the numbers of those with a signal:
  {"h":1893456000.56,"valid":1,"mode":3,"used":8,"prn":{"GP":[3,7,9,14,30],"BD":[11,23,34]}}
The module also says where it is and in which direction each satellite stands. Those fields are never looked at. The strength of a signal is only compared with 0. None of it is written, and nothing is sent to the module.
The lines stay on this computer. Only with --share-gnss-satellites a summary of every ten minutes becomes public (docs/JOIN_LISTENTOSPACE.md). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, json, os, pathlib, sys, time
import settings
HIGHEST = {"GP": 32, "BD": 63, "GB": 63}                                 # the letters that a list of satellites starts with, GPS and twice BeiDou, and the highest number that is one: GP above 32 is SBAS or QZSS
say = lambda text: print("gnss_pipe:", text, file=sys.stderr, flush=True)
number = lambda text, highest: int(text) if text.isdigit() and len(text) < 4 and int(text) <= highest else 0


def fields(line):
    """the fields of an NMEA sentence, none if its checksum is wrong"""
    body, _, given = line.rpartition(b"$")[2].strip().partition(b"*"); x = 0
    for c in body: x ^= c
    return body.decode("ascii", "replace").split(",") if given.upper() == b"%02X" % x else []


def satellite(letters, text):
    """the number of a satellite, 0 if it is not one of GPS or BeiDou. Some modules count BeiDou from 201 or from 401"""
    n = number(text, 999); n -= 0 if letters == "GP" else 400 if n > 400 else 200 if n > 200 else 0; return n if n <= HIGHEST[letters] else 0


def records(lines, clock=time.time):
    """sentences -> one record a second. GGA begins it: 6 says whether there is a position, 7 is the number of satellites in use. GSA: 2 is 1, 2D or 3D. GSV has four fields for each satellite, the first is its number and the last its signal"""
    q = None
    for f in map(fields, lines):
        letters, kind = (f[0][:2], f[0][2:]) if f else ("", "")
        if kind == "GGA" and len(f) > 7:
            now = clock()
            if q and abs(now - q["h"]) >= .5: yield q; q = None           # a module that says it ten times a second does not get ten lines
            q = q or dict(h=round(now, 2), valid=0, mode=1, used=0, prn={k: set() for k in HIGHEST})
            q["valid"], q["used"] = int(f[6] in ("1", "2", "3", "4", "5")), number(f[7], 99)      # 6 to 8 are estimated, typed in and simulated
        elif q and kind == "GSA" and len(f) > 2: q["mode"] = max(q["mode"], number(f[2], 3))
        elif q and kind == "GSV" and letters in HIGHEST: q["prn"][letters] |= {satellite(letters, f[k]) for k in range(4, len(f) - 3, 4) if number(f[k + 3], 99)} - {0}
    if q: yield q


def add(f, q, most=5 << 20, keep=1 << 19):
    """one more line, in a file for this user only. When it is full it begins anew with its last part, half an hour or more, so that the report of a running window misses nothing"""
    if f.exists() and f.stat().st_size > most:
        with open(f, "rb") as o: o.seek(-keep, os.SEEK_END); end = o.read().partition(b"\n")[2]
        new = f.with_name(f.name + ".new")
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as o: o.write(end)
        os.replace(new, f)
    with open(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as o: o.write(json.dumps({**q, "prn": {k: sorted(v) for k, v in q["prn"].items() if v}}, separators=(",", ":")) + "\n")


def listen(port, baud):
    """what the module says, line by line, also after it was unplugged for a while. Nothing is ever written to it"""
    try: from serial import Serial
    except ImportError: raise SystemExit("pyserial is missing in this Python. Run scripts/update.sh, then start with .venv/bin/python3 observatory/gnss_pipe.py") from None
    while True:
        try:
            with Serial(port, baud, timeout=2, exclusive=True) as p:
                late = time.time() + 10
                while True:
                    line = p.readline(200); yield line                   # no sentence is that long, and at a wrong speed the end of a line may never come
                    if late and fields(line): late = None
                    if late and time.time() > late: late = None; say("nothing readable from %s in 10 s. Another --baud? 9600, 38400 and 115200 are usual" % port)
        except OSError as e: say("%s. Next try in 15 s" % e); time.sleep(15)


if __name__ == "__main__":
    a = argparse.ArgumentParser(allow_abbrev=False, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("port", help="serial port of the GPS module, or - for standard input"); a.add_argument("--baud", type=int, default=9600, help="speed of the port, default 9600"); A = a.parse_args()
    d = pathlib.Path(settings.load()["DATA_DIR"]); d.mkdir(mode=0o700, parents=True, exist_ok=True); n = 0
    try:
        for q in records(sys.stdin.buffer if A.port == "-" else listen(A.port, A.baud)):
            add(d / "gnss.jsonl", q); n += 1
            if n == 1: say("the module answers. Every second one line goes to gnss.jsonl in DATA_DIR, without the position")
    except KeyboardInterrupt: pass
