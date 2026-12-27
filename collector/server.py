#!/usr/bin/env python3
"""server.py: a small collector for many stations. Pure standard library, one file of SQLite, no account system, nothing to install.

  POST /api/v1/ingest     one report (schema.py). With COLLECTOR_TOKEN set it needs  Authorization: Bearer <token>
  GET  /api/v1/stations   all stations of the last days: public name, grid cell, hardware, last report
  GET  /api/v1/feed       newest reports, ?limit=1..200
  GET  /api/v1/health

Settings (environment): COLLECTOR_HOST 127.0.0.1, COLLECTOR_PORT 8090, COLLECTOR_DB collector.sqlite3, COLLECTOR_TOKEN, KEEP_DAYS 30, MAX_REPORTS 200000, MAX_STATIONS 5000,
RATE_PER_MINUTE 30 per sender address (kept in memory only), TRUST_PROXY 0 (1: behind one reverse proxy of yours, take the last address of X-Forwarded-For).
A station proves who it is with a random key. The key is stored as a hash and never shown. No sender address is written anywhere.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import collections, hashlib, hmac, json, os, pathlib, sqlite3, sys, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import schema
SQL = """CREATE TABLE IF NOT EXISTS stations(id TEXT PRIMARY KEY, name TEXT, lat REAL, lon REAL, prec TEXT, hardware TEXT, first INT, last INT, reports INT, key_hash TEXT);
CREATE TABLE IF NOT EXISTS reports(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, at INT, period TEXT, body TEXT, UNIQUE(id, period)); CREATE INDEX IF NOT EXISTS by_time ON reports(at); CREATE INDEX IF NOT EXISTS by_station_seq ON reports(id, seq DESC);"""


class Store:
    def __init__(s, path, days=30, most=200000, stations=5000):
        s.db = sqlite3.connect(path, check_same_thread=False); s.db.executescript("PRAGMA journal_mode=WAL;" + SQL); s.lock, s.days, s.most, s.stations, s.swept = threading.RLock(), days, most, stations, 0.0
        if "key_hash" not in {r[1] for r in s.db.execute("PRAGMA table_info(stations)")}: s.db.execute("ALTER TABLE stations ADD COLUMN key_hash TEXT")
        if path != ":memory:": os.chmod(path, 0o600)

    def sweep(s, now):
        """bounded: old reports go, then the oldest above the limit, then stations without reports"""
        with s.lock:
            if now - s.swept < 60: return
            with s.db:
                s.db.execute("DELETE FROM reports WHERE at < ?", (now - 86400 * s.days,)); s.db.execute("DELETE FROM reports WHERE seq <= (SELECT MAX(seq) FROM reports) - ?", (s.most,)); s.db.execute("DELETE FROM stations WHERE last < ?", (now - 86400 * s.days,))
            s.swept = now

    def add(s, r, now=None):
        now = time.time() if now is None else now; q = r["station"]; kh = hashlib.sha256(q["key"].encode()).hexdigest(); i = kh[:12]; lat, lon = q["grid"] or (None, None); body = json.dumps({k: r[k] for k in ("satellites", "bands", "cells")}, separators=(",", ":"), allow_nan=False)
        with s.lock:
            s.sweep(now)
            with s.db:
                known = s.db.execute("SELECT key_hash FROM stations WHERE id=?", (i,)).fetchone()
                if known is not None:
                    if known[0] is not None and not hmac.compare_digest(known[0], kh): raise PermissionError("station key mismatch")
                elif s.db.execute("SELECT COUNT(*) FROM stations").fetchone()[0] >= s.stations: raise OverflowError("this collector is full")
                new = s.db.execute("INSERT OR IGNORE INTO reports(id, at, period, body) VALUES(?,?,?,?)", (i, int(now), r["period"]["from"], body)).rowcount      # sent twice counts once
                s.db.execute("INSERT INTO stations(id, name, lat, lon, prec, hardware, first, last, reports, key_hash) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, lat=excluded.lat, lon=excluded.lon, prec=excluded.prec, hardware=excluded.hardware, last=excluded.last, reports=reports+?, key_hash=COALESCE(stations.key_hash, excluded.key_hash)", (i, q.get("name") or "station " + i[:4], lat, lon, q["precision"], json.dumps(q["hardware"]), int(now), int(now), new, kh, new))
        return i

    def list(s):
        with s.lock: R = s.db.execute("SELECT s.id, s.name, s.lat, s.lon, s.prec, s.hardware, s.last, s.reports, (SELECT body FROM reports r WHERE r.id = s.id ORDER BY seq DESC LIMIT 1) FROM stations s ORDER BY s.last DESC").fetchall()
        return [dict(id=i, name=n, lat=a, lon=o, precision=p, hardware=json.loads(h), last_seen=t, reports=c, latest=json.loads(b) if b else None) for i, n, a, o, p, h, t, c, b in R]

    def feed(s, limit):
        with s.lock: R = s.db.execute("SELECT r.seq, r.id, s.name, r.at, r.period, r.body FROM reports r JOIN stations s ON s.id = r.id ORDER BY r.seq DESC LIMIT ?", (limit,)).fetchall()
        return [dict(seq=q, station=i, name=n, received=t, period_from=p, **json.loads(b)) for q, i, n, t, p, b in R]


class Rate:
    """token bucket per sender address, in memory, itself bounded"""
    def __init__(s, per_minute, cap=10000): s.n, s.cap, s.b, s.lock = per_minute, cap, collections.OrderedDict(), threading.Lock()

    def ok(s, who):
        with s.lock:
            now = time.monotonic()
            if who in s.b: v, t = s.b[who]; s.b.move_to_end(who)
            else:
                while len(s.b) >= s.cap: s.b.popitem(last=False)
                v, t = s.n, now
            v = min(s.n, v + (now - t) * s.n / 60); s.b[who] = (v - 1 if v >= 1 else v, now); return v >= 1


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version, timeout = "collector", "", 10
    def log_message(s, *a): pass                                          # an access log would be a list of addresses

    def answer(s, code, o, **h):
        b = json.dumps(o, separators=(",", ":"), allow_nan=False).encode(); s.send_response(code)
        for k, v in {"Content-Type": "application/json", "Content-Length": str(len(b)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Connection": "close", **h}.items(): s.send_header(k, v)
        s.end_headers(); s.wfile.write(b); s.close_connection = True

    def who(s):
        x = ",".join(s.headers.get_all("X-Forwarded-For") or ()) if s.server.proxy else ""; return x.rpartition(",")[2].strip()[:64] or s.client_address[0]

    def do_GET(s):
        u = urllib.parse.urlsplit(s.path); S = s.server.store
        if not s.server.rate_get.ok(s.who()): return s.answer(429, dict(error="too many requests"), **{"Retry-After": "60"})
        if u.path == "/api/v1/health": return s.answer(200, dict(ok=True, schema=schema.SCHEMA, token_needed=bool(s.server.token), max_bytes=schema.MAX_BYTES))
        if u.path == "/api/v1/stations": return s.answer(200, dict(stations=S.list()))
        if u.path == "/api/v1/feed":
            v = urllib.parse.parse_qs(u.query).get("limit", ["50"])[0]
            return s.answer(200, dict(reports=S.feed(int(v)))) if v.isascii() and v.isdigit() and len(v) < 4 and 1 <= int(v) <= 200 else s.answer(400, dict(error="limit: 1 to 200"))
        s.answer(404, dict(error="not found"))

    def do_POST(s):
        if s.path != "/api/v1/ingest": return s.answer(404, dict(error="not found"))
        if not s.server.rate.ok(s.who()): return s.answer(429, dict(error="too many reports"), **{"Retry-After": "60"})
        if s.server.token and not hmac.compare_digest(s.headers.get("Authorization", "").encode("utf-8", "replace"), b"Bearer " + s.server.token.encode()): return s.answer(401, dict(error="token"))
        cl = s.headers.get_all("Content-Length") or []
        if len(cl) > 1: return s.answer(400, dict(error="duplicate Content-Length"))
        n = cl[0].strip(" \t") if cl else ""
        if s.headers.get("Transfer-Encoding") or not (n.isascii() and n.isdigit()): return s.answer(411, dict(error="Content-Length needed"))
        if len(n) > 9 or int(n) > schema.MAX_BYTES: return s.answer(413, dict(error="at most %d bytes" % schema.MAX_BYTES))
        want = int(n); read1 = getattr(s.rfile, "read1", s.rfile.read)
        try:
            dead = time.monotonic() + s.timeout; buf = bytearray()
            while len(buf) < want:
                rem = dead - time.monotonic()
                if rem <= 0: raise TimeoutError("slow body")
                s.connection.settimeout(rem); chunk = read1(want - len(buf))
                if not chunk: break
                buf.extend(chunk)
            if len(buf) != want: raise schema.Invalid("cut short")
            r = schema.check(json.loads(bytes(buf).decode("utf-8"), parse_constant=lambda c: None))
        except schema.Invalid as e: return s.answer(422, dict(error=str(e)))
        except (ValueError, RecursionError, TimeoutError): return s.answer(400, dict(error="not JSON"))
        try: i = s.server.store.add(r)
        except PermissionError as e: return s.answer(403, dict(error=str(e)))
        except OverflowError as e: return s.answer(503, dict(error=str(e)))
        s.answer(202, dict(ok=True, station=i))


def serve(host="127.0.0.1", port=8090, db="collector.sqlite3", token="", days=30, most=200000, stations=5000, rate=30, proxy=False):
    h = ThreadingHTTPServer((host, port), Handler); h.daemon_threads = True; h.store, h.token, h.rate, h.rate_get, h.proxy = Store(db, days, most, stations), token, Rate(rate), Rate(10 * rate), proxy
    h.handle_error = lambda *a: print("request failed:", sys.exc_info()[0].__name__, file=sys.stderr, flush=True); return h      # the default prints the address of the sender


if __name__ == "__main__":
    e = os.environ.get; H = serve(e("COLLECTOR_HOST", "127.0.0.1"), int(e("COLLECTOR_PORT", "8090")), e("COLLECTOR_DB", "collector.sqlite3"), e("COLLECTOR_TOKEN", ""), int(e("KEEP_DAYS", "30")), int(e("MAX_REPORTS", "200000")), int(e("MAX_STATIONS", "5000")), int(e("RATE_PER_MINUTE", "30")), e("TRUST_PROXY", "0") == "1")
    print("collector on http://%s:%d, %s" % (*H.server_address[:2], "token needed" if H.token else "OPEN TO EVERYBODY who can reach it: set COLLECTOR_TOKEN"), flush=True)
    try: H.serve_forever()
    except KeyboardInterrupt: pass
    finally: H.server_close(); H.store.lock.acquire(); H.store.db.close()      # the lock is kept: a request still running must not touch a closed database
