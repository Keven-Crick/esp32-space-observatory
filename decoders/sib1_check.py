#!/usr/bin/env python3
"""sib1_check.py FILE...: strict check of tower_sib1 output. rrc.py reads SIB1 up to the v920 extension; the release 11 to 13 extensions after it (TS 36.331, v1130 to v1360) are read here.
Require zero padding unless v1360 explicitly announces a newer extension. Its contents are not checked.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import json, os, sys
import rrc


def tail(bits, is_tdd=False):
    """bits after the v920 extension: returns the fields and the unread rest"""
    s = rrc.Bits("00"); s.b = bits; s.p = 0; o = {}; low = lambda: 2 * s.r(-70, -22)
    tdd, cs, nce = s.f(), s.f(), s.f()
    if tdd:
        if not is_tdd: raise ValueError("TDD extension in an FDD cell")
        o["specialSubframePatterns_v1130"] = s.e("ssp7", "ssp9")
    if cs: o["q_QualMinWB_r11_dB"] = s.r(-34, -3)
    if not nce: return o, bits[s.p:]
    cs, pri, nce = s.f(), s.f(), s.f(); o["category0Allowed_r12"] = s.f(); o["freqBandIndicatorPriority_r12"] = pri      # v1250
    if cs: o["q_QualMinRSRQ_OnAllSymbols_r12_dB"] = s.r(-34, -3)
    if not nce: return o, bits[s.p:]
    hyp, edrx, ce, br, nce = (s.f() for _ in range(5)); o["eDRX_Allowed_r13"] = edrx                                      # v1310
    if hyp: o["hyperSFN_r13"] = s.u(10)
    if ce: q = s.f(); o["q_RxLevMinCE_r13_dBm"] = low(); o.update(dict(q_QualMinRSRQ_CE_r13_dB=s.r(-34, -3)) if q else {})
    if br:
        sch, dl, ul, val, tags = (s.f() for _ in range(5)); b = dict(si_WindowLength_BR_ms=s.e(20, 40, 60, 80, 120, 160, 200, "spare"), si_RepetitionPattern=s.e("everyRF", "every2ndRF", "every4thRF", "every8thRF"))
        if sch: b["schedulingInfoList_BR"] = [(s.r(1, 16), s.e(152, 208, 256, 328, 408, 504, 600, 712, 808, 936)) for _ in range(s.r(1, 32))]
        if dl: b["dl_SubframeBitmap"] = format(s.u(40), "040b") if s.f() else format(s.u(10), "010b")
        if ul: b["ul_SubframeBitmap"] = format(s.u(10), "010b")
        b["startSymbolBR"] = s.r(1, 4); b["si_HoppingConfigCommon"] = s.e("on", "off")
        if val: b["si_ValidityTime_r13"] = True
        if tags: b["valueTags"] = [s.r(0, 3) for _ in range(s.r(1, 32))]
        o["bandwidthReducedAccess_r13"] = b
    if not nce: return o, bits[s.p:]
    hop, nce = s.f(), s.f()                                                                                               # v1320
    if hop:
        nb, mode_a, mode_b, off = (s.f() for _ in range(4)); h = {}
        if nb: h["nb"] = s.e("nb2", "nb4")
        if mode_a: h["intervalA"] = s.e(1, 5, 10, 20) if s.f() else s.e(1, 2, 4, 8)
        if mode_b: h["intervalB"] = s.e(5, 10, 20, 40) if s.f() else s.e(2, 4, 8, 16)
        if off: h["offset"] = s.r(1, 16)
        o["freqHoppingParametersDL_r13"] = h
    if not nce: return o, bits[s.p:]
    ce1, nce = s.f(), s.f()                                                                                               # v1350
    if ce1: q = s.f(); o["q_RxLevMinCE1_r13_dBm"] = low(); o.update(dict(q_QualMinRSRQ_CE1_r13_dB=s.r(-34, -3)) if q else {})
    if not nce: return o, bits[s.p:]
    d, nce = s.f(), s.f()                                                                                                 # v1360
    if d: o["delta_RxLevMinCE1_v1360"] = s.r(-8, -1)
    if nce: o["unread"] = "v1430 or later"
    return o, bits[s.p:]


def band(late):
    """real band number when the main field says 64 (freqBandIndicator-v9e0)"""
    s = rrc.Bits(late); m, n = s.f(), s.f()
    if m: [s.r(1, 64) for _ in range(s.r(1, 8))]
    if not n: return None
    b = s.f(); s.f(); s.f(); return s.r(65, 256) if b else None


def check(hx):
    o = rrc.message(hx)
    if o["type"] != "SystemInformationBlockType1": raise ValueError("not SystemInformationBlockType1")
    e = o.get("nonCriticalExtension", {}); rest = "1" if not o["padding_all_zero"] else ""
    if "later_extension_bits" in e.get("v920", {}): o["release_11_to_13"], rest = tail(e["v920"].pop("later_extension_bits"), is_tdd="tdd_Config" in o)
    if o["freqBandIndicator"] == 64 and "lateNonCriticalExtension" in e: o["band"] = band(e["lateNonCriticalExtension"])
    later = o.get("release_11_to_13", {}).get("unread") == "v1430 or later"
    o["unread_bits"] = rest
    o["complete_with_zero_padding"] = not later and "1" not in rest
    o["clean_end"] = not later      # the message ends here. Some networks do not send zeros after it: then receiver.py wants to read the same bytes twice
    o["valid_sib1"] = o["complete_with_zero_padding"] or (later and len(rest) >= 2)
    return o


if __name__ == "__main__":
    good = 0; T = []
    for f in sys.argv[1:]:
        with open(f) as fh: cells = json.load(fh)["cells"]
        for c in cells:
            if not c.get("raw_hex"): print("%.1f MHz PCI %d: no SIB1 (%s CRC attempts)" % (c["fc_mhz"], c["pci"], c.get("crc_attempts"))); continue
            o = check(c["raw_hex"]); same = c["plmns"] == ["%s-%s" % (p["mcc"], p["mnc"]) for p in o["plmn_IdentityList"]] and c["tac"] == o["trackingAreaCode"] and c["cell_id_hex"] == o["cellIdentity_hex"]; ok = o["valid_sib1"] and same; good += ok
            status = "BAD" if not ok else "OK" if o["complete_with_zero_padding"] else "OK (Rel-14+)"
            print("%.1f MHz PCI %d: %s PLMN %s TAC %d cell %s eNB %d band %s" % (c["fc_mhz"], c["pci"], status, ",".join(c["plmns"]), c["tac"], c["cell_id_hex"], c["enb_id"], o.get("band") or o["freqBandIndicator"])); print("  ", json.dumps(o))
            h = o.get("release_11_to_13", {}).get("hyperSFN_r13")
            if h is not None: T.append((c["board_s"], h * 10.24 + c["frame_clock_s"], c))
    print("confirmed cells:", good); T.sort(key=lambda t: t[0])
    for a, b in zip(T, T[1:]):                                             # hyper frame number (SIB1) + frame number (MIB) is a network clock; the board clock is independent of it
        d = (b[0] - a[0]) / (1 + float(os.environ.get("CLOCK_PPM", 0)) * 1e-6); n = (b[1] - a[1]) % 10485.76; print("clock check %.1f -> %.1f MHz: board %.4f s, network %.4f s, difference %.1f us" % (a[2]["fc_mhz"], b[2]["fc_mhz"], d, n, (n - d) * 1e6))
