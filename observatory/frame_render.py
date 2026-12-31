"""frame_render.py: the observatory as one picture, for photo frames, e-ink panels, TVs and small displays that can fetch a PNG, JPEG or BMP and nothing more. Pure standard library (optional NumPy speeds up JPEG).

scene() picks what a picture may show; draw() sees only that. A frame hangs where guests see it, so the place of the antenna, serial ports, keys, area codes, cell numbers and Doppler never get into a scene.
Neither do distances: with those of eight satellites, their heights and the time, anybody can work out where the antenna stands, to about 1 km. Heights are written in steps of 10 degrees.
A shape is filled with exact pixel coverage, letters included (outlines in frame_font.py), so edges are smooth at every size. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, functools, json, math, os, re, struct, threading, time, urllib.parse, zlib
import attribution, frame_font as F
VIEWS, PALETTES, TURNS = ("split", "sky", "radar", "decodes"), ("dark", "eink"), (0, 90, 180, 270)
PRESETS = ("800x480", "480x320", "1024x600", "1280x800", "1280x720", "1920x1080"); WIDTH, HEIGHT, REFRESH = (240, 1920), (160, 1080), (5, 300)
DEFAULTS = dict(view="split", palette="dark", refresh_s=30, rotate=0, preset="800x480", show_bands=True, show_decodes=True, title="")
TITLE = "ESP32 Space Observatory"; SIDES = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
when = lambda s: datetime.datetime.fromisoformat(s).timestamp()


# ---------- settings that the page changes for all frames at once ----------
def valid(k, v):
    one = dict(view=VIEWS, palette=PALETTES, preset=PRESETS, rotate=TURNS).get(k)
    if one: ok, want = type(v) is type(one[0]) and v in one, "one of " + ", ".join(map(str, one))
    elif k == "refresh_s": ok, want = type(v) is int and REFRESH[0] <= v <= REFRESH[1], "whole seconds, %d to %d" % REFRESH
    elif k in ("show_bands", "show_decodes"): ok, want = type(v) is bool, "true or false"
    elif k == "title": ok, want = isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9 .,:+#()/_-]{0,32}", v), "up to 32 plain letters, figures, spaces and . , : + # ( ) / _ -"
    else: ok, want = False, "not a setting"
    if not ok: raise ValueError("%s: %s" % (str(k)[:20], want))


class Config:
    """in memory, and with a path also in that file (DATA_DIR/kiosk.json)"""
    def __init__(s, path=None):
        s.lock, s.path, s.now = threading.Lock(), path, dict(DEFAULTS)
        if path and path.exists():
            try: s.now = s.merged(json.loads(path.read_text()))
            except (OSError, ValueError) as e: print("kiosk.json not used:", type(e).__name__, flush=True)

    def merged(s, q):
        if not isinstance(q, dict) or not q: raise ValueError("an object with one or more of " + ", ".join(DEFAULTS))
        for k, v in q.items(): valid(k, v)
        return {**s.now, **q}

    def set(s, q):
        with s.lock:
            new = s.merged(q)
            if s.path:
                t = s.path.with_suffix(".tmp")
                with open(os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: json.dump(new, f)
                os.replace(t, s.path)
            s.now = new
        return new


def options(query, cfg):
    """?w=&h=&view=&palette=&rotate=&bits= -> all options; what is not in the address comes from the settings. w and h are pulled into their limits, other wrong values are refused"""
    q = {k: v[-1] for k, v in urllib.parse.parse_qs(query, max_num_fields=20).items()}; o = {k: cfg[k] for k in ("view", "palette", "rotate", "preset", "show_bands", "show_decodes", "title")}

    def whole(k):
        if not re.fullmatch(r"-?\d{1,9}", q[k], re.A): raise ValueError(k + ": a whole number")
        return int(q[k])
    for k in ("view", "palette", "preset"):
        if k in q: valid(k, q[k]); o[k] = q[k]
    if "rotate" in q: o["rotate"] = whole("rotate"); valid("rotate", o["rotate"])
    o["w"], o["h"] = map(int, o.pop("preset").split("x"))
    for k, (lo, hi) in (("w", WIDTH), ("h", HEIGHT)):
        if k in q: o[k] = min(hi, max(lo, whole(k)))
    o["bits"] = whole("bits") if "bits" in q else 2
    if o["bits"] not in (1, 2): raise ValueError("bits: 1 (black and white) or 2 (four greys), for palette=eink")
    return o


# ---------- what a picture may show ----------
def ago(d): d = max(0, d); return "%d s" % d if d < 90 else "%d min" % (d / 60) if d < 5400 else "%d h" % (d / 3600)


def sweep_age(bands, now):
    """a word on the small spectra. After a restart they can come from the log, and a receiver can be away for hours"""
    d = max((now - b["t"] for b in bands), default=0); return "last sweep" if d <= 600 else "up to %s old" % ago(d)


def scene(state, sky, now, demo=False, paused=False):
    H = state["health"] or {}; st = H.get("state") or "starting"
    fixed = {"no board": "no receiver connected", "stopped": "stopped by the transmit audit", "paused": "paused", "cooling": "pausing to cool down", "error": "an error, the receiver starts again"}.get(st)      # its own texts may name a serial port
    up = [dict(name=c["name"] if c["g"] == "d2c" else c["short"], short=c["short"], g=c["g"], el=c["el"], az=c["az"], tier=(c["heard"] or {}).get("tier"), trk=c["trk"]) for c in (sky or {}).get("up", ())]
    D = {}
    for r in state["sat_detection"]:
        m = r.get("match") or {}; n = m.get("name") if m.get("tier") == attribution.MOVING else None; k = ("s", n) if n else ("m", r["pci"]); D[k] = dict(kind="sat" if n else "part", name=n or "LTE cell %d" % r["pci"], what="SIB1 decoded" if r.get("sib1") else "MIB decoded", more="%.10g MHz" % (r.get("fc_mhz") or 1992.5), value="%.0f\u03c3" % r["mib_sigma"], tier="decoded", t=when(r["ts_utc"]))
    named = {(c["fc_mhz"], c["pci"]) for c in state["cell_sib1"]}
    for r in state["cell"]:
        sib = (r["fc_mhz"], r.get("pci")) in named; mib = r.get("tier") == "MIB"
        D["c", r["tech"], r["fc_mhz"], r.get("pci")] = dict(kind="cell", name="%s tower" % r["tech"], what="SIB1 decoded" if sib else "MIB decoded" if mib else "sync only", more="%.1f MHz" % r["fc_mhz"], value="%.0f dB" % r["snr_db"] if r.get("snr_db") is not None else "", tier="decoded" if sib or mib else "carrier", t=when(r["ts_utc"]))
    B = [r for r in state["ble"] if r["crc_ok"]]
    if B: D["b"] = dict(kind="ble", name="Bluetooth LE", what="advertising", more="channel %d" % B[-1]["channel"], value="%d pkt" % sum(r["crc_ok"] for r in B), tier="decoded", t=when(B[-1]["ts_utc"]))
    for signal in (True, False):                                          # optional external hardware: its newest signal and its newest level. Not the detail text
        r = next((r for r in reversed(state["addon"]) if r.get("value") and bool(r["tier"]) == signal), None)
        if r: D["x", signal] = dict(kind="addon", name=r["title"], what={"decoded": "decoded", "carrier": "received"}.get(r["tier"], "measured"), more=r["source"], value=r["value"], tier=r["tier"], t=when(r["ts_utc"]))
    bands = [dict(key=k, avg=b["avg_db"], ctl=b["ctl_db"] or b["avg_db"], t=when(b["ts_utc"])) for k, b in sorted(state["bands"].items())]
    return dict(now=now, demo=demo, stopped=st == "stopped", paused=paused, note=fixed or "Now: %s" % (H.get("what") or st), ready=bool(sky and sky.get("craft")), up=up, decodes=sorted(D.values(), key=lambda d: (now - d["t"] > 600, ("sat", "addon", "cell", "ble", "part").index(d["kind"]), -d["t"])), bands=bands,
                named=sum(k[0] == "s" for k in D), cells=sum(k[0] == "c" for k in D))


# ---------- pixels ----------
def cover(rings, top, bottom):
    """closed rings of points -> [(y, x0, x1, coverage 0..1)] for the rows top..bottom, exact area, nonzero winding"""
    R, floor, ceil = {}, math.floor, math.ceil
    for P in rings:
        x0, y0 = P[-1]
        for x1, y1 in P:
            ax, ay, bx, by, d = (x0, y0, x1, y1, 1.0) if y0 < y1 else (x1, y1, x0, y0, -1.0); x0, y0 = x1, y1
            if ay == by or by <= top or ay >= bottom: continue
            m = (bx - ax) / (by - ay)
            if ay < top: ax += m * (top - ay); ay = top
            if by > bottom: by = bottom
            x = ax
            for y in range(floor(ay), ceil(by)):
                h = min(y + 1, by) - max(y, ay); n = x + m * h; a, b = (x, n) if x < n else (n, x); x = n; h *= d
                r = R.get(y)
                if r is None: r = R[y] = {}
                i, j = floor(a), ceil(b)
                if j <= i + 1: f = (a + b) / 2 - i; r[i] = r.get(i, 0.0) + h * (1 - f); r[i + 1] = r.get(i + 1, 0.0) + h * f; continue
                s = 1 / (b - a); last = 0.0                                                       # the edge crosses several pixels of this row: area right of it, pixel by pixel
                for k in range(i, j + 1):
                    t = min(1.0, max(0.0, (k + 1 - a) * s)); u = max(0.0, (k - a) * s) if k > i else 0.0
                    if k < b: c = (t - u) * (k + 1 - (max(a, k) + min(b, k + 1)) / 2) + min(1.0, u)
                    else: c = 1.0
                    r[k] = r.get(k, 0.0) + h * (c - last); last = c
    out = []
    for y, r in R.items():
        c, K = 0.0, sorted(r)
        for i, k in enumerate(K[:-1]):
            c += r[k]; v = abs(c)
            if v > .004: out.append((y, k, K[i + 1], v if v < 1 else 1.0))
    return out


@functools.cache
def alphabet(bold):
    A = {c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+-")}; out = {}
    for ch, word in zip(F.CHARS, (F.BOLD if bold else F.MEDIUM).split(" ")):
        N, v, k = [], 0, 0
        for c in word:
            q = A[c]; v |= (q & 31) << k; k += 5
            if not q & 32: N.append(v >> 1 ^ -(v & 1)); v = k = 0
        it = iter(N); width, rings, x, y = next(it), [], 0, 0
        for _ in range(next(it)):
            P = []
            for _ in range(next(it)): d = next(it); x += d >> 1; y += next(it); P.append((x, y, d & 1))
            rings.append(P)
        out[ch] = width, rings
    return out


@functools.lru_cache(4096)
def letter(ch, size, bold, shift):
    """-> spans of one letter around its origin on the base line. Base line, x height and capitals are put on whole pixels: that is what makes small text sharp"""
    k = size / F.UNITS; xh, cap = F.X_HEIGHT * k, F.CAP_HEIGHT * k; X, C = max(1, round(xh)), max(2, round(cap)); up = lambda y: y if y <= 0 else y * X / xh if y <= xh else X + (y - xh) * (C - X) / (cap - xh) if y <= cap else C + y - cap
    n = 2 + size // 14; rings = []
    for P in alphabet(bold)[ch][1]:
        Q = []
        for i, (x, y, on) in enumerate(P):                                # between two control points lies an invisible point of the curve
            px, py, pon = P[i - 1]
            if not on and not pon: Q.append(((x + px) / 2, (y + py) / 2, 1))
            Q.append((x, y, on))
        while not Q[0][2]: Q.append(Q.pop(0))
        L = []
        for i, (x, y, on) in enumerate(Q):
            if on: L.append((x, y)); continue
            (ax, ay, _), (bx, by, _) = Q[i - 1], Q[(i + 1) % len(Q)]
            for j in range(1, n): t = j / n; u = 1 - t; L.append((u * u * ax + 2 * u * t * x + t * t * bx, u * u * ay + 2 * u * t * y + t * t * by))
        rings.append([(x * k + shift / 4, -up(y * k)) for x, y in L])
    return cover(rings, -2 * size, size)


class Canvas:
    def __init__(s, w, h, bg, crisp=False): s.w, s.h, s.crisp, s.b = w, h, crisp, bytearray(bytes(bg) * (w * h))

    def paint(s, spans, color, ox=0, oy=0, alpha=1.0):
        b, w, h, solid, (cr, cg, cb) = s.b, s.w, s.h, bytes(color), color
        for y, x0, x1, a in spans:
            y += oy; x0 += ox; x1 += ox
            if not 0 <= y < h: continue
            if x0 < 0: x0 = 0
            if x1 > w: x1 = w
            n = x1 - x0
            if n <= 0: continue
            i = (y * w + x0) * 3; a = int(a * alpha * 256 + .5)
            if a > 252: b[i:i + 3 * n] = solid * n
            elif n < 6:
                for j in range(i, i + 3 * n, 3): p = b[j]; b[j] = p + ((cr - p) * a >> 8); p = b[j + 1]; b[j + 1] = p + ((cg - p) * a >> 8); p = b[j + 2]; b[j + 2] = p + ((cb - p) * a >> 8)
            else:
                for q, c in enumerate(color): b[i + q:i + 3 * n:3] = b[i + q:i + 3 * n:3].translate(mix(c, a))

    def fill(s, rings, color, alpha=1.0): s.paint(cover(rings, 0, s.h), color, alpha=alpha)
    def rect(s, x, y, w, h, color): s.paint([(q, round(x), round(x + w), 1.0) for q in range(round(y), round(y + h))], color)
    def box(s, x, y, w, h, r, color, line=0, alpha=1.0):
        """rounded; line: only the edge, that wide"""
        def ring(x, y, w, h, r): return [(cx + r * math.cos(t), cy + r * math.sin(t)) for cx, cy, q in ((x + w - r, y + h - r, 0), (x + r, y + h - r, 1), (x + r, y + r, 2), (x + w - r, y + r, 3)) for t in ((q + i / 6) * math.pi / 2 for i in range(7))]
        s.fill([ring(x, y, w, h, r)] + ([ring(x + line, y + line, w - 2 * line, h - 2 * line, max(.1, r - line))[::-1]] if line else []), color, alpha)

    def disc(s, x, y, r, color, line=0, alpha=1.0):
        ring = lambda r: [(x + r * math.cos(t), y + r * math.sin(t)) for t in (2 * math.pi * i / n for i in range(n))]; n = max(12, int(r * 1.5) + 8)
        s.fill([ring(r)] + ([ring(max(.1, r - line))[::-1]] if line else []), color, alpha)

    def line(s, P, width, color, alpha=1.0):
        Q = []
        for (ax, ay), (bx, by) in zip(P, P[1:]):
            d = math.hypot(bx - ax, by - ay)
            if d > 1e-6: nx, ny = (ay - by) / d * width / 2, (bx - ax) / d * width / 2; Q.append([(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)])
        if Q: s.fill(Q, color, alpha)

    def text(s, x, y, t, size, color, bold=False, right=False, center=False):
        """y is the base line; -> width"""
        A, W, k = alphabet(bold), wide(t, size, bold), size / F.UNITS; x -= W if right else W / 2 if center else 0
        for ch in t:
            if ch not in A: ch = "?"
            q = round(x) * 4 if s.crisp else round(x * 4); s.paint(letter(ch, size, bold, q % 4), color, q // 4, round(y)); x += A[ch][0] * k
        return W

    def turned(s, a):
        """-> width, height, RGB; turned clockwise"""
        w, h, b = s.w, s.h, s.b
        if not a: return w, h, bytes(b)
        out = bytearray(len(b))
        for c in range(3):
            p = b[c::3]
            if a == 180: out[c::3] = p[::-1]
            else: out[c::3] = b"".join(p[x::w][::-1] for x in range(w)) if a == 90 else b"".join(p[x::w] for x in range(w - 1, -1, -1))
        return (w, h, bytes(out)) if a == 180 else (h, w, bytes(out))


@functools.lru_cache(2048)
def mix(c, a): return bytes(p + ((c - p) * a >> 8) for p in range(256))
def wide(t, size, bold=False): A = alphabet(bold); return sum(A.get(c, A["?"])[0] for c in t) * size / F.UNITS


def fit(t, size, room, bold=False):
    if wide(t, size, bold) <= room: return t
    while t and wide(t + "\u2026", size, bold) > room: t = t[:-1]
    return t.rstrip() + "\u2026" if t else ""


# ---------- the picture ----------
class Ink:
    def __init__(s, palette, bits):
        s.eink, s.bold = palette == "eink", palette == "eink" and bits == 1
        if s.eink: g = 0 if bits == 1 else 85; s.bg, s.fg, s.dim, s.line, s.grid = (255,) * 3, (0,) * 3, (g,) * 3, (0,) * 3 if bits == 1 else (170,) * 3, (0,) * 3 if bits == 1 else (170,) * 3; s.em = s.am = s.co = s.cy = s.fg
        else: s.bg, s.fg, s.dim, s.line, s.grid, s.em, s.am, s.co, s.cy = (0, 0, 0), (242, 242, 240), (150, 152, 156), (38, 42, 50), (24, 62, 74), (52, 211, 153), (242, 179, 61), (255, 111, 89), (69, 200, 220)
    def tier(s, t): return s.em if t == "decoded" else s.am if t == "carrier" else s.dim


class Picture:
    def __init__(s, S, o):
        w, h = (o["h"], o["w"]) if o["rotate"] in (90, 270) else (o["w"], o["h"]); s.S, s.o, s.w, s.h, s.k = S, o, w, h, Ink(o["palette"], o["bits"]); s.c = Canvas(w, h, s.k.bg, s.k.bold); s.wide = w >= h * 1.15
        s.u = min(w / 800, h / 480) if s.wide else min(w / 480, h / 800); s.pad = max(8, round(16 * s.u))

    def z(s, px, least=11): return max(least, round(px * s.u))
    def text(s, x, y, t, size, color, bold=False, room=None, **k):
        bold = bold or s.k.bold; return s.c.text(x, y, fit(t, size, room, bold) if room else t, size, color, bold, **k)
    def rule(s, x, y, w): s.c.rect(x, y, w, max(1, round(s.u)), s.k.line)

    def tag(s, x, y, t, color, filled=False, right=False):
        """y is the middle; -> left end, width"""
        z = s.z(12.5, 10); p = round(z * .55); h = round(z * 1.65); w = round(wide(t, z, True)) + 2 * p; x = round(x - w if right else x); top = round(y - h / 2)
        s.c.box(x, top, w, h, h * .24, color, 0 if filled else max(1, round(1.3 * s.u))); s.c.text(x + p, top + round((h + z * F.CAP_HEIGHT / F.UNITS) / 2), t, z, s.k.bg if filled else color, True); return x, w

    def state(s): S, k = s.S, s.k; return [("STOPPED", k.co, True) if S["stopped"] else ("RX ONLY", k.em, k.eink)] + [("DEMO", k.am, True)] * S["demo"] + [("PAUSED", k.am, False)] * (S["paused"] and not S["stopped"])

    def head(s):
        """title, state, clock -> first free row"""
        S, k, p = s.S, s.k, s.pad; h = max(30, round(46 * s.u)); mid = h / 2; z = s.z(19, 13); base = round(mid + z * F.CAP_HEIGHT / F.UNITS / 2); clock = time.strftime("%H:%M" if k.eink else "%H:%M:%S", time.gmtime(S["now"])) + " UTC"
        x = s.w - p; x -= s.text(x, base, clock, s.z(16, 12), k.dim, right=True) + p * .8
        for t, c, f in s.state(): x = s.tag(x, mid, t, c, f, right=True)[0] - p * .5
        room = x - p * 1.5; names = [s.o["title"]] if s.o["title"] else [TITLE, "Space Observatory", "Observatory"]; t = next((t for t in names if wide(t, z, True) <= room), names[-1])
        while z > 11 and wide(t, z, True) > room: z -= 1
        if room > 5 * z: s.text(p, base, t, z, k.fg, True, room=room)
        s.rule(0, h - 1, s.w); return h

    def foot(s):
        """what the receiver does now, and where the signals come from -> its first row"""
        S, k, p = s.S, s.k, s.pad; z = s.z(12.5, 10); y = s.h - max(20, round(28 * s.u)); base = y + round((s.h - y + z * F.CAP_HEIGHT / F.UNITS) / 2); right = "synthetic signals" if S["demo"] else ""
        w = s.text(s.w - p, base, right, z, k.am, right=True) if right else 0; s.rule(0, y, s.w); s.text(p, base, S["note"], z, k.dim, room=s.w - 2 * p - w - p); return y

    def mark(s, x, y, r, tier):
        """decoded: a disc with a halo. band heard: a disc. predicted: a circle. So the picture also reads without colour"""
        k, c = s.k, s.c; col = k.tier(tier)
        if tier == "decoded":
            if not k.eink: c.disc(x, y, r * 2.6, col, alpha=.10); c.disc(x, y, r * 1.9, col, alpha=.18)
            c.disc(x, y, r * 1.75, col, max(1.0, r * .28)); c.disc(x, y, r, col)
        elif tier: c.disc(x, y, r, col)
        else: c.disc(x, y, r * .62, k.bg); c.disc(x, y, r * .72, col, max(1.0, r * .24))

    def dome(s, x, y, w, h):
        """the sky from below the antenna: middle = overhead, edge = horizon, north up, east right as on a map"""
        S, k, c = s.S, s.k, s.c; z = s.z(14, 11); m = z * 1.35; R = min(w, h) / 2 - m; cx, cy = round(x + w / 2) + .5, round(y + h / 2) + .5; at = lambda az, el, f=1: (cx + f * R * (90 - el) / 90 * math.sin(math.radians(az)), cy - f * R * (90 - el) / 90 * math.cos(math.radians(az))); thin = max(1.0, 1.1 * s.u)
        if not k.eink:
            n = 16
            for i in range(n): f = i / (n - 1); c.disc(cx, cy, R * (1 - i / n), (round(1 + 3 * f), round(6 + 17 * f), round(9 + 20 * f)))
        for a in range(0, 360, 10):
            if a % 90: c.line([at(a, 0), at(a, 0, 1 - (.045 if a % 30 == 0 else .022))], thin, k.dim if k.eink else k.grid)
        for el in (60, 30): c.disc(cx, cy, R * (90 - el) / 90 + thin / 2, k.grid, thin)
        for a in (0, 90): c.line([at(a, 0), at(a + 180, 0)], thin, k.grid)
        c.disc(cx, cy, R + thin, k.fg if k.eink else (40, 120, 132), max(1.4, 1.8 * s.u))
        for a, t in ((0, "N"), (90, "E"), (180, "S"), (270, "W")): px, py = at(a, 0, 1 + m * .56 / R); s.c.text(px, py + z * .37, t, z, k.fg if t == "N" else k.dim, True, center=True)
        up = sorted(S["up"], key=lambda q: ({"decoded": 2, "carrier": 1}.get(q["tier"], 0), q["el"])); r = max(3.0, (5.4 if min(w, h) > 250 * s.u else 4.4) * s.u); low = [q for q in up if q["g"] == "d2c"]; tracks = [q for q in up if q["tier"] == "decoded"] + [q for q in low if not q["tier"]][-10:]
        for q in tracks:
            for past in (True, False):
                P = [at(a, max(0, e)) for t, a, e in q["trk"] if (t <= 0 if past else t >= 0)]
                if q["tier"]: c.line(P, 2.2 * s.u if past else 1.6 * s.u, k.em, 1.0 if past or k.eink else .55)
                elif past or k.bold is False: c.line(P, thin, k.dim, (.75 if past else .28) if not k.eink else 1.0 if past else .5)
        for q in up: s.mark(*at(q["az"], q["el"]), r if q["tier"] else r * .82, q["tier"])
        # names: the heard ones first, they may cover predicted ones; then the highest, only where they cover nothing
        z = s.z(13, 10); H = z * .74; busy, small = [], []
        for q in up: px, py = at(q["az"], q["el"]); g = r * (1.9 if q["tier"] == "decoded" else 1.1); (busy if q["tier"] else small).append((px - g, py - g, px + g, py + g))
        busy += [(px - m * .5, py - m * .5, px + m * .5, py + m * .5) for a in (0, 90, 180, 270) for px, py in [at(a, 0, 1 + m * .56 / R)]]
        free = lambda b, L: b[0] >= x + 1 and b[2] <= x + w - 1 and b[1] >= y and b[3] <= y + h and not any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in L)
        for q in list(reversed(up))[:6 + sum(bool(q["tier"]) for q in up)]:
            short = q["short"]; bold = q["tier"] == "decoded" or k.bold; px, py = at(q["az"], q["el"]); g = r * 1.9 + 3
            spot = next(((t, bx, by, b) for t in ((q["name"], short) if q["tier"] else (q["name"],) if R > 190 * s.u else (short,)) for W in (wide(t, z, bold),) for bx, by in ((px + g, py + H / 2), (px - g - W, py + H / 2), (px - W / 2, py - g), (px - W / 2, py + g + H), (px + g, py - g * .7), (px + g, py + g * .7 + H), (px - g - W, py - g * .7), (px - g - W, py + g * .7 + H))
                         for b in ((bx - 2, by - H - 2, bx + W + 2, by + 3),) if free(b, busy if q["tier"] else busy + small)), None)
            if spot: t, bx, by, b = spot; busy.append(b); c.box(b[0], b[1], b[2] - b[0], b[3] - b[1], 3, k.bg if k.eink else (2, 11, 15), alpha=1.0 if k.eink else .8); c.text(bx, by, t, z, k.tier(q["tier"]) if q["tier"] else k.dim, bold)
        if not S["ready"]: s.c.text(cx, cy + R * .3, "waiting for orbital elements", z, k.dim, center=True)

    def figures(s, x, y, w):
        S, k = s.S, s.k
        if w < 190: return y                                              # no room on the smallest screens
        z = s.z(34, 20); l = s.z(12.5, 10); n = 3
        for i, (v, t, col) in enumerate(((S["named"], "satellites decoded", k.em), (len(S["up"]), "overhead now", k.cy), (S["cells"], "tower cells", k.am))):
            q = x + w * i / n; s.c.text(q, y + z * .75, str(v), z, col, True); s.text(q, y + z * .75 + l * 1.45, t if wide(t, l, k.bold) < w / n - 6 else ("decoded", "overhead", "towers")[i], l, k.dim, room=w / n - 6)
        return y + z * .75 + l * 1.95

    def title(s, x, y, w, t, more=""):
        z = s.z(13, 11); a = s.text(x, y + z, t, z, s.k.fg, True); s.text(x + w, y + z, more, s.z(12, 10), s.k.dim, right=True) if more and wide(more, s.z(12, 10), s.k.bold) < w - a - 12 else 0; s.rule(x, y + z * 1.65, w); return y + z * 1.65 + 1

    def ago(s, t): return ago(s.S["now"] - t)

    def rows(s, x, y, w, h, R, big=1.0):
        """R: (tier, name, line below, right, right below). As many as fit"""
        k = s.k; z, l = s.z(15.5 * big, 12), s.z(12.5 * big, 10); step = round((z + l) * 1.62); n = max(0, int((h + step * .12) // step))
        if not n: return
        if not R: s.text(x, y + step * .6, "Nothing decoded yet", z, k.dim, room=w); return
        step = min(h / min(n, len(R)), step * 1.25) if len(R) >= n else step
        for i, (tier, a, b, c, d) in enumerate(R[:n]):
            if w < 200: d = d.replace(" ago", "")
            q = y + i * step; base = q + step * .5 - l * .12; r = z * .27; s.mark(x + r * 2.1, base - z * .27, r, tier); X = x + z * 1.55; e = max(wide(c, z, True), wide(d, l, k.bold)) + z * .7; room = w - (X - x) - e
            if wide(a, z, True) > room: a = re.sub(r"^[A-Z]+-(\d+)$", r"Sat \1", a)
            if wide(b, l, k.bold) > room: b = b.split(" \u00b7 ")[0]
            s.text(X, base, a, z, k.fg, True, room=room); s.text(X, base + l * 1.42, b, l, k.dim, room=room); s.text(x + w, base, c, z, k.tier(tier) if tier else k.fg, True, right=True); s.text(x + w, base + l * 1.42, d, l, k.dim, right=True)
            if i + 1 < min(n, len(R)): s.rule(X, q + step - 1, w - (X - x))

    def decoded(s): return [(d["tier"], d["name"], d["what"] + " \u00b7 " + d["more"], d["value"], s.ago(d["t"]) + " ago") for d in s.S["decodes"]]
    def craft(s): return [(q["tier"], q["name"], {"decoded": "heard and decoded", "carrier": "its band is heard"}.get(q["tier"], "predicted from its orbit"), SIDES[round(q["az"] / 45) % 8], "about %d\u00b0 up" % (10 * round(q["el"] / 10))) for q in s.S["up"]]

    def bands(s, x, y, w, h, n=7):
        """small spectra: with the antenna, and in grey with the antenna switch released. A board without a switch has no control, so all of it is grey"""
        k, c, B = s.k, s.c, sorted(s.S["bands"], key=lambda b: -b["t"])[:n]; l = s.z(11.5, 9); y = s.title(x, y, w, "Band activity", "MHz, " + sweep_age(B, s.S["now"])) + round(5 * s.u); H = s.pad * .2 + s.z(13, 11) * 1.65; h -= H + 5 * s.u
        if not B: s.text(x, y + l * 2, "no sweep yet", l, k.dim); return
        n = min(n, len(B)); gap = max(5, round(9 * s.u)); W = (w - gap * (n - 1)) / n; B.sort(key=lambda b: b["key"])
        for i, b in enumerate(B):
            X = round(x + i * (W + gap)); iw = round(W); G = max(6, round(h - l * 1.7)); lo = min(min(b["ctl"]), min(b["avg"])) - 1; hi = max(max(b["avg"]), lo + 12); bars = max(8, min(iw // 2, len(b["avg"]))); top = lambda V, j: max(V[len(V) * j // bars:max(len(V) * j // bars + 1, len(V) * (j + 1) // bars)])
            base = round(y + G)
            for j in range(bars):
                a, z0 = top(b["avg"], j), top(b["ctl"], j); x0, x1 = X + iw * j // bars, max(X + iw * j // bars + 1, X + iw * (j + 1) // bars - (1 if iw // bars > 2 else 0)); H1, H0 = (max(1, round((v - lo) / (hi - lo) * (G - 1))) for v in (a, min(a, z0)))
                c.rect(x0, base - H1, x1 - x0, H1, k.em if a - z0 > 1.5 and not k.eink else k.fg if k.eink and a - z0 > 1.5 else k.line if not k.bold else k.bg)
                if a - z0 > 1.5 and H1 > H0 and not k.eink: c.rect(x0, base - H0, x1 - x0, H0, (22, 92, 70))
            c.rect(X, base, iw, max(1, round(s.u)), k.dim); t = b["key"].replace("-", "\u2013"); t = t if wide(t, l, k.bold) <= iw + gap - 3 else t.split("\u2013")[0]; s.text(X, base + l * 1.35, t, l, k.dim)

    def radar(s):
        """the sky as large as the screen, everything else in its corners"""
        S, k, p, w, h = s.S, s.k, s.pad, s.w, s.h; s.dome((w - h) / 2, 0, h, h); room = (w - h) / 2 + h * .17; z, l, f = s.z(19, 13), s.z(12.5, 10), s.z(40, 22)
        words = (s.o["title"] or TITLE).split(" "); y = p + z * .75
        while words:                                                      # the title, broken where the circle comes near
            n = next((n for n in range(len(words), 0, -1) if wide(" ".join(words[:n]), z, True) <= room - p), 1); s.text(p, y, " ".join(words[:n]), z, k.fg, True, room=room - p); words = words[n:]; y += z * 1.25; room -= z * .5
        s.c.text(w - p, p + z * .75, time.strftime("%H:%M" if k.eink else "%H:%M:%S", time.gmtime(S["now"])) + " UTC", z, k.fg, k.bold, right=True); y = p + z * 2
        for t, col, fill in s.state(): s.tag(w - p, y, t, col, fill, right=True); y += l * 2.1
        for i, (v, t, col) in enumerate(((S["named"], "decoded", k.em), (len(S["up"]), "overhead", k.cy))): y = h - p - (1 - i) * (f + l * 1.3); s.c.text(p, y - l * 1.35, str(v), f, col, True); s.text(p, y, t, l, k.dim)
        y = h - p
        for t, tier in (("predicted", None), ("band heard", "carrier"), ("decoded", "decoded")): x = w - p - s.text(w - p, y, t, l, k.dim, right=True); s.mark(x - l, y - l * .36, l * .32, tier); y -= l * 1.75
        if S["demo"]: s.text(w - p, y - l * .2, "synthetic", l, k.am, right=True)

    def draw(s):
        o, p = s.o, s.pad
        if o["view"] == "radar" and s.wide: s.radar(); return s.c.turned(o["rotate"])
        top = s.head(); end = s.foot(); w, h = s.w, end - top; v = o["view"]; bands = o["show_bands"] and s.u > .5; X, W = p, w - 2 * p; D = s.decoded() if o["show_decodes"] or v == "decodes" else None
        if v == "radar":
            dh = min(h - 4, w); s.dome(0, top + 2, w, dh)
            if top + dh + p < end: q = s.figures(X, top + dh, W) + p * .3; a = s.title(X, q, W, "Overhead") + 2; s.rows(X, a, W, end - a - p * .5, s.craft())
        elif v == "decodes":
            q = top + p * .8; bh = round(86 * s.u) if bands else 0; q = s.figures(X, q, W) + p * .3; q = s.title(X, q, W, "Recent decodes", "strength \u00b7 age") + 2; s.rows(X, q, W, end - bh - q - p * .5, D, 1.22); bands and s.bands(X, end - bh, W, bh - p * .4)
        elif s.wide:
            sky = v == "sky"; dw = min(h, round(w * (.53 if not sky else .56))); s.dome(p * .4, top + 2, dw, h - 4); x = round(p * 1.2 + dw); W = w - x - p; q = s.figures(x, top + p * .8, W) + p * .3; bh = round((92 if not sky else 0) * s.u) if bands else 0; room = end - bh - q - p * .5
            if sky or D is None:
                half = room if D is None else room * .56; a = s.title(x, q, W, "Overhead", "side, height") + 2; s.rows(x, a, W, q + half - a, s.craft())
                if D is not None: q += half + p * .3; a = s.title(x, q, W, "Recent decodes") + 2; s.rows(x, a, W, end - a - p * .3, D)
            else: a = s.title(x, q, W, "Recent decodes") + 2; s.rows(x, a, W, q + room - a, D)
            if bh: s.bands(x, end - bh, W, bh - p * .4)
        else:
            dh = min(w, round(h * .55)); s.dome(0, top + 2, w, dh - 4); q = s.figures(X, top + dh + p * .2, W) + p * .3; bh = round(86 * s.u) if bands and v != "sky" else 0; a = s.title(X, q, W, "Overhead" if v == "sky" or D is None else "Recent decodes") + 2; s.rows(X, a, W, end - bh - a - p * .5, s.craft() if v == "sky" or D is None else D); bh and s.bands(X, end - bh, W, bh - p * .4)
        return s.c.turned(o["rotate"])


# ---------- files ----------
def packed(w, h, rgb, bits):
    """grey picture -> rows of 1, 2 or 8 bits per pixel. Two greys with 1 bit, else four"""
    lv = rgb[1::3].translate(bytes((v >= 128) if bits == 1 else round(v / 85) for v in range(256))); n = 8 // bits; pad = -w % n
    if pad: lv = b"".join(lv[i:i + w] + bytes(pad) for i in range(0, w * h, w))
    v = 0
    for i in range(n): v = v << bits | int.from_bytes(lv[i::n], "big")
    return (w + pad) // n, v.to_bytes(len(lv) // n, "big")


def png(w, h, rgb, grey=0):
    """grey: 0 colour, else bits per pixel"""
    n, b = packed(w, h, rgb, grey) if grey else (3 * w, rgb); chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, grey or 8, 0 if grey else 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + b[i:i + n] for i in range(0, n * h, n)), 6)) + chunk(b"IEND", b"")


def bmp(w, h, rgb, grey=0):
    """24 bit, or for e-ink 1 or 8 bit with a table of greys: the kinds that small readers know. Last row first, as they expect"""
    if grey: n, b = packed(w, h, rgb, 1 if grey == 1 else 8); table = b"".join(bytes((v, v, v, 0)) for v in ((0, 255) if grey == 1 else (0, 85, 170, 255)))
    else: a = bytearray(rgb); a[0::3], a[2::3] = rgb[2::3], rgb[0::3]; n, b, table = 3 * w, bytes(a), b""
    fill = bytes(-n % 4); data = b"".join(b[i:i + n] + fill for i in range(n * (h - 1), -1, -n)); at = 54 + len(table)
    return struct.pack("<2sIHHI", b"BM", at + len(data), 0, 0, at) + struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24 if not grey else 1 if grey == 1 else 8, 0, len(data), 2835, 2835, len(table) // 4, 0) + table + data


# Standard ITU-T T.81 Annex K tables for baseline JFIF JPEG (4:4:4 so thin colored text on pure black stays crisp)
_ZZ = (
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
)
_QY = (
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
)
_QC = (
    17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
)
_HDY = ((0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0), tuple(range(12)))
_HDC = ((0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0), tuple(range(12)))
_HAY = (
    (0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 125),
    (0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
     0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0,
     0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0a, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x25, 0x26, 0x27, 0x28,
     0x29, 0x2a, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
     0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
     0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
     0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7,
     0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3, 0xc4, 0xc5,
     0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda, 0xe1, 0xe2,
     0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
     0xf9, 0xfa),
)
_HAC = (
    (0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 119),
    (0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
     0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91, 0xa1, 0xb1, 0xc1, 0x09, 0x23, 0x33, 0x52, 0xf0,
     0x15, 0x62, 0x72, 0xd1, 0x0a, 0x16, 0x24, 0x34, 0xe1, 0x25, 0xf1, 0x17, 0x18, 0x19, 0x1a, 0x26,
     0x27, 0x28, 0x29, 0x2a, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
     0x49, 0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
     0x69, 0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
     0x88, 0x89, 0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5,
     0xa6, 0xa7, 0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3,
     0xc4, 0xc5, 0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda,
     0xe2, 0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
     0xf9, 0xfa),
)


@functools.cache
def _jpg_tables():
    def huff(bits, vals):
        t, c, k = {}, 0, 0
        for n, m in enumerate(bits, 1):
            for _ in range(m): t[vals[k]] = (c, n); c += 1; k += 1
            c <<= 1
        return t
    d = [tuple((.5 / math.sqrt(2) if u == 0 else .5) * math.cos((2 * x + 1) * u * math.pi / 16) for x in range(8)) for u in range(8)]
    vli = {0: (0, 0)}
    for v in range(1, 2048): n = v.bit_length(); vli[v] = (n, v); vli[-v] = (n, ((1 << n) - 1) - v)
    hdy, hdc, hay, hac = (huff(*t) for t in (_HDY, _HDC, _HAY, _HAC))
    dht = b"".join(struct.pack(">BBH", 0xff, 0xc4, 3 + len(b) + len(v)) + bytes([i, *b, *v]) for i, (b, v) in ((0x00, _HDY), (0x10, _HAY), (0x01, _HDC), (0x11, _HAC)))
    return tuple(d), vli, hdy, hdc, hay, hac, dht


def _numpy():
    try:
        import numpy as np
        return np
    except ImportError:
        return None


def _jpg_pack(blocks_y, blocks_cb, blocks_cr, has_y, has_cb, has_cr):
    """quantized zigzag sequences -> stuffed baseline scan bytes"""
    _, vli, hdy, hdc, hay, hac, _ = _jpg_tables()
    eob_y, zrl_y = hay[0x00], hay[0xf0]
    eob_c, zrl_c = hac[0x00], hac[0xf0]
    zero_y = (hdy[0][0] << eob_y[1] | eob_y[0], hdy[0][1] + eob_y[1])
    zero_c = (hdc[0][0] << eob_c[1] | eob_c[0], hdc[0][1] + eob_c[1])
    out = bytearray(); acc = 0; nb = 0; py = pb = pr = 0

    def emit_block(blk, has_ac, prev, hd, ha, eob, zrl, z0):
        nonlocal acc, nb
        dc = blk[0]; diff = dc - prev
        if diff == 0 and not has_ac:
            acc = (acc << z0[1]) | z0[0]; nb += z0[1]
            if nb >= 32: nb -= 32; out.extend(((acc >> nb) & 0xffffffff).to_bytes(4, "big")); acc &= (1 << nb) - 1
            return dc
        sz, bt = vli[diff]; hc, hl = hd[sz]
        acc = (acc << (hl + sz)) | (hc << sz) | bt; nb += hl + sz
        if not has_ac:
            acc = (acc << eob[1]) | eob[0]; nb += eob[1]
            if nb >= 32: nb -= 32; out.extend(((acc >> nb) & 0xffffffff).to_bytes(4, "big")); acc &= (1 << nb) - 1
            return dc
        run = 0; last = 63
        while last > 0 and blk[last] == 0: last -= 1
        for i in range(1, last + 1):
            v = blk[i]
            if v == 0: run += 1; continue
            while run >= 16:
                acc = (acc << zrl[1]) | zrl[0]; nb += zrl[1]; run -= 16
                if nb >= 32: nb -= 32; out.extend(((acc >> nb) & 0xffffffff).to_bytes(4, "big")); acc &= (1 << nb) - 1
            sz, bt = vli[v]; hc, hl = ha[(run << 4) | sz]
            acc = (acc << (hl + sz)) | (hc << sz) | bt; nb += hl + sz; run = 0
            if nb >= 32: nb -= 32; out.extend(((acc >> nb) & 0xffffffff).to_bytes(4, "big")); acc &= (1 << nb) - 1
        if last < 63:
            acc = (acc << eob[1]) | eob[0]; nb += eob[1]
        if nb >= 32: nb -= 32; out.extend(((acc >> nb) & 0xffffffff).to_bytes(4, "big")); acc &= (1 << nb) - 1
        return dc

    for by, bb, br, hy, hb, hr in zip(blocks_y, blocks_cb, blocks_cr, has_y, has_cb, has_cr):
        py = emit_block(by, hy, py, hdy, hay, eob_y, zrl_y, zero_y)
        pb = emit_block(bb, hb, pb, hdc, hac, eob_c, zrl_c, zero_c)
        pr = emit_block(br, hr, pr, hdc, hac, eob_c, zrl_c, zero_c)
    pad = -nb & 7
    if pad: acc = (acc << pad) | ((1 << pad) - 1); nb += pad
    if nb: out.extend(acc.to_bytes(nb // 8, "big"))
    return bytes(out).replace(b"\xff", b"\xff\x00")


def jpg(w, h, rgb, quality=85):
    """baseline JFIF JPEG (4:4:4 YCbCr). Uses NumPy for the 8x8 DCT when installed, pure stdlib otherwise"""
    q = max(1, min(100, int(quality))); scale = 5000 // q if q < 50 else 200 - 2 * q
    qy = [max(1, min(255, (v * scale + 50) // 100)) for v in _QY]
    qc = [max(1, min(255, (v * scale + 50) // 100)) for v in _QC]
    D, _, _, _, _, _, dht = _jpg_tables()
    bw, bh = (w + 7) // 8, (h + 7) // 8; pw, ph = bw * 8, bh * 8
    np = _numpy()
    if np is not None:
        im = np.frombuffer(rgb, dtype=np.uint8).reshape(h, w, 3)
        if pw != w or ph != h:
            im = np.pad(im, ((0, ph - h), (0, pw - w), (0, 0)), mode="edge")
        im = im.astype(np.float32)
        M = np.array([[.299, .587, .114], [-.168736, -.331264, .5], [.5, -.418688, -.081312]], dtype=np.float32)
        ycc = np.clip(im @ M.T + np.array([-128.0, 0.0, 0.0], dtype=np.float32), -128.0, 127.0)
        C = np.array(D, dtype=np.float32); CT = C.T; zz = np.array(_ZZ, dtype=np.intp)
        iqy = (1.0 / np.array(qy, dtype=np.float32)).reshape(8, 8)
        iqc = (1.0 / np.array(qc, dtype=np.float32)).reshape(8, 8)
        ch = []
        for idx, iq in ((0, iqy), (1, iqc), (2, iqc)):
            blk = ycc[:, :, idx].reshape(bh, 8, bw, 8).transpose(0, 2, 1, 3)
            dct = np.rint((C @ blk @ CT) * iq).astype(np.int16)
            flat = np.clip(dct.reshape(-1, 64)[:, zz], -1023, 1023)
            ch.append((flat.tolist(), np.any(flat[:, 1:], axis=1).tolist()))
        scan = _jpg_pack(ch[0][0], ch[1][0], ch[2][0], ch[0][1], ch[1][1], ch[2][1])
    else:
        iqy = [1.0 / v for v in qy]; iqc = [1.0 / v for v in qc]
        d0, d1, d2, d3, d4, d5, d6, d7 = D; zz = _ZZ
        row_b = 3 * w; pad_x = pw - w
        rows = [rgb[y * row_b:(y + 1) * row_b] + (rgb[(y + 1) * row_b - 3:(y + 1) * row_b] * pad_x if pad_x else b"") for y in range(h)]
        if ph != h: rows.extend([rows[-1]] * (ph - h))
        by_l, bb_l, br_l, hy_l, hb_l, hr_l = [], [], [], [], [], []
        zeros64 = [0] * 64

        def dct_q(pix, iq):
            tmp = [0.0] * 64
            for r in range(8):
                o = r * 8; p0, p1, p2, p3, p4, p5, p6, p7 = pix[o:o + 8]
                tmp[o]     = d0[0] * p0 + d0[1] * p1 + d0[2] * p2 + d0[3] * p3 + d0[4] * p4 + d0[5] * p5 + d0[6] * p6 + d0[7] * p7
                tmp[o + 1] = d1[0] * p0 + d1[1] * p1 + d1[2] * p2 + d1[3] * p3 + d1[4] * p4 + d1[5] * p5 + d1[6] * p6 + d1[7] * p7
                tmp[o + 2] = d2[0] * p0 + d2[1] * p1 + d2[2] * p2 + d2[3] * p3 + d2[4] * p4 + d2[5] * p5 + d2[6] * p6 + d2[7] * p7
                tmp[o + 3] = d3[0] * p0 + d3[1] * p1 + d3[2] * p2 + d3[3] * p3 + d3[4] * p4 + d3[5] * p5 + d3[6] * p6 + d3[7] * p7
                tmp[o + 4] = d4[0] * p0 + d4[1] * p1 + d4[2] * p2 + d4[3] * p3 + d4[4] * p4 + d4[5] * p5 + d4[6] * p6 + d4[7] * p7
                tmp[o + 5] = d5[0] * p0 + d5[1] * p1 + d5[2] * p2 + d5[3] * p3 + d5[4] * p4 + d5[5] * p5 + d5[6] * p6 + d5[7] * p7
                tmp[o + 6] = d6[0] * p0 + d6[1] * p1 + d6[2] * p2 + d6[3] * p3 + d6[4] * p4 + d6[5] * p5 + d6[6] * p6 + d6[7] * p7
                tmp[o + 7] = d7[0] * p0 + d7[1] * p1 + d7[2] * p2 + d7[3] * p3 + d7[4] * p4 + d7[5] * p5 + d7[6] * p6 + d7[7] * p7
            out = [0] * 64
            for c in range(8):
                t0, t1, t2, t3, t4, t5, t6, t7 = tmp[c], tmp[c + 8], tmp[c + 16], tmp[c + 24], tmp[c + 32], tmp[c + 40], tmp[c + 48], tmp[c + 56]
                for u, du in enumerate(D):
                    k = u * 8 + c
                    v = round((du[0] * t0 + du[1] * t1 + du[2] * t2 + du[3] * t3 + du[4] * t4 + du[5] * t5 + du[6] * t6 + du[7] * t7) * iq[k])
                    out[k] = 1023 if v > 1023 else -1023 if v < -1023 else v
            z = [out[i] for i in zz]
            return z, any(z[1:])

        for gy in range(0, ph, 8):
            r8 = rows[gy:gy + 8]
            for gx in range(0, pw * 3, 24):
                p0 = r8[0][gx:gx + 3]; flat_row = p0 * 8
                if all(row[gx:gx + 24] == flat_row for row in r8):
                    R, G, B = p0[0], p0[1], p0[2]
                    yv = max(-128.0, min(127.0, .299 * R + .587 * G + .114 * B - 128.0))
                    bv = max(-128.0, min(127.0, -.168736 * R - .331264 * G + .5 * B))
                    rv = max(-128.0, min(127.0, .5 * R - .418688 * G - .081312 * B))
                    dy = max(-1023, min(1023, round(8.0 * yv * iqy[0])))
                    db = max(-1023, min(1023, round(8.0 * bv * iqc[0])))
                    dr = max(-1023, min(1023, round(8.0 * rv * iqc[0])))
                    by_l.append([dy] + zeros64[1:] if dy else zeros64); hy_l.append(False)
                    bb_l.append([db] + zeros64[1:] if db else zeros64); hb_l.append(False)
                    br_l.append([dr] + zeros64[1:] if dr else zeros64); hr_l.append(False)
                    continue
                yp, bp, rp = [], [], []
                for row in r8:
                    sl = row[gx:gx + 24]
                    for i in range(0, 24, 3):
                        R, G, B = sl[i], sl[i + 1], sl[i + 2]
                        yp.append(max(-128.0, min(127.0, .299 * R + .587 * G + .114 * B - 128.0)))
                        bp.append(max(-128.0, min(127.0, -.168736 * R - .331264 * G + .5 * B)))
                        rp.append(max(-128.0, min(127.0, .5 * R - .418688 * G - .081312 * B)))
                zy, hy = dct_q(yp, iqy); zb, hb = dct_q(bp, iqc); zr, hr = dct_q(rp, iqc)
                by_l.append(zy); hy_l.append(hy); bb_l.append(zb); hb_l.append(hb); br_l.append(zr); hr_l.append(hr)
        scan = _jpg_pack(by_l, bb_l, br_l, hy_l, hb_l, hr_l)
    seg = lambda m, d: struct.pack(">BBH", 0xff, m, len(d) + 2) + d
    app0 = seg(0xe0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    dqt = seg(0xdb, bytes([0, *(qy[i] for i in _ZZ)])) + seg(0xdb, bytes([1, *(qc[i] for i in _ZZ)]))
    sof0 = seg(0xc0, struct.pack(">BHHB", 8, h, w, 3) + bytes((1, 0x11, 0, 2, 0x11, 1, 3, 0x11, 1)))
    sos = seg(0xda, bytes((3, 1, 0x00, 2, 0x11, 3, 0x11, 0, 63, 0)))
    return b"\xff\xd8" + app0 + dqt + sof0 + dht + sos + scan + b"\xff\xd9"


def icon(n):
    """the app icon as PNG: iOS takes no SVG for the home screen"""
    c = Canvas(n, n, (0, 0, 0)); k = Ink("dark", 2); m = n / 2
    for r, w, col in ((.36, .022, (24, 92, 84)), (.235, .022, (30, 130, 110))): c.disc(m, m, n * r, col, n * w)
    c.line([(m + .36 * n * math.cos(t / 40), m - .2 * n * math.sin(t / 40) - .06 * n) for t in range(12, 115)], n * .02, k.cy); c.disc(m, m, n * .13, k.em, alpha=.25); c.disc(m, m, n * .085, k.em); a = .9; c.disc(m + .36 * n * math.cos(a), m - .2 * n * math.sin(a) - .06 * n, n * .042, k.am)
    return png(n, n, bytes(c.b))


class Busy(Exception): "too many pictures at once"


class Frames:
    """one picture at a time, and the same picture for everybody who asks within two seconds: many frames must not take the computer away from the receiver"""
    def __init__(s): s.lock, s.kept = threading.Lock(), {}

    def get(s, kind, o, make):
        key = (kind, *sorted(o.items()))
        if not s.lock.acquire(timeout=10): raise Busy
        try:
            now = time.monotonic(); s.kept = {k: v for k, v in s.kept.items() if now - v[0] < 2}
            if key not in s.kept:
                grey = o["bits"] if o["palette"] == "eink" else 0; p = Picture(make(), o).draw()
                if kind == "mjpeg": b = jpg(*p, 70); b = jpg(*p, 55) if len(b) > 115000 and p[0] * p[1] <= 1280 * 720 else b
                else: b = jpg(*p) if kind == "jpg" else (png if kind == "png" else bmp)(*p, grey)
                s.kept[key] = time.monotonic(), b
            return s.kept[key][1]
        finally: s.lock.release()
