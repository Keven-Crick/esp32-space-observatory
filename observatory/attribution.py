"""attribution.py: which spacecraft, if any, a decoded cell belongs to. One verdict, made once when the decode arrives; the page, the pictures, the log and everything that leaves the station use it.

A cell number is not a catalogue number. In the one network where it was checked (US, 1992.5 MHz) the eNodeB number of SIB1 is the number in the name STARLINK-n. In another network that is an assumption,
and a ground tower can share the operator code and have any number. So it is tested on every decode, with the orbit at the time of the decode:
  decoded_cell_only     a cell with checked system information; no craft is named
  pass_time_consistent  exactly one Direct to Cell craft has this number, it stood above the horizon at that moment, and at every other recent decode of that number
  doppler_consistent    also, in this pass, its frequency moved as that of no ground tower does, and the names at this station agree with the sky in general
What Doppler can say here: a satellite removes the shift of the centre of its beam, so a remainder of 1 or 2 kHz arrives, not the 45 kHz of its orbit, and it may rise or fall. That tells a moving transmitter
from a fixed one, but not one satellite from another. Only the rate decides: a wrong or missing crystal correction shifts all frequencies alike and leaves the rate as it is.
If the crystal was measured on an LTE tower or by GPS, the frequency itself says something, too: a ground tower stays near 0. A number that did so in every look of this pass, two or more, is marked static_carrier. That explains a verdict
and never lowers one: a satellite may pass through 0 as well, and with the first look that shows motion the mark is gone.
Standard library only. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import math
CELL, PASS, MOVING = "decoded_cell_only", "pass_time_consistent", "doppler_consistent"
RATE, SAME_PASS, AGE = 25.0, 600, (-14400, 259200)          # Hz/s: a tower was never reported above 15, with a crystal that drifts by 5; seconds; age of the elements in seconds
CALIBRATED, ZERO, STILL = {"4g-tower": "4G-", "cached-4g": "4G-", "gps-1pps": "GPS-", "cached-gps": "GPS-", "manual": ""}, 300.0, 15.0      # cal_source of receiver.py that gives a frequency a meaning, and its name; Hz and Hz/s: what a ground tower stays within


def same_tx(a, b):
    """whether two verdicts can come from the same transmitter: same eNodeB, an operator code in common when both have one, and the same frequency when both have one"""
    if a["enb"] != b["enb"]: return False
    pa, pb = a.get("plmns"), b.get("plmns")
    if pa and pb and not (set(pa) & set(pb)): return False
    fa, fb = a.get("fc_mhz"), b.get("fc_mhz")
    return fa is None or fb is None or abs(fa - fb) < 0.5


def hours(s, limit):
    """whole hours, or tenths where rounding would show the limit itself"""
    if not math.isfinite(s): return "?"
    h = math.floor(s / 3600 + 0.5); return "%d" % h if h > limit else "%.1f" % max(s / 3600, limit + 0.1)


def _num(x): return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def by_rate(n, t, rate, earlier, craft, look, plmns=None, fc_mhz=None):
    """the verdict from number, orbit and drift, without a frequency. Arguments as for judge"""
    v = dict(tier=CELL, name=None, norad=None, enb=n, t=float(t) if _num(t) else None, el=None, rate=abs(float(rate)) if _num(rate) else None, why="")
    if plmns: v["plmns"] = sorted({str(p) for p in plmns if p})
    if _num(fc_mhz): v["fc_mhz"] = float(fc_mhz)
    if v["t"] is None: v["why"] = "invalid decode time"; return v
    C = [c for c in craft if c.gid == "d2c" and c.name == "STARLINK-%d" % n]
    if len(C) != 1: v["why"] = "no Direct to Cell craft has this number" if craft else "no place set, or no orbital elements"; return v
    dt = v["t"] - C[0].sat.epoch
    if not AGE[0] <= dt <= AGE[1]:
        v["why"] = "orbital elements from the future (%s h ahead, limit 4 h)" % hours(-dt, 4) if dt < AGE[0] else "orbital elements too old (%s h, limit 72 h)" % hours(dt, 72); return v
    try:
        el = look(C[0].sat, v["t"])[0]
        if not _num(el): raise ValueError("non-finite elevation")
        v["el"] = round(el, 1)
    except (ValueError, ZeroDivisionError): v["why"] = "orbit cannot be computed"; return v
    low = {}
    for q in (*earlier, v):
        if _num(q.get("el")): low[q["enb"]] = min(q["el"], low.get(q["enb"], 90))
    bad = sum(e < 0 for e in low.values()); ok = len(low) - bad; v["agree"] = [ok, ok + bad]
    if min(q["el"] for q in (*earlier, v) if _num(q.get("el")) and same_tx(q, v)) < 0: v["why"] = "the craft with this number was below the horizon" + ("" if v["el"] < 0 else " at an earlier decode: a ground station"); return v
    v.update(tier=PASS, name=C[0].name, norad=C[0].norad)
    if not any(_num(q.get("rate")) and q["rate"] >= RATE for q in (*earlier, v) if same_tx(q, v) and _num(q.get("t")) and 0 <= v["t"] - q["t"] < SAME_PASS): v["why"] = "number and time fit; no motion seen yet, so a ground station is not excluded"
    elif ok < 3 or bad > max(2, ok / 9): v["why"] = "number, time and motion fit, but only %d of %d numbers decoded here agree with the sky" % (ok, ok + bad)
    else: v.update(tier=MOVING, why="number and time fit, and the transmitter moves")
    return v


def judge(n, t, rate, earlier, craft, look, doppler_hz=None, cal_source=None, plmns=None, fc_mhz=None):
    """a decode of eNodeB number n at time t with a drift of rate Hz/s. earlier: the verdicts before it, oldest first. craft: the catalogue, empty if the place of the antenna is not set. look: sgp4_passes.look.
    doppler_hz, cal_source: its frequency, and where the crystal correction behind it comes from; plmns, fc_mhz: operator codes and carrier frequency of this decode"""
    v = by_rate(n, t, rate, earlier, craft, look, plmns=plmns, fc_mhz=fc_mhz)
    if not _num(doppler_hz) or cal_source not in CALIBRATED or v["t"] is None: return v
    v.update(doppler_hz=doppler_hz, cal_source=cal_source); L = [q for q in (*earlier, v) if same_tx(q, v) and _num(q.get("t")) and 0 <= v["t"] - q["t"] < SAME_PASS]; F = [q["doppler_hz"] for q in L if "doppler_hz" in q]
    v["static_carrier"] = len(F) > 1 and all(_num(f) and abs(f) <= ZERO for f in F) and all(_num(q.get("rate")) and q["rate"] < STILL for q in L)
    if v["static_carrier"]: w = "%scalibrated frequency stays near 0 Hz with <%d Hz/s drift: static ground tower likely" % (CALIBRATED[cal_source], STILL); v["why"] = w if v["tier"] == PASS else v["why"] + "; " + w
    return v


def demo(n): return dict(tier=MOVING, name="DEMOSAT-%d" % n, norad=None, enb=n, el=60.0, rate=0.0, why="synthetic, nothing was received")
