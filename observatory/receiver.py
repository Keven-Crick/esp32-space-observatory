"""receiver.py: the live receiver. Talks to an ESP32-C6 or ESP32-S3 with the firmware of this repository, records, runs the decoders and hands records to a store.

Most of the time belongs to the satellite frequency, 1992.5 MHz unless SAT_FREQ_MHZ says otherwise: one look of 8 s after the other, each decoded while the next one is recorded. A cell whose SIB1 is still missing gets more snapshots, exactly on it.
In between, one at a time: panoramas of 2.4 GHz and the other bands, each with the antenna and with the antenna switch released (a board without a switch has no such control, see decoders/bands.py), a look for LTE and 5G cells, and Bluetooth LE advertising.
While satellites are heard, all of that gets an eighth of the time, otherwise about a third. Before every look: temperature and transmit audit.
A board without a switch, in the US: every 8 minutes also a short look for the modulation of the SiriusXM satellites, Receiver.sdars().
Which panoramas and cell frequencies: REGION, tables REGIONS in decoders/bands.py and SEARCH here.
Receive only: the firmware has no command that transmits, and this program stops for good if its audit counters ever move.
Needs pyserial and the compiled decoders (make -C decoders). Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import concurrent.futures, datetime, importlib.util, json, math, os, pathlib, re, statistics, struct, subprocess, sys, threading, time, traceback, zlib
DEC = pathlib.Path(__file__).resolve().parent.parent / "decoders"; sys.path.insert(0, str(DEC))
import bands, rrc, sched_sib1, sib1_check                                # noqa: E402
import gps_clock                                                         # noqa: E402
HDR = struct.Struct("<IIQQIIHHBBBBhhII"); MAGIC = struct.pack("<I", 0x31425346)
MAX_DIE_C = dict(esp32c6=65.0, esp32s3=68.0)                               # firmware fs_ext.h stops a recording at 73 C on both chips; keep a comfortable margin below 73 C without muting warm rooms
TB = [16380, 6, 4, 15]                                                     # samples, 16 MS/s, 4 bit, automatic scale
# A look at satellites, by time, because boards send between 5 and 47 snapshots per second: LOOK seconds, and twice as long while none is heard, for the weak ones, or while the decoder still works on the look before. At least LEAST snapshots: with 110,
# a board that sends 10 per second named a fifth fewer cells. Never more than 0.7 * MOST: c6_live_det takes MOST, and the rest is for those that are aimed at a SIB1. AIMS: for how many seconds, but not fewer than FEW snapshots. The first is enough for most cells, a weak one gets the second as well, together
# 280 snapshots at 40 ms. NEAR: a cell that seems to have ended less than that many seconds before the end of a look may still be there: c6_live_det cannot tell it so exactly, least of all for a weak one. HEARD: seconds for which a satellite counts as heard. SHARE: how many times as long as one of the other things took the satellites get before the next one: the bands, the towers and Bluetooth then take about 100 s for a turn
LOOK, LEAST, MOST, AIMS, FEW, NEAR, HEARD, SHARE = 8.0, 160, 1000, (2.0, 9.2), 20, 1.5, 60, 7
# where cells are looked for, 6.9 MHz to both sides; from which MHz on the 5G synchronisation signal has 30 kHz spacing (TS 38.104 table 5.4.3.3-1: Bands 40 and 41, not Band 7); names of the bands
SEARCH = dict(US=[*range(1936, 1990, 12), *range(2116, 2180, 12), 2355, *range(2502, 2684, 12)], EU=[*range(1811, 1880, 12), *range(2116, 2170, 12), *range(2626, 2690, 12)], APAC=[*range(1811, 1880, 12), *range(2116, 2170, 12), *range(2307, 2400, 12), *range(2502, 2684, 12)], AU=[*range(1811, 1880, 12), *range(2116, 2170, 12), *range(2626, 2690, 12)])
SCS30 = dict(US=2490, EU=9999, APAC=2290, AU=9999); B1, B3, B41 = (2110, 2170, "2.1 GHz (1)"), (1805, 1880, "1.8 GHz (3)"), (2496, 2690, "2.5 GHz (41)")
CELLULAR = dict(US=((1930, 1995, "PCS (2/25)"), (2110, 2200, "AWS (4/66)"), (2350, 2360, "WCS (30)"), B41), EU=(B3, B1, (2620, 2690, "2.6 GHz (7)")), APAC=(B3, B1, (2300, 2400, "2.3 GHz (40)"), B41), AU=(B3, B1, (2620, 2690, "2.6 GHz (7)")))
PAIRED = (1805, 2200), (2350, 2360), (2620, 2690)                          # MHz where LTE towers have an uplink of their own. Those of Bands 40 and 41 have none, are not decoded, and so cannot serve as a clock
GAINS, MAX_CLIP = (60, 45, 30), 0.1                                       # for a tower that overloads the receiver at gain 75, in this order, and the clipped values per sample that are still fine
SDARS_EVERY, SDARS_FRAMES, SDARS_LO = 480, 64, 2333                       # seconds between two looks, snapshots, MHz: Receiver.sdars()
BLE = ((37, 2404), (38, 2428), (39, 2478))
SLOW, FAST, CH343 = 921600, 2000000, (0x1a86, 0x55d3)                      # baud, for an S3 on its COM socket. 2 Mbaud only behind this USB bridge: tested without a loss. What others carry is not known
ESPRESSIF = 0x303a                                                         # USB vendor of the socket that belongs to the chip itself; every other one is a bridge to its serial pins
BLINDLY = (400000, 0, 0, 197920)                                           # timing of a burst: a grid of 2.5 ms, faster than any link, so the board sends as fast as it can
EXPECTED = (ImportError, OSError, RuntimeError, ValueError, subprocess.TimeoutExpired)      # what a board, a cable, a setting or a decoder can cause. TimeoutError and the errors of a serial port are OSError


def utc(t=None): return datetime.datetime.fromtimestamp(time.time() if t is None else t, datetime.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
def log(*a): print(utc()[11:19], *a, flush=True)
def finite(v): return v if isinstance(v, (int, float)) and math.isfinite(v) else None


def epoch(s):
    """the seconds of a time that utc() wrote; 0, which is long ago, if it is none"""
    try: return datetime.datetime.fromisoformat(s).timestamp()
    except (TypeError, ValueError, OverflowError): return 0.0


def at_160_mhz(b, mhz):
    """a snapshot whose start time and duration were counted at another CPU clock, counted at 160 MHz (to 6 ns, a tenth of a sample)"""
    h = list(HDR.unpack_from(b)); h[2], h[4] = (h[2] * 160 + mhz // 2) // mhz, h[4] * 160 // mhz; b = HDR.pack(*h) + b[HDR.size:-4]; return b + struct.pack("<I", zlib.crc32(b))


def tuning(lo):
    """the commands that put the LO on lo MHz. Below 1842 MHz FREQ alone does not: it says OK, but leaves the 5/6 divider off (rx_lo.h of ESP-SDR), and without it the oscillator does not reach that far down.
    An ESP32-S3 then stood at 2195 MHz, whatever the number. SY, in every firmware of this repository, sets oscillator and divider directly; that holds until the next FREQ or panorama"""
    return ("FREQ %d" % lo, "SY %d 1" % (1200 * lo)) if lo < 1842 else ("FREQ %d" % lo,)


def below(chip, lo):
    """Hz by which the oscillator of an ESP32-S3 is below its setting of lo MHz, always the same for the same setting: 259 at 1997. Its synthesiser runs at 4/3 of the PLL, takes that as a multiple of the 40 MHz crystal
    with 16 bits behind the point, and cuts off the rest. Below 2210 MHz the PLL runs at 6/5 of the tuning. Measured by harmonics of that crystal, at 1997 and from 2116 to 2682 MHz: within 0.02 Hz.
    An ESP32-C6 is not corrected. It has 18 bits and runs one step higher, so it is above its setting, 27 Hz at 1997 (measured) and never more than 114: too little to matter"""
    if chip != "esp32s3": return 0.0
    up, down, khz = (6, 5, 1200 * lo) if lo < 2210 else (1, 1, 1000 * lo); return (khz << 16) % 30000 / 30000 * 30e6 / 65536 * down / up


class Audit(Exception): "the firmware reported a transmit attempt, or is not the receive-only firmware"
class Leave(Exception): "somebody wants to aim: what is being recorded does not count any more"


def skip_set(cfg):
    return frozenset(b.strip() for b in str(cfg.get("SKIP_BANDS", "")).split(",") if b.strip())


class Orders:
    """what the page may ask for: which band to look at. Nothing else exists, in particular nothing that transmits"""
    HOLD = 600

    def __init__(s, region="US", sat=1992.5, skip=()): s.lock, s.band, s.t, s._paused, s.region, s.sat, s.skip = threading.Lock(), "auto", 0.0, False, region, "%.10g" % sat, frozenset(skip); s.board("esp32c6")
    @property
    def paused(s):
        with s.lock: return s._paused
    @paused.setter
    def paused(s, v):
        with s.lock: s._paused = bool(v)
    def board(s, chip):
        with s.lock: s.BANDS = ("auto", s.sat, *(k for k in bands.heard_by(chip, s.region) if k not in s.skip)); s.band = s.band if s.band in s.BANDS else "auto"
    def focus(s, band):
        with s.lock:
            if band not in s.BANDS: raise ValueError("band: one of " + ", ".join(s.BANDS))
            s.band, s.t = band, time.time()
    def now(s):
        with s.lock: return s.band if s.band != "auto" and time.time() - s.t < s.HOLD else "auto"


def usb(port):
    """(vendor, product) of the USB device behind a port, None if there is none or nobody can tell"""
    try: from serial.tools.list_ports import comports
    except ImportError: return None
    return next(((q.vid, q.pid) for q in comports() if q.vid and os.path.realpath(q.device) == os.path.realpath(port)), None)


def quick(port):
    """whether the port is a bridge that carries 2 Mbaud"""
    return usb(port) == CH343


class Board:
    leave = staticmethod(lambda: False)                                   # asked while it records: Receiver.wanted, once it has the board
    def __init__(s, port):
        try: from serial import Serial                                    # only the live receiver needs it. There is another package named "serial", without a Serial
        except ImportError: raise ImportError("pyserial is missing in this Python. Run scripts/update.sh, then start with .venv/bin/python3 observatory/server.py") from None
        s._boot_tones = None                                              # boot_cal_tones of this connection, from its first audit
        p = Serial(); p.port, p.baudrate, p.timeout, p.rts, p.exclusive = port, SLOW, 0.2, False, True      # exclusive: two programs on one port would take each other's bytes
        if sys.platform != "win32": p.inter_byte_timeout = 0.05           # changes nothing for us, but keeps VMIN at 1, as in every new port. pyserial makes it 0, Linux remembers that, and later Chrome takes the board for unplugged when it is to flash it
        p.open()
        try:
            try: p.dtr = False
            except OSError: pass                                          # a pseudo terminal has no such line
            s.p, s.buf = p, bytearray(); time.sleep(0.3); p.reset_input_buffer(); i = usb(port); s.socket, s.pace = i and ("USB" if i[0] == ESPRESSIF else "COM"), None      # pace: snapshots per second, from burst()
            s.fast = False; rates = (SLOW, FAST) if quick(port) else (SLOW,)      # a program that was killed leaves the board at the fast rate
            for i in range(5):
                p.baudrate = rates[i % len(rates)]
                if s.sync(): s.identify(); s.hurry(len(rates) > 1); return
            raise TimeoutError("no answer on %s: is the firmware of this repository on the board?" % port)
        except Exception:
            try: p.close()
            except Exception: pass
            raise

    def sync(s):
        """whether the board answers. Whatever it was still sending is read and dropped"""
        n = b"SYNC %d" % (int(time.time() * 1000) % 10 ** 9); s.p.write(b"\n" + n + b"\n"); e = time.time() + 1.5; b = b""
        while time.time() < e and n not in b: b += s.p.read(max(1, s.p.in_waiting))
        time.sleep(0.05); s.p.reset_input_buffer(); s.buf.clear(); return n in b

    def answers(s):
        """whether the board is still there, asked after something went wrong"""
        try: return s.sync()
        except Exception: return False                                    # unplugged: the port itself fails, in more than one way

    def identify(s):
        """which chip, how fast its cycle counter runs, and whether it has an antenna switch. Firmware v1.2.0 and older does not say, and is only for the C6, which has one"""
        s.fsid = s.cmd("FSID"); d = dict(re.findall(r"(\w+)=(\S+)", s.fsid)); s.chip, s.mhz = d.get("chip", "?"), int(d.get("cpu_mhz", 160)); s.switch = d.get("has_rf_switch", str(int(s.chip == "esp32c6"))) == "1"
        if s.chip == "esp32s3": s.cmd("FOFS 0")                           # a program that listened without a break (IQS) may have left the oscillator up to 1 MHz beside its setting, and only an S3 can do that

    def built(s):
        """when its firmware was built, as it says itself: every published file has its own time. None if it does not say. So the page can tell whether another file would send more, or whether the computer is the limit"""
        try: m = re.search(r'"build_timestamp":"([0-9TZ:.+-]{10,32})"', s.cmd("VERSION?"))
        except RuntimeError: return None
        return m and m[1]

    def rate(s, baud): s.cmd("BAUD %d" % baud); time.sleep(0.05); s.p.baudrate = baud; time.sleep(0.05); s.p.reset_input_buffer(); s.fast = baud == FAST

    def hurry(s, can):
        """11 snapshots per second over the COM socket of an S3 instead of 5. Firmware from before this refuses the first command: it knows no way back to the slow rate, which the other scripts need"""
        if not can: return
        try: s.rate(SLOW)
        except RuntimeError: return
        s.rate(FAST)

    def close(s):
        """antenna switch and speed as after power-up, port closed: another program may have the board"""
        try:
            s.antenna(0)
            if s.fast: s.rate(SLOW)
        except Exception: pass
        try: s.p.close()
        except Exception: pass

    def antenna(s, n):
        if s.switch: s.cmd("ANT %d" % n)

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
        """the transmit counters. After its start the firmware never changes boot_cal_tones, so another number than at the first audit of this connection means that the board started again unasked"""
        a = s.cmd("TXAUDIT"); m = re.search(r"rx_only=1 boot_cal_tones=(\d+) after_boot_blocked=(\d+)", a)
        if not m or int(m[2]): raise Audit(a)
        n = int(m[1]); s._boot_tones = n if s._boot_tones is None else s._boot_tones
        if n != s._boot_tones: raise Audit("%s, but boot_cal_tones was %d before: the board restarted" % (a, s._boot_tones))
        return dict(rx_only=True, boot_cal_tones=n, after_boot_blocked=int(m[2]))

    def burst(s, f, frames, timing=BLINDLY, enough=None):
        """timed snapshots into file f; returns how many arrived whole. By default as fast as the board can, but each start on a grid of 2.5 ms plus 1.237 ms for every snapshot: so all moments of the 5 ms frame are met equally often, whatever its speed. enough() is asked after each of them and can end the recording. Leave, if somebody wants to aim. Times, here and in the file, are in cycles of 160 MHz whatever the chip: the decoders know nothing else"""
        if s.leave(): raise Leave
        T = ((timing[0] << 16) + timing[1]) * s.mhz // 160; s.p.write(("TB " + " ".join(map(str, [frames] + TB + [T >> 16, T & 65535] + [t * s.mhz // 160 for t in timing[2:]])) + "\n").encode()); good = 0; last = first = whole = time.time(); told = left = False
        while True:
            if not told and s.leave(): s.p.write(b"\n"); told = left = True      # any byte ends a recording early (fs_ext.h), with the same last line. One that already has enough stays whole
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
                    del s.buf[:n]; b = b if s.mhz == 160 else at_160_mhz(b, s.mhz); f.write(b"F" + struct.pack("<Id", n + 8, now) + b); good += 1; first, whole = first if good > 1 else now, now
                    if enough and not told and enough(): s.p.write(b"\n"); told = True
                    continue
                i, j = s.buf.find(MAGIC), s.buf.find(b"\nTBEND "); e = -1 if good else s.buf.find(b"ERR ")
                if e >= 0:
                    k = s.buf.find(b"\n", e)
                    if k >= 0: msg = s.buf[e:k].decode("latin1").strip(); del s.buf[:k + 1]; raise RuntimeError(msg)
                if j >= 0 and (i < 0 or j < i):
                    k = s.buf.find(b"\n", j + 1)
                    if k < 0: break
                    l = s.buf[j + 1:k].decode("latin1").strip(); del s.buf[:k + 1]
                    if not l.endswith("tones_after=0"): raise Audit(l)
                    if left: raise Leave
                    if enough and not told and good < frames: raise RuntimeError("the recording ended by itself after %d snapshots: %s" % (good, l))
                    if timing is BLINDLY and good > 9: s.pace = round((good - 1) / max(whole - first, 1e-3), 1)
                    return good
                if i < 0: del s.buf[:max(0, len(s.buf) - 16)]; break
                del s.buf[:i]


EXE = ".exe" if sys.platform == "win32" else ""   # Windows build of the decoders (MinGW); plain names elsewhere


def ready():
    """without the decoders there is nothing to do. server.py asks this before it starts anything: Python can crash when it ends while a thread prepares an encrypted connection, here for the orbits, and nobody should be enrolled for sharing who cannot receive yet"""
    if any(not (DEC / (n + EXE)).exists() for n in ("c6_live_det", "c6_band_det", "nr_sync", "tower_sib1")): raise SystemExit("decoders not built: run  make -C decoders")


def tool(name, *a, timeout=180, **env):
    args, cwd, idx = list(map(str, a)), None, 1 if name == "c6_band_det" else 0
    if idx < len(args) and os.path.isfile(args[idx]):
        fp = pathlib.Path(args[idx]); cwd, args[idx] = str(fp.parent), fp.name      # C decoders use narrow fopen(); running in the file's directory lets non-ANSI parent folders work on Windows
    exe = [sys.executable, str(DEC / name)] if name.endswith(".py") else [str(DEC / (name + EXE))]; r = subprocess.run([*exe, *args], capture_output=True, text=True, timeout=timeout, cwd=cwd, env={**os.environ, **env})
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


def clipped(p):
    """clipped values per sample, I and Q counted apart, by the headers of a recording: the median over its snapshots. The firmware counts what does not fit into 4 bits. Its automatic scale fits the
    quiet part of a snapshot: noise alone gives up to 0.017 then, and towers with their louder moments gave up to 0.04 on an ESP32-S3 that had plenty of room. Overloaded by towers next door, a C6 gave 0.24 to 0.82,
    and one that is driven to the end of its range gives about 1, because there only the upper end counts"""
    b, i, C = pathlib.Path(p).read_bytes(), 0, []
    while i + 13 + HDR.size <= len(b): h = HDR.unpack_from(b, i + 13); C.append(h[14] / h[6]); i += 5 + struct.unpack_from("<I", b, i + 1)[0]
    return statistics.median(C) if C else 0.0


def band_name(f, region="US"): return next((n for a, z, n in CELLULAR[region] if a <= f <= z), "?")


# The crystal is measured on LTE towers: at the first start, and again before a round when that was CAL_AGE seconds ago, the chip is CAL_WARM degrees warmer or colder than then, no tower was found yet,
# or CAL_BLANK normal looks in a row had no MIB: a crystal follows the temperature, outdoors most of all, and more than about 1.5 ppm away no tower decodes, a weak one from 0.6 on, so the normal looks alone would never find back.
# Again means CAL_TUNINGS tunings at a time, CAL_RETRY seconds apart: satellites hardly wait. The towers of the normal looks count as well, with a MIB of CAL_SIGMA and an error that a crystal can have, CAL_MAX ppm.
# A new value is used when it is CAL_STEP ppm away from the old one: each change moves all Doppler, 1 ppm by 2 kHz
# A tower that is too weak for the usual CAL_LOOK snapshots still shows its synchronisation signal in them. From CAL_HINT sigma on it is worth a longer look, with CAL_LONG. Noise alone mostly stays below that.
# So is one with a MIB below CAL_SIGMA: a fast board sends CAL_LOOK snapshots in 1.3 s, and the error of the crystal from those was up to 0.5 ppm off. With a stronger MIB it was at most 0.16, and from CAL_LONG snapshots at most 0.11
# If the first start finds no tower at all, 0 ppm is assumed, clock.json says so, and the next start begins with satellites at once. But with 0 ppm many boards hear none, and perhaps the antenna was just not plugged in the last time. So as long as none is heard,
# the search goes through all tunings once in between, and the satellites get as much time as it takes. After that, and while one is heard, CAL_RETRY counts, as above
# An ESP32-S3 with a GPS module needs none of this while its pulses come: pulses(). When they stop, their last value goes on like that of a tower
CAL_AGE, CAL_WARM, CAL_TUNINGS, CAL_RETRY, CAL_SIGMA, CAL_MAX, CAL_STEP, CAL_BLANK = 6 * 3600, 10.0, 3, 1800, 12.0, 60.0, 0.5, 6
CAL_LOOK, CAL_LONG, CAL_HINT = 60, 200, 11.0
GPS, NO_TOWER = ("gps-1pps", "cached-gps"), "assumed, no tower found"


def private(p):
    """a new file for this user only: raw recordings can tell where they were made. Never over an old one: what replaces a file is written to the disk at once, a new file only after half a minute (ext4), and by then it is decoded and gone"""
    drop(p); return open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb")


def drop(p):
    try: pathlib.Path(p).unlink(missing_ok=True)
    except OSError: pass                                                  # Windows, while another program looks at it


class Look:
    """a look at one satellite frequency. Board.burst() writes into it, and the snapshots stay in memory until it is decoded. at: the start of each in cycles; t: for how many seconds there were some, without the pauses;
    end: when the last one came; aims, cell, hits: how often it was continued on the SIB1 of a cell, of which one, and how many of these snapshots hold all of it; first: the cells that it had before that"""
    def __init__(s, mhz): s.mhz, s.lo, s.tape, s.at, s.t, s.t0, s.end, s.aims, s.cell, s.hits, s.first = mhz, math.floor(mhz + 4.5), bytearray(), [], 0.0, None, 0.0, 0, None, None, []
    def write(s, b):
        c = HDR.unpack_from(b, 13)[2]; d = (c - s.at[-1]) / 160e6 if s.at else 0.0; s.t += d if 0 < d < 1 else 0.0; s.at.append(c); s.tape += b; s.t0, s.end = s.t0 or time.time(), time.monotonic()

    def merged(s, cells):
        """cells: those of the longer recording, with what only the shorter one had: a beam may have ended meanwhile"""
        by = {c["pci"]: c for c in cells}
        for c in s.first:
            if c["pci"] not in by: cells.append(c)
            elif c["sib1_hex"] and not by[c["pci"]]["sib1_hex"]: by[c["pci"]].update({k: c[k] for k in ("sib1_hex", "dci_1a_confirmed", "sib2_hex", "sib3_hex")})
        return cells


class Receiver:
    """emit(record): called for every result. stop: threading.Event"""
    def __init__(s, cfg, emit, orders=None, stop=None):
        s.region, s.mhz, s.sdars_t = cfg["REGION"], cfg["SAT_FREQ_MHZ"], -math.inf; s.lost = False      # sdars_t: when sdars() looked last; lost: nobody answered the last time
        raw_freqs = str(cfg.get("SAT_FREQS_MHZ", "")).strip()
        freqs = list(dict.fromkeys(float(x) for x in raw_freqs.split(",") if x.strip())) if raw_freqs else []
        if any(not math.isfinite(x) for x in freqs): raise ValueError("SAT_FREQS_MHZ contains a non-finite number")
        s.freqs = freqs or [s.mhz]
        s.lo = math.floor(s.mhz + 4.5); s.cfg, s.emit, s.orders, s.stop = cfg, emit, orders or Orders(s.region, s.mhz, skip_set(cfg)), stop or threading.Event(); s.dir = pathlib.Path(cfg["DATA_DIR"]); s.dir.mkdir(mode=0o700, parents=True, exist_ok=True); s.k, s.round_no, s.looks = 0, 0, 1; s.homes, s.named, s.padded, s.surveys = [], {}, {}, 0      # k counts dwells (one per frequency), round_no counts rounds: rotation must key on the latter, or the start frequency never moves
        f = s.dir / "clock.json"; s.ppm, s.clock = None, "not measured"; s.source, s.cal_t, s.cal_temp, s.cal_mib = "uncalibrated", None, None, None; s.towers, s.asked, s.turn, s.blank = [], -math.inf, 0, 0; s.took, s.swept = HEARD / 2, False; s.pulse, s.module, s.second = None, False, 0; s.aim, s.said = None, (None, [])      # aim: what the page aims at (aim.py), if there is a page
        s.pool, s.job, s.last, s.tried, s.heard_t = concurrent.futures.ThreadPoolExecutor(1), None, None, {}, -math.inf; s.steps, s.pin, s.later = iter(()), "auto", 0.0      # last: the look that is being decoded; tried: when a cell was named or aimed at in vain; steps: survey(), as far as it has come; later: when its next step may come
        if cfg["CLOCK_PPM"] != "": s.ppm, s.clock, s.source = float(cfg["CLOCK_PPM"]), "set by CLOCK_PPM", "manual"
        elif f.exists():
            try:
                q = json.loads(f.read_text())
                if "no_tower_utc" in q: s.ppm, s.clock, s.asked = 0.0, NO_TOWER, time.monotonic(); log("no LTE tower was found last time, crystal error assumed 0 ppm: satellites first, and the search goes on in between")
                elif abs(v := float(q["ppm"])) <= CAL_MAX: s.ppm, s.clock = v, "measured " + str(q.get("measured_utc", ""))[:10]; s.source, s.cal_t, s.cal_temp, s.cal_mib = "cached-gps" if q.get("source") in GPS else "cached-4g", epoch(q.get("measured_utc")), finite(q.get("die_temp_c")), finite(q.get("mib_sigma"))
            except (OSError, ValueError, KeyError, TypeError): log("ignoring corrupt clock.json")

    def cal(s):
        """about the crystal correction in use. cal_source: manual (CLOCK_PPM), 4g-tower or gps-1pps (measured since the start), cached-4g or cached-gps (clock.json) or uncalibrated (0 is assumed); seconds since a tower or the GPS gave or confirmed it, the MIB of that tower, and the error by the last towers"""
        return dict(cal_source=s.source, cal_age_s=None if s.cal_t is None else max(0, round(time.time() - s.cal_t)), cal_tower_mib=s.cal_mib, cal_tower_ppm=round(statistics.median(s.towers), 2) if s.towers else None)

    def link(s):
        """the socket that the board is plugged in with, USB for the chip's own or COM for a bridge, and how many snapshots per second it delivers at most. None: not known, or not yet"""
        b = getattr(s, "b", None); return dict(socket=getattr(b, "socket", None), looks_per_s=getattr(b, "pace", None)) if b else {}

    def health(s, state, what=None, error=None, **k):
        """state "no board": the port is missing or cannot be opened, or nobody answers. "error": something else went wrong, and what says what. error: only for a fault in this program, for a report. It is in every record, because server.py keeps what a record does not name"""
        s.emit(dict(type="health", ts_utc=utc(), state=state, what=what, error=error, port=s.cfg["SERIAL_PORT"], clock_ppm=s.ppm, clock=s.clock, **s.cal(), **s.link(), **k))

    def suit(s, chip):
        """what this chip can tune to: the cell frequencies, and the satellite frequency or a clear message"""
        a, z = bands.reach(chip); s.search = [f for f in SEARCH[s.region] if a <= f <= z]
        for f in s.freqs:
            if not a <= math.floor(f + 4.5) <= z: raise ValueError("SAT_FREQ_MHZ %.10g cannot be received with the %s, only %.1f to %.1f" % (f, chip, a - 4.5, z - 4.5))

    def tune(s, lo, bw=14, gain=75):
        s.b.antenna(s.cfg["ANTENNA"])
        for c in ("BANDWIDTH %d" % bw, "FREQ 2437", "GAIN MANUAL %d" % gain, *tuning(lo)): s.b.cmd(c)

    def record(s, name, frames, lo, bw=14, gain=75):
        s.tune(lo, bw, gain); p, t = s.dir / name, time.time()
        with private(p) as f: n = s.b.burst(f, frames)
        if n < 0.8 * frames: raise RuntimeError("short capture, %d of %d" % (n, frames))
        return str(p), t

    def tower(s, frames, lo):
        """record() for towers. One next door overloads the receiver at the usual gain, and then not even its MIB decodes: short looks find a gain that fits, and it is recorded again"""
        p, t = s.record("scan.bin", frames, lo)
        if clipped(p) <= MAX_CLIP: return p, t
        seen = {}
        for gain in GAINS:
            seen[gain] = clipped(s.record("scan.bin", 12, lo, gain=gain)[0])
            if seen[gain] <= MAX_CLIP: break
        gain = min(seen, key=seen.get); log("strong signals near", lo, "MHz: gain", gain); return s.record("scan.bin", frames, lo, gain=gain)

    def wanted(s):
        """the page aims at something that needs the board: the round ends early"""
        return bool(s.aim and s.aim.board)

    def release(s):
        """another program may have the board. What the last look has found is still reported"""
        if s.b: b, s.b = s.b, None; b.close()
        s.finish()

    def finish(s):
        """waits for the decoders, and reports what the last look has found"""
        if s.last: s.report()
        if s.job: s.job.exception()

    def pulses(s):
        """asks an ESP32-S3 about its GPS module, if it has one: its pulses tell the error of the crystal at any moment, so they come before every tower. -> gps_clock.Crystal, or None: all goes on as without a module"""
        s.pulse, said, seconds = gps_clock.read(s.b, time.time()) if s.b.chip == "esp32s3" else (None, None, []); s.module = s.module or bool(said); s.said = s.pulse, seconds[-1:]
        if s.module: s.vital["gps"] = said                                # the satellites that it hears: together with the time they tell the region, so they stay on this computer unless the owner shares them
        if seconds:
            if seconds[-1][0] < s.second: s.second = 0                    # the board has started again
            gps_clock.keep(s.dir / "gnss.jsonl", [l for us, l in seconds if us > s.second]); s.second = seconds[-1][0]
        if s.source == "manual": s.pulse = None
        if s.pulse: s.towers = []; s.measured(round(s.pulse.at(time.time())[0], 3), None, GPS[0])
        return s.pulse

    def calibrate(s):
        """the crystal may be off by 10 ppm, 20 kHz up here, and the satellite search covers 10.4 kHz. An LTE tower is an excellent clock: try every error until its MIB decodes. Most ESP32-C6 are within 12 ppm, so it goes outwards from 0; one was 31 ppm off and one ESP32-S3 26 to 30, so it goes on to 40, in the same recording.
        If none decodes, but something looks like the synchronisation signal of one, a longer recording follows, and only the three errors at which that was strongest. It also follows a weak MIB: that shows a tower, but its value is not exact.
        Towers stand every 100 kHz, and with an error that is 100 kHz away, 54 ppm at 1850 MHz and 37 at 2690, a strong one can decode as its neighbour, with a weaker MIB. So that error is tried as well, and the strongest MIB counts.
        The first start tries every tuning where LTE can be decoded. After that there is a value to work with, so only a few are tried at a time, those with known cells first, each close to that value before anywhere else, and if none answers it stays.
        Whoever pauses or wants to aim does not have to wait for all that: Leave. The next search goes on with the same tuning. took: seconds for the last one in vain; swept: all tunings had their turn since the start"""
        first, s.asked = s.ppm is None, time.monotonic(); todo = [f for f in dict.fromkeys(s.homes + s.search) if any(a - 7 < f < z + 7 for a, z in PAIRED)]; near = [] if first else [round(s.ppm) + k for k in (0, -4, 4)]; errors = list(dict.fromkeys(near + sorted(range(-40, 41, 4), key=abs)))
        every = len(todo); n = s.turn % max(1, every); todo = todo[n:] if first else (todo[n:] + todo[:n])[:CAL_TUNINGS]
        for lo in todo:
            if s.pulses(): return
            s.health("calibrating" if first else "receiving", "crystal error, LTE towers near %d MHz" % lo, **s.vital)      # later it is part of a round: any other state would end the window that member_sender.py counts
            Z = {}; p, _ = s.tower(CAL_LOOK, lo)

            def look(q):
                """the clocks in the recording p if the crystal is within 2 ppm of the error q. Z keeps how strong a synchronisation signal is there"""
                d = tool("c6_band_det", "lte", p, lo, q, 2); Z[q] = (d["pss_top"] or [[0, 0.0]])[0][1]; return s.clocks(d["cells"], 0.0 if s.source == "uncalibrated" else CAL_SIGMA)

            def seek(errors):
                """the clocks at the first of these errors that has any"""
                for q in errors:
                    if s.stop.is_set() or s.orders.paused or s.wanted(): raise Leave
                    if C := look(q): return C
                return []
            best = lambda: max(C, key=lambda c: c["mib_sigma"]); C = seek(errors)
            if best()["mib_sigma"] < CAL_SIGMA if C else max(Z.values()) >= CAL_HINT:
                p, _ = s.tower(CAL_LONG, lo); C = seek([round(best()["clock_ppm"])] if C else sorted(Z, key=Z.get, reverse=True)[:3]) or C
            if C:
                c = best()
                for q in (round(c["clock_ppm"] + k * 1e5 / c["fc_mhz"]) for k in (-1, 1)): C += look(q) if abs(q) <= 40 else []
                c = best(); s.turn, s.towers = 0, [c["clock_ppm"]]; s.measured(c["clock_ppm"], c["mib_sigma"]); log("crystal error %.1f ppm" % s.ppm)
                if lo not in s.homes: s.homes.append(lo)
                return
            s.turn += 1                                                   # in vain
        s.took, s.swept = time.monotonic() - s.asked, s.turn >= every
        if first: s.ppm, s.clock = 0.0, NO_TOWER; s.keep(no_tower_utc=utc()); log("no LTE tower found, crystal error assumed 0 ppm; set CLOCK_PPM if you know it")
        else: log("no LTE tower near", todo, "MHz, crystal error stays %.1f ppm, %s" % (s.ppm, s.clock))

    def clocks(s, cells, sigma=0.0):
        """those that can serve as a clock: LTE cells with a MIB and a believable error. Not on the satellite frequency: there it may be a satellite, and its Doppler would be taken for an error of the crystal"""
        return [c for c in cells if c["tier"] == "MIB" and c["mib_sigma"] >= sigma and abs(c["clock_ppm"]) <= CAL_MAX and all(abs(c["fc_mhz"] - f) > 2.5 for f in s.freqs) and not (s.region == "AU" and 2620 <= c["fc_mhz"] <= 2630)]

    def measured(s, ppm, sigma, source="4g-tower"):
        """a tower or the GPS gave this value or confirmed it. Also kept for the next start"""
        gps = source in GPS; s.blank, s.ppm, s.clock = 0, ppm, "measured " + utc()[:10] + " by GPS 1PPS" * gps; s.source, s.cal_t, s.cal_temp, s.cal_mib = source, time.time(), s.vital["die_temp_c"], sigma
        s.keep(ppm=ppm, measured_utc=utc(s.cal_t), mib_sigma=sigma, die_temp_c=s.cal_temp, **({"source": source} if gps else {}))

    def keep(s, **q):
        """clock.json, for the next start. Without ppm it says when no tower was found: a version from before that searches again, as it always did"""
        tmp = s.dir / "clock.json.tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as h: h.write(json.dumps(q))
        os.replace(tmp, s.dir / "clock.json")

    def follow(s, cells):
        """a normal look at LTE cells also shows how the crystal ages and warms up: the median of the last five strong towers. CLOCK_PPM is never changed"""
        C = s.clocks(cells, CAL_SIGMA); s.blank = 0 if s.clocks(cells) else s.blank + 1
        if not C or s.source == "manual" or s.pulse: return
        s.towers = (s.towers + [c["clock_ppm"] for c in C])[-5:]; m = round(statistics.median(s.towers), 2); new = s.source == "uncalibrated" or round(abs(m - s.ppm), 2) >= CAL_STEP
        if new: log("crystal error %.1f ppm by LTE towers, until now %.1f, %s" % (m, s.ppm, s.clock))
        elif s.source in GPS: return                                      # the pulses have stopped, but their last value is still good
        s.measured(m if new else s.ppm, max(c["mib_sigma"] for c in C))

    def due(s):
        """is it time to look for a tower again? Not while the normal looks find one"""
        wait = CAL_RETRY if s.source != "uncalibrated" or s.swept or s.heard() else 2 * s.took      # from the beginning of one search to that of the next: as long again for the satellites
        return s.source != "manual" and time.monotonic() - s.asked >= wait and (s.source == "uncalibrated" or s.blank >= CAL_BLANK or time.time() - s.cal_t > CAL_AGE or s.cal_temp is not None and abs(s.vital["die_temp_c"] - s.cal_temp) >= CAL_WARM)

    def behind(s, work, *a, **k):
        """starts a decoder while the board goes on recording. One comes after the other: a slow computer makes longer looks, and nothing piles up"""
        s.job = s.pool.submit(work, *a, **k); return s.job

    def result(s, *a, **k):
        """the same for survey(): hands out the decoder until it is done -> what it says"""
        job = s.behind(*a, **k)
        while not job.done(): yield job
        return job.result()

    def heard(s):
        """whether there was a satellite within the last minute, or is one in the last look, if that is decoded"""
        q = s.last; return bool(q and q.job.done() and not q.job.exception() and q.job.result()["cells"]) or time.monotonic() - s.heard_t < HEARD

    def satellites(s, mhz=None):
        """one look at a satellite frequency, while the one before is decoded. If a cell in that one lacks its SIB1, this look is interrupted and that one is continued: closer(). A look that is cut off is dropped: by Pause, by the end of the program, or because somebody wants to aim"""
        q = Look(s.mhz if mhz is None else mhz); s.health("receiving", "%s MHz satellites" % ("%.10g" % q.mhz), **s.vital)
        off = lambda: s.stop.is_set() or s.orders.paused; free = lambda: not s.last or s.last.job.done()
        full = lambda: len(q.at) >= .7 * MOST or len(q.at) >= LEAST and q.t >= (LOOK if s.heard() and free() else 2 * LOOK)
        while not off() and s.b.temp() < s.hot:
            cell = s.missing()
            if cell: s.closer(cell)
            elif not full(): s.tune(q.lo); s.b.burst(q, MOST - len(q.at), enough=lambda: off() or full() or s.missing()); s.pulses()      # pulses right after the recording: the crystal of a chip that warms up moves by 0.02 ppm every second
            elif s.last:
                s.last.job.exception()                                    # a slow computer still decodes: wait for it
                if not s.missing(): s.report()
            else: q.ppm = s.ppm; s.decode(q); s.last = q; return

    def decode(s, q):
        """c6_live_det on all snapshots that a look has by now. Their file is gone as soon as that is done, before the computer writes it to its disk: on an SD card that would be 60 GB a day"""
        p = s.dir / "sat.bin"; say = (str(p), "%.3f" % q.ppm, "%.10g" % (q.mhz + below(s.b.chip, q.lo) * 1e-6))      # with the oscillator too low, every signal seems that much too high
        with private(p) as f: f.write(q.tape)

        def work():
            try: return tool("c6_live_det", *say, SIB_MIN="8.0")
            finally: drop(p)
        q.job = s.behind(work)

    def missing(s):
        """the cell of the last look that is worth more snapshots, once that look is decoded: SIB1 not read, still on the air at the end, and not named or tried in vain within the last minute. The strongest one, and after that only the same again.
        None if decoding took longer than a look: most cells are gone by then, and such a computer has no time to spare"""
        q = s.last
        if not q or not q.job.done() or q.aims == len(AIMS) or time.monotonic() - q.end > LOOK or q.job.exception(): return None
        D = q.job.result(); return sched_sib1.pick_target([c for c in D["cells"] if not c["sib1_hex"] and (c.get("off") is None or D["utc0"] + D["span_s"] - c["off"] < NEAR) and (c["pci"] == q.cell if q.aims else time.monotonic() - s.tried.get((q.mhz, c["pci"]), -math.inf) > HEARD)])

    def closer(s, cell):
        """continues the last look with snapshots exactly on the SIB1 of one of its cells, and decodes it again. Decoding took time, and the cell went on: aim at where it is by now"""
        q, D = s.last, s.last.job.result()
        try: plan = sched_sib1.plan(q.at, dict(D, cells=[cell]), q.ppm, lead_s=1.2 + time.monotonic() - q.end, mhz=q.mhz)
        except ValueError: plan = None
        if not plan: q.aims = len(AIMS); return
        _, sib1, timing, n = plan; until = q.t + AIMS[q.aims]; q.aims, q.cell, q.first = q.aims + 1, cell["pci"], q.merged(D["cells"]); s.tune(q.lo)
        s.b.burst(q, MOST - n, timing, enough=lambda: q.t >= until and len(q.at) >= n + FEW or s.stop.is_set() or s.orders.paused); s.pulses()
        whole, _, m = sched_sib1.verify_hits(sib1, q.ppm, q.at[n:]); q.hits = [whole + (q.hits or (0, 0))[0], m + (q.hits or (0, 0))[1]]; s.decode(q)

    def report(s):
        """what the last look has found. Waits for its decoder"""
        q, s.last = s.last, None; gps = s.pulse                           # asked after that look: what the crystal did during it is known by now, and is no Doppler and no drift
        try: D = q.job.result()
        except ValueError as e: log(e); D = dict(cells=[], span_s=None)
        C, mode = q.merged(D["cells"]), "blind, then locked 40 ms" if q.hits else "blind"
        s.k += 1; s.emit(dict(type="sat_dwell", ts_utc=utc(q.t0), dwell=s.k, fc_mhz=q.mhz, mode=mode, locked_hits=q.hits, cells=len(C), span_s=D["span_s"]))
        for c in C:
            own = q.ppm
            if gps: own, rate = gps.at(c["utc_of_doppler"]); own = round(own, 3); c.update(doppler_hz=round(c["doppler_hz"] + (own - q.ppm) * q.mhz), drift_hz_s=round(c["drift_hz_s"] + rate * q.mhz))
            s.emit(dict(type="sat_detection", ts_utc=utc(c["utc_of_frame"]), doppler_utc=utc(c["utc_of_doppler"]), clock_ppm=own, clock=s.clock, **s.cal(), dwell=s.k, fc_mhz=q.mhz, **{k: c[k] for k in ("pci", "mib_sigma", "pbch", "sss_sigma", "crs_z", "doppler_hz", "drift_hz_s", "delay_us", "frame_number", "rb", "ports")}, drift_error_hz_s=c.get("drift_error_hz_s"), sib1=block(c, "sib1"), sib2=block(c, "sib2"), sib3=block(c, "sib3")))
            if c["sib1_hex"] or c["pci"] == q.cell and q.aims == len(AIMS): s.tried[q.mhz, c["pci"]] = time.monotonic()
        if C: s.heard_t = time.monotonic()
        log("satellites:", mode, q.hits or "", [(c["pci"], c["mib_sigma"], bool(c["sib1_hex"])) for c in C])

    def sdars(s):
        """SiriusXM on a board without an antenna switch: its sweep has no control, so its own noise could make every hump there. siriusxm/sdars.py needs none. It finds the symbol rate and the QPSK of the satellite
        carriers, which noise, Wi-Fi and LTE do not have. Tuned to 2333 MHz both strong ones fit in, 2330.207 and 2335.305; at 2336 the first runs off the edge of the filter and the second lies on the LO.
        found: false means not proven in this short look, not absent. Needs NumPy: without it the station goes on as if this did not exist. A part of survey(), and a generator like it"""
        s.sdars_t = time.monotonic()
        if importlib.util.find_spec("numpy") is None: s.sdars_t = math.inf; log("SiriusXM cannot be proven without NumPy: %s -m pip install numpy, then restart" % sys.executable); return
        s.health("receiving", "SiriusXM satellites, %d MHz" % SDARS_LO, **s.vital); p, t = s.record("scan.bin", SDARS_FRAMES, SDARS_LO); ppm = s.ppm
        try: D = yield from s.result(tool, "siriusxm/sdars.py", p, "--ppm", "%.3f" % ppm)
        except ValueError as e: log("SiriusXM, next look in 8 minutes:", e); return
        finally: drop(p)
        C = [dict(mhz=c["mhz"], service=n, **{k: c[k] for k in ("z_symbol", "z_fourth", "offset_hz", "mer_db", "found")}) for c in D["carriers"] for a, z, n in bands.SDARS if a <= c["mhz"] <= z]
        s.emit(dict(type="sdars", ts_utc=utc(t), lo_mhz=D["lo_mhz"], snapshots=D["snapshots"], clock_ppm=ppm, carriers=C)); s.b.audit(); log("SiriusXM:", [(c["mhz"], c["z_symbol"], c["z_fourth"], c["found"]) for c in C])

    def others(s):
        """the bands, the towers and Bluetooth have their turn. While satellites are heard, only one step of survey(), and not before they had SHARE times as long as the last one took. Without satellites all of it, until one shows up in the last look or the towers are being decoded.
        The first two surveys are never cut, so that a new page fills, and neither is one with a band that somebody has chosen"""
        pin, a = s.orders.now(), time.monotonic(); cut = s.surveys > 1 and pin == "auto"
        if pin != s.pin: s.finish(); s.pin, s.steps = pin, s.survey()
        if cut and s.heard() and a < s.later: return
        for job in s.steps:
            if cut and (job or s.heard()): break
            if job: job.exception()                                       # waits for the decoder
        else: s.steps = s.survey()
        z = time.monotonic(); s.later = z + SHARE * (z - a)

    def survey(s):
        """half of the bands, in turns, the towers near one frequency, and Bluetooth. A generator: it stops after each band, and while the towers are being decoded, so that satellites can be recorded meanwhile"""
        warm = lambda: s.stop.is_set() or s.orders.paused or s.wanted() or s.b.temp() >= s.hot - 1; skip = skip_set(s.cfg); active = [k for k in bands.heard_by(s.b.chip, s.region) if k not in skip]; pin = s.orders.now()
        if pin == s.orders.sat: return
        s.surveys += 1; todo = active[(s.surveys - 1) % 2::2]
        if pin in active: todo = [pin] + [k for k in todo if k != pin][:2]
        for key in todo:
            if warm(): return
            s.health("receiving", key + " MHz", **s.vital); t = time.time()
            try: m = bands.measure(s.b, key, s.cfg["ANTENNA"])
            except bands.AuditError as e: raise Audit(str(e)) from None
            s.emit(dict(ts_utc=utc(t), **m)); s.b.audit(); yield
        if warm(): return
        home = s.homes and s.surveys % 2; s.looks += not home; lo = s.homes[s.surveys // 2 % len(s.homes)] if home else s.search[s.looks % len(s.search)]; s.health("receiving", "LTE and 5G cells near %d MHz" % lo, **s.vital); p, t = s.tower(170, lo); s.pulses(); ppm = "%.3f" % s.ppm

        def find():
            try:
                L, N = tool("c6_band_det", "lte", p, lo, ppm)["cells"], tool("nr_sync", p, lo, ppm, 30 if lo > SCS30[s.region] else 15)["cells"]
                return L, N, tool("tower_sib1", p, lo, ppm)["cells"] if any(c["tier"] == "MIB" and c["bw_mhz"] >= 10 and time.time() - s.named.get((c["fc_mhz"], c["pci"]), 0) > 3600 for c in L) else []
            finally: drop(p)
        L, N, T = yield from s.result(find); before = dict(s.padded)
        for c in L: s.emit(dict(type="cell", tech="LTE", ts_utc=utc(t), band=band_name(c["fc_mhz"], s.region), **c))
        for c in N: s.emit(dict(type="cell", tech="5G NR", ts_utc=utc(t), band=band_name(c["fc_mhz"], s.region), **c))
        s.follow(L)
        if (L or N) and lo not in s.homes: s.homes.append(lo)
        for c in T:
            if not c.get("raw_hex"): continue
            try: o = sib1_check.check(c["raw_hex"])
            except (AssertionError, IndexError, KeyError, ValueError): continue
            if o["clean_end"] and not o["valid_sib1"]:      # nonzero padding: only if an earlier recording gave the same bytes
                s.padded[c["fc_mhz"], c["pci"]] = c["raw_hex"]; o["valid_sib1"] = before.get((c["fc_mhz"], c["pci"])) == c["raw_hex"]
            if o["valid_sib1"]: s.named[c["fc_mhz"], c["pci"]] = time.time(); s.emit(dict(type="cell_sib1", ts_utc=utc(t), **{k: c[k] for k in ("fc_mhz", "pci", "plmns", "tac", "cell_id_hex", "enb_id", "raw_hex")}))
        log("cells near", lo, [(c["fc_mhz"], c["pci"], c["tier"]) for c in L + N]); s.b.audit()
        if not s.b.switch and "2320-2345" in active and time.monotonic() - s.sdars_t >= SDARS_EVERY and not warm(): yield from s.sdars()      # active: only the US has this band, and SKIP_BANDS can take it out
        if warm(): return
        ch, lo = BLE[s.surveys % 3]; s.health("receiving", "Bluetooth LE channel %d" % ch, **s.vital); p, t = s.record("scan.bin", 80, lo, gain=55); D = tool("c6_band_det", "ble", p, lo, ch); drop(p); s.emit(dict(type="ble", ts_utc=utc(t), **{k: D[k] for k in ("channel", "listen_ms", "sync", "crc_ok", "types", "companies", "services")}))

    def run(s, rounds=None):
        """until stop is set, or for a number of rounds (then errors are not hidden)"""
        s.b = None
        try:
            while not s.stop.is_set() and (rounds is None or s.round_no < rounds):
                try:
                    if s.orders.paused: s.release(); s.health("paused", "serial port released"); s.stop.wait(2); continue
                    if s.b is None: s.release(); s.lost = True; s.b = Board(s.cfg["SERIAL_PORT"]); s.lost = False; s.b.leave = s.wanted; s.steps = s.survey(); s.b.audit(); s.suit(s.b.chip); s.orders.board(s.b.chip); s.hardware = dict(chip=s.b.chip, antenna_switch=s.b.switch, firmware_built=s.b.built()); s.hot = float(s.cfg["MAX_DIE_C"] or MAX_DIE_C.get(s.b.chip, 65.0)); log("connected:", s.b.fsid)
                    s.vital = dict(die_temp_c=s.b.temp(), tx_audit=s.b.audit(), **s.hardware)
                    if s.vital["die_temp_c"] >= s.hot: s.finish(); s.health("cooling", "paused to cool down (resumes below %g °C)" % s.hot, max_die_c=s.hot, **s.vital); s.stop.wait(35); continue
                    if s.wanted():
                        s.finish()                                        # first what the last look has found
                        try: log(s.aim.measure(s))
                        except bands.AuditError as e: raise Audit(str(e)) from None
                        s.steps = s.survey(); s.b.audit(); continue       # that can have taken 15 minutes, so the other bands begin anew: a tower from before is no news any more. What is known of satellites expires by itself
                    s.pulses()
                    if s.ppm is None or s.due(): s.finish(); s.calibrate(); continue
                    n = s.round_no % len(s.freqs)
                    for i, mhz in enumerate(s.freqs[n:] + s.freqs[:n]):
                        if i and (s.stop.is_set() or s.orders.paused or s.b.temp() >= s.hot): break
                        s.satellites(mhz)
                    s.round_no += 1; s.others(); s.health("idle", die_temp_c=s.b.temp(), tx_audit=s.b.audit())
                except Leave: s.asked = -math.inf                         # it may have been the look for a tower: then that is still due
                except Audit as e: s.last = None; s.health("stopped", "transmit audit failed: %s" % e); log("STOP:", e); raise SystemExit(7)
                except Exception as e:
                    if rounds is not None: raise
                    if s.b: s.lost = not s.b.answers()
                    if isinstance(e, EXPECTED): log("error:", type(e).__name__, e); s.health("no board" if s.lost else "error", str(e)[:120])
                    else: log("an error in this program. Please report the lines below"); traceback.print_exc(); s.health("error", "an error in this program, next try in 15 s", error=("%s: %s" % (type(e).__name__, e))[:200])      # without a word the page would stay at "receiving" for ever
                    if s.b:
                        b, s.b = s.b, None
                        try: b.p.close()
                        except Exception: pass
                    s.stop.wait(15)
        finally:
            try: s.release()
            finally:
                for n in ("sat.bin", "scan.bin"): drop(s.dir / n)      # raw recordings can tell where they were made: none is kept
