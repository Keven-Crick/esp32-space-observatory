"""rrc.py - unaligned PER reader for the LTE BCCH-DL-SCH-Message (TS 36.331): SystemInformationBlockType1 and SystemInformation. Public broadcast only.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
class Bits:
    def __init__(s, hx): s.b = "".join(format(v, "08b") for v in bytes.fromhex(hx)); s.p = 0
    def u(s, n):
        if s.p + n > len(s.b): raise ValueError("message too short")
        v = int(s.b[s.p:s.p + n] or "0", 2); s.p += n; return v
    def f(s): return s.u(1) == 1
    def r(s, lo, hi):
        v = s.u((hi - lo).bit_length()) + lo
        if v > hi: raise ValueError(("range", lo, hi, v))
        return v
    def e(s, *names): v = s.r(0, len(names) - 1); return names[v]
    def length(s):
        if not s.f(): return s.u(7)
        if not s.f(): return s.u(14)
        raise ValueError("fragmented length")
    def octets(s): n = s.length(); return bytes(s.u(8) for _ in range(n)).hex()
    def nsmall(s): return s.u(6) if not s.f() else int.from_bytes(bytes(s.u(8) for _ in range(s.length())), "big")
    def ext(s):
        """extension additions: list of (index, open type octets)"""
        n = s.nsmall() + 1; m = [s.f() for _ in range(n)]; return {f"addition_{i + 1}": s.octets() for i, v in enumerate(m) if v}
PERIOD = ("rf8", "rf16", "rf32", "rf64", "rf128", "rf256", "rf512"); WINDOW = (1, 2, 5, 10, 15, 20, 40); SIBT = [*range(3, 19)]
def plmn(s, prev=None):
    mcc = "".join(str(s.r(0, 9)) for _ in range(3)) if s.f() else prev
    if mcc is None: raise ValueError("missing MCC")
    n = s.r(2, 3); return mcc, "".join(str(s.r(0, 9)) for _ in range(n))
def sib1(s):
    pmax, tdd, nce = s.f(), s.f(), s.f(); csg = s.f(); n = s.r(1, 6); L, mcc = [], None
    for _ in range(n): mcc, mnc = plmn(s, mcc); L.append(dict(mcc=mcc, mnc=mnc, cellReservedForOperatorUse=s.e("reserved", "notReserved")))
    o = dict(type="SystemInformationBlockType1", plmn_IdentityList=L, trackingAreaCode=s.u(16)); c = s.u(28); o.update(cellIdentity=c, cellIdentity_hex="0x%07x" % c, enb_id=c >> 8, cell_in_enb=c & 255, cellBarred=s.e("barred", "notBarred"), intraFreqReselection=s.e("allowed", "notAllowed"), csg_Indication=s.f())
    if csg: o["csg_Identity"] = s.u(27)
    off = s.f(); o["q_RxLevMin_dBm"] = 2 * s.r(-70, -22)
    if off: o["q_RxLevMinOffset"] = s.r(1, 8)
    if pmax: o["p_Max_dBm"] = s.r(-30, 33)
    o["freqBandIndicator"] = s.r(1, 64); S = []
    for _ in range(s.r(1, 32)):
        p = s.e(*PERIOD); m = []
        for _ in range(s.r(0, 31)): m.append("sibType%d" % SIBT[s.u(4)] if not s.f() else "ext%d" % (19 + s.nsmall()))
        S.append(dict(si_Periodicity=p, sib_MappingInfo=m))
    S[0]["sib_MappingInfo"] = ["sibType2 (implicit)"] + S[0]["sib_MappingInfo"]; o["schedulingInfoList"] = S
    if tdd: o["tdd_Config"] = dict(subframeAssignment=s.r(0, 6), specialSubframePatterns=s.r(0, 8))
    o["si_WindowLength_ms"] = s.e(*WINDOW); o["systemInfoValueTag"] = s.r(0, 31)
    if nce: o["nonCriticalExtension"] = v890(s)
    return o
def v890(s):
    """SystemInformationBlockType1-v890-IEs and -v920-IEs; anything later is reported as raw bits"""
    late, nce = s.f(), s.f(); o = {}
    if late: o["lateNonCriticalExtension"] = s.octets()
    if nce:
        ims, cs, n2 = s.f(), s.f(), s.f(); o["v920"] = dict(ims_EmergencySupport_r9=ims)
        if cs: q = s.f(); o["v920"]["q_QualMin_r9_dB"] = s.r(-34, -3); o["v920"].update(dict(q_QualMinOffset_r9=s.r(1, 8)) if q else {})
        if n2: o["v920"]["later_extension_bits"] = s.b[s.p:]
    return o
def rr_common(s):
    e0 = s.f(); e1 = s.f(); rach = dict(numberOfRA_Preambles=None); ga = s.f(); rach["numberOfRA_Preambles"] = 4 + 4 * s.u(4)
    if ga:
        x = s.f(); rach["preamblesGroupA"] = dict(size=4 + 4 * s.r(0, 14), messageSizeGroupA_bits=s.e(56, 144, 208, 256), messagePowerOffsetGroupB_dB=s.e("-inf", 0, 5, 8, 10, 12, 15, 18))
        if x: s.ext()
    rach.update(powerRampingStep_dB=2 * s.u(2), preambleInitialReceivedTargetPower_dBm=-120 + 2 * s.u(4), preambleTransMax=s.e(3, 4, 5, 6, 7, 8, 10, 20, 50, 100, 200), ra_ResponseWindowSize_sf=s.e(2, 3, 4, 5, 6, 7, 8, 10), mac_ContentionResolutionTimer_sf=8 + 8 * s.u(3), maxHARQ_Msg3Tx=s.r(1, 8))
    if e1: rach["ext"] = s.ext()
    o = dict(rach_ConfigCommon=rach, modificationPeriodCoeff=s.e(2, 4, 8, 16), defaultPagingCycle_rf=s.e(32, 64, 128, 256), nB=s.e("4T", "2T", "T", "T/2", "T/4", "T/8", "T/16", "T/32"))
    o["prach_Config"] = dict(rootSequenceIndex=s.r(0, 837), prach_ConfigIndex=s.u(6), highSpeedFlag=s.f(), zeroCorrelationZoneConfig=s.u(4), prach_FreqOffset=s.r(0, 94))
    o["pdsch_ConfigCommon"] = dict(referenceSignalPower_dBm=s.r(-60, 50), p_b=s.u(2))
    o["pusch_ConfigCommon"] = dict(n_SB=s.r(1, 4), hoppingMode=s.e("interSubFrame", "intraAndInterSubFrame"), pusch_HoppingOffset=s.r(0, 98), enable64QAM=s.f(), groupHoppingEnabled=s.f(), groupAssignmentPUSCH=s.r(0, 29), sequenceHoppingEnabled=s.f(), cyclicShift=s.u(3))
    o["pucch_ConfigCommon"] = dict(deltaPUCCH_Shift=s.e(1, 2, 3), nRB_CQI=s.r(0, 98), nCS_AN=s.u(3), n1PUCCH_AN=s.u(11))
    if s.f(): m = s.f(); o["soundingRS_UL"] = dict(srs_BandwidthConfig=s.u(3), srs_SubframeConfig=s.u(4), ackNackSRS_Simultaneous=s.f(), **(dict(srs_MaxUpPts=True) if m else {}))
    else: o["soundingRS_UL"] = "release"
    o["uplinkPowerControl"] = dict(p0_NominalPUSCH_dBm=s.r(-126, 24), alpha=s.e(0, .4, .5, .6, .7, .8, .9, 1), p0_NominalPUCCH_dBm=s.r(-127, -96), deltaF_PUCCH_Format1=s.e(-2, 0, 2), deltaF_PUCCH_Format1b=s.e(1, 3, 5), deltaF_PUCCH_Format2=s.e(-2, 0, 1, 2), deltaF_PUCCH_Format2a=s.e(-2, 0, 2), deltaF_PUCCH_Format2b=s.e(-2, 0, 2), deltaPreambleMsg3=s.r(-1, 6))
    o["ul_CyclicPrefixLength"] = s.e("len1", "len2")
    if e0: o["ext"] = s.ext()
    return o
def barring(s): return dict(factor=s.e("p00", "p05", "p10", "p15", "p20", "p25", "p30", "p40", "p50", "p60", "p70", "p75", "p80", "p85", "p90", "p95"), time_s=s.e(4, 8, 16, 32, 64, 128, 256, 512), specialAC_11_15=format(s.u(5), "05b"))
def sib2(s):
    e, ac, mb = s.f(), s.f(), s.f(); o = dict(type="sib2")
    if ac: a, b = s.f(), s.f(); o["ac_BarringInfo"] = dict(forEmergency=s.f(), **(dict(mo_Signalling=barring(s)) if a else {})); o["ac_BarringInfo"].update(dict(mo_Data=barring(s)) if b else {})
    o["radioResourceConfigCommon"] = rr_common(s); e2 = s.f(); T = (100, 200, 300, 400, 600, 1000, 1500, 2000)
    o["ue_TimersAndConstants"] = dict(t300_ms=s.e(*T), t301_ms=s.e(*T), t310_ms=s.e(0, 50, 100, 200, 500, 1000, 2000), n310=s.e(1, 2, 3, 4, 6, 8, 10, 20), t311_ms=s.e(1000, 3000, 5000, 10000, 15000, 20000, 30000), n311=s.e(1, 2, 3, 4, 5, 6, 8, 10))
    if e2: o["ue_TimersAndConstants"]["ext"] = s.ext()
    c, b = s.f(), s.f(); fi = dict(ul_CarrierFreq="absent (default duplex distance)", ul_Bandwidth="absent (same as downlink)")
    if c: fi["ul_CarrierFreq"] = s.u(16)
    if b: fi["ul_Bandwidth"] = s.e(6, 15, 25, 50, 75, 100)
    fi["additionalSpectrumEmission"] = s.r(1, 32); o["freqInfo"] = fi
    if mb: raise ValueError("MBSFN list not implemented")
    o["timeAlignmentTimerCommon"] = s.e(500, 750, 1280, 1920, 2560, 5120, 10240, "infinity")
    if e: o["extension_additions"] = s.ext()
    return o
def sib3(s):
    e, sp = s.f(), s.f(); o = dict(type="sib3", q_Hyst_dB=s.e(0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24))
    if sp: o["speedStateReselectionPars"] = dict(t_Evaluation_s=s.e(30, 60, 120, 180, 240, "spare3", "spare2", "spare1"), t_HystNormal_s=s.e(30, 60, 120, 180, 240, "spare3", "spare2", "spare1"), n_CellChangeMedium=s.r(1, 16), n_CellChangeHigh=s.r(1, 16), sf_Medium_dB=s.e(-6, -4, -2, 0), sf_High_dB=s.e(-6, -4, -2, 0))
    ni = s.f(); f = {}
    if ni: f["s_NonIntraSearch_dB"] = 2 * s.u(5)
    f.update(threshServingLow_dB=2 * s.u(5), cellReselectionPriority=s.u(3)); pm, si, bw, sf = s.f(), s.f(), s.f(), s.f(); f["q_RxLevMin_dBm"] = 2 * s.r(-70, -22)
    if pm: f["p_Max_dBm"] = s.r(-30, 33)
    if si: f["s_IntraSearch_dB"] = 2 * s.u(5)
    if bw: f["allowedMeasBandwidth"] = s.e(6, 15, 25, 50, 75, 100)
    f.update(presenceAntennaPort1=s.f(), neighCellConfig=format(s.u(2), "02b"), t_ReselectionEUTRA_s=s.u(3))
    if sf: f["t_ReselectionEUTRA_SF"] = (s.u(2), s.u(2))
    o.update(f)
    if e: o["extension_additions"] = s.ext()
    return o
def si(s):
    if s.f(): raise ValueError("criticalExtensionsFuture")
    nce = s.f(); L = []
    for _ in range(s.r(1, 32)):
        if s.f(): raise ValueError("SIB type beyond sib11")
        k = s.r(0, 9) + 2
        if k not in (2, 3): L.append(dict(type="sib%d" % k, note="not parsed")); break
        L.append(sib2(s) if k == 2 else sib3(s))
    o = dict(type="SystemInformation", sib_TypeAndInfo=L)
    if nce: o["nonCriticalExtension_bits"] = s.b[s.p:]
    return o
def message(hx):
    s = Bits(hx)
    if s.f(): raise ValueError("messageClassExtension")
    k = s.f(); o = sib1(s) if k else si(s); o["bits_used"] = s.p; o["bits_total"] = len(s.b); o["padding_all_zero"] = "1" not in s.b[s.p:]; return o
if __name__ == "__main__":
    import json, sys
    for h in sys.argv[1:]: print(json.dumps(message(h)))
