"""guests.py: what people may know who only see a screen or a picture of this station, and a foreign web page that may read it (ALLOW_WEB_ORIGIN). The page of the owner keeps every number as it was measured.

The sky above an antenna is its address. From the heights and sides of a few satellites anybody can work out the place to less than a kilometre, and nobody needs a clock for that: the satellites themselves tell the time.
So guests get a sky of their own, calculated for the middle of the area of four characters (Maidenhead, for example IO91, about 110 by 140 km) that the antenna is in. Every antenna in that area has the same one, so a
thousand pictures say no more than one. A satellite that was heard, but is below the horizon there, is not in it.
What was measured tells the place as well: Doppler, delay and frame number of a satellite (positioning/blind_geo.py works that out), and the cell numbers of the masts around, which are in public lists. The number of a satellite's cell
and the error of the crystal, by which one board is told from another, stay here, too. So these are lists of what may go out. Whatever they do not name does not, fields of later versions included.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import member_sender
CRAFT = ("name", "short", "g", "el", "az", "alt", "v", "trk", "age_h")      # not km and dop: with those of the middle anybody could still think that they are measured
HEARD = ("tier", "step", "says", "utc")                                 # not note: it says how high the satellite stood above the antenna
HEALTH = ("type", "ts_utc", "state", "chip", "antenna_switch", "die_temp_c", "max_die_c", "tx_audit", "looks_per_s")
WORDS = ("receiving", "idle", "calibrating", "cooling", "paused")          # states whose own words name no serial port
VERDICT = ("tier", "name", "norad")
RECORDS = dict(sat_detection=("type", "ts_utc", "fc_mhz", "mib_sigma", "step"), sat_dwell=("type", "ts_utc", "fc_mhz", "cells"), cell=("type", "ts_utc", "tech", "band", "tier", "fc_mhz", "bw_mhz", "snr_db"), cell_sib1=(),
               ble=("type", "ts_utc", "channel", "crc_ok", "companies"), addon=("type", "ts_utc", "source", "title", "value", "tier"), sdars=("type", "ts_utc", "carriers"))
CARRIER = ("mhz", "service", "found")
only = lambda r, keys: {k: r[k] for k in keys if k in r}


def middle(lat, lon):
    """of the area of four characters that a place is in: latitude, longitude"""
    return member_sender.grid_centre(member_sender.grid_of(lat, lon))


def sky(now, up, **more):
    """up: the satellites above that middle, each as in server.Sky"""
    return dict(epoch=now, up=[dict(only(c, CRAFT), heard=only(c["heard"], HEARD) if c["heard"] else None) for c in up], **more)


def state(S):
    """the records of server.Store"""
    H = S["health"]; out = dict(health=dict(only(H, HEALTH), calibrated=H.get("clock_ppm") is not None, what=H.get("what") if H.get("state") in WORDS else None) if H else None, bands=S["bands"], **{k: [only(r, keys) for r in S[k]] if keys else [] for k, keys in RECORDS.items()})
    cells, masts, read = {}, {}, {(c["fc_mhz"], c["pci"]) for c in S["cell_sib1"]}      # what belongs to one cell or to one mast is kept together by a number that means nothing
    for q, r in zip(out["sat_detection"], S["sat_detection"]): q.update(cell=cells.setdefault((r.get("fc_mhz"), r["pci"]), len(cells) + 1), sib1=bool(r.get("sib1")), match=only(r["match"], VERDICT) if r.get("match") else None)
    for q in out["sdars"]: q["carriers"] = [only(c, CARRIER) for c in q["carriers"]]
    for q, r in zip(out["cell"], S["cell"]): q.update(mast=masts.setdefault((r["tech"], r["fc_mhz"], r.get("pci")), len(masts) + 1), sib1=(r["fc_mhz"], r.get("pci")) in read)
    return out
