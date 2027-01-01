#!/usr/bin/env python3
"""test_drive_test.py: end-to-end and fail-closed tests for scripts/drive_test.py.

Runs drive_test.py against tests/synthetic_board.py over a real POSIX PTY and a local mock gpsd
TCP server (127.0.0.1 only), plus unit tests for NMEA 0183 checksum/hemisphere/void handling,
adaptive gain step-down, out-of-range frequency refusal, TXAUDIT halts and CSV formula safety.
Exit code 0 only if every check passes. Needs NumPy, pyserial and compiled decoders.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import csv, http.client, json, os, pathlib, socket, stat, struct, sys, tempfile, threading, time, types, zlib
R = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R / "tests"), str(R / "scripts"), str(R / "observatory"), str(R / "decoders")]
import drive_test, receiver                                                # noqa: E402
from synthetic_board import SyntheticBoard                                 # noqa: E402

BAD = []


def check(name, ok):
    print("PASS" if ok else "FAIL", name, flush=True)
    if not ok: BAD.append(name)


def nmea_wrap(body):
    c = 0
    for b in body.encode("ascii"): c ^= b
    return "$%s*%02X" % (body, c)


def write_fake_fsb1(path, clips, n_samples=16380, lo=2140, gain=75):
    payload = b"\x00" * n_samples
    with open(path, "wb") as f:
        for i, cl in enumerate(clips):
            h = receiver.HDR.pack(0x31425346, i, i * 1000, i * 10, 163840, i, n_samples, lo, 6, 4, 0, gain, 0, 0, cl, n_samples)
            frame = h + payload + struct.pack("<I", zlib.crc32(h + payload))
            f.write(b"F" + struct.pack("<Id", len(frame) + 8, 1893456000.0 + i * 0.04) + frame)


class MockGpsd:
    """Minimal local-only TCP mock gpsd sending JSON lines after ?WATCH (optionally periodic)."""
    def __init__(self, messages, repeat_s=None):
        self.messages = messages
        self.repeat_s = repeat_s
        self.watches = []
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        self.srv.listen(4)
        self.srv.settimeout(0.2)
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._serve, daemon=True)
        self._t.start()

    def _serve(self):
        while not self._stop.is_set():
            try: conn, _ = self.srv.accept()
            except socket.timeout: continue
            except OSError: break
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _client(self, conn):
        try:
            conn.settimeout(2.0)
            conn.sendall(b'{"class":"VERSION","release":"3.25"}\n')
            data = conn.recv(4096)
            self.watches.append(data.decode("utf-8", errors="replace").strip())
            conn.sendall(b'{"class":"WATCH","enable":true,"json":true}\n')
            for msg in self.messages:
                conn.sendall((json.dumps(msg) + "\n").encode("utf-8"))
            while not self._stop.is_set():
                time.sleep(self.repeat_s or 0.05)
                if self.repeat_s:
                    for msg in self.messages:
                        conn.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        except OSError: pass
        finally:
            try: conn.close()
            except OSError: pass

    def close(self):
        self._stop.set()
        try: self.srv.close()
        except OSError: pass
        self._t.join(2.0)


def test_nmea():
    # Valid sentences across N/S/E/W hemispheres
    gga_nw = nmea_wrap("GPGGA,123519,5130.4440,N,00007.6680,W,1,08,0.9,35.2,M,46.9,M,,")
    gga_se = nmea_wrap("GNGGA,123520,3352.1280,S,15112.5580,E,2,10,0.8,19.0,M,20.0,M,,")
    rmc_ne = nmea_wrap("GPRMC,123521,A,3540.5720,N,13946.0260,E,19.438,84.4,301226,003.1,W")
    rmc_sw = nmea_wrap("GNRMC,123522,A,3436.2220,S,05822.8960,W,0.0,0.0,301226,003.1,W")

    p1 = drive_test.parse_nmea_line(gga_nw)
    p2 = drive_test.parse_nmea_line(gga_se)
    p3 = drive_test.parse_nmea_line(rmc_ne)
    p4 = drive_test.parse_nmea_line(rmc_sw)
    check("NMEA GGA N/W parsed accurately", p1 is not None and abs(p1["lat"] - 51.5074) < 1e-4 and abs(p1["lon"] + 0.1278) < 1e-4 and p1["alt_m"] == 35.2 and p1["fix"] == "3D")
    check("NMEA GNGGA S/E parsed accurately", p2 is not None and abs(p2["lat"] + 33.8688) < 1e-4 and abs(p2["lon"] - 151.2093) < 1e-4 and p2["alt_m"] == 19.0 and p2["fix"] == "3D")
    check("NMEA GPRMC N/E parsed with knots->m/s", p3 is not None and abs(p3["lat"] - 35.6762) < 1e-4 and abs(p3["lon"] - 139.7671) < 1e-4 and abs(p3["speed_mps"] - 10.0) < 0.01 and p3["fix"] == "2D")
    check("NMEA GNRMC S/W parsed accurately", p4 is not None and abs(p4["lat"] + 34.6037) < 1e-4 and abs(p4["lon"] + 58.3816) < 1e-4 and p4["speed_mps"] == 0.0)

    # Fail-closed rejections: corrupted checksums, void fixes, zero quality, bad coords, garbage
    bad_csum_gga = gga_nw[:-2] + ("%02X" % (int(gga_nw[-2:], 16) ^ 0xFF))
    bad_csum_rmc = rmc_ne[:-2] + ("%02X" % (int(rmc_ne[-2:], 16) ^ 0x01))
    void_rmc = nmea_wrap("GPRMC,123521,V,3540.5720,N,13946.0260,E,19.438,84.4,301226,003.1,W")
    nofix_gga = nmea_wrap("GPGGA,123519,5130.4440,N,00007.6680,W,0,00,99.9,35.2,M,46.9,M,,")
    bad_min = nmea_wrap("GPGGA,123519,5165.0000,N,00007.6680,W,1,08,0.9,35.2,M,46.9,M,,")
    bad_lat = nmea_wrap("GPGGA,123519,9100.0000,N,00007.6680,W,1,08,0.9,35.2,M,46.9,M,,")
    bad_lon = nmea_wrap("GPGGA,123519,5130.4440,N,18100.0000,W,1,08,0.9,35.2,M,46.9,M,,")
    bad_hemi = nmea_wrap("GPGGA,123519,5130.4440,E,00007.6680,N,1,08,0.9,35.2,M,46.9,M,,")
    neg_spd = nmea_wrap("GPRMC,123521,A,3540.5720,N,13946.0260,E,-5.0,84.4,301226,003.1,W")
    rejects = [bad_csum_gga, bad_csum_rmc, void_rmc, nofix_gga, bad_min, bad_lat, bad_lon, bad_hemi, neg_spd,
               gga_nw.split("*")[0], gga_nw[1:], "$GPGGA,123519*ZZ", "$GPGGA,\xe9*00", "garbage line", "", nmea_wrap("GPGSV,1,1,00")]
    check("NMEA fail-closed rejects bad checksums, void V, fix=0, invalid coords and garbage", all(drive_test.parse_nmea_line(s) is None for s in rejects))

    with tempfile.TemporaryDirectory() as d:
        nf = pathlib.Path(d) / "track.nmea"
        nf.write_text("\n".join([bad_csum_gga, void_rmc, gga_nw, nmea_wrap("GNRMC,123519,A,5130.4440,N,00007.6680,W,10.0,0.0,301226,,"), "not nmea"]) + "\n", encoding="ascii")
        src = drive_test.NmeaSource(str(nf)); src.start(); snap = src.snapshot(); src.close()
        check("NmeaSource merges GGA+RMC and counts rejected lines", snap["gps_fix"] == "3D" and abs(snap["lat"] - 51.5074) < 1e-4 and snap["alt_m"] == 35.2 and abs(snap["speed_mps"] - 5.14) < 0.02 and src.rejected == 3)


def test_adaptive_gain():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "cap.bin")
        # A tower next door: steps 75 -> 60 -> 45 -> 30
        clips_by_gain = {75: [6000] * 20, 60: [5000] * 20, 45: [4000] * 20, 30: [100] * 20}
        tried = []
        def cap_clip(g):
            tried.append(g); write_fake_fsb1(p, clips_by_gain[g], gain=g); return p, 1893456000.0
        _, _, g_out, cp = drive_test.record_auto_gain(cap_clip, "auto", 79)
        check("adaptive gain steps down 75->60->45->30 on >10% clip", tried == [75, 60, 45, 30] and g_out == 30 and abs(cp - 100.0 * 100 / 16380) < 0.01)

        # Ordinary towers, which gave up to 4.7% on an ESP32-S3 with plenty of room: stays at 75 with zero extra captures
        tried_clean = []
        def cap_clean(g):
            tried_clean.append(g); write_fake_fsb1(p, [770] * 20, gain=g); return p, 1893456000.0
        _, _, g_clean, cp_clean = drive_test.record_auto_gain(cap_clean, "auto", 79)
        check("adaptive gain stays at 75 with zero extra captures at the 4.7% clip of ordinary towers", tried_clean == [75] and g_clean == 75 and abs(cp_clean - 100.0 * 770 / 16380) < 0.01)

        # Persistent heavy clipping terminates cleanly at 30
        tried_heavy = []
        def cap_heavy(g):
            tried_heavy.append(g); write_fake_fsb1(p, [9000] * 20, gain=g); return p, 1893456000.0
        _, _, g_heavy, cp_heavy = drive_test.record_auto_gain(cap_heavy, "auto", 79)
        check("adaptive gain stops cleanly at 30 if still clipping", tried_heavy == [75, 60, 45, 30] and g_heavy == 30 and cp_heavy > 50.0)

        # Manual gain validated against gain_max
        tried_man = []
        def cap_man(g):
            tried_man.append(g); write_fake_fsb1(p, [900] * 20, gain=g); return p, 1893456000.0
        _, _, g_man, _ = drive_test.record_auto_gain(cap_man, "50", 79)
        bad_gain = False
        try: drive_test.record_auto_gain(cap_man, "85", 79)
        except ValueError: bad_gain = True
        check("manual gain runs once and refuses > gain_max", tried_man == [50] and g_man == 50 and bad_gain)


def test_negative_controls():
    def refused(fn, *a):
        try: fn(*a); return False
        except (ValueError, SystemExit): return True

    # Out-of-range frequencies (global and chip-specific)
    check("out-of-range frequencies refused (700 MHz, 3500 MHz, decimal, S3 limits)",
          refused(drive_test.parse_freqs, "700")
          and refused(drive_test.parse_freqs, "3500")
          and refused(drive_test.parse_freqs, "1955.5")
          and drive_test.validate_freqs([1811, 2850], "esp32c6") == [1811, 2850]
          and refused(drive_test.validate_freqs, [1811], "esp32s3")
          and refused(drive_test.validate_freqs, [2850], "esp32s3"))

    # CLI rejects out-of-range --freqs and invalid --frames fail-closed
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "nope.csv")
        check("CLI refuses --freqs 700, --freqs 3500, --frames 19, --frames 121, --serve 70000",
              refused(drive_test.main, ["--port", "/dev/null", "--freqs", "700", "--no-gps", "--out", out])
              and refused(drive_test.main, ["--port", "/dev/null", "--freqs", "3500", "--no-gps", "--out", out])
              and refused(drive_test.main, ["--port", "/dev/null", "--freqs", "2140", "--frames", "19", "--no-gps", "--out", out])
              and refused(drive_test.main, ["--port", "/dev/null", "--freqs", "2140", "--frames", "121", "--no-gps", "--out", out])
              and refused(drive_test.main, ["--port", "/dev/null", "--freqs", "2140", "--serve", "70000", "--no-gps", "--out", out])
              and not os.path.exists(out))

    # Spreadsheet formula injection neutralized while numbers remain numeric
    attacks = ["=1+1", "+CMD|' /C calc'!A0", "-2+3", "@SUM(A1:A2)", "\t=1", " =HYPERLINK(1)", "\r=1", "\n=1"]
    check("CSV formula injection neutralized, numbers kept numeric, NaN/Inf blanked",
          all(drive_test.csv_cell(x) == "'" + x for x in attacks)
          and drive_test.csv_cell(-0.1278) == -0.1278
          and drive_test.csv_cell(-3.5) == -3.5
          and drive_test.csv_cell("001-01") == "001-01"
          and drive_test.csv_cell(float("nan")) == ""
          and drive_test.csv_cell(float("inf")) == "")

    # open_private locks down even pre-existing 0644 files to 0600 and refuses symlinks
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "existing.csv")
        pathlib.Path(p).write_text("old", encoding="utf-8"); os.chmod(p, 0o644)
        with drive_test.open_private(p) as f: f.write("new\n")
        sym = os.path.join(d, "link.csv"); os.symlink(p, sym)
        sym_refused = False
        try: drive_test.open_private(sym)
        except OSError: sym_refused = True
        check("open_private enforces 0600 on existing 0644 file and refuses symlinks",
              stat.S_IMODE(os.stat(p).st_mode) == 0o600 and sym_refused)

    # resolve_ppm fallback chain: cli -> CLOCK_PPM -> clock.json -> 0.0
    with tempfile.TemporaryDirectory() as d:
        (pathlib.Path(d) / "clock.json").write_text(json.dumps({"ppm": 3.25}), encoding="utf-8")
        old_env = (os.environ.get("CLOCK_PPM"), os.environ.get("DATA_DIR"))
        try:
            os.environ["DATA_DIR"] = d
            os.environ.pop("CLOCK_PPM", None)
            from_file = drive_test.resolve_ppm(None)
            board = lambda chip, number: types.SimpleNamespace(chip=chip, number=number)      # the numbers of chips are invented
            (pathlib.Path(d) / "clock.json").write_text(json.dumps({"ppm": 3.25, **receiver.badge(board("esp32c6", "1"))}), encoding="utf-8")
            of_board = [drive_test.resolve_ppm(None, board=board(c, n)) for c, n in (("esp32c6", "1"), ("esp32c6", None), ("esp32s3", None), ("esp32c6", "2"))]
            os.environ["CLOCK_PPM"] = "-4.5"
            from_env = drive_test.resolve_ppm(None)
            from_cli = drive_test.resolve_ppm(1.75)
            os.environ.pop("CLOCK_PPM", None)
            os.environ["DATA_DIR"] = os.path.join(d, "missing")
            from_def = drive_test.resolve_ppm(None)
        finally:
            if old_env[0] is None: os.environ.pop("CLOCK_PPM", None)
            else: os.environ["CLOCK_PPM"] = old_env[0]
            if old_env[1] is None: os.environ.pop("DATA_DIR", None)
            else: os.environ["DATA_DIR"] = old_env[1]
        check("resolve_ppm chain cli -> CLOCK_PPM -> clock.json -> 0.0",
              from_cli == (1.75, "cli") and from_env == (-4.5, "env") and from_file == (3.25, "clock.json") and from_def == (0.0, "default"))
        check("resolve_ppm: clock.json only for the board that it was measured with, or if it is not known to be another one",
              of_board == [(3.25, "clock.json")] * 2 + [(0.0, "default, clock.json is of another board")] * 2)

    # TXAUDIT after_boot_blocked=1 halts immediately (exit 7) without writing misleading rows
    with tempfile.TemporaryDirectory() as d:
        csv_p = os.path.join(d, "sabotage.csv"); geo_p = os.path.join(d, "sabotage.geojson")
        bad = SyntheticBoard(sabotage=True); code = None
        try:
            try: drive_test.main(["--port", bad.port, "--freqs", "2140", "--frames", "25", "--ppm", "2.5", "--no-gps", "--no-sib1", "--out", csv_p, "--geojson", geo_p, "--rounds", "1"])
            except SystemExit as e: code = e.code
        finally: bad.close()
        check("TXAUDIT after_boot_blocked=1 on connect halts (exit 7) with zero files/rows written",
              code == 7 and not os.path.exists(csv_p) and not os.path.exists(geo_p))

    # Mid-run TXAUDIT failure halts before writing rows for the compromised capture
    with tempfile.TemporaryDirectory() as d:
        csv_p = os.path.join(d, "mid_sab.csv"); geo_p = os.path.join(d, "mid_sab.geojson")
        board = SyntheticBoard(sabotage=False); orig_burst = receiver.Board.burst; code = None
        def sabotage_on_burst(self, f, frames, *a, **k):
            res = orig_burst(self, f, frames, *a, **k)
            board.sabotage = True
            return res
        receiver.Board.burst = sabotage_on_burst
        try:
            try: drive_test.main(["--port", board.port, "--freqs", "2140", "--frames", "25", "--ppm", "2.5", "--no-gps", "--no-sib1", "--out", csv_p, "--geojson", geo_p, "--rounds", "1"])
            except SystemExit as e: code = e.code
        finally:
            receiver.Board.burst = orig_burst
            board.close()
        rows = list(csv.DictReader(open(csv_p, encoding="utf-8"))) if os.path.exists(csv_p) else None
        gdoc = json.loads(pathlib.Path(geo_p).read_text(encoding="utf-8")) if os.path.exists(geo_p) else None
        check("TXAUDIT mid-run after_boot_blocked=1 halts (exit 7) with zero misleading rows",
              code == 7 and rows == [] and gdoc is not None and gdoc["features"] == [])

    # GpsdSource mode=1 fix loss clears fix; stale timeout omits coordinates
    gpsd = MockGpsd([{"class": "TPV", "mode": 3, "lat": 51.5074, "lon": -0.1278, "altMSL": 40.0, "speed": 5.0}])
    try:
        g = drive_test.GpsdSource("127.0.0.1:%d" % gpsd.port); g.start()
        deadline = time.time() + 2.0
        while time.time() < deadline and g.snapshot()["gps_fix"] != "3D": time.sleep(0.02)
        s_live = g.snapshot()
        # Simulate stale timestamp beyond GPS_STALE_S
        with g._lock:
            t, lat, lon, alt, spd, fix = g._fix
            g._fix = (t - (drive_test.GPS_STALE_S + 5.0), lat, lon, alt, spd, fix)
        s_stale = g.snapshot()
        g._clear()
        s_lost = g.snapshot()
        g.close()
        check("GpsdSource live 3D -> stale omits coords -> clear gives no_fix",
              s_live["gps_fix"] == "3D" and s_live["lat"] == 51.5074 and s_stale["gps_fix"] == "stale" and s_stale["lat"] is None and s_stale["lon"] is None and s_lost["gps_fix"] == "no_fix")
    finally: gpsd.close()


def test_end_to_end_pty_gpsd():
    calls = []
    real_connect = socket.socket.connect
    socket.socket.connect = lambda s, a: (calls.append(a), real_connect(s, a))[1]
    gpsd = MockGpsd([{"class": "TPV", "mode": 3, "lat": 51.5074, "lon": -0.1278, "altMSL": 42.5, "speed": 13.4}], repeat_s=0.5)
    board = SyntheticBoard(seed=1, chip="esp32c6")
    try:
        with tempfile.TemporaryDirectory() as d:
            csv_p = os.path.join(d, "drive.csv")
            geo_p = os.path.join(d, "drive.geojson")
            rc = drive_test.main([
                "--port", board.port,
                "--freqs", "2140,1948",
                "--frames", "50",
                "--ppm", "2.5",
                "--gpsd", "127.0.0.1:%d" % gpsd.port,
                "--out", csv_p,
                "--geojson", geo_p,
                "--rounds", "1",
            ])
            csv_mode = stat.S_IMODE(os.stat(csv_p).st_mode)
            geo_mode = stat.S_IMODE(os.stat(geo_p).st_mode)
            with open(csv_p, encoding="utf-8", newline="") as f:
                rdr = csv.reader(f)
                hdr = next(rdr)
                rows = [dict(zip(hdr, r)) for r in rdr]
            gdoc = json.loads(pathlib.Path(geo_p).read_text(encoding="utf-8"))
    finally:
        socket.socket.connect = real_connect
        board.close()
        gpsd.close()

    lte_rows = [r for r in rows if r["tech"] == "LTE"]
    nr_rows = [r for r in rows if r["tech"] == "5G NR"]
    cmds = {c.split()[0] for c in board.commands}
    ant_cmds = [c for c in board.commands if c.startswith("ANT ")]
    only_local_gpsd = len(calls) >= 1 and all(isinstance(a, tuple) and a[0] == "127.0.0.1" and a[1] == gpsd.port for a in calls)

    check("E2E PTY + mock gpsd exits 0 with strict 0600 CSV and 0600 GeoJSON", rc == 0 and csv_mode == 0o600 and geo_mode == 0o600)
    check("E2E CSV header matches exact 21-column schema", tuple(hdr) == drive_test.COLUMNS)
    check("E2E LTE MIB + SIB1 decoded with GPS, PLMN, TAC, CellID, eNB, gain and clip_pct",
          len(lte_rows) == 1
          and lte_rows[0]["fc_mhz"] == "2142.0" and lte_rows[0]["pci"] == "150"
          and lte_rows[0]["bw_mhz"] == "10" and lte_rows[0]["tier"] == "SIB1"
          and lte_rows[0]["plmns"] == "001-01" and lte_rows[0]["tac"] == "1"
          and lte_rows[0]["cell_id_hex"] == "0x0109207" and lte_rows[0]["enb_id"] == "4242"
          and float(lte_rows[0]["snr_db_uncalibrated"]) > 0 and float(lte_rows[0]["mib_sigma"]) >= 8.0
          and lte_rows[0]["lat"] == "51.5074" and lte_rows[0]["lon"] == "-0.1278"
          and lte_rows[0]["alt_m"] == "42.5" and lte_rows[0]["speed_mps"] == "13.4"
          and lte_rows[0]["gps_fix"] == "3D" and lte_rows[0]["gain"] == "75"
          and lte_rows[0]["clip_pct"] == "0.0" and lte_rows[0]["die_temp_c"] == "41.5")
    check("E2E 5G NR cell decoded with GPS and uncalibrated SNR",
          len(nr_rows) == 1
          and nr_rows[0]["fc_mhz"] == "1947.85" and nr_rows[0]["pci"] == "123"
          and nr_rows[0]["tier"] == "SSS" and float(nr_rows[0]["snr_db_uncalibrated"]) > 0
          and nr_rows[0]["lat"] == "51.5074" and nr_rows[0]["lon"] == "-0.1278"
          and nr_rows[0]["gps_fix"] == "3D")
    check("E2E GeoJSON FeatureCollection valid with notices and Point coordinates [lon, lat, alt]",
          gdoc.get("type") == "FeatureCollection"
          and "uncalibrated" in gdoc["properties"]["uncalibrated_snr_notice"].lower()
          and len(gdoc["features"]) == 2
          and all(ft["geometry"]["type"] == "Point" and ft["geometry"]["coordinates"] == [-0.1278, 51.5074, 42.5] for ft in gdoc["features"]))
    check("E2E ONLY receive commands sent, TXAUDIT ran >=3x, antenna released (ANT 0)",
          cmds <= {"SYNC", "FSID", "TXAUDIT", "TEMP", "ANT", "BANDWIDTH", "FREQ", "GAIN", "SY", "TB"}
          and board.commands.count("TXAUDIT") >= 3
          and ant_cmds[-1:] == ["ANT 0"])
    check("E2E local-only: only TCP connection was to local mock gpsd (zero remote calls)",
          only_local_gpsd and any("WATCH" in w for w in gpsd.watches))


def test_e2e_s3_nmea_and_nogps():
    # ESP32-S3 in EU Band 3 (1835 MHz uses SY divider below 1842 MHz, no ANT switch) with --nmea
    board = SyntheticBoard(seed=2, chip="esp32s3", tower=1832.5, nr=2649.85)
    try:
        with tempfile.TemporaryDirectory() as d:
            nf = pathlib.Path(d) / "drive.nmea"
            nf.write_text("\n".join([
                nmea_wrap("GPGGA,123519,5130.4440,N,00007.6680,W,1,08,0.9,28.0,M,46.9,M,,"),
                nmea_wrap("GPRMC,123519,A,5130.4440,N,00007.6680,W,15.0,90.0,301226,,"),
            ]) + "\n", encoding="ascii")
            csv_p = os.path.join(d, "s3.csv"); geo_p = os.path.join(d, "s3.geojson")
            rc = drive_test.main([
                "--port", board.port, "--freqs", "1835", "--region", "EU", "--frames", "30",
                "--ppm", "2.5", "--nmea", str(nf), "--no-sib1", "--out", csv_p, "--geojson", geo_p, "--rounds", "1",
            ])
            rows = list(csv.DictReader(open(csv_p, encoding="utf-8", newline="")))
            gdoc = json.loads(pathlib.Path(geo_p).read_text(encoding="utf-8"))
            # Also verify --no-gps writes blank coordinates and empty GeoJSON features
            csv_ng = os.path.join(d, "nogps.csv"); geo_ng = os.path.join(d, "nogps.geojson")
            rc_ng = drive_test.main([
                "--port", board.port, "--freqs", "1835", "--region", "EU", "--frames", "25",
                "--ppm", "2.5", "--no-gps", "--no-sib1", "--out", csv_ng, "--geojson", geo_ng, "--rounds", "1",
            ])
            rows_ng = list(csv.DictReader(open(csv_ng, encoding="utf-8", newline="")))
            gdoc_ng = json.loads(pathlib.Path(geo_ng).read_text(encoding="utf-8"))
            # S3 rejects 1811 MHz fail-closed after reading FSID
            s3_refused = False
            try: drive_test.main(["--port", board.port, "--freqs", "1811", "--no-gps", "--out", os.path.join(d, "bad.csv"), "--rounds", "1"])
            except SystemExit: s3_refused = True
    finally: board.close()
    check("E2E ESP32-S3 Band 3 (SY below 1842 MHz) + NMEA decodes LTE tower with zero ANT commands",
          rc == 0 and len(rows) == 1 and rows[0]["fc_mhz"] == "1832.5" and rows[0]["pci"] == "150"
          and rows[0]["lat"] == "51.5074" and rows[0]["lon"] == "-0.1278" and rows[0]["gps_fix"] == "3D"
          and len(gdoc["features"]) == 1 and not any(c.startswith("ANT") for c in board.commands)
          and any(c.startswith("SY ") for c in board.commands) and s3_refused)
    check("E2E --no-gps logs blank coordinates with gps_fix=none and zero GeoJSON points",
          rc_ng == 0 and len(rows_ng) == 1 and rows_ng[0]["lat"] == "" and rows_ng[0]["lon"] == ""
          and rows_ng[0]["alt_m"] == "" and rows_ng[0]["speed_mps"] == "" and rows_ng[0]["gps_fix"] == "none"
          and gdoc_ng["features"] == [])


def test_live_dashboard_serve():
    def http_req(port, method, path, host=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            hdrs = {"Host": host} if host is not None else {}
            c.request(method, path, headers=hdrs)
            r = c.getresponse()
            body = r.read()
            return r.status, dict((k.lower(), v) for k, v in r.getheaders()), body
        finally: c.close()

    # Run a real 2-round PTY sweep with --serve 0 (ephemeral port) and probe HTTP endpoints live
    gpsd = MockGpsd([{"class": "TPV", "mode": 3, "lat": 51.5074, "lon": -0.1278, "altMSL": 42.5, "speed": 13.4}], repeat_s=0.5)
    board = SyntheticBoard(seed=1, chip="esp32c6")
    probe = {}
    ready = threading.Event()
    done_probe = threading.Event()

    def on_serve(port):
        probe["port"] = port
        ready.set()

    def client_worker():
        if not ready.wait(10.0): return
        port = probe["port"]
        probe["root"] = http_req(port, "GET", "/")
        probe["js"] = http_req(port, "GET", "/drive.js")
        probe["css"] = http_req(port, "GET", "/drive.css")
        probe["bad_host_root"] = http_req(port, "GET", "/", host="evil.example:%d" % port)
        probe["bad_host_js"] = http_req(port, "GET", "/drive.js", host="evil.example:%d" % port)
        probe["bad_host_api"] = http_req(port, "GET", "/api/drive", host="attacker.test")
        probe["not_found"] = http_req(port, "GET", "/missing")
        probe["post_api"] = http_req(port, "POST", "/api/drive")
        # Wait until live sweep populates both LTE and 5G NR cells with rolling history
        best_api = None
        deadline = time.time() + 180.0
        while time.time() < deadline:
            try: st, hdrs, body = http_req(port, "GET", "/api/drive")
            except OSError: break
            if st == 200:
                doc = json.loads(body.decode("utf-8"))
                best_api = (st, hdrs, doc)
                if len(doc.get("cells") or []) >= 2 and any(len(c.get("history") or []) >= 2 for c in doc["cells"]):
                    break
            time.sleep(0.05)
        probe["api"] = best_api
        done_probe.set()

    t = threading.Thread(target=client_worker, daemon=True)
    t.start()
    try:
        with tempfile.TemporaryDirectory() as d:
            csv_p = os.path.join(d, "dash.csv")
            args = drive_test.build_parser().parse_args([
                "--port", board.port, "--freqs", "2140,1948", "--frames", "50",
                "--ppm", "2.5", "--gpsd", "127.0.0.1:%d" % gpsd.port,
                "--serve", "0", "--out", csv_p, "--rounds", "2",
            ])
            drive_test.run_drive_test(args, on_serve=on_serve)
    finally:
        t.join(5.0)
        board.close()
        gpsd.close()

    st_r, h_r, b_r = probe.get("root", (0, {}, b""))
    html = b_r.decode("utf-8", errors="replace")
    csp = h_r.get("content-security-policy", "")
    st_j, h_j, b_j = probe.get("js", (0, {}, b""))
    js = b_j.decode("utf-8", errors="replace")
    st_c, h_c, b_c = probe.get("css", (0, {}, b""))
    st_a, h_a, doc = probe.get("api") or (0, {}, {})
    cells = doc.get("cells") or []

    check("dashboard GET / returns 200 with strict CSP (script-src 'self', no unsafe-inline) and RX/LOCAL/SNR badges",
          st_r == 200 and "text/html" in h_r.get("content-type", "")
          and "script-src 'self'" in csp and "unsafe-inline" not in csp
          and h_r.get("x-content-type-options") == "nosniff" and h_r.get("cache-control") == "no-store"
          and "RX ONLY" in html and "LOCAL ONLY" in html and "Relative uncalibrated SNR" in html and "/drive.js" in html)
    check("dashboard GET /drive.js and /drive.css return 200 using safe textContent (zero innerHTML)",
          st_j == 200 and "javascript" in h_j.get("content-type", "")
          and "textContent" in js and "innerHTML" not in js and "eval(" not in js
          and st_c == 200 and "text/css" in h_c.get("content-type", "") and len(b_c) > 100)
    check("dashboard GET /api/drive returns live rx_only JSON with decoded LTE+5G cells, rolling SNR history and GPS",
          st_a == 200 and doc.get("rx_only") is True and doc.get("local_only") is True
          and "uncalibrated" in (doc.get("uncalibrated_snr_notice") or "").lower()
          and doc.get("freqs") == [2140, 1948] and doc.get("gain") == 75 and doc.get("clip_pct") == 0.0
          and (doc.get("gps") or {}).get("gps_fix") == "3D" and (doc.get("gps") or {}).get("speed_mps") == 13.4
          and {(c["tech"], c["fc_mhz"], c["pci"]) for c in cells} == {("LTE", 2142.0, 150), ("5G NR", 1947.85, 123)}
          and any(c["tech"] == "LTE" and c.get("plmns") == "001-01" and len(c.get("history") or []) >= 2 for c in cells))
    check("dashboard refuses foreign Host header with 421 on /, /drive.js, /api/drive (and 404/405 guards)",
          probe.get("bad_host_root", (0,))[0] == 421
          and probe.get("bad_host_js", (0,))[0] == 421
          and probe.get("bad_host_api", (0,))[0] == 421
          and probe.get("not_found", (0,))[0] == 404
          and probe.get("post_api", (0,))[0] == 405)


def test_missed_cells_and_burst_start_gps_alignment():
    # Missed-cell distinction: DriveState marks cells absent once a newer look on their LO misses them,
    # clearing current_snr_db_uncalibrated / snr_db_uncalibrated while preserving history & last_seen_*.
    st = drive_test.DriveState()
    st.configure("esp32c6", (1777, 2929), [2140, 1948], 30, 0.0, False)
    gps0 = dict(lat=40.0, lon=-86.0, alt_m=200.0, speed_mps=15.0, gps_fix="3D")
    row_2140 = dict(tech="LTE", lo_mhz=2140, fc_mhz=2142.0, pci=123, bw_mhz=10, tier="MIB",
                    snr_db_uncalibrated=20.0, mib_sigma=18.5, plmns="310-260", tac=100,
                    cell_id_hex="0x1234", enb_id=18, gain=75, clip_pct=0.0)
    row_1948 = dict(tech="5G NR", lo_mhz=1948, fc_mhz=1947.8, pci=42, bw_mhz=None, tier="SSS",
                    snr_db_uncalibrated=11.0, mib_sigma=None, plmns=None, tac=None,
                    cell_id_hex=None, enb_id=None, gain=75, clip_pct=0.0)
    st.begin_look(1, 2140, 42.0)
    st.record_look(1700000001.0, gps0, 2140, [row_2140], 75, 0.0, 42.0, rnd=1)
    st.begin_look(1, 1948, 42.0)
    st.record_look(1700000002.0, gps0, 1948, [row_1948], 75, 0.0, 42.0, rnd=1)
    s1 = st.snapshot()
    check("missed-cell r1: both cells live/present", s1["active_cells"] == 2 and all(c["present"] is True for c in s1["cells"]))
    for r in (2, 3, 4):
        st.begin_look(r, 2140, 42.5)
        st.record_look(1700000000.0 + r * 10, gps0, 2140, [], 75, 0.0, 42.5, rnd=r)
    s4 = st.snapshot()
    by_lo = {c["lo_mhz"]: c for c in s4["cells"]}
    check("missed-cell r4: active_cells drops to 1 and live cell sorts first", s4["active_cells"] == 1 and s4["cells"][0]["lo_mhz"] == 1948 and s4["cells"][0]["present"] is True)
    c2140 = by_lo[2140]
    check("missed-cell r4: absent cell clears current SNR and retains last_snr/missed_looks/last_seen_round",
          c2140["present"] is False and c2140["current_snr_db_uncalibrated"] is None and c2140["snr_db_uncalibrated"] is None
          and c2140["last_snr_db_uncalibrated"] == 20.0 and c2140["missed_looks"] == 3 and c2140["last_seen_round"] == 1 and c2140["looks"] == 1)
    row_2140_r5 = dict(row_2140, snr_db_uncalibrated=14.5)
    st.begin_look(5, 2140, 43.0)
    st.record_look(1700000050.0, gps0, 2140, [row_2140_r5], 75, 0.0, 43.0, rnd=5)
    s5 = st.snapshot()
    c2140_5 = {c["lo_mhz"]: c for c in s5["cells"]}[2140]
    check("missed-cell r5: re-detected cell returns to present=True with missed_looks=0 and looks=2",
          s5["active_cells"] == 2 and c2140_5["present"] is True and c2140_5["missed_looks"] == 0
          and c2140_5["current_snr_db_uncalibrated"] == 14.5 and c2140_5["looks"] == 2 and c2140_5["last_seen_round"] == 5)

    # Burst-start GPS alignment across moving GPS and adaptive gain retries
    with tempfile.TemporaryDirectory(prefix="drive_gps_align_") as td:
        p1 = os.path.join(td, "clip.bin")
        p2 = os.path.join(td, "clean.bin")
        write_fake_fsb1(p1, [5000] * 4, gain=75)
        write_fake_fsb1(p2, [10] * 4, gain=60)
        lat_box = [40.000]
        def fake_capture(gain):
            if gain == 75:
                t0, g0 = 1700001000.0, dict(lat=lat_box[0], lon=-86.0, alt_m=100.0, speed_mps=20.0, gps_fix="3D")
                lat_box[0] = 40.001
                return p1, (t0, g0)
            lat_box[0] = 40.002
            t0, g0 = 1700001002.0, dict(lat=lat_box[0], lon=-86.0, alt_m=100.0, speed_mps=20.0, gps_fix="3D")
            lat_box[0] = 40.003
            return p2, (t0, g0)
        path, (ts, g), used_g, cp = drive_test.record_auto_gain(fake_capture, "auto", 79)
        check("gps alignment: retained adaptive-gain burst carries its own burst-start (ts, gps) pair",
              path == p2 and used_g == 60 and ts == 1700001002.0 and g["lat"] == 40.002 and cp < 2.0)

        csv_out = os.path.join(td, "moving.csv")
        geo_out = os.path.join(td, "moving.geojson")
        moved_lat, used_ppm = [40.0], []
        orig_board, orig_gps, orig_decode = drive_test.receiver.Board, drive_test.NoGpsSource, drive_test.decode_look
        class FakeBoard:
            chip = "esp32c6"
            fsid = "FSID chip=esp32c6 cpu_mhz=160 gain_max=79 synthetic=1"
            def __init__(self, port): pass
            def close(self): pass
            def audit(self): return dict(rx_only=True, boot_cal_tones=57, after_boot_blocked=0)
            def temp(self): return 40.0
            def antenna(self, v): pass
            def cmd(self, c): return "OK"
            def burst(self, fh, frames):
                payload = b"\x00" * 16380
                for i in range(frames):
                    h = receiver.HDR.pack(0x31425346, i, i * 1000, i * 10, 163840, i, 16380, 2140, 6, 4, 0, 75, 0, 0, 0, 16380)
                    frame = h + payload + struct.pack("<I", zlib.crc32(h + payload))
                    fh.write(b"F" + struct.pack("<Id", len(frame) + 8, 1700000000.0 + i * 0.04) + frame)
                moved_lat[0] = 40.001
                return frames
        class MovingGps:
            def start(self): pass
            def close(self): pass
            def snapshot(self): return dict(lat=moved_lat[0], lon=-86.5, alt_m=150.0, speed_mps=25.0, gps_fix="3D")
        def fake_decode(cap, lo, ppm, region, do_sib1, cache):
            used_ppm.append(ppm)
            return [dict(fc_mhz=2142.0, pci=77, bw_mhz=10, tier="MIB", snr_db=18.0, mib_sigma=16.0)], [], {}
        try:
            drive_test.receiver.Board, drive_test.NoGpsSource, drive_test.decode_look = FakeBoard, MovingGps, fake_decode
            args = drive_test.build_parser().parse_args(["--port", "/dev/null", "--freqs", "2140", "--frames", "25", "--gain", "75", "--no-sib1", "--no-gps", "--out", csv_out, "--geojson", geo_out, "--rounds", "1"])
            drive_test.run_drive_test(args)
            with open(csv_out, encoding="utf-8") as f: rows = list(csv.DictReader(f))
            with open(geo_out, encoding="utf-8") as f: gj = json.load(f)
            env = {k: os.environ.pop(k, None) for k in ("CLOCK_PPM", "DATA_DIR")}; os.environ["DATA_DIR"] = td
            try:
                for chip in ("esp32c6", "esp32s3"):
                    (pathlib.Path(td) / "clock.json").write_text(json.dumps({"ppm": -30.9, "chip": chip}), encoding="utf-8")
                    drive_test.run_drive_test(args)
            finally:
                for k, v in env.items():
                    if v is None: os.environ.pop(k, None)
                    else: os.environ[k] = v
        finally:
            drive_test.receiver.Board, drive_test.NoGpsSource, drive_test.decode_look = orig_board, orig_gps, orig_decode
        check("a drive test with an ESP32-C6 uses the crystal error in clock.json if it is that of an ESP32-C6, not if it is that of an ESP32-S3", used_ppm[1:] == [-30.9, 0.0])
        check("gps alignment full export path: CSV and GeoJSON record burst-start lat 40.0, not post-burst 40.001",
              len(rows) == 1 and float(rows[0]["lat"]) == 40.0 and gj["features"][0]["geometry"]["coordinates"][1] == 40.0 and moved_lat[0] == 40.001)


def test_hardening_regressions():
    # 1. NMEA FIFO: non-blocking start (no writer yet) + prompt close even with idle open writer
    with tempfile.TemporaryDirectory(prefix="drive_fifo_") as td:
        fifo = os.path.join(td, "gps.fifo")
        os.mkfifo(fifo)
        # Close with no writer ever connected
        t0 = time.monotonic()
        s0 = drive_test.NmeaSource(fifo)
        s0.start()
        s0.close()
        dt0 = time.monotonic() - t0
        # Open reader first, then connect writer, send GGA+RMC, keep writer open, close must not deadlock
        s1 = drive_test.NmeaSource(fifo)
        s1.start()
        wfd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        try:
            gga = nmea_wrap("GPGGA,123519,5130.4440,N,00007.6680,W,1,08,0.9,35.2,M,46.9,M,,") + "\n"
            rmc = nmea_wrap("GPRMC,123519,A,5130.4440,N,00007.6680,W,10.0,0.0,301226,,") + "\n"
            os.write(wfd, (gga + rmc).encode("ascii"))
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and s1.snapshot()["gps_fix"] != "3D": time.sleep(0.02)
            snap = s1.snapshot()
            t1 = time.monotonic()
            s1.close()
            dt1 = time.monotonic() - t1
        finally:
            os.close(wfd)
        check("NMEA FIFO opens non-blocking and closes promptly without writer deadlock",
              dt0 < 0.8 and dt1 < 1.0 and snap["gps_fix"] == "3D" and snap["alt_m"] == 35.2
              and (s1._thread is None or not s1._thread.is_alive()))

    # 2. Checksum-valid NMEA void RMC (V) and fix=0 GGA clear fix, cached alt, and speed; corrupt checksum does not
    with tempfile.TemporaryDirectory(prefix="drive_nmea_void_") as td:
        nf = pathlib.Path(td) / "empty.nmea"
        nf.write_text("", encoding="ascii")
        src = drive_test.NmeaSource(str(nf))
        gga = nmea_wrap("GPGGA,123519,5130.4440,N,00007.6680,W,1,08,0.9,35.2,M,46.9,M,,")
        rmc_ok = nmea_wrap("GPRMC,123520,A,5130.4440,N,00007.6680,W,10.0,0.0,301226,,")
        rmc_void = nmea_wrap("GPRMC,123521,V,5130.4440,N,00007.6680,W,10.0,0.0,301226,,")
        rmc_void_bad = rmc_void[:-2] + ("%02X" % (int(rmc_void[-2:], 16) ^ 0xFF))
        gga_nofix = nmea_wrap("GPGGA,123522,5130.4440,N,00007.6680,W,0,00,99.9,35.2,M,46.9,M,,")
        src._ingest(gga)
        src._ingest(rmc_ok)
        src._ingest(rmc_void_bad)  # negative control: bad checksum must NOT clear active fix
        after_bad = src.snapshot()
        src._ingest(rmc_void)
        after_void_rmc = src.snapshot()
        # Next 2D RMC must NOT resurrect pre-outage altitude
        src._ingest(rmc_ok)
        after_2d_reacq = src.snapshot()
        src._ingest(gga)
        src._ingest(gga_nofix)
        after_gga0 = src.snapshot()
        check("NMEA checksum-valid void RMC/GGA clears fix+alt+speed while bad-checksum void does not",
              after_bad["gps_fix"] == "3D" and after_bad["alt_m"] == 35.2
              and after_void_rmc["gps_fix"] == "no_fix" and after_void_rmc["lat"] is None and after_void_rmc["alt_m"] is None
              and after_2d_reacq["gps_fix"] == "2D" and after_2d_reacq["alt_m"] is None
              and after_gga0["gps_fix"] == "no_fix" and after_gga0["alt_m"] is None)

    # 3. Windows COM port detection without os.stat
    orig_plat = sys.platform
    try:
        sys.platform = "win32"
        c4 = drive_test.NmeaSource("COM4", baud=115200)
        c12 = drive_test.NmeaSource(r"\\.\COM12", baud=9600)
        non_com_failed = False
        try: drive_test.NmeaSource("COM4.txt")
        except FileNotFoundError: non_com_failed = True
    finally:
        sys.platform = orig_plat
    check("Windows COM4 and \\\\.\\COM12 recognized as serial without os.stat; COM4.txt still stats",
          c4._is_chr and not c4._is_fifo and not c4._static
          and c12._is_chr and not c12._is_fifo and not c12._static
          and non_com_failed)

    # 4. GpsdSource falls back from altMSL: null to alt / altHAE (including 0.0)
    gpsd = MockGpsd([
        {"class": "TPV", "mode": 3, "lat": 51.5074, "lon": -0.1278, "altMSL": None, "altHAE": 123.4, "speed": 2.5},
    ])
    gpsd_zero = MockGpsd([
        {"class": "TPV", "mode": 3, "lat": 51.5074, "lon": -0.1278, "altMSL": None, "alt": 0.0, "altHAE": 99.0},
    ])
    try:
        g1 = drive_test.GpsdSource("127.0.0.1:%d" % gpsd.port); g1.start()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and g1.snapshot()["gps_fix"] != "3D": time.sleep(0.02)
        s_hae = g1.snapshot(); g1.close()

        g2 = drive_test.GpsdSource("127.0.0.1:%d" % gpsd_zero.port); g2.start()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and g2.snapshot()["gps_fix"] != "3D": time.sleep(0.02)
        s_zero = g2.snapshot(); g2.close()
        check("GpsdSource falls back from explicit altMSL:null to altHAE and preserves alt=0.0",
              s_hae["alt_m"] == 123.4 and s_zero["alt_m"] == 0.0)
    finally:
        gpsd.close(); gpsd_zero.close()

    # 5. write_geojson cleans up .tmp file on serialization failure and --nmea-baud <= 0 refused
    with tempfile.TemporaryDirectory(prefix="drive_tmp_clean_") as td:
        geo = os.path.join(td, "fail.geojson")
        failed_geo = False
        try: drive_test.write_geojson(geo, [{"bad": float("nan")}])
        except ValueError: failed_geo = True
        baud_refused = False
        try: drive_test.main(["--port", "/dev/null", "--freqs", "2140", "--nmea", "/dev/null", "--nmea-baud", "0", "--out", os.path.join(td, "o.csv")])
        except SystemExit: baud_refused = True
        check("write_geojson removes .tmp on error and --nmea-baud <= 0 fails closed",
              failed_geo and not os.path.exists(geo) and not os.path.exists(geo + ".tmp") and baud_refused)

    # 6. finally: still releases board antenna(0) and serial port if csv_f.close() raises OSError
    with tempfile.TemporaryDirectory(prefix="drive_fin_") as td:
        csv_out = os.path.join(td, "fin.csv")
        orig_board, orig_decode, orig_open = drive_test.receiver.Board, drive_test.decode_look, drive_test.open_private
        antennas, closed = [], []
        class FinBoard:
            chip = "esp32c6"
            fsid = "FSID chip=esp32c6 cpu_mhz=160 gain_max=79 synthetic=1"
            fast, close = False, orig_board.close      # the real one: it is what releases antenna and port
            def __init__(self, port):
                self.p = type("P", (), {"close": lambda _s: closed.append(True)})()
            def audit(self): return dict(rx_only=True, boot_cal_tones=57, after_boot_blocked=0)
            def temp(self): return 40.0
            def antenna(self, v): antennas.append(v)
            def cmd(self, c): return "OK"
            def burst(self, fh, frames):
                payload = b"\x00" * 16380
                for i in range(frames):
                    h = receiver.HDR.pack(0x31425346, i, i * 1000, i * 10, 163840, i, 16380, 2140, 6, 4, 0, 75, 0, 0, 0, 16380)
                    frame = h + payload + struct.pack("<I", zlib.crc32(h + payload))
                    fh.write(b"F" + struct.pack("<Id", len(frame) + 8, 1700000000.0 + i * 0.04) + frame)
                return frames
        class FailCloseFile:
            def __init__(self, inner): self._inner = inner
            def write(self, s): return self._inner.write(s)
            def flush(self): return self._inner.flush()
            def close(self):
                self._inner.close()
                raise OSError("simulated disk full on close")
        def open_wrap(path, binary=False):
            f = orig_open(path, binary=binary)
            return f if binary else FailCloseFile(f)
        try:
            drive_test.receiver.Board = FinBoard
            drive_test.decode_look = lambda *a: ([], [], {})
            drive_test.open_private = open_wrap
            args = drive_test.build_parser().parse_args(["--port", "/dev/null", "--freqs", "2140", "--frames", "20", "--gain", "75", "--no-sib1", "--no-gps", "--out", csv_out, "--rounds", "1"])
            drive_test.run_drive_test(args)
        finally:
            drive_test.receiver.Board, drive_test.decode_look, drive_test.open_private = orig_board, orig_decode, orig_open
        check("finally releases ANT 0 and serial port even if csv_f.close() raises OSError",
              antennas[-1:] == [0] and closed == [True])


def main():
    test_nmea()
    test_adaptive_gain()
    test_negative_controls()
    test_end_to_end_pty_gpsd()
    test_e2e_s3_nmea_and_nogps()
    test_live_dashboard_serve()
    test_missed_cells_and_burst_start_gps_alignment()
    test_hardening_regressions()
    return int(bool(BAD))


if __name__ == "__main__":
    sys.exit(main())
