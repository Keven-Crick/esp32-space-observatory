"""federation.py: reporting to a collector. OFF unless AGGREGATOR_URL is set; then one summary every 10 minutes and nothing else.

What is sent is built field by field from counters and checked against collector/schema.py before it leaves. The place is the centre of a grid cell (0.5 degrees by default) or nothing.
Never sent: coordinates, Doppler, delays, area codes, cell numbers, exact times, raw messages, network names, addresses. Your internet address is visible to the collector, as for any web request.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, http.client, json, math, os, pathlib, re, secrets, sys, threading, time, urllib.error, urllib.parse, urllib.request
import attribution
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from collector import schema                                             # noqa: E402  by its full name: ESP-IDF brings a package called schema, too
PERIOD = 600


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(s, *a): return None                             # a redirect could carry the token to somebody else


def base(url, token=""):
    u = urllib.parse.urlsplit(url); local = u.hostname in ("127.0.0.1", "localhost", "::1")
    try: _ = u.port
    except ValueError: raise SystemExit("collector address: https://host[:port][/path]") from None
    if u.scheme not in ("http", "https") or not u.hostname or u.username is not None or u.password is not None or u.query or u.fragment: raise SystemExit("collector address: https://host[:port][/path]")
    if token and u.scheme == "http" and not local: raise SystemExit("AGGREGATOR_TOKEN would travel unencrypted: use https")
    return url.rstrip("/")


def request(url, body=None, token="", limit=1 << 20):
    h = {"User-Agent": "esp32-space-observatory", "Accept": "application/json", **({"Content-Type": "application/json"} if body else {}), **({"Authorization": "Bearer " + token} if token else {})}
    with urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, data=body, headers=h), timeout=15) as r:
        b = r.read(limit + 1)
        if len(b) > limit: raise ValueError("answer too long")
        return json.loads(b, parse_constant=lambda _: None)


def station_key(folder):
    """random, made once; it has nothing to do with the hardware"""
    p = pathlib.Path(folder) / "station_key"
    try:
        with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f: f.write(secrets.token_hex(16))
    except FileExistsError: pass
    k = p.read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{32}", k): raise SystemExit("station_key: corrupt key file")
    return k


def summary(cfg, records, start, key, demo=False):
    """records: what the receiver emitted in the 10 minutes from start"""
    clamp = lambda v, lo, hi: lo if not (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)) else max(lo, min(hi, v))
    of = lambda t: [r for r in records if r.get("type") == t]; prec = cfg["SHARE_LOCATION_PRECISION"]; S = of("sat_detection"); named = sorted({r["match"]["name"] for r in S if (r.get("match") or {}).get("tier") == attribution.MOVING}); B = {r["band"]: r for r in of("band")}
    chip = next((r["chip"] for r in reversed(records) if r.get("chip")), "esp32c6"); hw = [chip[:5] + "-" * (len(chip) > 5) + chip[5:]] + (["antenna-external" if cfg["ANTENNA"] else "antenna-ceramic"] if chip == "esp32c6" else []) + sorted({a.strip() for a in cfg["ADDONS"].split(",")} & set(schema.TAGS)) + (["demo"] if demo else [])
    r = dict(schema=schema.SCHEMA, rx_only=True, station=dict(key=key, precision=prec, grid=schema.to_grid(cfg["LAT"], cfg["LON"], prec), hardware=list(dict.fromkeys(hw))),
             period={"from": datetime.datetime.fromtimestamp(start // PERIOD * PERIOD, datetime.UTC).strftime("%Y-%m-%dT%H:%MZ"), "minutes": 10},
             satellites=dict(dwells=min(1000, len(of("sat_dwell"))), cells=min(1000, len(S)), sib1=min(1000, sum(bool(q.get("sib1")) for q in S)), best_sigma=round(clamp(max((q.get("mib_sigma", 0.0) for q in S if isinstance(q.get("mib_sigma"), (int, float)) and not isinstance(q.get("mib_sigma"), bool) and math.isfinite(q["mib_sigma"])), default=0.0), 0.0, 10000.0))),
             bands=[dict(band=k, floor_db=round(clamp(b.get("floor_db"), -200.0, 200.0)), excess_db=round(clamp(b.get("external_excess_db"), -200.0, 200.0))) for k, b in sorted(B.items()) if k in schema.BANDS and b.get("control")], cells=dict(lte=min(1000, len({(c["fc_mhz"], c["pci"]) for c in of("cell") if c["tech"] == "LTE"})), nr=min(1000, len({(c["fc_mhz"], c["pci"]) for c in of("cell") if c["tech"] == "5G NR"}))))
    if cfg["STATION_NAME"]: r["station"]["name"] = cfg["STATION_NAME"]
    if prec == "grid": r["satellites"]["names"] = named[:64]      # who is overhead narrows the place down to about a grid cell, so not with a coarser setting
    return schema.check(r)


class Reporter:
    """collects records and reports once per period. Without AGGREGATOR_URL there is no object, no thread and no key file"""
    KEEP = frozenset(("sat_dwell", "sat_detection", "band", "cell", "health"))

    def __init__(s, cfg, stop, demo=False, period=PERIOD):
        if not cfg["LAT"] and not cfg["LON"] and cfg["SHARE_LOCATION_PRECISION"] != "none": raise SystemExit("AGGREGATOR_URL is set, but LAT and LON are not. Set them, or SHARE_LOCATION_PRECISION=none")
        if cfg["STATION_NAME"] and not re.fullmatch(r"[^\W_][\w .()-]{0,39}", cfg["STATION_NAME"]): raise SystemExit("STATION_NAME: not allowed")
        s.cfg, s.url, s.demo, s.period, s.stop, s.lock, s.rows, s.status = cfg, base(cfg["AGGREGATOR_URL"], cfg["AGGREGATOR_TOKEN"]), demo, period, stop, threading.Lock(), [], "waiting"; s.key = station_key(cfg["DATA_DIR"]); threading.Thread(target=s.run, daemon=True).start()

    def add(s, r):
        if r.get("type") not in s.KEEP: return
        with s.lock: s.rows.append(r); del s.rows[:-5000]

    def send(s, start):
        with s.lock: rows, s.rows = s.rows, []
        try: request(s.url + "/api/v1/ingest", json.dumps(summary(s.cfg, rows, start, s.key, s.demo), allow_nan=False).encode(), s.cfg["AGGREGATOR_TOKEN"]); s.status = "reported"
        except schema.Invalid as e: s.status = "not reported: Invalid (%s)" % e
        except (OSError, ValueError, http.client.HTTPException) as e: s.status = "not reported: %s" % type(e).__name__      # lost, not queued: the next one is only minutes away

    def run(s):
        start = time.time()
        while not s.stop.wait(s.period): s.send(start); start = time.time()


def stations(url):
    """stations of a collector, reduced to what the page shows"""
    out = []; a = request(base(url) + "/api/v1/stations", limit=8 << 20); L = a.get("stations", []) if isinstance(a, dict) else None
    if not isinstance(L, list): raise ValueError("no list of stations")
    for q in L[:5000]:
        try:
            if q["lat"] is None: continue
            schema.number(q["lat"], -90, 90, "lat"); schema.number(q["lon"], -180, 180, "lon"); schema.number(q["last_seen"], 0, 1e11, "last_seen")
            if not (isinstance(q["name"], str) and re.fullmatch(r"[\w .()-]{1,40}", q["name"])): raise schema.Invalid("name")
            schema.text(q["id"], r"[0-9a-f]{12}", "id")
            x = (q.get("latest") or {}).get("satellites") or {}; n = lambda k: x[k] if isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool) and math.isfinite(x[k]) else 0; out.append(dict(id=q["id"], name=q["name"], lat=q["lat"], lon=q["lon"], last_seen=q["last_seen"], hardware=[h for h in q.get("hardware", []) if h in schema.TAGS], cells=n("cells"), sib1=n("sib1"), best_sigma=n("best_sigma")))
        except (KeyError, TypeError, AttributeError, schema.Invalid): continue
    return out
