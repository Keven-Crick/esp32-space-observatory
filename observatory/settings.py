"""settings.py: one place for all settings. Order: built-in defaults, config.json, .env, environment. Pure standard library.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import json, math, os, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULTS = dict(
    LAT=0.0, LON=0.0, ALT_KM=0.0,            # where the antenna is. Stays on this computer
    SERIAL_PORT="/dev/ttyACM0", ANTENNA=1,   # ANTENNA: 1 external connector, 0 ceramic antenna on the board
    CLOCK_PPM="", MAX_DIE_C=53.0,            # CLOCK_PPM: crystal error of the board; empty = measure it on an LTE tower
    HTTP_HOST="127.0.0.1", HTTP_PORT=8080, DATA_DIR="data",
    ADDONS="",                               # optional external hardware, for example "rtlsdr,flipper" (docs/OPTIONAL_HARDWARE.md)
    AGGREGATOR_URL="", AGGREGATOR_TOKEN="",  # empty = this station reports to nobody
    SHARE_LOCATION_PRECISION="grid",         # grid: centre of a 0.5 degree cell, coarse: 5 degrees, none: no location at all
    STATION_NAME="", NETWORK_VIEW_URL="")    # NETWORK_VIEW_URL: show the stations of a collector without reporting to it


def load(environ=os.environ, root=ROOT):
    s = dict(DEFAULTS); f = root / "config.json"; given = {}
    if f.exists():
        data = json.loads(f.read_text())
        if not isinstance(data, dict): raise SystemExit("config.json: JSON object expected")
        given.update({k: v for k, v in data.items() if not k.startswith("_")})
    if (root / ".env").exists():
        for line in (root / ".env").read_text().splitlines():
            line = line.strip()
            if line and line[0] != "#" and "=" in line:
                k, v = line.split("=", 1); v = v.strip()
                if len(v) >= 2 and v[0] in "\"'" and v[0] in v[1:]: v = v[1:v.index(v[0], 1)]
                else: v = v.split(" #", 1)[0].strip()
                given[k.strip()] = v
    unknown = set(given) - set(DEFAULTS)
    if unknown: raise SystemExit("unknown setting: " + ", ".join(sorted(unknown)))
    given.update({k: environ[k] for k in DEFAULTS if k in environ})
    for k, v in given.items():
        d = DEFAULTS[k]
        if not isinstance(d, str):
            if isinstance(v, bool): raise SystemExit("%s: %r is not a number" % (k, v))
            try: x = type(d)(v)
            except (ValueError, TypeError): raise SystemExit("%s: %r is not a number" % (k, v)) from None
            if isinstance(x, float) and not math.isfinite(x): raise SystemExit("%s: %r is not a number" % (k, v))
            s[k] = x
        else: s[k] = str(v)
    if not (-90 <= s["LAT"] <= 90 and -180 <= s["LON"] <= 180): raise SystemExit("LAT is -90 to 90, LON is -180 to 180")
    if not (-1 <= s["ALT_KM"] <= 100): raise SystemExit("ALT_KM is -1 to 100")
    if s["ANTENNA"] not in (0, 1): raise SystemExit("ANTENNA is 0 or 1")
    if not (20 <= s["MAX_DIE_C"] <= 100): raise SystemExit("MAX_DIE_C is 20 to 100")
    if not (0 <= s["HTTP_PORT"] <= 65535): raise SystemExit("HTTP_PORT is 0 to 65535")
    if s["CLOCK_PPM"] != "":
        try: ppm = float(s["CLOCK_PPM"])
        except ValueError: raise SystemExit("CLOCK_PPM: %r is not a number" % s["CLOCK_PPM"]) from None
        if not (math.isfinite(ppm) and -500 <= ppm <= 500): raise SystemExit("CLOCK_PPM is -500 to 500")
    if s["SHARE_LOCATION_PRECISION"] not in ("grid", "coarse", "none"): raise SystemExit("SHARE_LOCATION_PRECISION is grid, coarse or none")
    s["DATA_DIR"] = str((root / s["DATA_DIR"]).resolve()); return s
