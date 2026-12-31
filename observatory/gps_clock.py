"""gps_clock.py: the error of an ESP32-S3's crystal by the pulses of a GPS module (docs/GPS_MODULE.md).

Once a second the module gives a pulse, regular to about 0.1 us. The firmware (fs_gps.h) stamps it in hardware with a counter that runs on the crystal of the board, like CPU, samples and oscillator.
What the counter gains from pulse to pulse is the error of the crystal, and how that changes is its drift, for example while the chip warms up.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import json, os, re
ASK, LEAST, MOST = 120, 12, 30          # pulses: to ask for, so that they reach back to the start of a long recording; that are needed; that are used for one moment. With more, the uneven drift of a chip that warms up costs more than the average gains
STEP, OLD = 2e-6, 2.5                   # s by which one second of the counter may differ from the next; s without a pulse after which they have stopped
FULL, HALF_HOUR = 1 << 20, 1800         # bytes of gnss.jsonl, about 2.5 hours, after which only the last half hour stays
SYSTEMS = dict(GP="GPS", BD="BeiDou", GB="BeiDou", GL="GLONASS", GA="Galileo", GQ="QZSS")


class Crystal:
    """t: when the last pulse came, by the clock of the computer; y: s that the counter had gained by then (0), a pulse earlier, two pulses earlier ..."""
    def __init__(s, t, y): s.t, s.y = t, y

    def at(s, t):
        """-> error in ppm and drift in ppm per s at the time t, by a parabola through the MOST pulses around it"""
        t = max(t, s.t - len(s.y)); k = max(0, min(round(s.t - t - MOST / 2), len(s.y) - MOST)); y = s.y[k:k + MOST]; n = len(y); z = [(n - 1) / 2 - i for i in range(n)]; q = [v * v for v in z]; S = sum(q)
        b = sum(v * w for v, w in zip(z, y)) / S; c = (n * sum(v * w for v, w in zip(q, y)) - S * sum(y)) / (n * sum(v * v for v in q) - S * S); return (b + 2 * c * (t - s.t + k + (n - 1) / 2)) * 1e6, 2e6 * c


def crystal(pulses, now, utc, hz=80e6):
    """pulses: [(counter, 32 bits at hz, esp_timer in us)], oldest first; now, utc: esp_timer in us and the clock of the computer in s, at the same moment. -> Crystal by the last pulses that follow each other
    without a gap or a false one; None if they are too few or have stopped"""
    y, last = [0.0], None
    for (c0, u0), (c1, u1) in zip(pulses[-2::-1], pulses[:0:-1]):
        gain = (c1 - c0) % 2 ** 32 / hz - 1
        if abs(u1 - u0 - 1e6) > 5e4 or abs(gain) > 1e-4 or last is not None and abs(gain - last) > STEP: break      # no crystal is 100 ppm off
        y.append(y[-1] - gain); last = gain
    age = (now - pulses[-1][1]) * 1e-6 if pulses else OLD
    return Crystal(utc - age, y) if len(y) >= LEAST and age < OLD else None


def satellite(talker, n):
    """the two letters and the number of NMEA -> system and number as everybody knows them, or None"""
    k = SYSTEMS.get(talker)
    if k == "GPS" and n > 32: return ("SBAS", n + 87) if n <= 64 else ("SBAS", n) if 120 <= n <= 158 else ("QZSS", n - 192) if 193 <= n <= 202 else None
    return (k, n) if k else None


def read(board, utc):
    """asks the firmware. utc: the clock of the computer now -> Crystal or None; what the module hears, or None if there is no module; its last seconds [(esp_timer in us, line of gnss.jsonl)].
    A firmware that does not know the question: None, None, []"""
    try: l = board.cmd("PPS %d" % ASK)
    except RuntimeError: return None, None, []
    d = dict(re.findall(r"(\w+)=(\S+)", l)); P, S, heard = [], [], {}; hz, edges, now, valid, used, good = (int(d[k]) for k in ("hz", "edges", "now_us", "valid", "used", "good")); numbers = lambda x: [n + 1 for n in range(64) if int(x, 16) >> n & 1]
    while (l := board.line()) != "PPSEND":
        k, *v = l.split()
        if k == "E": P.append((int(v[0]), int(v[1])))
        if k == "S": S.append((int(v[0]), dict(h=round(utc - (now - int(v[0])) * 1e-6, 2), valid=int(v[1]), mode=int(v[2]), used=int(v[3]), prn=dict(GP=numbers(v[4]), BD=numbers(v[5])))))
    if not edges and not good: return None, None, []
    for k, n in filter(None, (satellite(k, int(n)) for k, n in re.findall(r"([A-Z]{2})(\d+)", d["heard"]))): heard.setdefault(k, []).append(n)
    return crystal(P, now, utc, hz) if valid else None, dict(valid=bool(valid), used=used, heard={k: sorted(v) for k, v in sorted(heard.items())}), S


def keep(path, lines):
    """adds lines to gnss.jsonl, the one source for a station that shares the satellites of its GPS module, wherever that is. Readable for this user only, and never long"""
    own = lambda p, flag, how: open(os.open(p, os.O_WRONLY | os.O_CREAT | flag, 0o600), how); new = str(path) + ".tmp"
    with own(path, os.O_APPEND, "a") as f: f.writelines(json.dumps(l, separators=(",", ":")) + "\n" for l in lines); full = f.tell() > FULL
    if full:
        with open(path) as f: last = f.readlines()[-HALF_HOUR:]
        with own(new, os.O_TRUNC, "w") as f: f.writelines(last)
        os.replace(new, path)
