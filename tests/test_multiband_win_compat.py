#!/usr/bin/env python3
"""test_multiband_win_compat.py: pre-merge verification of SAT_FREQS_MHZ multi-band rotation,
Windows compatibility and credential security hardening (Linux native + mocked win32),
decoders/win_compat.h C11 compilation, opt-in FS_NO_RF_SWITCH in firmware/fs_ext.h, and the packing of firmware/fs_pack.h.

Runs strictly offline against synthetic boards on POSIX pseudo terminals and temporary directories.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import copy
import math
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import types

R = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R / "tests"), str(R / "samples"), str(R / "observatory"), str(R / "decoders"), str(R / "decoders/nr"), str(R / "scripts")]
import drive_test  # noqa: E402
import firmware_tx_audit  # noqa: E402
import make_samples as M  # noqa: E402
import member_sender  # noqa: E402
import nrmib  # noqa: E402
import receiver  # noqa: E402
import settings  # noqa: E402
import survey  # noqa: E402
from synthetic_board import SyntheticBoard  # noqa: E402

bad = []


def check(what, ok):
    print("PASS" if ok else "FAIL", what)
    if not ok:
        bad.append(what)


def refused(fn, exc=(SystemExit, ValueError, OSError)):
    try:
        fn()
        return False
    except exc:
        return True


class MultiBandBoard(SyntheticBoard):
    """Synthetic ESP32-C6 board with multiple satellite frequencies and optional switchless FSID (Unit C6L)."""

    def __init__(self, sats, has_rf_switch=True, seed=1, chip="esp32c6", tower=2142.0, nr=1947.85):
        self._sats_by_lo = {}
        self._has_switch = has_rf_switch
        for mhz, cells in sats.items():
            lo = math.floor(mhz + 4.5)
            cloned = []
            for c in cells:
                q = copy.copy(c)
                q.mhz = mhz
                cloned.append(q)
            self._sats_by_lo[lo] = cloned
        first_mhz = next(iter(sats))
        super().__init__(seed=seed, chip=chip, sat=first_mhz, tower=tower, nr=nr)

    def signal(self, t):
        if self.ant == 2:
            return 0
        if self.rx in self._sats_by_lo:
            cells = self._sats_by_lo[self.rx]
            return sum(c(t, self.rx) for c in cells) if cells else 0
        return super().signal(t)

    def serve(self):
        buf = b""
        while True:
            try:
                chunk = os.read(self.master, 4096)
            except OSError:
                chunk = b""
            if not chunk:
                try:
                    os.close(self.master)
                except OSError:
                    pass
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                w = line.decode("latin1").split()
                if not w:
                    continue
                self.commands.append(" ".join(w))
                a = w[1:]
                if w[0] == "SYNC":
                    self.out(line + b"\n")
                elif w[0] == "TEMP":
                    self.out(b"TEMP 41.5\n")
                elif w[0] == "TXAUDIT":
                    self.out(b"TXAUDIT rx_only=1 boot_cal_tones=%d after_boot_blocked=0 slots=1\n" % self.tones)
                elif w[0] == "FSID":
                    sw = 1 if self._has_switch else 0
                    self.out(b"FSID chip=%s cpu_mhz=%d gain_max=79 has_rf_switch=%d iq_invert=1 synthetic=1\n" % (self.chip.encode(), self.clk, sw))
                elif w[0] == "TB":
                    self.burst(*map(int, a))
                elif w[0] == "PN":
                    self.panorama(*map(int, a))
                elif w[0] == "SY":
                    self.tune(int(a[0]), a[1] != "0")
                    self.out(b"OK SY us=90 vwin=0 regs=00 ck=00\n")
                elif w[0] == "ANT" and not self._has_switch:
                    self.out(b"OK ANT 0 no_rf_switch\n" if a == ["0"] else b"ERR no_rf_switch\n")
                elif w[0] in ("ANT", "FREQ", "GAIN", "BANDWIDTH"):
                    if w[0] == "ANT":
                        self.ant = int(a[0])
                    if w[0] == "FREQ":
                        self.mhz = int(a[0])
                        self.freq()
                    self.out(b"OK " + line + b"\n")
                else:
                    self.out(b"ERR command\n")


def test_settings_multiband():
    with tempfile.TemporaryDirectory() as d:
        root = pathlib.Path(d)
        load = lambda **env: settings.load(env, root=root)

        c0 = load()
        check("settings: single-frequency default backward compatible", c0["SAT_FREQ_MHZ"] == 1992.5 and c0["SAT_FREQS_MHZ"] == "")

        c1 = load(SAT_FREQS_MHZ=" 2112.5 , 2132.5 , 2167.5 ")
        check("settings: SAT_FREQS_MHZ trims whitespace and sets SAT_FREQ_MHZ to first", c1["SAT_FREQS_MHZ"] == "2112.5,2132.5,2167.5" and c1["SAT_FREQ_MHZ"] == 2112.5)

        c2 = load(SAT_FREQS_MHZ="2167.5, 2112.5, 2167.50, 2132.5, 2112.5")
        check("settings: duplicate SAT_FREQS_MHZ entries deduplicated preserving order", c2["SAT_FREQS_MHZ"] == "2167.5,2112.5,2132.5" and c2["SAT_FREQ_MHZ"] == 2167.5)

        c3 = load(SAT_FREQ_MHZ="2112.5,2132.5,2167.5")
        check("settings: comma list in SAT_FREQ_MHZ promoted to SAT_FREQS_MHZ", c3["SAT_FREQS_MHZ"] == "2112.5,2132.5,2167.5" and c3["SAT_FREQ_MHZ"] == 2112.5)

        # Regression guard: .env has blank SAT_FREQS_MHZ= (as in .env.example) while env passes comma SAT_FREQ_MHZ.
        (root / ".env").write_text("SAT_FREQ_MHZ=1992.5\nSAT_FREQS_MHZ=\n", encoding="utf-8")
        c4 = load(SAT_FREQ_MHZ="2112.5,2132.5")
        check("settings: blank SAT_FREQS_MHZ in .env does not swallow comma SAT_FREQ_MHZ from env", c4["SAT_FREQS_MHZ"] == "2112.5,2132.5" and c4["SAT_FREQ_MHZ"] == 2112.5)
        (root / ".env").unlink()

        c5 = load(SAT_FREQS_MHZ="   ", SAT_FREQ_MHZ="1807.6")
        check("settings: whitespace-only SAT_FREQS_MHZ normalizes to single-frequency mode", c5["SAT_FREQS_MHZ"] == "" and c5["SAT_FREQ_MHZ"] == 1807.6)

        c6 = load(SAT_FREQS_MHZ="1777,2924")
        check("settings: boundary endpoints 1777 and 2924 accepted", c6["SAT_FREQS_MHZ"] == "1777,2924" and c6["SAT_FREQ_MHZ"] == 1777.0)

        bad_lists = (",", " , , ", "2112.5,abc", "2112.5,nan", "2112.5,inf", "2112.5,-inf", "1776.9,2112.5", "2112.5,2924.1", "-2112.5,2132.5")
        check("settings negative controls: invalid SAT_FREQS_MHZ refused", all(refused(lambda v=v: load(SAT_FREQS_MHZ=v)) for v in bad_lists))
        check("settings negative controls: invalid comma SAT_FREQ_MHZ refused", all(refused(lambda v=v: load(SAT_FREQ_MHZ=v)) for v in bad_lists))
        check("settings negative control: invalid SAT_FREQ_MHZ alongside valid SAT_FREQS_MHZ refused", refused(lambda: load(SAT_FREQ_MHZ="9999", SAT_FREQS_MHZ="2112.5,2132.5")) and refused(lambda: load(SAT_FREQ_MHZ="garbage,9999", SAT_FREQS_MHZ="2112.5,2132.5")))

        # Windows PowerShell/Notepad UTF-8 BOM and tab/leading inline # comments
        (root / ".env").write_bytes(b'\xef\xbb\xbfLAT=35.68\nSAT_FREQ_MHZ=2112.5\t# JP\nCLOCK_PPM=# auto\nSTATION_NAME="A # B"\n')
        c_bom = load()
        check("settings: UTF-8 BOM .env and tab/leading inline # comments load cleanly", c_bom["LAT"] == 35.68 and c_bom["SAT_FREQ_MHZ"] == 2112.5 and c_bom["CLOCK_PPM"] == "" and c_bom["STATION_NAME"] == "A # B")
        (root / ".env").unlink()
        (root / "config.json").write_bytes(b'\xef\xbb\xbf{"LAT": 35.68}')
        check("settings: UTF-8 BOM config.json loads cleanly", load()["LAT"] == 35.68)
        (root / "config.json").unlink()

        for js in ('{"SAT_FREQS_MHZ": true}', '{"SAT_FREQS_MHZ": [2112.5, 2132.5]}'):
            (root / "config.json").write_text(js, encoding="utf-8")
            check("settings negative control: config.json " + js + " refused", refused(lambda: load()))
        (root / "config.json").unlink()


def test_receiver_multiband_unit_and_pty():
    with tempfile.TemporaryDirectory() as d:
        cfg = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5", "REGION": "APAC", "SAT_FREQS_MHZ": "2112.5,2132.5,2167.5"})
        R_unit = receiver.Receiver(cfg, lambda r: None)

        # clocks() must exclude LTE cells within +/-2.5 MHz of EVERY configured satellite frequency.
        cell = lambda f: dict(tier="MIB", mib_sigma=20.0, clock_ppm=1.0, fc_mhz=f)
        near = [2110.1, 2112.5, 2114.9, 2130.1, 2132.5, 2134.9, 2165.1, 2167.5, 2169.9]
        far = [2109.9, 2115.1, 2129.9, 2135.1, 2164.9, 2170.1]
        kept = [c["fc_mhz"] for c in R_unit.clocks([cell(f) for f in near + far])]
        check("receiver.clocks() excludes +/-2.5 MHz around all SAT_FREQS_MHZ and keeps others", kept == far)

        # suit(chip) checks every frequency in SAT_FREQS_MHZ against chip reach.
        def reaches(freqs, chip):
            try:
                receiver.Receiver({**cfg, "SAT_FREQS_MHZ": freqs, "SAT_FREQ_MHZ": float(freqs.split(",")[0])}, lambda r: None).suit(chip)
                return True
            except ValueError as e:
                return "SAT_FREQ_MHZ" not in str(e)

        check(
            "receiver.suit() checks all SAT_FREQS_MHZ on S3 vs C6",
            [reaches(*q) for q in (("2112.5,1810.0", "esp32s3"), ("2112.5,1810.0", "esp32c6"), ("2112.5,2800.0", "esp32s3"), ("2112.5,2800.0", "esp32c6"), ("2112.5,2132.5,2167.5", "esp32s3"))]
            == [False, True, False, True, True],
        )

        # Survey excludes LTE towers on all configured satellite frequencies.
        sv = survey.Survey(2112.5, [2112.5, 2132.5, 2167.5])
        ts = "2030-01-01T00:00:00Z"
        for f in (2112.5, 2132.5, 2167.5, 2142.0):
            sv.add(dict(type="cell", tech="LTE", ts_utc=ts, band="2.1 GHz (1)", fc_mhz=f, pci=10, tier="MIB", bw_mhz=10, snr_db=5.0))
        check("survey excludes LTE towers on all configured SAT_FREQS_MHZ", [r["freq_mhz"] for r in sv.rows("towers")] == [2142.0])

        # Real POSIX PTY end-to-end test: 2 full rounds across 3 carriers on a switchless C6 (Unit C6L mode).
        orig_search = receiver.SEARCH
        receiver.SEARCH = {**orig_search, "APAC": [2140]}
        board = MultiBandBoard({2112.5: [M.SKY[0]], 2132.5: [M.SKY[2]], 2167.5: []}, has_rf_switch=False, chip="esp32c6")
        events = []
        try:
            cfg_pty = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5", "REGION": "APAC", "SAT_FREQS_MHZ": "2112.5,2132.5,2167.5", "ANTENNA": "0"})
            cfg_pty["SERIAL_PORT"] = board.port
            rx = receiver.Receiver(cfg_pty, events.append)
            rx.run(rounds=2)
        finally:
            receiver.SEARCH = orig_search
            board.close()

        dwells = [r for r in events if r["type"] == "sat_dwell"]
        dets = [r for r in events if r["type"] == "sat_detection"]
        healths = [r for r in events if r["type"] == "health"]
        bands_ev = [r for r in events if r["type"] == "band"]
        seq = [w["fc_mhz"] for w in dwells]
        by_freq = {}
        for r in dets:
            if r["sib1"]:
                by_freq.setdefault(r["fc_mhz"], set()).add((r["pci"], r["sib1"]["enb_id"]))

        check("PTY multi-band: run(rounds=2) completes 2 rounds / 6 dwells and rotates start frequency", rx.round_no == 2 and seq == [2112.5, 2132.5, 2167.5, 2132.5, 2167.5, 2112.5])
        check("PTY multi-band: per-detection fc_mhz matches exact carrier and empty carrier has 0 decodes", by_freq == {2112.5: {(211, 90007)}, 2132.5: {(340, 90031)}} and not any(r["fc_mhz"] == 2167.5 for r in dets))
        check("PTY Unit C6L (has_rf_switch=0): zero ANT commands sent, antenna_switch=False, uncontrolled panoramas", not any(c.startswith("ANT") for c in board.commands) and any(h.get("chip") == "esp32c6" and h.get("antenna_switch") is False for h in healths) and bands_ev and all(b["control"] is None for b in bands_ev))

        # Deterministic check of blind-SIB1 skip vs locked re-capture (multi-band) AND single-freq backward compat.
        real_tool = receiver.tool
        calls = []

        def fake_tool(name, *a, **kw):
            if name == "c6_live_det":
                fc = float(a[2])
                calls.append(fc)
                base_cell = dict(
                    pci=211 if fc == 2112.5 else 340,
                    mib_sigma=24.0,
                    pbch=40,
                    sss_sigma=12.0,
                    crs_z=10.0,
                    doppler_hz=120.0,
                    drift_hz_s=-35.0,
                    delay_us=100.0,
                    frame_number=10,
                    rb=25,
                    ports=1,
                    utc_of_frame=1700000001.0,
                    utc_of_doppler=1700000001.0,
                    sib1_hex=M.SKY[0].sib1_hex if fc == 2112.5 else None,
                    dci_1a_confirmed=True if fc == 2112.5 else None,
                    sib2_hex=None,
                    sib3_hex=None,
                )
                return dict(utc0=1700000000.0, span_s=3.9, cells=[base_cell])
            return dict(cells=[], channel=37, listen_ms=80, sync=0, crc_ok=0, types=[], companies=[], services=[])

        board2 = MultiBandBoard({2112.5: [], 2132.5: []}, has_rf_switch=False, chip="esp32c6")
        ev_mb, ev_sf = [], []
        try:
            receiver.tool = fake_tool
            cfg_mb = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5", "REGION": "APAC", "SAT_FREQS_MHZ": "2112.5,2132.5", "ANTENNA": "0"})
            cfg_mb["SERIAL_PORT"] = board2.port
            rx_mb = receiver.Receiver(cfg_mb, ev_mb.append)
            rx_mb.orders.focus("2112.5")  # skip survey panoramas for speed
            rx_mb.run(rounds=1)
            mb_calls = list(calls)
            mb_tb = [c for c in board2.commands if c.startswith("TB ")]

            calls.clear()
            board2.commands.clear()
            cfg_sf = settings.load({"DATA_DIR": d, "CLOCK_PPM": "2.5", "REGION": "APAC", "SAT_FREQ_MHZ": "2112.5", "ANTENNA": "0"})
            cfg_sf["SERIAL_PORT"] = board2.port
            rx_sf = receiver.Receiver(cfg_sf, ev_sf.append)
            rx_sf.orders.focus("2112.5")
            rx_sf.run(rounds=1)
            sf_calls = list(calls)
            sf_tb = [c for c in board2.commands if c.startswith("TB ")]
        finally:
            receiver.tool = real_tool
            board2.close()

        mb_dwells = {w["fc_mhz"]: w for w in ev_mb if w["type"] == "sat_dwell"}
        sf_dwells = [w for w in ev_sf if w["type"] == "sat_dwell"]
        check(
            "multi-band blind-SIB1 skip: skips locked burst & duplicate decode when blind SIB1 present; locks when absent",
            mb_dwells[2112.5]["mode"] == "blind, SIB1 already read"
            and mb_dwells[2112.5]["locked_hits"] is None
            and mb_calls.count(2112.5) == 1
            and mb_dwells[2132.5]["mode"] == "locked 40 ms"
            and mb_calls.count(2132.5) == 2
            and len(mb_tb) == 3,  # 1 blind on 2112.5 + 1 blind + 1 locked on 2132.5
        )
        check(
            "single-frequency backward compat: keeps locked 40 ms re-capture even if blind pass saw SIB1",
            len(sf_dwells) == 1 and sf_dwells[0]["mode"] == "locked 40 ms" and sf_calls == [2112.5, 2112.5] and len(sf_tb) == 2,
        )


class _StatProxy:
    """Wraps os.stat_result to inject Windows st_file_attributes (e.g. FILE_ATTRIBUTE_REPARSE_POINT=0x0400)."""

    def __init__(self, real, attrs=0):
        self._real = real
        self.st_file_attributes = attrs

    def __getattr__(self, name):
        return getattr(self._real, name)


class _WinOsProxy:
    """Simulates Windows os module surface: no pwrite, O_NOFOLLOW, O_NONBLOCK, O_DIRECTORY, fchmod, getuid."""

    _OMIT = frozenset(("pwrite", "O_NOFOLLOW", "O_NONBLOCK", "O_DIRECTORY", "fchmod", "getuid"))

    def __init__(self, reparse_paths=None, swap_lstat=None):
        self._reparse = {os.fspath(p) for p in (reparse_paths or ())}
        self._swap = {os.fspath(k): os.fspath(v) for k, v in (swap_lstat or {}).items()}
        self.lseek_calls = 0
        self.write_calls = 0

    def __getattr__(self, name):
        if name in self._OMIT:
            raise AttributeError(name)
        if name == "O_BINARY":
            return 0
        return getattr(os, name)

    def lstat(self, path, *a, **kw):
        sp = os.fspath(path)
        target = self._swap.get(sp, sp)
        st = os.lstat(target, *a, **kw)
        return _StatProxy(st, 0x0400 if sp in self._reparse else 0)

    def lseek(self, fd, pos, how):
        self.lseek_calls += 1
        return os.lseek(fd, pos, how)

    def write(self, fd, data):
        self.write_calls += 1
        return os.write(fd, data)


def test_member_sender_linux_and_win32():
    k1 = "a" * 64
    k2 = "b" * 64
    k3 = "c" * 64

    with tempfile.TemporaryDirectory() as d:
        base = pathlib.Path(d)
        old_home = os.environ.get("HOME")

        # --- Part A: Real Linux checks ---
        h_lin = base / "home_lin"
        h_lin.mkdir()
        os.environ["HOME"] = str(h_lin)
        try:
            st_dir = member_sender.auto_directory(create=True)
            check("Linux auto_directory creates 0700 private dir", (st_dir.stat().st_mode & 0o777) == 0o700)

            st_dir.chmod(0o755)
            check("Linux auto_directory(create=False) refuses 0755", refused(lambda: member_sender.auto_directory(create=False), ValueError))
            check("Linux auto_directory(create=True) tightens owned 0755 -> 0700", member_sender.auto_directory(create=True) == st_dir and (st_dir.stat().st_mode & 0o777) == 0o700)

            real_dir = h_lin / "real_dir"
            st_dir.rename(real_dir)
            real_dir.chmod(0o755)
            st_dir.symlink_to(real_dir)
            check("Linux auto_directory refuses symlink without touching target mode", refused(lambda: member_sender.auto_directory(create=True), ValueError) and (real_dir.stat().st_mode & 0o777) == 0o755)
            st_dir.unlink()
            real_dir.rename(st_dir)
            st_dir.chmod(0o700)

            kf = st_dir / "report.key"
            member_sender._create_private(kf, k1)
            raw = kf.read_bytes()
            check("Linux _create_private writes 0600 LF-only credential", (kf.stat().st_mode & 0o777) == 0o600 and raw == (k1 + "\n").encode("ascii") and member_sender.credential(kf) == k1)

            kf.chmod(0o644)
            check("Linux credential refuses 0644", refused(lambda: member_sender.credential(kf), ValueError))
            kf.chmod(0o600)

            sym_k = st_dir / "sym.key"
            sym_k.symlink_to(kf)
            check("Linux credential refuses symlink", refused(lambda: member_sender.credential(sym_k), (OSError, ValueError)))
            check("Linux _overwrite_key refuses symlink", refused(lambda: member_sender._overwrite_key(sym_k, k1, k2), (OSError, ValueError)))
            sym_k.unlink()

            # CRLF accepted, but 64-hex + CRLF + trailing byte (67 bytes) MUST be refused!
            crlf_k = st_dir / "crlf.key"
            member_sender._create_private(crlf_k, k1)
            crlf_k.write_bytes((k1 + "\r\n").encode("ascii"))
            crlf_k.chmod(0o600)
            check("Linux credential accepts valid 66-byte CRLF credential", member_sender.credential(crlf_k) == k1)

            junk_k = st_dir / "junk.key"
            member_sender._create_private(junk_k, k1)
            junk_k.write_bytes((k1 + "\r\nX").encode("ascii"))
            junk_k.chmod(0o600)
            check("Linux credential negative control: refuses 67-byte CRLF + trailing junk", refused(lambda: member_sender.credential(junk_k), ValueError))
            check("Linux _overwrite_key negative control: refuses 67-byte CRLF + trailing junk", refused(lambda: member_sender._overwrite_key(junk_k, k1, k2), ValueError))

            # Spy on os.pwrite to prove Linux preserves pwrite!
            pwrite_calls = []
            orig_pwrite = os.pwrite

            def spy_pwrite(fd, data, offset):
                pwrite_calls.append((offset, len(data)))
                return orig_pwrite(fd, data, offset)

            os.pwrite = spy_pwrite
            try:
                member_sender._overwrite_key(kf, k1, k2)
            finally:
                os.pwrite = orig_pwrite
            check("Linux _overwrite_key preserves os.pwrite at offset 0", pwrite_calls == [(0, 65)] and member_sender.credential(kf) == k2)

            # Negative control: non-regular file and wrong previous key.
            check("Linux _overwrite_key refuses wrong previous key", refused(lambda: member_sender._overwrite_key(kf, k1, k3), ValueError))
            check("Linux credential refuses directory", refused(lambda: member_sender.credential(st_dir), (OSError, ValueError)))
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home

        # --- Part B: Simulated win32 checks ---
        h_win = base / "home_win"
        h_win.mkdir()
        os.environ["HOME"] = str(h_win)
        orig_sys, orig_os, orig_lstat = member_sender.sys, member_sender.os, pathlib.Path.lstat
        fake_sys = types.SimpleNamespace(platform="win32")

        def run_win(reparse_paths=(), swap_lstat=None, fn=None):
            proxy = _WinOsProxy(reparse_paths=reparse_paths, swap_lstat=swap_lstat)
            member_sender.sys = fake_sys
            member_sender.os = proxy
            pathlib.Path.lstat = lambda self: proxy.lstat(self)
            try:
                return fn(proxy)
            finally:
                member_sender.sys = orig_sys
                member_sender.os = orig_os
                pathlib.Path.lstat = orig_lstat

        try:
            # Positive win32 flow: auto_directory -> _create_private (binary LF) -> CRLF read -> _overwrite_key (lseek+write fallback)
            def pos_flow(proxy):
                sd = member_sender.auto_directory(create=True)
                rk = sd / "report.key"
                member_sender._create_private(rk, k1)
                raw1 = rk.read_bytes()
                got1 = member_sender.credential(rk)
                # Write CRLF manually and verify both credential() and _overwrite_key() handle it cleanly.
                rk.write_bytes((k1 + "\r\n").encode("ascii"))
                got_crlf = member_sender.credential(rk)
                member_sender._overwrite_key(rk, k1, k2)
                raw2 = rk.read_bytes()
                return (
                    sd == h_win / ".config/listentospace/station"
                    and raw1 == (k1 + "\n").encode("ascii")
                    and got1 == k1
                    and got_crlf == k1
                    and raw2 == (k2 + "\n").encode("ascii")
                    and not hasattr(member_sender.os, "pwrite")
                    and proxy.lseek_calls >= 1
                    and proxy.write_calls >= 1
                )

            check("win32 mock: auto_directory, binary LF _create_private, CRLF read, lseek+write _overwrite_key", run_win(fn=pos_flow))

            sd = h_win / ".config/listentospace/station"
            rk = sd / "report.key"
            other = h_win / "victim.key"
            other.write_bytes((k2 + "\n").encode("ascii"))

            # Symlink negative controls on win32 (O_NOFOLLOW is absent!).
            sym_file = sd / "sym.key"
            sym_file.symlink_to(other)
            check("win32 mock negative control: credential refuses symlink", run_win(fn=lambda _: refused(lambda: member_sender.credential(sym_file), ValueError)))
            check("win32 mock negative control: _create_private refuses existing symlink", run_win(fn=lambda _: refused(lambda: member_sender._create_private(sym_file, k3), ValueError)))
            check("win32 mock negative control: _overwrite_key refuses symlink and leaves target untouched", run_win(fn=lambda _: refused(lambda: member_sender._overwrite_key(sym_file, k2, k3), ValueError)) and other.read_bytes() == (k2 + "\n").encode("ascii"))
            sym_file.unlink()

            # Symlink at station dir and at parent dir (.config/listentospace).
            real_sd = h_win / "real_station"
            sd.rename(real_sd)
            sd.symlink_to(real_sd)
            check("win32 mock negative control: auto_directory refuses symlink dir", run_win(fn=lambda _: refused(lambda: member_sender.auto_directory(create=True), ValueError)))
            sd.unlink()
            real_sd.rename(sd)

            parent_dir = h_win / ".config/listentospace"
            real_parent = h_win / "real_parent"
            parent_dir.rename(real_parent)
            parent_dir.symlink_to(real_parent)
            check("win32 mock negative control: auto_directory refuses symlink parent dir", run_win(fn=lambda _: refused(lambda: member_sender.auto_directory(create=True), ValueError)))
            parent_dir.unlink()
            real_parent.rename(parent_dir)

            # Reparse point / NTFS junction (FILE_ATTRIBUTE_REPARSE_POINT = 0x0400) negative controls.
            check("win32 mock negative control: auto_directory refuses FILE_ATTRIBUTE_REPARSE_POINT=0x0400 on station dir", run_win(reparse_paths=(sd,), fn=lambda _: refused(lambda: member_sender.auto_directory(create=True), ValueError)))
            check("win32 mock negative control: auto_directory refuses FILE_ATTRIBUTE_REPARSE_POINT=0x0400 on parent dir", run_win(reparse_paths=(parent_dir,), fn=lambda _: refused(lambda: member_sender.auto_directory(create=True), ValueError)))
            check("win32 mock negative control: credential refuses FILE_ATTRIBUTE_REPARSE_POINT=0x0400", run_win(reparse_paths=(rk,), fn=lambda _: refused(lambda: member_sender.credential(rk), ValueError)))
            check("win32 mock negative control: _create_private refuses FILE_ATTRIBUTE_REPARSE_POINT=0x0400 on file and parent", run_win(reparse_paths=(sd / "new.key",), fn=lambda _: (sd / "new.key").write_text("x") and False or refused(lambda: member_sender._create_private(sd / "new.key", k3), ValueError)) and run_win(reparse_paths=(sd,), fn=lambda _: refused(lambda: member_sender._create_private(sd / "new2.key", k3), ValueError)))
            (sd / "new.key").unlink(missing_ok=True)
            check("win32 mock negative control: _overwrite_key refuses FILE_ATTRIBUTE_REPARSE_POINT=0x0400 and leaves file untouched", run_win(reparse_paths=(rk,), fn=lambda _: refused(lambda: member_sender._overwrite_key(rk, k2, k3), ValueError)) and rk.read_bytes() == (k2 + "\n").encode("ascii"))

            # Non-regular file & samestat swap negative controls on win32.
            check("win32 mock negative control: credential & _overwrite_key refuse directory", run_win(fn=lambda _: refused(lambda: member_sender.credential(sd), ValueError) and refused(lambda: member_sender._overwrite_key(sd, k2, k3), ValueError)))
            check("win32 mock negative control: credential & _overwrite_key refuse samestat inode swap", run_win(swap_lstat={rk: other}, fn=lambda _: refused(lambda: member_sender.credential(rk), ValueError) and refused(lambda: member_sender._overwrite_key(rk, k2, k3), ValueError)) and rk.read_bytes() == (k2 + "\n").encode("ascii"))

            # Trailing junk after CRLF refused on win32 too.
            bad_win = sd / "bad_win.key"
            bad_win.write_bytes((k2 + "\r\n!").encode("ascii"))
            check("win32 mock negative control: 67-byte CRLF + trailing byte refused", run_win(fn=lambda _: refused(lambda: member_sender.credential(bad_win), ValueError) and refused(lambda: member_sender._overwrite_key(bad_win, k2, k3), ValueError)))
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home


def test_drive_test_and_nrmib_win32():
    # drive_test.open_private on simulated win32 (no fchmod, refuses symlink and reparse point).
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d) / "out.csv"
        pb = pathlib.Path(d) / "cap.bin"
        sym = pathlib.Path(d) / "sym.csv"
        sym.symlink_to(p)
        orig_sys, orig_os = drive_test.sys, drive_test.os
        proxy = _WinOsProxy(reparse_paths=(pb,))
        drive_test.sys = types.SimpleNamespace(platform="win32")
        drive_test.os = proxy
        try:
            with drive_test.open_private(p) as f:
                f.write("ok\n")
            ok_write = p.read_text(encoding="utf-8") == "ok\n"
            ok_sym = refused(lambda: drive_test.open_private(sym), OSError)
            pb.write_bytes(b"x")
            ok_rep = refused(lambda: drive_test.open_private(pb, binary=True), OSError)
        finally:
            drive_test.sys, drive_test.os = orig_sys, orig_os
        check("drive_test.open_private win32 mock: works without fchmod, refuses symlink & reparse point", ok_write and ok_sym and ok_rep)

        # drive_test decoder check respects receiver.EXE (.exe on Windows).
        orig_dec, orig_exe = receiver.DEC, receiver.EXE
        fake_dec = pathlib.Path(d) / "dec"
        fake_dec.mkdir()
        for name in ("c6_band_det.exe", "nr_sync.exe", "tower_sib1.exe"):
            (fake_dec / name).write_bytes(b"")
        receiver.DEC, receiver.EXE = fake_dec, ".exe"
        try:
            args = drive_test.build_parser().parse_args(["--no-gps", "--out", str(p), "--freqs", "999"])
            try:
                drive_test.run_drive_test(args)
                saw_freq_err = False
            except SystemExit as e:
                # Reached frequency validation -> decoder .exe presence check passed!
                saw_freq_err = "outside ESP32 hardware reach" in str(e) and "decoders not built" not in str(e)
            (fake_dec / "tower_sib1.exe").unlink()
            try:
                drive_test.run_drive_test(args)
                saw_missing = False
            except SystemExit as e:
                saw_missing = "decoders not built" in str(e) and "tower_sib1" in str(e)
        finally:
            receiver.DEC, receiver.EXE = orig_dec, orig_exe
        check("drive_test decoder check uses receiver.EXE (.exe on win32)", saw_freq_err and saw_missing)

    # decoders/nr/nrmib.py loads polar_scl.dll on win32 and polar_scl.so on POSIX.
    loaded = []
    orig_cdll, orig_nrmib_sys = nrmib.ctypes.CDLL, nrmib.sys

    class _FakeLib:
        def polar_dummy(self):
            return 1

    nrmib.ctypes.CDLL = lambda path: (loaded.append(path), _FakeLib())[1]
    try:
        for plat, suffix in (("win32", "/polar_scl.dll"), ("linux", "/polar_scl.so")):
            nrmib.sys = types.SimpleNamespace(platform=plat)
            lib = nrmib._Lib()
            _ = lib.polar_dummy
            check("nrmib loads " + suffix.lstrip("/") + " on " + plat, loaded[-1].endswith(suffix))
    finally:
        nrmib.ctypes.CDLL, nrmib.sys = orig_cdll, orig_nrmib_sys


def test_win_compat_c11():
    dec = R / "decoders"
    with tempfile.TemporaryDirectory() as d:
        td = pathlib.Path(d)
        cflags = ["-O2", "-std=gnu11", "-ffast-math", "-Wall", "-Wno-misleading-indentation", "-Wno-missing-braces", "-include", str(dec / "win_compat.h")]
        targets = [
            ("c6_live_det", ["c6_live_det.c", "ltedec.c"]),
            ("c6_band_det", ["c6_band_det.c", "ltedec.c"]),
            ("tower_sib1", ["tower_sib1.c", "ltedec.c"]),
            ("nr_sync", ["nr_sync.c"]),
        ]
        all_ok = True
        for name, srcs in targets:
            r = subprocess.run(["gcc", *cflags, "-o", str(td / name), *[str(dec / s) for s in srcs], "-lm"], capture_output=True, text=True)
            if r.returncode != 0:
                print("  compile failed:", name, r.stderr)
                all_ok = False
        check("decoders/win_compat.h: all C decoders compile cleanly with -include win_compat.h", all_ok)

        # Verify _WIN32 CMPLXF macro semantics AND that I stays usable as a plain variable without <complex.h> (as in ltedec.c).
        no_complex = td / "plain_i.c"
        no_complex.write_text("#define _WIN32 1\n#include \"win_compat.h\"\nint plain_i(void) { int I = 42; return I; }\n", encoding="utf-8")
        with_complex = td / "cmplx_test.c"
        with_complex.write_text(
            "#include <complex.h>\n"
            "#include <math.h>\n"
            "#undef CMPLXF\n"
            "#define _WIN32 1\n"
            "#include \"win_compat.h\"\n"
            "int plain_i(void);\n"
            "int main(void) {\n"
            "    float complex z = CMPLXF(1.5f, -2.5f);\n"
            "    return !(fabsf(crealf(z) - 1.5f) < 1e-6f && fabsf(cimagf(z) + 2.5f) < 1e-6f && plain_i() == 42);\n"
            "}\n",
            encoding="utf-8",
        )
        r = subprocess.run(["gcc", "-O2", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-I", str(dec), str(no_complex), str(with_complex), "-o", str(td / "cmplx_test"), "-lm"], capture_output=True, text=True)
        run_ok = r.returncode == 0 and subprocess.run([str(td / "cmplx_test")]).returncode == 0
        if not run_ok:
            print("  win_compat macro test stderr:", r.stderr)
        check("decoders/win_compat.h: _WIN32 CMPLXF exact values and ltedec.c plain-I compatibility", run_ok)


def test_firmware_fs_ext_preprocess():
    fw = R / "firmware"
    tx_syms = firmware_tx_audit.NEVER + firmware_tx_audit.NEVER_S3
    tx_rx = re.compile(r"\b(?:" + "|".join(re.escape(s) for s in tx_syms) + r")\b")
    with tempfile.TemporaryDirectory() as d:
        inc = pathlib.Path(d) / "inc"
        (inc / "driver").mkdir(parents=True)
        (inc / "soc").mkdir(parents=True)
        # Minimal ESP-IDF type/function stubs strictly for syntax & preprocessing verification of firmware/fs_ext.h.
        (inc / "sdkconfig.h").write_text("#pragma once\n#ifndef CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ\n#define CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ 160\n#endif\n", encoding="utf-8")
        (inc / "esp_cpu.h").write_text("#pragma once\n#include <stdint.h>\nstatic inline uint32_t esp_cpu_get_cycle_count(void){return 0;}\n", encoding="utf-8")
        (inc / "esp_attr.h").write_text("#pragma once\n#define IRAM_ATTR\n", encoding="utf-8")
        (inc / "esp_rom_crc.h").write_text("#pragma once\n#include <stdint.h>\nstatic inline uint32_t esp_rom_crc32_le(uint32_t c,const uint8_t*p,uint32_t n){(void)p;(void)n;return c;}\n", encoding="utf-8")
        (inc / "esp_rom_sys.h").write_text("#pragma once\n#include <stdint.h>\nstatic inline void esp_rom_delay_us(uint32_t u){(void)u;}\n", encoding="utf-8")
        (inc / "esp_timer.h").write_text("#pragma once\n#include <stdint.h>\nstatic inline int64_t esp_timer_get_time(void){return 0;}\n", encoding="utf-8")
        (inc / "esp_system.h").write_text("#pragma once\nstatic inline int esp_reset_reason(void){return 1;}\n", encoding="utf-8")
        (inc / "driver/gpio.h").write_text("#pragma once\n#include <stdint.h>\n#define GPIO_MODE_DISABLE 0\n#define GPIO_MODE_OUTPUT 2\ntypedef struct{uint64_t pin_bit_mask;int mode;} gpio_config_t;\nstatic inline void gpio_set_level(int p,int v){(void)p;(void)v;}\nstatic inline void gpio_config(const gpio_config_t*g){(void)g;}\n", encoding="utf-8")
        # the GPS module of the ESP32-S3, firmware/fs_gps.h
        (inc / "driver/uart.h").write_text("#pragma once\n#include <stdint.h>\ntypedef int esp_err_t;\nenum{UART_NUM_1=1,UART_PIN_NO_CHANGE=-1,UART_DATA_8_BITS=3,UART_PARITY_DISABLE=0,UART_STOP_BITS_1=1,UART_HW_FLOWCTRL_DISABLE=0,UART_SCLK_DEFAULT=4,GPIO_PULLUP_ONLY=0,GPIO_PULLDOWN_ONLY=1};\ntypedef struct{int baud_rate,data_bits,parity,stop_bits,flow_ctrl,source_clk;} uart_config_t;\nesp_err_t uart_param_config(int p,const uart_config_t*c);\nesp_err_t uart_set_pin(int p,int tx,int rx,int rts,int cts);\nesp_err_t uart_driver_install(int p,int rx,int tx,int q,void*h,int f);\nesp_err_t uart_set_rx_full_threshold(int p,int n);\nesp_err_t uart_set_baudrate(int p,uint32_t b);\nint uart_read_bytes(int p,void*b,uint32_t n,uint32_t t);\nesp_err_t gpio_set_pull_mode(int g,int m);\n", encoding="utf-8")
        (inc / "driver/mcpwm_cap.h").write_text("#pragma once\n#include <stdbool.h>\n#include \"driver/uart.h\"\n#define MCPWM_CAPTURE_CLK_SRC_DEFAULT 0\ntypedef struct t_s*mcpwm_cap_timer_handle_t;\ntypedef struct c_s*mcpwm_cap_channel_handle_t;\ntypedef struct{uint32_t cap_value;} mcpwm_capture_event_data_t;\ntypedef struct{int group_id,clk_src;} mcpwm_capture_timer_config_t;\ntypedef struct{int gpio_num,prescale;struct{unsigned pos_edge:1;} flags;} mcpwm_capture_channel_config_t;\ntypedef struct{bool(*on_cap)(mcpwm_cap_channel_handle_t,const mcpwm_capture_event_data_t*,void*);} mcpwm_capture_event_callbacks_t;\nesp_err_t mcpwm_new_capture_timer(const mcpwm_capture_timer_config_t*c,mcpwm_cap_timer_handle_t*t);\nesp_err_t mcpwm_new_capture_channel(mcpwm_cap_timer_handle_t t,const mcpwm_capture_channel_config_t*c,mcpwm_cap_channel_handle_t*h);\nesp_err_t mcpwm_capture_channel_register_event_callbacks(mcpwm_cap_channel_handle_t h,const mcpwm_capture_event_callbacks_t*c,void*a);\nesp_err_t mcpwm_capture_channel_enable(mcpwm_cap_channel_handle_t h);\nesp_err_t mcpwm_capture_timer_enable(mcpwm_cap_timer_handle_t t);\nesp_err_t mcpwm_capture_timer_start(mcpwm_cap_timer_handle_t t);\nesp_err_t mcpwm_capture_timer_get_resolution(mcpwm_cap_timer_handle_t t,uint32_t*hz);\n", encoding="utf-8")
        (inc / "driver/temperature_sensor.h").write_text("#pragma once\n#define ESP_OK 0\n#define TEMPERATURE_SENSOR_CONFIG_DEFAULT(a,b) {(a),(b)}\ntypedef struct{int a,b;} temperature_sensor_config_t;\ntypedef void* temperature_sensor_handle_t;\nstatic inline int temperature_sensor_install(const temperature_sensor_config_t*c,temperature_sensor_handle_t*h){(void)c;*h=0;return 0;}\nstatic inline void temperature_sensor_enable(temperature_sensor_handle_t h){(void)h;}\nstatic inline void temperature_sensor_get_celsius(temperature_sensor_handle_t h,float*t){(void)h;*t=40.0f;}\n", encoding="utf-8")
        (inc / "soc/rtc.h").write_text("#pragma once\ntypedef struct{int x;} rtc_cpu_freq_config_t;\nstatic inline void rtc_clk_cpu_freq_get_config(rtc_cpu_freq_config_t*c){c->x=0;}\nstatic inline void rtc_clk_cpu_freq_mhz_to_config(int m,rtc_cpu_freq_config_t*c){c->x=m;}\nstatic inline void rtc_clk_cpu_freq_set_config_fast(const rtc_cpu_freq_config_t*c){(void)c;}\n", encoding="utf-8")
        (inc / "soc/systimer_reg.h").write_text("#pragma once\n#define SYSTIMER_UNIT0_OP_REG 0\n#define SYSTIMER_TIMER_UNIT0_UPDATE 1\n#define SYSTIMER_TIMER_UNIT0_VALUE_VALID 1\n#define SYSTIMER_UNIT0_VALUE_HI_REG 0\n#define SYSTIMER_UNIT0_VALUE_LO_REG 0\n", encoding="utf-8")

        wrapper = pathlib.Path(d) / "wrap.c"
        wrapper.write_text(
            "#include <stdbool.h>\n#include <stddef.h>\n#include <stdint.h>\n#include <stdio.h>\n"
            "#define REG_READ(r) ((uint32_t)(r))\n#define REG_WRITE(r,v) do{(void)(r);(void)(v);}while(0)\n"
            "#define SRAM_OWNER_REG 0\n#define BURST_GAIN_REG 0\n#define GAIN_MANUAL 1\n"
            "#define RX_LO_BLOCK 0\n#define RX_LO_HOST 0\n#define RX_LO_REG 0\n"
            "static uint32_t IQ_BUFFER[32];\n"
            "static unsigned frequency_mhz = 2412, gain_mode = 1, gain_code = 75;\n"
            "static bool rx_ready = true;\n"
            "static unsigned gain_max(void){return 79;}\n"
            "static unsigned portSET_INTERRUPT_MASK_FROM_ISR(void){return 0;}\n"
            "static void portCLEAR_INTERRUPT_MASK_FROM_ISR(unsigned x){(void)x;}\n"
            "static void rx_analog_apply(unsigned*s){(void)s;}\n"
            "static void rx_analog_restore(unsigned*s){(void)s;}\n"
            "static void rx_filter_apply(void){}\nstatic void rx_filter_restore(void){}\n"
            "static void phy_pbus_workmode(void){}\nstatic void prepare_rx(void){}\n"
            "static void pack_iq(unsigned n){(void)n;}\nstatic uint32_t packed_size(unsigned n){return n;}\n"
            "static bool burst_serial_stop_requested(void){return false;}\n"
            "static bool burst_serial_send(const void*p,size_t n){(void)p;(void)n;return true;}\n"
            "static bool burst_serial_send_part(const void*p,size_t n){(void)p;(void)n;return true;}\n"
            "static unsigned rx_lo_read(int a,int b,int c){(void)a;(void)b;(void)c;return 0;}\n"
            "uint64_t fs_hi; uint32_t fs_lo;\n"
            "#include \"fs_ext.h\"\n"
            "int use_fs(const char *s) { fs_guard(); fs_temp_init(); (void)fs_temp(); return fs_command(s) ? FS_SWITCH : -1; }\n"
            "#if CONFIG_IDF_TARGET_ESP32C6\n"
            "void boot_c6(void) { fs_antenna(0); }\n"
            "#endif\n",
            encoding="utf-8",
        )

        def check_variant(label, defs, expect_switch, expect_gpio, board_opt=None):
            opt_file = inc / "fs_board_opts.h"
            if board_opt is None:
                opt_file.unlink(missing_ok=True)
            else:
                opt_file.write_text(board_opt, encoding="utf-8")
            base_cmd = ["gcc", "-std=gnu11", "-I", str(inc), "-I", str(fw), *defs]
            pp = subprocess.run([*base_cmd, "-E", "-P", str(wrapper)], capture_output=True, text=True)
            # Only compile-check on non-target-asm code by stripping riscv/xtensa inline asm in a copy for -fsyntax-only:
            # on x86_64 host, gcc -fsyntax-only still parses inline asm cleanly (syntax only, no assembler invoked!).
            syn = subprocess.run([*base_cmd, "-fsyntax-only", "-Wall", "-Wextra", "-Werror", "-Wno-address", str(wrapper)], capture_output=True, text=True)
            out = pp.stdout
            has_gpio = "1ull << 3 | 1ull << 14" in out
            has_no_sw = "ERR no_rf_switch" in out and "OK ANT 0 no_rf_switch" in out
            has_ok_ant = "OK ANT %u" in out
            has_c6_cmds = ("OK PBUS %u" in out and "OK QUIET %u" in out)
            expect_c6 = "-DCONFIG_IDF_TARGET_ESP32C6=1" in defs
            sw_val_ok = (f"return fs_command(s) ? {expect_switch} : -1;" in out)
            tx_clean = not tx_rx.search(out)
            ok = (
                pp.returncode == 0
                and syn.returncode == 0
                and sw_val_ok
                and (has_gpio == expect_gpio)
                and (has_ok_ant == bool(expect_switch))
                and (has_no_sw == (not expect_switch))
                and (has_c6_cmds == expect_c6)
                and tx_clean
            )
            if not ok:
                print(f"  variant {label} failed: pp={pp.returncode} syn={syn.returncode} sw={sw_val_ok} gpio={has_gpio} ok_ant={has_ok_ant} no_sw={has_no_sw} tx={tx_clean}")
                if syn.stderr:
                    print("  syn stderr:", syn.stderr[:400])
            check(f"firmware/fs_ext.h {label}", ok)

        check_variant("C6 default (FS_SWITCH=1, XIAO switch intact)", ["-DCONFIG_IDF_TARGET_ESP32C6=1", '-DCONFIG_IDF_TARGET="esp32c6"'], 1, True)
        check_variant("C6 -DFS_NO_RF_SWITCH=1 (FS_SWITCH=0, GPIO3/14 untouched)", ["-DCONFIG_IDF_TARGET_ESP32C6=1", '-DCONFIG_IDF_TARGET="esp32c6"', "-DFS_NO_RF_SWITCH=1"], 0, False)
        check_variant("C6 -DFS_NO_RF_SWITCH bare flag (FS_SWITCH=0)", ["-DCONFIG_IDF_TARGET_ESP32C6=1", '-DCONFIG_IDF_TARGET="esp32c6"', "-DFS_NO_RF_SWITCH"], 0, False)
        check_variant("C6 -DFS_NO_RF_SWITCH=0 (FS_SWITCH=1)", ["-DCONFIG_IDF_TARGET_ESP32C6=1", '-DCONFIG_IDF_TARGET="esp32c6"', "-DFS_NO_RF_SWITCH=0"], 1, True)
        check_variant("C6 via fs_board_opts.h (NO_RF_SWITCH=1 build.sh flow)", ["-DCONFIG_IDF_TARGET_ESP32C6=1", '-DCONFIG_IDF_TARGET="esp32c6"'], 0, False, board_opt="#define FS_NO_RF_SWITCH 1\n")
        check_variant("S3 default (FS_SWITCH=0, zero -Wunused-function warnings)", ["-DCONFIG_IDF_TARGET_ESP32S3=1", '-DCONFIG_IDF_TARGET="esp32s3"'], 0, False)



def test_firmware_packing():
    """firmware/fs_pack.h, the code of the chip: 10 bits into 4, at every level, with a DC offset, and next to bursts"""
    import numpy as np
    main_c = """#include <stdio.h>
#include "fs_pack.h"
int main(void) {
    static uint32_t d[16380];
    while (fread(d, 4, 16380, stdin) == 16380) {
        const fs_level_t l = fs_level(d, 16380, 15);
        const int o[4] = {l.i, l.q, (int)l.shift, (int)l.clip};
        fs_code_make(&l);
        for (unsigned k = 0; k < 16380; k += 64) fs_pack4(d + k, (uint8_t *)d + k, 16380 - k < 64 ? 16380 - k : 64);
        fwrite(o, sizeof o, 1, stdout);
        fwrite(d, 1, 16380, stdout);
    }
    return 0;
}
"""
    g, n = np.random.default_rng(1), 16380
    levels = (1, 2, 3, 4.5, 6, 9, 12.5, 18, 25, 36, 50, 75)
    snaps = [g.normal(0, a, (2, n)) + g.integers(-40, 41, (2, 1)) for a in levels]
    burst = g.normal(0, 6, (2, n)) + 9
    burst[:, 4000:9000] += g.normal(0, 60, (2, 5000))
    raw = [np.clip(np.rint(s), -512, 511).astype(int) for s in [*snaps, burst]]
    with tempfile.TemporaryDirectory() as d:
        exe = pathlib.Path(d) / "pack"
        subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(R / "firmware"), "-x", "c", "-", "-o", str(exe)], input=main_c, text=True, check=True)
        out = subprocess.run([str(exe)], input=b"".join(((x & 1023) | (y & 1023) << 10).astype("<u4").tobytes() for x, y in raw), capture_output=True, check=True).stdout
    loss, off = [], []
    for k, z in enumerate(raw):
        o = out[k * (16 + n):]
        dc_shift = np.frombuffer(o[:16], "<i4")
        q = np.frombuffer(o[16:16 + n], np.uint8).astype(int)
        step, dc = 1 << dc_shift[2], dc_shift[:2, None]
        error = z - (np.array([((q & 15) ^ 8) - 8, ((q >> 4) ^ 8) - 8]) * step + dc)
        quiet = np.ones(n, bool) if k < len(levels) else np.r_[np.ones(4000, bool), np.zeros(5000, bool), np.ones(n - 9000, bool)]
        loss.append(10 * np.log10(1 + error[:, quiet].var(1).sum() / z[:, quiet].var(1).sum()))
        t = (z - dc + step // 2) // step
        off.append(abs(dc_shift[3] - ((t < -8) | (t > 7)).sum()) / (2 * n))
    check("firmware/fs_pack.h: 10 bits into 4 cost at most 0.2 dB at every level, also between bursts ten times as strong", max(loss) < 0.2)
    check("firmware/fs_pack.h: the header says how many values did not fit, to 1 %", max(off) < 0.01)
    print("     loss in dB:", [round(float(v), 3) for v in loss])


def test_tool_cwd_for_non_ansi_parent_dir():
    """receiver.tool() runs C decoders in the recording's parent dir with bare filename so non-ANSI folders work on Windows."""
    seen = []
    orig_run = receiver.subprocess.run
    with tempfile.TemporaryDirectory(prefix="obs_unicode_") as td:
        sub = pathlib.Path(td) / "\u89b3\u6e2c\u6240"
        sub.mkdir()
        cap = sub / "scan.bin"
        cap.write_bytes(b"")
        def fake_run(cmd, **kw):
            seen.append((cmd, kw.get("cwd")))
            return types.SimpleNamespace(returncode=0, stdout='{"cells":[]}', stderr="")
        receiver.subprocess.run = fake_run
        try:
            receiver.tool("c6_band_det", "lte", str(cap), 2140, "0.000")
            receiver.tool("c6_live_det", str(cap), "0.000", "1992.5")
            receiver.tool("nr_sync", str(cap), 2140, "0.000", 15)
            receiver.tool("tower_sib1", str(cap), 2140, "0.000")
        finally:
            receiver.subprocess.run = orig_run
    check("tool() c6_band_det passes bare filename with cwd=non-ANSI parent dir",
          seen[0][1] == str(sub) and seen[0][0][1] == "lte" and seen[0][0][2] == "scan.bin")
    check("tool() c6_live_det/nr_sync/tower_sib1 pass bare filename with cwd=non-ANSI parent dir",
          all(cwd == str(sub) and cmd[1] == "scan.bin" for cmd, cwd in seen[1:]))

    # Real compiled c6_band_det on samples/lte_2140.bin copied into a Unicode '観測所' folder!
    sample = R / "samples" / "lte_2140.bin"
    if sample.exists() and (receiver.DEC / ("c6_band_det" + receiver.EXE)).exists():
        with tempfile.TemporaryDirectory(prefix="obs_unicode_real_") as td:
            sub = pathlib.Path(td) / "\u89b3\u6e2c\u6240"
            sub.mkdir()
            dst = sub / "lte_2140.bin"
            dst.write_bytes(sample.read_bytes())
            res = receiver.tool("c6_band_det", "lte", str(dst), 2140, "2.500")
            check("tool() real c6_band_det decodes sample inside Unicode directory",
                  any(c["tier"] == "MIB" and c["pci"] == 150 for c in res.get("cells", [])))


def main():
    test_settings_multiband()
    test_receiver_multiband_unit_and_pty()
    test_member_sender_linux_and_win32()
    test_drive_test_and_nrmib_win32()
    test_tool_cwd_for_non_ansi_parent_dir()
    test_win_compat_c11()
    test_firmware_fs_ext_preprocess()
    test_firmware_packing()
    if bad:
        print(f"\nFAIL ({len(bad)} failed): " + ", ".join(bad))
        return 1
    print("\nALL MULTIBAND + WINDOWS + FS_NO_RF_SWITCH CHECKS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
