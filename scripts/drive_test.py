#!/usr/bin/env python3
"""drive_test.py: local-only, receive-only cell-tower drive-test CLI for ESP32-C6 and ESP32-S3.

Sweeps chosen cellular LO frequencies in a loop, runs the local LTE, 5G NR and optional LTE SIB1
decoders, tags detections with local GPS (gpsd or NMEA 0183), and writes private (0600) CSV and
optional GeoJSON files. Never connects to ListenToSpace, CelesTrak or any remote collector.
snr_db_uncalibrated is relative decoder SNR, not calibrated RSRP or dBm.
Tuning reach: 1777 to 2929 MHz on ESP32-C6, 1830 to 2799 MHz on ESP32-S3 (no low-band < 1.78 GHz).
Idea credited to @Maticated. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, csv, json, math, os, pathlib, re, select, signal, socket, stat, statistics, sys, tempfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "observatory"), str(ROOT / "decoders")]
import bands, receiver, sib1_check                                         # noqa: E402

COLUMNS = ("ts_utc", "lat", "lon", "alt_m", "speed_mps", "gps_fix", "tech", "lo_mhz", "fc_mhz", "pci", "bw_mhz", "tier", "snr_db_uncalibrated", "mib_sigma", "plmns", "tac", "cell_id_hex", "enb_id", "gain", "clip_pct", "die_temp_c")
GAIN_STEPS, CLIP_LIMIT_PCT, MIN_FRAMES, MAX_FRAMES, GPS_STALE_S, KNOTS_TO_MPS = (75, 60, 45, 30), 2.0, 20, 120, 15.0, 0.514444
GLOBAL_LO_MIN, GLOBAL_LO_MAX = min(a for a, _ in bands.RANGE.values()), max(z for _, z in bands.RANGE.values())
FORMULA_LEAD = tuple("=+-@\t\r\n")
PRIVATE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
WIN_COM_RE = re.compile(r"^(?:\\\\\.\\)?COM\d+$", re.IGNORECASE)
DASH_HOST = "127.0.0.1"
DASH_CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
SNR_NOTICE = "Relative uncalibrated SNR (not a calibrated dBm / RSRP RF power meter)."
HISTORY_MAX, CELL_MAX = 40, 200

DASH_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ESP32 Drive Test (RX Only)</title>
<link rel="stylesheet" href="/drive.css">
</head>
<body>
<header class="top">
  <div class="title-row">
    <h1>ESP32 Drive Test</h1>
    <span class="badge rx">RX ONLY</span>
    <span class="badge local">LOCAL ONLY</span>
    <span id="status" class="badge dim">CONNECTING</span>
  </div>
  <div class="banner">Relative uncalibrated SNR (not a calibrated dBm / RSRP RF power meter). Keep drive logs local.</div>
</header>
<section id="meta" class="meta"></section>
<main>
  <div id="empty" class="empty">Waiting for first sweep...</div>
  <div id="cells" class="cells"></div>
</main>
<script src="/drive.js" defer></script>
</body>
</html>
""".encode("utf-8")

DASH_CSS = """*{box-sizing:border-box}
body{margin:0;padding:14px;background:#090d14;color:#e5edf7;font:15px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.top{margin-bottom:12px}
.title-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:8px}
h1{margin:0;font-size:20px;letter-spacing:.01em;margin-right:auto}
.badge{padding:3px 9px;border-radius:999px;font-size:12px;font-weight:700;letter-spacing:.04em}
.rx{background:#123524;color:#4ade80;border:1px solid #1f5c3d}
.local{background:#0f2942;color:#38bdf8;border:1px solid #1e4d78}
.dim{background:#1b2433;color:#94a3b8;border:1px solid #2b384d}
.live{background:#162f26;color:#86efac;border:1px solid #245742}
.banner{padding:9px 12px;border-radius:8px;background:#2a1f0b;border:1px solid #6b4e16;color:#fcd34d;font-size:13px;font-weight:600}
.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin-bottom:14px}
.kv{background:#111826;border:1px solid #202c40;border-radius:8px;padding:8px 10px}
.kv .k{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#8da0b8}
.kv .v{font-size:15px;font-weight:700;color:#f8fafc;margin-top:2px;word-break:break-word}
.empty{padding:28px;text-align:center;color:#94a3b8;background:#111826;border:1px dashed #26344a;border-radius:10px}
.cells{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:10px}
.card{background:#111826;border:1px solid #223047;border-radius:10px;padding:12px}
.card.absent{background:#0d131f;border-color:#1e293b;border-style:dashed;opacity:.82}
.card-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px;margin-bottom:6px}
.state-live{font-size:11px;font-weight:700;padding:2px 7px;border-radius:6px;background:#123524;color:#4ade80;border:1px solid #1f5c3d}
.state-absent{font-size:11px;font-weight:700;padding:2px 7px;border-radius:6px;background:#262015;color:#fbbf24;border:1px solid #594419}
.snr-absent{color:#94a3b8;font-size:16px}
.hist-note{font-size:12px;color:#94a3b8;margin:6px 0 4px}
.freq{font-size:21px;font-weight:800;color:#f8fafc}
.tech{font-size:12px;font-weight:700;padding:2px 7px;border-radius:6px;background:#1b283d;color:#7dd3fc}
.tier{font-size:12px;font-weight:700;padding:2px 7px;border-radius:6px;background:#1e293b;color:#cbd5e1}
.snr-val{margin-left:auto;font-size:22px;font-weight:800}
.snr-high{color:#4ade80;fill:#4ade80;stroke:#4ade80}
.snr-mid{color:#38bdf8;fill:#38bdf8;stroke:#38bdf8}
.snr-low{color:#f59e0b;fill:#f59e0b;stroke:#f59e0b}
.bar-svg{width:100%;height:12px;display:block;margin:6px 0}
.bar-bg{fill:#1d283b}
.spark-svg{width:100%;height:38px;display:block;margin:6px 0;background:#0c121d;border-radius:6px}
.spark-line{fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.spark-grid{stroke:#1d283b;stroke-width:1}
.details{display:flex;flex-wrap:wrap;gap:6px 12px;font-size:13px;color:#b6c4d8;margin-top:6px}
.details b{color:#f1f5f9}
.hidden{display:none}
""".encode("utf-8")

DASH_JS = """"use strict";
(function(){
  var NS = "http://www.w3.org/2000/svg";
  var statusEl = document.getElementById("status");
  var metaEl = document.getElementById("meta");
  var emptyEl = document.getElementById("empty");
  var cellsEl = document.getElementById("cells");

  function el(tag, cls, text){
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function svgEl(tag, attrs){
    var n = document.createElementNS(NS, tag);
    for (var k in attrs) n.setAttribute(k, String(attrs[k]));
    return n;
  }
  function snrClass(v){
    if (v === null || v === undefined) return "snr-low";
    return v >= 10 ? "snr-high" : (v >= 2 ? "snr-mid" : "snr-low");
  }
  function snrPct(v){
    if (v === null || v === undefined) return 0;
    var p = ((v + 10) / 40) * 100;
    return Math.max(4, Math.min(100, p));
  }
  function makeBar(v){
    var s = svgEl("svg", {class: "bar-svg", viewBox: "0 0 100 10", preserveAspectRatio: "none"});
    s.appendChild(svgEl("rect", {class: "bar-bg", x: 0, y: 0, width: 100, height: 10, rx: 4}));
    if (v !== null && v !== undefined){
      s.appendChild(svgEl("rect", {class: snrClass(v), x: 0, y: 0, width: snrPct(v).toFixed(1), height: 10, rx: 4}));
    }
    return s;
  }
  function makeSpark(hist, cls){
    var s = svgEl("svg", {class: "spark-svg", viewBox: "0 0 200 38", preserveAspectRatio: "none"});
    s.appendChild(svgEl("line", {class: "spark-grid", x1: 0, y1: 19, x2: 200, y2: 19}));
    var pts = [];
    for (var i = 0; i < hist.length; i++){
      var v = hist[i][1];
      if (typeof v === "number" && isFinite(v)) pts.push(v);
    }
    if (!pts.length) return s;
    var lo = -5, hi = 25;
    for (var j = 0; j < pts.length; j++){
      if (pts[j] < lo) lo = pts[j];
      if (pts[j] > hi) hi = pts[j];
    }
    var span = Math.max(5, hi - lo);
    var coords = [];
    for (var k = 0; k < pts.length; k++){
      var x = pts.length === 1 ? 100 : (6 + (188 * k) / (pts.length - 1));
      var y = 33 - ((pts[k] - lo) / span) * 28;
      coords.push(x.toFixed(1) + "," + y.toFixed(1));
    }
    if (pts.length === 1){
      var xy = coords[0].split(",");
      s.appendChild(svgEl("circle", {class: cls, cx: xy[0], cy: xy[1], r: 3}));
    } else {
      s.appendChild(svgEl("polyline", {class: "spark-line " + cls, points: coords.join(" ")}));
    }
    return s;
  }
  function kv(label, val){
    var box = el("div", "kv");
    box.appendChild(el("div", "k", label));
    box.appendChild(el("div", "v", val));
    return box;
  }
  function detail(label, val){
    var span = el("span", "");
    span.appendChild(el("b", "", label + " "));
    span.appendChild(document.createTextNode(String(val)));
    return span;
  }
  function render(d){
    statusEl.className = "badge live";
    statusEl.textContent = "ROUND " + (d.round || 0) + (d.active_lo_mhz ? (" | LO " + d.active_lo_mhz + " MHz") : "");
    metaEl.replaceChildren();
    var freqs = (d.freqs || []).join(", ") + " MHz";
    var g = d.gps || {};
    var gpsText = g.gps_fix || "none";
    if (g.lat !== null && g.lat !== undefined && g.lon !== null && g.lon !== undefined){
      gpsText += " " + Number(g.lat).toFixed(4) + ", " + Number(g.lon).toFixed(4);
      if (g.speed_mps !== null && g.speed_mps !== undefined) gpsText += " (" + (g.speed_mps * 3.6).toFixed(0) + " km/h)";
    }
    metaEl.appendChild(kv("Chip & Reach", (d.chip || "-") + " (" + (d.reach_mhz ? d.reach_mhz.join("-") + " MHz" : "-") + ")"));
    metaEl.appendChild(kv("Sweep LOs", freqs));
    metaEl.appendChild(kv("Gain / Clip", (d.gain !== null && d.gain !== undefined ? d.gain : "-") + " / " + (d.clip_pct !== null && d.clip_pct !== undefined ? d.clip_pct.toFixed(2) + "%" : "-")));
    metaEl.appendChild(kv("GPS", gpsText));
    metaEl.appendChild(kv("Temp / Rows", (d.die_temp_c !== null && d.die_temp_c !== undefined ? d.die_temp_c.toFixed(1) + " C" : "-") + " / " + (d.total_rows || 0)));

    var cells = d.cells || [];
    emptyEl.className = cells.length ? "empty hidden" : "empty";
    cellsEl.replaceChildren();
    for (var i = 0; i < cells.length; i++){
      var c = cells[i];
      var present = c.present !== false;
      var curSnr = present ? c.current_snr_db_uncalibrated : null;
      var lastSnr = (c.last_snr_db_uncalibrated !== null && c.last_snr_db_uncalibrated !== undefined) ? c.last_snr_db_uncalibrated : curSnr;
      var cls = present ? snrClass(curSnr) : "snr-absent";
      var card = el("article", present ? "card" : "card absent");
      var head = el("div", "card-head");
      head.appendChild(el("span", "freq", c.fc_mhz + " MHz"));
      head.appendChild(el("span", "tech", c.tech));
      head.appendChild(el("span", "tier", c.tier || "-"));
      head.appendChild(el("span", present ? "state-live" : "state-absent", present ? "LIVE" : "ABSENT (HISTORY)"));
      var snrTxt = present
        ? ((curSnr !== null && curSnr !== undefined) ? (curSnr.toFixed(1) + " dB rel") : "n/a")
        : "Not seen";
      head.appendChild(el("span", "snr-val " + cls, snrTxt));
      card.appendChild(head);
      if (present){
        card.appendChild(makeBar(curSnr));
      } else {
        var seenTime = c.last_seen_utc ? String(c.last_seen_utc).slice(11, 19) + "Z" : "-";
        var lastTxt = (lastSnr !== null && lastSnr !== undefined) ? (lastSnr.toFixed(1) + " dB rel") : "n/a";
        card.appendChild(el("div", "hist-note", "History only: not decoded on latest LO " + c.lo_mhz + " MHz look. Last seen round " + (c.last_seen_round || "-") + " at " + seenTime + " (" + lastTxt + ")."));
      }
      card.appendChild(makeSpark(c.history || [], present ? cls : snrClass(lastSnr)));
      var det = el("div", "details");
      det.appendChild(detail("PCI", c.pci !== null && c.pci !== undefined ? c.pci : "-"));
      if (c.bw_mhz) det.appendChild(detail("BW", c.bw_mhz + " MHz"));
      if (c.plmns) det.appendChild(detail("PLMN", c.plmns));
      if (c.enb_id !== null && c.enb_id !== undefined) det.appendChild(detail("eNB", c.enb_id));
      if (c.tac !== null && c.tac !== undefined) det.appendChild(detail("TAC", c.tac));
      det.appendChild(detail("Gain", c.gain));
      det.appendChild(detail("Clip", Number(c.clip_pct || 0).toFixed(2) + "%"));
      det.appendChild(detail("Looks", c.looks || 1));
      if (!present && c.missed_looks) det.appendChild(detail("Missed", c.missed_looks));
      card.appendChild(det);
      cellsEl.appendChild(card);
    }
  }
  function poll(){
    fetch("/api/drive", {cache: "no-store"}).then(function(r){
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(render).catch(function(){
      statusEl.className = "badge dim";
      statusEl.textContent = "OFFLINE";
    });
  }
  poll();
  setInterval(poll, 1500);
})();
""".encode("utf-8")


class DriveState:
    """Thread-safe rolling state backing optional local-only --serve dashboard."""
    def __init__(self):
        self._lock = threading.Lock()
        self._meta = dict(rx_only=True, local_only=True, uncalibrated_snr_notice=SNR_NOTICE, chip=None, reach_mhz=None, freqs=[], frames=None, ppm=None, sib1=True, round=0, active_lo_mhz=None, die_temp_c=None, gain=None, clip_pct=None, total_rows=0, updated_utc=None, gps=dict(lat=None, lon=None, alt_m=None, speed_mps=None, gps_fix="none"))
        self._cells = {}

    def configure(self, chip, reach_mhz, freqs, frames, ppm, sib1):
        with self._lock:
            self._meta.update(chip=chip, reach_mhz=list(reach_mhz), freqs=list(freqs), frames=frames, ppm=ppm, sib1=bool(sib1), updated_utc=receiver.utc())

    def begin_look(self, rnd, lo, die_temp):
        with self._lock:
            self._meta.update(round=rnd, active_lo_mhz=lo, die_temp_c=round(die_temp, 1), updated_utc=receiver.utc())

    def record_look(self, ts, gps, lo, rows, gain, clip_pct, die_temp, rnd=None):
        ts_s = receiver.utc(ts)
        with self._lock:
            look_rnd = self._meta["round"] if rnd is None else rnd
            self._meta.update(round=look_rnd, active_lo_mhz=lo, gps=dict(gps), gain=gain, clip_pct=round(clip_pct, 2), die_temp_c=round(die_temp, 1), total_rows=self._meta["total_rows"] + len(rows), updated_utc=ts_s)
            seen = {(r["tech"], r["fc_mhz"], r["pci"]) for r in rows}
            for key, prev in self._cells.items():
                if prev["lo_mhz"] == lo and key not in seen:
                    prev["present"] = False
                    prev["missed_looks"] = prev.get("missed_looks", 0) + 1
                    prev["current_snr_db_uncalibrated"] = None
                    prev["snr_db_uncalibrated"] = None
            for r in rows:
                key = (r["tech"], r["fc_mhz"], r["pci"])
                prev = self._cells.pop(key, None)
                hist = list(prev["history"]) if prev else []
                hist.append([ts_s, r["snr_db_uncalibrated"]])
                if len(hist) > HISTORY_MAX: hist = hist[-HISTORY_MAX:]
                entry = {k: r[k] for k in ("tech", "lo_mhz", "fc_mhz", "pci", "bw_mhz", "tier", "snr_db_uncalibrated", "mib_sigma", "plmns", "tac", "cell_id_hex", "enb_id", "gain", "clip_pct")}
                if prev:
                    for k in ("plmns", "tac", "cell_id_hex", "enb_id"):
                        if entry[k] is None and prev.get(k) is not None: entry[k] = prev[k]
                entry["present"] = True
                entry["missed_looks"] = 0
                entry["current_snr_db_uncalibrated"] = r["snr_db_uncalibrated"]
                entry["last_snr_db_uncalibrated"] = r["snr_db_uncalibrated"]
                entry["looks"] = (prev["looks"] + 1) if prev else 1
                entry["last_seen_round"] = look_rnd
                entry["last_seen_utc"] = ts_s
                entry["history"] = hist
                self._cells[key] = entry
                if len(self._cells) > CELL_MAX: del self._cells[next(iter(self._cells))]

    def snapshot(self):
        with self._lock:
            cells = sorted(
                self._cells.values(),
                key=lambda c: (
                    not c.get("present", True),
                    c["current_snr_db_uncalibrated"] is None,
                    -(c["current_snr_db_uncalibrated"] if c["current_snr_db_uncalibrated"] is not None else -999.0),
                    -(c.get("last_seen_round") or 0),
                    c["fc_mhz"],
                ),
            )
            return dict(
                self._meta,
                gps=dict(self._meta["gps"]),
                active_cells=sum(1 for c in cells if c.get("present", True)),
                cells=[dict(c, history=list(c["history"])) for c in cells],
            )


def _valid_loopback_host(header_values):
    if len(header_values) != 1: return False
    raw = header_values[0].strip()
    if not raw or any(c in raw for c in "@/\\?# \t\r\n"): return False
    try: u = urllib.parse.urlsplit("//" + raw); h = (u.hostname or "").lower(); _ = u.port
    except ValueError: return False
    return h in ("localhost", "127.0.0.1", "::1")


class DriveHandler(BaseHTTPRequestHandler):
    server_version, sys_version, timeout = "drive-test", "", 15
    def log_message(self, *a): pass

    def _reply(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes): body = json.dumps(body, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", DASH_CSP)):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not _valid_loopback_host(self.headers.get_all("Host") or []):
            return self._reply(421, {"error": "unknown host name"})
        path = urllib.parse.urlsplit(self.path).path
        if path == "/": return self._reply(200, DASH_HTML, "text/html; charset=utf-8")
        if path == "/drive.js": return self._reply(200, DASH_JS, "text/javascript; charset=utf-8")
        if path == "/drive.css": return self._reply(200, DASH_CSS, "text/css; charset=utf-8")
        if path == "/api/drive": return self._reply(200, self.server.state.snapshot())
        return self._reply(404, {"error": "not found"})

    def do_POST(self):
        if not _valid_loopback_host(self.headers.get_all("Host") or []):
            return self._reply(421, {"error": "unknown host name"})
        return self._reply(405, {"error": "read-only dashboard"})


def start_dashboard(state, port=8090, host=DASH_HOST):
    """Start local-only ThreadingHTTPServer bound to 127.0.0.1 -> (server, actual_port)."""
    srv = ThreadingHTTPServer((host, port), DriveHandler)
    srv.daemon_threads = True
    srv.state = state
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def finite_or_none(v): return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def csv_cell(v):
    """Sanitize CSV field against spreadsheet formula injection while keeping numbers numeric."""
    if isinstance(v, (list, tuple)): v = " ".join(map(str, v))
    if v is None: return ""
    if isinstance(v, bool): return str(v)
    if isinstance(v, (int, float)): return v if math.isfinite(v) else ""
    s = str(v)
    return "'" + s if (s[:1] in FORMULA_LEAD or s.lstrip(" ")[:1] in FORMULA_LEAD) else s


def open_private(path, binary=False):
    """Create or truncate path strictly with 0600 permissions, refusing symlinks and Windows reparse points."""
    p = pathlib.Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
        if os.path.islink(p): raise OSError("refusing symlink: %s" % p)
        try: li = os.lstat(p)
        except FileNotFoundError: li = None
        if li is not None and (stat.S_ISLNK(li.st_mode) or bool(getattr(li, "st_file_attributes", 0) & reparse)):
            raise OSError("refusing symlink or reparse point: %s" % p)
    flags = PRIVATE_FLAGS | (getattr(os, "O_BINARY", 0) if binary else 0)
    fd = os.open(p, flags, 0o600)
    try:
        if hasattr(os, "fchmod"): os.fchmod(fd, 0o600)
        return os.fdopen(fd, "wb" if binary else "w", **({} if binary else dict(encoding="utf-8", newline="")))
    except BaseException:
        os.close(fd)
        raise


def write_geojson(path, features):
    """Atomically write an RFC 7946 FeatureCollection with strict 0600 permissions."""
    p = pathlib.Path(path); tmp = p.with_name(p.name + ".tmp")
    doc = {"type": "FeatureCollection", "properties": {"uncalibrated_snr_notice": "snr_db_uncalibrated is relative decoder SNR, not calibrated RSRP or dBm.", "local_only_privacy_notice": "Contains exact GPS coordinates, timestamps and cell IDs. Keep local; do not publish."}, "features": features}
    created = False
    try:
        with open_private(tmp) as f:
            created = True
            json.dump(doc, f, indent=1, allow_nan=False); f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        if created:
            try: tmp.unlink(missing_ok=True)
            except OSError: pass
        raise


def find_port():
    """Locate an ESP32 serial port from SERIAL_PORT env or USB VID 0x303A (never prints serial numbers)."""
    env = os.environ.get("SERIAL_PORT", "").strip()
    if env: return env
    try: from serial.tools import list_ports
    except ImportError: raise SystemExit("pyserial is missing in this Python. Run scripts/update.sh or pass --port.") from None
    esp = sorted(p.device for p in list_ports.comports() if p.vid == 0x303A and not p.device.startswith("/dev/tty.usb"))
    if len(esp) == 1: return esp[0]
    if len(esp) > 1: raise SystemExit("multiple ESP32 ports found (%s): choose one with --port" % ", ".join(esp))
    if os.path.exists("/dev/ttyACM0"): return "/dev/ttyACM0"
    raise SystemExit("no ESP32 serial port found; connect the board or pass --port PATH")


def resolve_ppm(cli_ppm, root=ROOT):
    """Crystal correction in ppm: --ppm -> CLOCK_PPM env -> data/clock.json -> 0.0."""
    def check_ppm(raw, label):
        try: v = float(raw)
        except (TypeError, ValueError): raise SystemExit("%s: %r is not a valid ppm number" % (label, raw)) from None
        if not (math.isfinite(v) and -500.0 <= v <= 500.0): raise SystemExit("%s must be between -500 and 500 ppm" % label)
        return v
    if cli_ppm is not None: return check_ppm(cli_ppm, "--ppm"), "cli"
    env = os.environ.get("CLOCK_PPM", "").strip()
    if env: return check_ppm(env, "CLOCK_PPM"), "env"
    f = pathlib.Path(os.environ.get("DATA_DIR", str(root / "data"))) / "clock.json"
    if f.exists():
        try:
            v = float(json.loads(f.read_text(encoding="utf-8"))["ppm"])
            if math.isfinite(v) and abs(v) <= receiver.CAL_MAX: return v, "clock.json"
        except (OSError, ValueError, KeyError, TypeError): pass
    return 0.0, "default"


def parse_freqs(spec):
    """Parse comma-separated whole-MHz LO frequencies and enforce global hardware reach."""
    out = []
    for s in (raw.strip() for raw in spec.split(",") if raw.strip()):
        if not re.fullmatch(r"\d+", s): raise ValueError("LO frequency %r must be a whole integer in MHz" % s)
        lo = int(s)
        if not (GLOBAL_LO_MIN <= lo <= GLOBAL_LO_MAX):
            raise ValueError("LO %d MHz is outside ESP32 hardware reach (%d to %d MHz; bands below 1.78 GHz are unsupported)" % (lo, GLOBAL_LO_MIN, GLOBAL_LO_MAX))
        if lo not in out: out.append(lo)
    if not out: raise ValueError("--freqs requires at least one LO frequency in MHz")
    return out


def validate_freqs(freqs, chip):
    """Verify every LO frequency against bands.reach(chip), failing closed if out of reach."""
    a, z = bands.reach(chip); bad = [lo for lo in freqs if not (a <= lo <= z)]
    if bad: raise ValueError("LO %s MHz outside %s tuning range (%d to %d MHz; bands below 1.78 GHz are unsupported)" % (", ".join(map(str, bad)), chip, a, z))
    return list(freqs)


def parse_gain_max(fsid):
    m = re.search(r"\bgain_max=(\d+)\b", fsid or "")
    return int(m[1]) if m else 79


def clip_pct_of(path):
    """Median (hdr.clip / hdr.n) * 100 across all FSB1 records in capture file."""
    data = pathlib.Path(path).read_bytes(); pos, ratios = 0, []
    while pos + 5 <= len(data):
        kind, rec_len = data[pos:pos + 1], int.from_bytes(data[pos + 1:pos + 5], "little"); end = pos + 5 + rec_len
        if end > len(data): break
        if kind == b"F" and rec_len >= 8 + receiver.HDR.size:
            h = receiver.HDR.unpack_from(data, pos + 13)
            if h[0] == 0x31425346 and h[6] > 0: ratios.append(100.0 * h[14] / h[6])
        pos = end
    return statistics.median(ratios) if ratios else 0.0


def record_auto_gain(capture_fn, gain_spec, gain_max):
    """Capture with explicit gain or adaptive step-down 75 -> 60 -> 45 -> 30 when median clip > 2%."""
    if gain_spec != "auto":
        g = int(gain_spec)
        if not (0 <= g <= gain_max): raise ValueError("gain %d is outside 0..%d for this chip" % (g, gain_max))
        path, ts = capture_fn(g); return path, ts, g, clip_pct_of(path)
    last = None
    for g in [x for x in GAIN_STEPS if x <= gain_max] or [gain_max]:
        path, ts = capture_fn(g); cp = clip_pct_of(path); last = (path, ts, g, cp)
        if cp <= CLIP_LIMIT_PCT: return last
    return last


def _nmea_coord(raw, hemi, deg_digits, limit):
    if not raw or not re.fullmatch(r"\d{%d}\d{2}(?:\.\d+)?" % deg_digits, raw): return None
    deg, mins = int(raw[:deg_digits]), float(raw[deg_digits:])
    if not (math.isfinite(mins) and 0.0 <= mins < 60.0): return None
    val = deg + mins / 60.0
    return None if val > limit else (-val if hemi in ("S", "W") else val)


def _nmea_fields(line):
    s = line.strip()
    if not s.startswith("$") or "*" not in s: return None
    body, _, csum = s[1:].partition("*")
    if len(csum) != 2 or not re.fullmatch(r"[0-9A-Fa-f]{2}", csum): return None
    try: raw = body.encode("ascii", errors="strict")
    except UnicodeEncodeError: return None
    xor = 0
    for ch in raw: xor ^= ch
    if xor != int(csum, 16): return None
    f = body.split(",")
    return f if len(f[0]) == 5 and f[0].startswith("G") else None


def _is_nmea_void(line):
    f = _nmea_fields(line)
    if not f: return False
    kind = f[0][2:]
    return (kind == "GGA" and len(f) >= 7 and f[6] == "0") or (kind == "RMC" and len(f) >= 3 and f[2] == "V")


def parse_nmea_line(line):
    """Strict checksum-verified NMEA 0183 GGA/RMC parser. Rejects corrupt checksums and void fixes."""
    f = _nmea_fields(line)
    if not f: return None
    tag = f[0]
    if tag[2:] == "GGA" and len(f) >= 10:
        if not f[6].isdigit() or int(f[6]) < 1 or f[3] not in ("N", "S") or f[5] not in ("E", "W"): return None
        lat, lon = _nmea_coord(f[2], f[3], 2, 90.0), _nmea_coord(f[4], f[5], 3, 180.0)
        if lat is None or lon is None: return None
        alt = None
        if f[9] and (len(f) <= 10 or f[10] in ("", "M")):
            try: alt = finite_or_none(float(f[9]))
            except ValueError: return None
        return dict(kind="GGA", lat=lat, lon=lon, alt_m=alt, speed_mps=None, fix="3D" if alt is not None else "2D")
    if tag[2:] == "RMC" and len(f) >= 8:
        if f[2] != "A" or f[4] not in ("N", "S") or f[6] not in ("E", "W"): return None
        lat, lon = _nmea_coord(f[3], f[4], 2, 90.0), _nmea_coord(f[5], f[6], 3, 180.0)
        if lat is None or lon is None: return None
        spd = None
        if f[7]:
            try: v = finite_or_none(float(f[7]))
            except ValueError: return None
            if v is None or v < 0: return None
            spd = v * KNOTS_TO_MPS
        return dict(kind="RMC", lat=lat, lon=lon, alt_m=None, speed_mps=spd, fix="2D")
    return None


def parse_host_port(spec, default_port=2947):
    s = (spec or "127.0.0.1:2947").strip()
    if s.startswith("["):
        if "]" not in s: raise ValueError("invalid gpsd address: %r" % spec)
        host, _, rest = s[1:].partition("]")
        if rest and not rest.startswith(":"): raise ValueError("invalid gpsd address: %r" % spec)
        port = int(rest[1:]) if rest.startswith(":") else default_port
    elif ":" in s: host, _, p = s.rpartition(":"); port = int(p)
    else: host, port = s, default_port
    if not host or not (1 <= port <= 65535): raise ValueError("invalid gpsd address: %r" % spec)
    return host, port


class _BaseGps:
    def __init__(self, static_file=False, merge_fields=False):
        self._lock, self._stop, self._fix, self._alt, self._spd = threading.Lock(), threading.Event(), None, (None, 0.0), (None, 0.0)
        self._warned, self._static, self._merge, self._io, self._fifo_fd, self._thread = False, static_file, merge_fields, None, None, None

    def _clear(self):
        with self._lock: self._fix, self._alt, self._spd = None, (None, 0.0), (None, 0.0)

    def _update(self, lat, lon, alt_m, speed_mps, fix):
        now = time.monotonic()
        with self._lock:
            if self._merge:
                if alt_m is not None: self._alt = (alt_m, now)
                elif now - self._alt[1] <= GPS_STALE_S: alt_m = self._alt[0]
                if speed_mps is not None: self._spd = (speed_mps, now)
                elif now - self._spd[1] <= GPS_STALE_S: speed_mps = self._spd[0]
                if fix == "2D" and alt_m is not None: fix = "3D"
            self._fix, self._warned = (now, lat, lon, alt_m, speed_mps, fix), False

    def snapshot(self):
        with self._lock:
            if self._fix is None: return dict(lat=None, lon=None, alt_m=None, speed_mps=None, gps_fix="no_fix")
            t, lat, lon, alt_m, spd, fix = self._fix; age = time.monotonic() - t
            if not self._static and age > GPS_STALE_S:
                if not self._warned:
                    print("drive_test: warning: GPS fix stale (%.1fs old); omitting coordinates until fresh fix" % age, file=sys.stderr, flush=True); self._warned = True
                return dict(lat=None, lon=None, alt_m=None, speed_mps=None, gps_fix="stale")
            return dict(lat=round(lat, 6), lon=round(lon, 6), alt_m=None if alt_m is None else round(alt_m, 1), speed_mps=None if spd is None else round(spd, 2), gps_fix=fix)

    def close(self):
        self._stop.set()
        io = self._io
        if io is not None and hasattr(io, "shutdown"):
            try: io.shutdown(socket.SHUT_RDWR)
            except OSError: pass
        if self._thread and self._thread.is_alive():
            self._thread.join(2.0)
        self._io = None
        if io is not None:
            try: io.close()
            except (OSError, ValueError): pass
        fd = self._fifo_fd
        if fd is not None:
            self._fifo_fd = None
            try: os.close(fd)
            except OSError: pass


class NoGpsSource(_BaseGps):
    def start(self): pass
    def snapshot(self): return dict(lat=None, lon=None, alt_m=None, speed_mps=None, gps_fix="none")


class GpsdSource(_BaseGps):
    def __init__(self, spec="127.0.0.1:2947", timeout=5.0):
        super().__init__(); self.host, self.port, self.timeout = *parse_host_port(spec), timeout

    def start(self):
        s = socket.create_connection((self.host, self.port), timeout=self.timeout)
        try:
            s.settimeout(1.0)
            s.sendall(b'?WATCH={"enable":true,"json":true}\n')
        except BaseException:
            s.close()
            raise
        self._io = s
        self._thread = threading.Thread(target=self._run, daemon=True); self._thread.start()

    def _run(self):
        io, buf = self._io, b""
        while not self._stop.is_set() and io is not None:
            try: chunk = io.recv(4096)
            except socket.timeout: continue
            except OSError: break
            if not chunk:
                if not self._stop.is_set(): print("drive_test: warning: gpsd connection closed", file=sys.stderr, flush=True)
                break
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                try: obj = json.loads(raw.decode("utf-8", errors="ignore"))
                except ValueError: continue
                if not isinstance(obj, dict) or obj.get("class") != "TPV": continue
                mode = obj.get("mode", 0)
                if not isinstance(mode, int) or isinstance(mode, bool): continue
                if mode < 2: self._clear(); continue
                lat, lon = finite_or_none(obj.get("lat")), finite_or_none(obj.get("lon"))
                if lat is None or lon is None or not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0): continue
                alt = next((x for k in ("altMSL", "alt", "altHAE") if (x := finite_or_none(obj.get(k))) is not None), None)
                spd = finite_or_none(obj.get("speed")); spd = None if (spd is not None and spd < 0) else spd
                self._update(lat, lon, alt, spd, "3D" if mode >= 3 else "2D")


class NmeaSource(_BaseGps):
    def __init__(self, path, baud=9600):
        if baud <= 0: raise ValueError("--nmea-baud must be > 0")
        if sys.platform == "win32" and WIN_COM_RE.match(str(path)):
            self._is_chr, self._is_fifo, static_file = True, False, False
        else:
            st = os.stat(path)
            self._is_chr = stat.S_ISCHR(st.st_mode)
            self._is_fifo = stat.S_ISFIFO(st.st_mode) and hasattr(os, "O_NONBLOCK")
            static_file = stat.S_ISREG(st.st_mode)
        super().__init__(static_file=static_file, merge_fields=True)
        self.path, self.baud, self.rejected = path, baud, 0

    def start(self):
        if self._is_chr:
            from serial import Serial
            self._io = Serial(self.path, baudrate=self.baud, timeout=0.3, inter_byte_timeout=None if sys.platform == "win32" else 0.05)      # the last one leaves the port as it was: see Board in observatory/receiver.py
        elif self._is_fifo:
            self._fifo_fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)
        else: self._io = open(self.path, "r", encoding="ascii", errors="replace")
        if self._static:
            try:
                for line in self._io: self._ingest(line)
            finally:
                self._io.close(); self._io = None
            return
        self._thread = threading.Thread(target=self._run, daemon=True); self._thread.start()

    def _ingest(self, line):
        if not line.strip(): return
        parsed = parse_nmea_line(line)
        if parsed is None:
            self.rejected += 1
            if _is_nmea_void(line): self._clear()
            return
        self._update(parsed["lat"], parsed["lon"], parsed["alt_m"], parsed["speed_mps"], parsed["fix"])

    def _run_fifo(self):
        fd, buf = self._fifo_fd, b""
        while not self._stop.is_set() and fd is not None:
            try: ready, _, _ = select.select([fd], [], [], 0.3)
            except (OSError, ValueError): break
            if not ready: continue
            try: chunk = os.read(fd, 4096)
            except (BlockingIOError, InterruptedError): continue
            except OSError: break
            if not chunk:
                if buf: self._ingest(buf.decode("ascii", errors="replace")); buf = b""
                self._stop.wait(0.1)
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                self._ingest(raw.decode("ascii", errors="replace"))

    def _run(self):
        if self._is_fifo: return self._run_fifo()
        io = self._io
        while not self._stop.is_set() and io is not None:
            try: raw = io.readline()
            except (OSError, ValueError): break
            if not raw:
                if not self._is_chr: break
                continue
            self._ingest(raw.decode("ascii", errors="replace") if isinstance(raw, bytes) else raw)


def decode_look(cap_path, lo, ppm, region, do_sib1, padded_cache):
    """Run c6_band_det (LTE), nr_sync (5G NR) and optional validated tower_sib1 on one capture."""
    lte = receiver.tool("c6_band_det", "lte", cap_path, lo, "%.3f" % ppm)["cells"]
    nr = receiver.tool("nr_sync", cap_path, lo, "%.3f" % ppm, 30 if lo > receiver.SCS30[region] else 15)["cells"]
    sib_map = {}
    if do_sib1 and any(c.get("tier") == "MIB" and (c.get("bw_mhz") or 0) >= 10 for c in lte):
        before = dict(padded_cache)
        for c in receiver.tool("tower_sib1", cap_path, lo, "%.3f" % ppm)["cells"]:
            hx = c.get("raw_hex")
            if not hx: continue
            try: o = sib1_check.check(hx)
            except (AssertionError, IndexError, KeyError, ValueError): continue
            key = (c["fc_mhz"], c["pci"])
            if o["clean_end"] and not o["valid_sib1"]:
                padded_cache[key] = hx; o["valid_sib1"] = before.get(key) == hx
            if o["valid_sib1"]: sib_map[key] = {k: c.get(k) for k in ("plmns", "tac", "cell_id_hex", "enb_id")}
    return lte, nr, sib_map


def make_rows(ts, gps, lo, lte, nr, sib_map, gain, clip_pct, die_temp_c):
    rows = []
    for tech, cells in (("LTE", lte), ("5G NR", nr)):
        for c in cells:
            sib = sib_map.get((c["fc_mhz"], c.get("pci"))) if tech == "LTE" else None
            snr = finite_or_none(c.get("snr_db")); snr = None if (snr is not None and snr <= -99.0) else snr
            mib = finite_or_none(c.get("mib_sigma")) if tech == "LTE" else None; mib = None if (mib is not None and mib <= -9.0) else mib
            rows.append(dict(ts_utc=receiver.utc(ts), **gps, tech=tech, lo_mhz=lo, fc_mhz=c["fc_mhz"], pci=c.get("pci"), bw_mhz=c.get("bw_mhz") if tech == "LTE" else None,
                             tier="SIB1" if sib else c.get("tier"), snr_db_uncalibrated=snr, mib_sigma=mib, plmns=" ".join(sib["plmns"] or ()) if sib else None,
                             tac=sib["tac"] if sib else None, cell_id_hex=sib["cell_id_hex"] if sib else None, enb_id=sib["enb_id"] if sib else None,
                             gain=gain, clip_pct=round(clip_pct, 2), die_temp_c=round(die_temp_c, 1)))
    return rows


def build_parser():
    p = argparse.ArgumentParser(description="Receive-only, local-only ESP32 cell-tower drive-test CLI.")
    p.add_argument("--port", default=None, help="ESP32 serial port (auto-detected if omitted)")
    p.add_argument("--freqs", default=None, help="Comma-separated LO frequencies in integer MHz, e.g. 1955,2135,2650")
    p.add_argument("--region", type=str.upper, choices=("US", "EU", "APAC", "AU"), default="US", help="Region preset when --freqs is omitted, and 5G SCS rule (default US)")
    p.add_argument("--frames", type=int, default=30, help="Snapshots per look, %d..%d (default 30; >=50 recommended for LTE SIB1)" % (MIN_FRAMES, MAX_FRAMES))
    p.add_argument("--gain", default="auto", help="Manual gain 0..gain_max or 'auto' (75->60->45->30 if median clip > 2%%)")
    p.add_argument("--ppm", type=float, default=None, help="Crystal correction in ppm (else CLOCK_PPM env, data/clock.json, or 0.0)")
    p.add_argument("--antenna", type=int, choices=(0, 1), default=1, help="Antenna switch for C6: 1=U.FL external (default), 0=board ceramic")
    p.add_argument("--sib1", dest="sib1", action=argparse.BooleanOptionalAction, default=True, help="Decode LTE SIB1 on MIB-decoded >=10 MHz cells (default on; --no-sib1 for speed)")
    gps = p.add_mutually_exclusive_group(required=True)
    gps.add_argument("--gpsd", nargs="?", const="127.0.0.1:2947", default=None, metavar="HOST:PORT", help="Connect to local gpsd (default 127.0.0.1:2947)")
    gps.add_argument("--nmea", default=None, metavar="PATH", help="Read NMEA 0183 GGA/RMC from serial device, FIFO or file")
    gps.add_argument("--no-gps", action="store_true", help="Log without GPS position")
    p.add_argument("--nmea-baud", type=int, default=9600, help="Baud rate when --nmea points to a serial port (default 9600)")
    p.add_argument("--out", required=True, metavar="PATH", help="Output CSV path (created 0600, local-only)")
    p.add_argument("--geojson", default=None, metavar="PATH", help="Optional GeoJSON output path (created 0600, atomic updates)")
    p.add_argument("--serve", nargs="?", const=8090, default=None, type=int, metavar="PORT", help="Optional live local browser dashboard on 127.0.0.1:PORT (default 8090 when flag given)")
    p.add_argument("--rounds", type=int, default=0, help="Stop after N full frequency sweeps (0 = run until Ctrl+C)")
    return p


def run_drive_test(args, on_serve=None):
    if not (MIN_FRAMES <= args.frames <= MAX_FRAMES): raise SystemExit("--frames must be between %d and %d (decoders require >= %d snapshots)" % (MIN_FRAMES, MAX_FRAMES, MIN_FRAMES))
    if args.rounds < 0: raise SystemExit("--rounds must be >= 0")
    if args.nmea_baud <= 0: raise SystemExit("--nmea-baud must be > 0")
    if args.serve is not None and not (0 <= args.serve <= 65535): raise SystemExit("--serve port must be between 0 and 65535")
    if args.gain != "auto" and not re.fullmatch(r"\d+", args.gain): raise SystemExit("--gain must be 'auto' or an integer 0..gain_max")
    missing = [n for n in (["c6_band_det", "nr_sync"] + (["tower_sib1"] if args.sib1 else [])) if not (receiver.DEC / (n + receiver.EXE)).exists()]
    if missing: raise SystemExit("decoders not built (%s): run  make -C decoders" % ", ".join(missing))
    try: cli_freqs = parse_freqs(args.freqs) if args.freqs is not None else None
    except ValueError as e: raise SystemExit(str(e)) from None
    ppm, ppm_src = resolve_ppm(args.ppm); port = args.port or find_port()
    try: gps = GpsdSource(args.gpsd) if args.gpsd is not None else NmeaSource(args.nmea, baud=args.nmea_baud) if args.nmea is not None else NoGpsSource()
    except (OSError, ValueError) as e: raise SystemExit("GPS error: %s" % e) from None

    stop = threading.Event(); is_main = threading.current_thread() is threading.main_thread()
    prev_term = signal.signal(signal.SIGTERM, lambda *_: stop.set()) if is_main else None
    b = csv_f = srv = None; total_rows, features, padded_cache, state = 0, [], {}, DriveState()
    try:
        try: gps.start()
        except (OSError, ValueError, ImportError) as e: raise SystemExit("GPS source failed to open: %s" % e) from None
        b = receiver.Board(port); b.audit(); gain_max = parse_gain_max(b.fsid)
        if args.gain != "auto" and not (0 <= int(args.gain) <= gain_max): raise SystemExit("--gain %s is outside 0..%d for %s" % (args.gain, gain_max, b.chip))
        a, z = bands.reach(b.chip)
        try: freqs = validate_freqs(cli_freqs, b.chip) if cli_freqs is not None else [f for f in receiver.SEARCH[args.region] if a <= f <= z]
        except ValueError as e: raise SystemExit(str(e)) from None
        if not freqs: raise SystemExit("no frequencies in reach of %s (%d to %d MHz)" % (b.chip, a, z))
        hot = receiver.MAX_DIE_C.get(b.chip, 65.0)
        state.configure(b.chip, (a, z), freqs, args.frames, ppm, args.sib1)
        if args.serve is not None:
            try: srv, actual_port = start_dashboard(state, port=args.serve)
            except OSError as e: raise SystemExit("dashboard failed to bind %s:%d: %s" % (DASH_HOST, args.serve, e)) from None
            print("drive_test: live local dashboard at http://%s:%d/ (127.0.0.1 only, RX ONLY)" % (DASH_HOST, actual_port), file=sys.stderr, flush=True)
            if on_serve: on_serve(actual_port)
        print("drive_test: %s (%d..%d MHz, gain_max=%d) ppm=%.2f (%s) freqs=%s frames=%d sib1=%s [uncalibrated relative SNR; local-only 0600]" % (b.chip, a, z, gain_max, ppm, ppm_src, freqs, args.frames, "on" if args.sib1 else "off"), file=sys.stderr, flush=True)
        csv_f = open_private(args.out); writer = csv.writer(csv_f); writer.writerow(COLUMNS); csv_f.flush()
        if args.geojson: write_geojson(args.geojson, features)
        with tempfile.TemporaryDirectory(prefix="drive_cap_") as tmpdir:
            cap_path, rnd = os.path.join(tmpdir, "look.bin"), 0
            while not stop.is_set() and (args.rounds == 0 or rnd < args.rounds):
                rnd += 1
                for lo in freqs:
                    if stop.is_set(): break
                    die_temp = b.temp()
                    state.begin_look(rnd, lo, die_temp)
                    if die_temp >= hot:
                        print("drive_test: chip %.1f C >= %.1f C; cooling 10s" % (die_temp, hot), file=sys.stderr, flush=True); stop.wait(10); continue
                    def capture(gain, lo=lo):
                        b.antenna(args.antenna)
                        for c in ("BANDWIDTH 14", "FREQ 2437", "GAIN MANUAL %d" % gain, *receiver.tuning(lo)): b.cmd(c)
                        t0, g0 = time.time(), gps.snapshot()
                        with open_private(cap_path, binary=True) as fh: got = b.burst(fh, args.frames)
                        if got < max(MIN_FRAMES, int(0.8 * args.frames)): raise RuntimeError("short capture on %d MHz: %d of %d" % (lo, got, args.frames))
                        return cap_path, (t0, g0)
                    _, (ts, g), used_gain, clip_pct = record_auto_gain(capture, args.gain, gain_max)
                    b.audit()                                              # fail closed before writing rows if TX audit moved
                    lte, nr, sib_map = decode_look(cap_path, lo, ppm, args.region, args.sib1, padded_cache)
                    rows = make_rows(ts, g, lo, lte, nr, sib_map, used_gain, clip_pct, die_temp); added_geo = False
                    state.record_look(ts, g, lo, rows, used_gain, clip_pct, die_temp, rnd=rnd)
                    for r in rows:
                        writer.writerow([csv_cell(r[k]) for k in COLUMNS])
                        if args.geojson and r["lat"] is not None and r["lon"] is not None:
                            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]] + ([r["alt_m"]] if r["alt_m"] is not None else [])}, "properties": r}); added_geo = True
                    csv_f.flush()
                    if args.geojson and added_geo: write_geojson(args.geojson, features)
                    total_rows += len(rows)
                    print("drive_test: r%d lo=%dMHz gain=%d clip=%.2f%% gps=%s cells=%d (LTE=%d NR=%d SIB1=%d)" % (rnd, lo, used_gain, clip_pct, g["gps_fix"], len(rows), len(lte), len(nr), len(sib_map)), file=sys.stderr, flush=True)
                if not stop.is_set(): b.audit()
        return total_rows
    except receiver.Audit as e:
        print("STOP: transmit audit failed: %s" % e, file=sys.stderr, flush=True); raise SystemExit(7) from None
    except KeyboardInterrupt:
        print("\ndrive_test: stopped (%d rows logged)" % total_rows, file=sys.stderr, flush=True); return total_rows
    finally:
        if is_main and prev_term is not None: signal.signal(signal.SIGTERM, prev_term)
        if srv:
            try: srv.shutdown()
            except Exception: pass
            try: srv.server_close()
            except Exception: pass
        if csv_f:
            try: csv_f.close()
            except Exception: pass
        try: gps.close()
        except Exception: pass
        if b:
            b.close()


def main(argv=None):
    run_drive_test(build_parser().parse_args(argv)); return 0


if __name__ == "__main__": sys.exit(main())
