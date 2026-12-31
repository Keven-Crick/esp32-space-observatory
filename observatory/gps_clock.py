"""gps_clock.py: the error of an ESP32-S3's crystal by the pulses of a GPS module (docs/GPS_MODULE.md).

Once a second the module gives a pulse, regular to about 0.1 us. The firmware (fs_gps.h) stamps it in hardware with a counter that runs on the crystal of the board, like CPU, samples and oscillator.
What the counter gains from pulse to pulse is the error of the crystal, and how that changes is its drift, for example while the chip warms up.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import json, os, re
from gnss_pipe import SATELLITE
ASK, LEAST, MOST = 120, 12, 30          # pulses: to ask for, so that they reach back to the start of a long recording; that are needed; that are used for one moment. With more, the uneven drift of a chip that warms up costs more than the average gains
STEP, OLD = 2e-6, 2.5                   # s by which one second of the counter may differ from the next; s without a pulse after which they have stopped
FULL, HALF_HOUR = 1 << 20, 1800         # bytes of gnss.jsonl, about 2.5 hours, after which only the last half hour stays
SYSTEMS = dict(GP="GPS", BD="BeiDou", GA="Galileo", GL="GLONASS", GQ="QZSS")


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


def read(board, utc):
    """asks the firmware. utc: the clock of the computer now -> Crystal or None; what the module hears, or None if there is no module; its last seconds [(esp_timer in us, line of gnss.jsonl)].
    A firmware that does not know the question: None, None, []"""
    try: l = board.cmd("PPS %d" % ASK)
    except RuntimeError: return None, None, []
    d = dict(re.findall(r"(\w+)=(\S+)", l)); hz, edges, now, good = (int(d[k]) for k in ("hz", "edges", "now_us", "good")); P, S = [], []
    sats = [SATELLITE.get((x[:2], int(x[2:]))) for x in d.get("sats", "").split(",") if x]      # as the module names them -> as everybody knows them; None: of no system that we show
    heard = lambda x: {k: n for k in SYSTEMS if (n := sorted({q[1] for i, q in enumerate(sats) if q and q[0] == k and int(x, 16) >> i & 1}))}
    while (l := board.line()) != "PPSEND":
        k, *v = l.split()
        if k == "E": P.append((int(v[0]), int(v[1])))
        if k == "S": S.append((int(v[0]), dict(h=round(utc - (now - int(v[0])) * 1e-6, 2), valid=int(v[1]), mode=int(v[2]), used=int(v[3]), prn=heard(v[4]))))
    if not edges and not good: return None, None, []
    q = S[-1][1] if S and now - S[-1][0] < 3e6 else dict(valid=0, used=0, prn={})
    return crystal(P, now, utc, hz) if q["valid"] else None, dict(valid=bool(q["valid"]), used=q["used"], heard={SYSTEMS[k]: n for k, n in q["prn"].items()}), S


def strengths(board):
    """how strong the satellites of the last second are, for whoever aims the antenna of the module: {"GP": {3: 41}, ...} in dB-Hz, letters and numbers as in gnss.jsonl. None: a firmware that does not know the question.
    The firmware keeps strengths only while somebody asks, whole seconds only: the first one or two answers are empty, and 5 s after the last one they are wiped. They are for the screen, never for a file"""
    try: l = board.cmd("CN0")
    except RuntimeError: return None
    q = {}
    for k, n, db in ((*SATELLITE[x], int(db)) for a, n, db in re.findall(r"([A-Z]{2})(\d+):(\d+)", l) if (x := (a, int(n))) in SATELLITE): q.setdefault(k, {})[n] = max(db, q.get(k, {}).get(n, 0))
    return q


def keep(path, lines):
    """adds lines to gnss.jsonl, the one source for a station that shares the satellites of its GPS module, wherever that is. Readable for this user only, and never long"""
    own = lambda p, flag, how: open(os.open(p, os.O_WRONLY | os.O_CREAT | flag, 0o600), how); new = str(path) + ".tmp"
    with own(path, os.O_APPEND, "a") as f: f.writelines(json.dumps(l, separators=(",", ":")) + "\n" for l in lines); full = f.tell() > FULL
    if full:
        with open(path) as f: last = f.readlines()[-HALF_HOUR:]
        with own(new, os.O_TRUNC, "w") as f: f.writelines(last)
        os.replace(new, path)
