"""receiver.py: the live receiver. Talks to an ESP32-C6 with the firmware of this repository, records, runs the decoders and hands records to a store.

One round, about 40 s: temperature and transmit audit; 16 s on 1992.5 MHz for satellites (4 s blind, then one snapshot every 40 ms exactly on SIB1 of the best cell);
panoramas of 2.4 GHz and three other bands, each with the antenna and with the antenna switch released; one 6 s look for LTE and 5G cells; 3 s of Bluetooth LE advertising.
Receive only: the firmware has no command that transmits, and this program stops for good if its audit counters ever move.
Needs pyserial and the compiled decoders (make -C decoders). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import datetime, json, math, os, pathlib, re, struct, subprocess, sys, threading, time, zlib
DEC = pathlib.Path(__file__).resolve().parent.parent / "decoders"; sys.path.insert(0, str(DEC))
import bands, rrc, sched_sib1, sib1_check                                # noqa: E402
HDR = struct.Struct("<IIQQIIHHBBBBhhII"); MAGIC = struct.pack("<I", 0x31425346)
FRAMES, BLIND, LOCKED = 450, 110, 280; TB = [16380, 6, 4, 15]            # samples, 16 MS/s, 4 bit, automatic scale
SEARCH = [*range(1936, 1990, 12), *range(2116, 2180, 12), 2355, *range(2502, 2684, 12)]; BLE = ((37, 2404), (38, 2428), (39, 2478))


def utc(t=None): return datetime.datetime.fromtimestamp(time.time() if t is None else t, datetime.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
def log(*a): print(utc()[11:19], *a, flush=True)


class Audit(Exception): "the firmware reported a transmit attempt, or is not the receive-only firmware"


class Orders:
    """what the page may ask for: which band to look at. Nothing else exists, in particular nothing that transmits"""
    BANDS = ("auto", "1992.5", *bands.BANDS); HOLD = 600

    def __init__(s): s.lock, s.band, s.t, s._paused = threading.Lock(), "auto", 0.0, False
    @property
    def paused(s):
        with s.lock: return s._paused
    @paused.setter
    def paused(s, v):
        with s.lock: s._paused = bool(v)
    def focus(s, band):
        if band not in s.BANDS: raise ValueError("band: one of " + ", ".join(s.BANDS))
        with s.lock: s.band, s.t = band, time.time()
    def now(s):
        with s.lock: return s.band if s.band != "auto" and time.time() - s.t < s.HOLD else "auto"


class Board:
    def __init__(s, port):
        import serial                                                     # only the live receiver needs it
        p = serial.Serial(); p.port, p.baudrate, p.timeout, p.rts = port, 921600, 0.2, False; p.open()
        try:
            try: p.dtr = False
            except OSError: pass                                          # a pseudo terminal has no such line
            s.p, s.buf = p, bytearray(); time.sleep(0.3); p.reset_input_buffer()
            for _ in range(5):
                n = b"SYNC %d" % (int(time.time() * 1000) % 10 ** 9); p.write(b"\n" + n + b"\n"); e = time.time() + 1.5; b = b""
                while time.time() < e and n not in b: b += p.read(max(1, p.in_waiting))
                if n in b: time.sleep(0.05); p.reset_input_buffer(); return
            raise TimeoutError("no answer on %s: is the firmware of this repository on the board?" % port)
        except Exception: p.close(); raise

    def line(s, timeout=20.0):
        e = time.time() + timeout
        while time.time() < e:
            i = s.buf.find(b"\n")
            if i < 0: s.buf += s.p.read(max(1, s.p.in_waiting)); continue
            l = bytes(s.buf[:i]); del s.buf[:i + 1]
            if l.strip(): return l.decode("latin1").strip()
        raise TimeoutError("no reply")

    def cmd(s, c):
        s.p.write(c.encode() + b"\n"); r = s.line()
        if r.startswith("ERR"): raise RuntimeError("%s: %s" % (c, r))
        return r

    def temp(s):
        parts = s.cmd("TEMP").split()
        if len(parts) < 2: raise ValueError("TEMP: " + " ".join(parts))
        return float(parts[1])

    def audit(s):
        a = s.cmd("TXAUDIT"); m = re.search(r"rx_only=1 boot_cal_tones=(\d+) after_boot_blocked=(\d+)", a)
        if not m or int(m[2]): raise Audit(a)
        return dict(rx_only=True, boot_cal_tones=int(m[1]), after_boot_blocked=int(m[2]))

    def burst(s, f, frames, timing=(800000, 0, 0, 197920)):
        """timed snapshots into file f; returns how many arrived whole"""
        s.p.write(("TB " + " ".join(map(str, [frames] + TB + list(timing))) + "\n").encode()); good = 0; last = time.time()
        while True:
            d = s.p.read(4096); now = time.time()
            if d: s.buf += d; last = now
            elif now - last > 6: raise TimeoutError("capture stalled after %d frames" % good)
            while True:
                if s.buf[:4] == MAGIC:
                    if len(s.buf) < HDR.size: break
                    n = HDR.size + HDR.unpack_from(s.buf)[15] + 4
                    if n > 70000: del s.buf[:4]; continue
                    if len(s.buf) < n:
                        j = s.buf.find(b"\nTBEND ")
                        if j >= 0 and s.buf.find(b"\n", j + 1) >= 0: del s.buf[:4]; continue
                        break
                    b = bytes(s.buf[:n])
                    if zlib.crc32(b[:-4]) != struct.unpack("<I", b[-4:])[0]: del s.buf[:4]; continue
                    del s.buf[:n]; f.write(b"F" + struct.pack("<Id", n + 8, now) + b); good += 1; continue
                i, j = s.buf.find(MAGIC), s.buf.find(b"\nTBEND "); e = -1 if good else s.buf.find(b"ERR ")
                if e >= 0:
                    k = s.buf.find(b"\n", e)
                    if k >= 0: msg = s.buf[e:k].decode("latin1").strip(); del s.buf[:k + 1]; raise RuntimeError(msg)
                if j >= 0 and (i < 0 or j < i):
                    k = s.buf.find(b"\n", j + 1)
                    if k < 0: break
                    l = s.buf[j + 1:k].decode("latin1").strip(); del s.buf[:k + 1]
                    if not l.endswith("tones_after=0"): raise Audit(l)
                    return good
                if i < 0: del s.buf[:max(0, len(s.buf) - 16)]; break
                del s.buf[:i]


def tool(name, *a, timeout=180, **env):
    r = subprocess.run([str(DEC / name), *map(str, a)], capture_output=True, text=True, timeout=timeout, env={**os.environ, **env})
    if r.returncode: raise ValueError(name + ": " + r.stderr.strip()[-200:])
    return json.loads(r.stdout)


def block(c, k):
    """the message behind c[k + "_hex"], whose CRC-24A already passed, if it parses completely with zero padding"""
    hx = c.get(k + "_hex")
    if not hx: return None
    try: m = rrc.message(hx); b = m if k == "sib1" else m["sib_TypeAndInfo"][0]; ok = m["padding_all_zero"] and b["type"] == ("SystemInformationBlockType1" if k == "sib1" else k)
    except (AssertionError, IndexError, KeyError, ValueError): ok = False
    if not ok: return None
    if k != "sib1": return b
    return dict(plmns=[p["mcc"] + "-" + p["mnc"] for p in m["plmn_IdentityList"]], tac=m["trackingAreaCode"], cell_id_hex=m["cellIdentity_hex"], enb_id=m["enb_id"], band=m["freqBandIndicator"], q_rx_lev_min_dbm=m["q_RxLevMin_dBm"], raw_hex=hx, dci_1a_confirmed=c.get("dci_1a_confirmed"))


def band_name(f): return next((n for a, z, n in ((1930, 1995, "PCS (2/25)"), (2110, 2200, "AWS (4/66)"), (2350, 2360, "WCS (30)"), (2496, 2690, "2.5 GHz (41)")) if a <= f <= z), "?")


class Receiver:
    """emit(record): called for every result. stop: threading.Event"""
    def __init__(s, cfg, emit, orders=None, stop=None):
        s.cfg, s.emit, s.orders, s.stop = cfg, emit, orders or Orders(), stop or threading.Event(); s.dir = pathlib.Path(cfg["DATA_DIR"]); s.dir.mkdir(mode=0o700, parents=True, exist_ok=True); s.k = 0; s.homes, s.named = [], {}
        f = s.dir / "clock.json"; s.ppm = None
        if cfg["CLOCK_PPM"] != "": s.ppm = float(cfg["CLOCK_PPM"])
        elif f.exists():
            try:
                v = float(json.loads(f.read_text())["ppm"])
                if math.isfinite(v): s.ppm = v
            except (OSError, ValueError, KeyError, TypeError): log("ignoring corrupt clock.json")
        missing = [n for n in ("c6_live_det", "c6_band_det", "nr_sync", "tower_sib1") if not (DEC / n).exists()]
        if missing: raise SystemExit("decoders not built: run  make -C decoders")

    def health(s, state, what=None, **k): s.emit(dict(type="health", ts_utc=utc(), state=state, what=what, port=s.cfg["SERIAL_PORT"], clock_ppm=s.ppm, **k))

    def record(s, name, frames, lo, bw=14, gain=75):
        for c in ("ANT %d" % s.cfg["ANTENNA"], "BANDWIDTH %d" % bw, "FREQ 2437", "GAIN MANUAL %d" % gain, "FREQ %d" % lo): s.b.cmd(c)
        p, t = s.dir / name, time.time()
        with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f: n = s.b.burst(f, frames)
        if n < 0.8 * frames: raise RuntimeError("short capture, %d of %d" % (n, frames))
        return str(p), t

    def calibrate(s):
        """the crystal may be off by 10 ppm, 20 kHz up here, and the satellite search covers 6 kHz. An LTE tower is an excellent clock: try every error until its MIB decodes"""
        for lo in SEARCH:
            if s.stop.is_set(): return
            s.health("calibrating", "crystal error, LTE towers near %d MHz" % lo); p, _ = s.record("scan.bin", 60, lo); scan = lambda q: tool("c6_band_det", "lte", p, lo, q)
            z, q0 = max((((scan(q)["pss_top"] or [[0, 0.0]])[0][1], q) for q in range(-12, 13, 4)))      # synchronisation signal alone: tolerant, fast
            if z < 10: continue
            C = [c for q in range(q0 - 4, q0 + 5) for c in scan(q)["cells"] if c["tier"] == "MIB"]
            if C:
                c = max(C, key=lambda c: c["mib_sigma"]); s.ppm = c["clock_ppm"]; s.homes.append(lo); tmp = s.dir / "clock.json.tmp"
                with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as h: h.write(json.dumps(dict(ppm=s.ppm, measured_utc=utc(), mib_sigma=c["mib_sigma"])))
                os.replace(tmp, s.dir / "clock.json"); log("crystal error %.1f ppm" % s.ppm); return
        s.ppm = 0.0; log("no LTE tower found, crystal error assumed 0 ppm; set CLOCK_PPM if you know it")

    def satellites(s):
        s.health("receiving", "1992.5 MHz satellites", **s.vital); p, t0 = s.record("sat.bin", BLIND, 1997); mode, hits = "blind", None; first = None; env = {}
        with open(p, "ab") as f:
            try: first = tool("c6_live_det", p, "%.3f" % s.ppm); plan = sched_sib1.plan(p, first, s.ppm)
            except ValueError: plan = None
            if plan: _, cell, timing, n = plan; s.b.burst(f, LOCKED, timing); f.flush(); w, _, m = sched_sib1.verify_hits(cell, s.ppm, sched_sib1.read_cycles(p)[n:]); mode, hits, env = "locked 40 ms", [w, m], dict(SIB_MIN="8.0")
            else: s.b.burst(f, FRAMES - BLIND)
        try: D = tool("c6_live_det", p, "%.3f" % s.ppm, **env)
        except ValueError as e: log(e); D = dict(cells=[], span_s=None)
        by = {c["pci"]: c for c in D["cells"]}
        for c in (first or {}).get("cells", ()):                          # a beam may have ended before the second part
            if c["pci"] not in by: D["cells"].append(c)
            elif c["sib1_hex"] and not by[c["pci"]]["sib1_hex"]: by[c["pci"]].update({k: c[k] for k in ("sib1_hex", "dci_1a_confirmed", "sib2_hex", "sib3_hex")})
        s.k += 1; s.emit(dict(type="sat_dwell", ts_utc=utc(t0), dwell=s.k, mode=mode, locked_hits=hits, cells=len(D["cells"]), span_s=D["span_s"]))
        for c in D["cells"]: s.emit(dict(type="sat_detection", ts_utc=utc(c["utc_of_frame"]), dwell=s.k, **{k: c[k] for k in ("pci", "mib_sigma", "sss_sigma", "crs_z", "doppler_hz", "drift_hz_s", "delay_us", "frame_number", "rb", "ports")}, sib1=block(c, "sib1"), sib2=block(c, "sib2"), sib3=block(c, "sib3")))
        log("satellites:", mode, hits or "", [(c["pci"], c["mib_sigma"], bool(c["sib1_hex"])) for c in D["cells"]])

    def survey(s):
        warm = lambda: s.stop.is_set() or s.b.temp() >= s.cfg["MAX_DIE_C"] - 1; slow = [k for k in bands.BANDS if k != "2400-2484"]; pin = s.orders.now(); todo = ["2400-2484"] + slow[s.k % 2::2]
        if pin == "1992.5": return
        if pin in bands.BANDS: todo = [pin] + [k for k in todo if k != pin][:2]
        for key in todo:
            if warm(): return
            s.health("receiving", key + " MHz", **s.vital); t = time.time()
            try: m = bands.measure(s.b, key, s.cfg["ANTENNA"])
            except bands.AuditError as e: raise Audit(str(e)) from None
            s.emit(dict(ts_utc=utc(t), **m)); s.b.audit()
        if warm(): return
        lo = s.homes[s.k // 2 % len(s.homes)] if s.homes and s.k % 2 else SEARCH[s.k % len(SEARCH)]; s.health("receiving", "LTE and 5G cells near %d MHz" % lo, **s.vital); p, t = s.record("scan.bin", 170, lo)
        L = tool("c6_band_det", "lte", p, lo, "%.3f" % s.ppm)["cells"]; N = tool("nr_sync", p, lo, "%.3f" % s.ppm, 30 if lo > 2490 else 15)["cells"]
        for c in L: s.emit(dict(type="cell", tech="LTE", ts_utc=utc(t), band=band_name(c["fc_mhz"]), **c))
        for c in N: s.emit(dict(type="cell", tech="5G NR", ts_utc=utc(t), band=band_name(c["fc_mhz"]), **c))
        if (L or N) and lo not in s.homes: s.homes.append(lo)
        if any(c["tier"] == "MIB" and c["bw_mhz"] >= 10 and time.time() - s.named.get((c["fc_mhz"], c["pci"]), 0) > 3600 for c in L):
            for c in tool("tower_sib1", p, lo, "%.3f" % s.ppm)["cells"]:
                if not c.get("raw_hex"): continue
                try: o = sib1_check.check(c["raw_hex"])
                except (AssertionError, IndexError, KeyError, ValueError): continue
                if o["complete_with_zero_padding"]: s.named[c["fc_mhz"], c["pci"]] = time.time(); s.emit(dict(type="cell_sib1", ts_utc=utc(t), **{k: c[k] for k in ("fc_mhz", "pci", "plmns", "tac", "cell_id_hex", "enb_id", "raw_hex")}))
        log("cells near", lo, [(c["fc_mhz"], c["pci"], c["tier"]) for c in L + N]); s.b.audit()
        if warm(): return
        ch, lo = BLE[s.k % 3]; s.health("receiving", "Bluetooth LE channel %d" % ch, **s.vital); p, t = s.record("scan.bin", 80, lo, gain=55); D = tool("c6_band_det", "ble", p, lo, ch); s.emit(dict(type="ble", ts_utc=utc(t), **{k: D[k] for k in ("channel", "listen_ms", "sync", "crc_ok", "types", "companies", "services")}))

    def run(s, rounds=None):
        """until stop is set, or for a number of rounds (then errors are not hidden)"""
        s.b = None
        try:
            while not s.stop.is_set() and (rounds is None or s.k < rounds):
                try:
                    if s.b is None: s.b = Board(s.cfg["SERIAL_PORT"]); s.b.audit(); log("connected:", s.b.cmd("FSID"))
                    if s.orders.paused: s.health("paused"); s.stop.wait(2); continue
                    s.vital = dict(die_temp_c=s.b.temp(), tx_audit=s.b.audit())
                    if s.vital["die_temp_c"] >= s.cfg["MAX_DIE_C"]: s.health("cooling", **s.vital); s.stop.wait(35); continue
                    if s.ppm is None: s.calibrate(); continue
                    s.satellites(); s.survey(); s.health("idle", die_temp_c=s.b.temp(), tx_audit=s.b.audit()); s.stop.wait(1 if rounds else 3)
                except (Audit, bands.AuditError) as e: s.health("stopped", "transmit audit failed: %s" % e); log("STOP:", e); raise SystemExit(7)
                except (OSError, TimeoutError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:      # serial errors are OSError
                    if rounds is not None: raise
                    log("error:", type(e).__name__, e); s.health("no board", str(e)[:120])
                    if s.b: s.b.p.close(); s.b = None
                    s.stop.wait(15)
        finally:
            for n in ("sat.bin", "scan.bin"): (s.dir / n).unlink(missing_ok=True)      # raw recordings can tell where they were made: none is kept
            if s.b:
                try: s.b.cmd("ANT 0")
                except Exception: pass
                try: s.b.p.close()
                except Exception: pass
