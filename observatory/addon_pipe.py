#!/usr/bin/env python3
"""addon_pipe.py NAME: records of optional external hardware from standard input to the page. Optional external hardware required.

One JSON object per line. The fields of the page are used as they are: title, detail, freq_mhz, ts_utc. Any other JSON works too; its content becomes the detail. Two examples:
  rtl_433 -F json | python3 observatory/addon_pipe.py rtlsdr                           weather sensors around 433 or 915 MHz with an RTL-SDR
  python3 addons/flipper/flipper_bridge.py | python3 observatory/addon_pipe.py flipper  levels and packets below 1 GHz with a Flipper Zero, receive only
A record that also has a "value", a few characters like "-97 dBm", appears in the pictures for photo frames, too; "tier" may be "decoded" or "carrier".
Then name it in the settings, ADDONS=rtlsdr, and start the server. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, json, math, os, pathlib, re, sys
import settings


def convert(r):
    num = next((float(r[k]) for k in ("freq_mhz", "freq", "freq1") if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) and math.isfinite(r[k])), None); rest = {k: v for k, v in r.items() if k not in ("title", "detail", "freq_mhz", "freq", "freq1", "ts_utc", "time")}
    more = {"value": str(r["value"])[:12]} if isinstance(r.get("value"), str) else {}
    if more and r.get("tier") in ("decoded", "carrier"): more["tier"] = r["tier"]
    return dict(ts_utc=r.get("ts_utc") or datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds").replace("+00:00", "Z"), title=str(r.get("title") or r.get("model") or r.get("type") or "record")[:80], detail=str(r.get("detail") or ", ".join("%s %s" % q for q in rest.items()))[:300], freq_mhz=num, **more)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"[a-z0-9-]{1,20}", sys.argv[1]): raise SystemExit(__doc__)
    d = pathlib.Path(settings.load()["DATA_DIR"]) / "addons"; d.mkdir(mode=0o700, parents=True, exist_ok=True); f = d / (sys.argv[1] + ".jsonl")
    for line in sys.stdin:
        try: r = json.loads(line, parse_constant=lambda _: None)
        except ValueError: continue
        if not isinstance(r, dict): continue
        flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if f.exists() and f.stat().st_size > 5 << 20 else os.O_APPEND)
        with open(os.open(f, flags, 0o600), "a") as o: o.write(json.dumps(convert(r), allow_nan=False) + "\n")
