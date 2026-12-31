"""compare.py: reproducible before/after A/B experiment comparison for ESP32 Space Observatory logs.

Compares antenna swaps, Low-E glass vs open window, reflectors, boards, or day-vs-night runs from
data/live.jsonl* (or /api/state snapshots) using pure Python standard library math: Wilson/Newcombe 95% CIs,
exact Fisher / pooled-z p-values, exact Garwood Poisson count/rate and conditional rate-ratio 95% CIs,
deterministic seeded bootstrap median-difference 95% CIs, and orbit-independent paired SNR of fixed cellular masts
with an exact sign test. Only the masts name a winner, and only for terrestrial signals.

Privacy-safe by construction: never emits lat, lon, clock_ppm, port, pci, cell_id_hex, tac, enb_id,
doppler_hz, delay_us, frame_number, individual tower frequencies, satellite names, or sub-10-min timestamps.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import csv, datetime, io, json, math, os, pathlib, random, re
import carriers, survey

Z95 = 1.959963984540054
BOOT_SEED = 20261231
BOOT_ITERS = 1000
DEMO_EPOCH = 1767225600.0  # 2026-01-01T00:00:00Z for samples/demo_feed.jsonl relative 'at' offsets
DEFAULT_SERVER_MAX_BYTES = 64 << 20
MAX_GAP_S = 600.0
MIN_DWELLS = 20
MIN_HOURS = 1.0
MIN_MASTS = 6  # five of five in one direction still happen by chance once in 16 (p = 0.0625, two-sided), six of six once in 32
SAT_NOTE = ("Satellite intervals and p-values take every look and every detection as independent, but looks within one pass are not: "
            "one good pass can move them. So satellites are described here and never name a winner.")
DUR_RE = re.compile(r"^([1-9]\d{0,3})([mhd])$")
CSV_COLS = (
    "section", "metric", "label_a", "value_a", "ci_a_lo", "ci_a_hi",
    "label_b", "value_b", "ci_b_lo", "ci_b_hi",
    "delta", "ci_delta_lo", "ci_delta_hi", "p_value", "unit", "note",
)


def _reject_constant(c):
    raise ValueError("non-finite JSON constant: %s" % c)


def _finite(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("not a finite number")
    f = float(v)
    if not math.isfinite(f):
        raise ValueError("non-finite number")
    return f


def _opt_finite(v):
    if v is None:
        return None
    try:
        return _finite(v)
    except ValueError:
        return None


def _r(v, n=2):
    return None if v is None or not math.isfinite(v) else round(float(v), n)


def _r_ci(ci, n=2):
    return None if ci is None else [_r(ci[0], n), _r(ci[1], n)]


def clean_label(raw, default):
    if raw is None:
        return default
    if not isinstance(raw, str):
        raise ValueError("label must be text")
    s = raw.strip()
    if not s:
        return default
    if len(s) > 60 or any(ord(ch) < 32 or ord(ch) == 127 for ch in s):
        raise ValueError("label must be 1..60 printable characters")
    return s


def parse_iso_utc(s):
    if not isinstance(s, str) or not s.strip():
        raise ValueError("empty timestamp")
    raw = s.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        raise ValueError("timestamp must include UTC offset or Z")
    return dt.timestamp()


def parse_split_spec(spec):
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("split must be 'auto', a duration like 6h, or an ISO-8601 UTC timestamp")
    s = spec.strip()
    if s.lower() == "auto":
        return ("auto", None)
    m = DUR_RE.fullmatch(s.lower())
    if m:
        n, unit = int(m.group(1)), m.group(2)
        sec = n * {"m": 60, "h": 3600, "d": 86400}[unit]
        if sec > 365 * 86400:
            raise ValueError("split duration too large (max 365d)")
        return ("duration", (float(sec), s.lower()))
    try:
        return ("timestamp", parse_iso_utc(s))
    except ValueError as e:
        raise ValueError("invalid split %r: expected 'auto', duration (e.g. 6h), or ISO UTC timestamp" % (s,)) from e


def parse_window(spec):
    if not isinstance(spec, str) or ".." not in spec:
        raise ValueError("window must be START..END in ISO-8601 UTC")
    parts = spec.split("..")
    if len(parts) != 2:
        raise ValueError("window must have exactly one '..'")
    t0, t1 = parse_iso_utc(parts[0]), parse_iso_utc(parts[1])
    if t1 <= t0:
        raise ValueError("window end must be after start")
    return (t0, t1)


def order_files(paths):
    """Order rotated siblings (live.jsonl.1 before live.jsonl) oldest-first."""
    groups = {}
    for p in paths:
        s = str(p)
        m = re.fullmatch(r"(.+)\.(\d+)", s)
        base, n = (m.group(1), int(m.group(2))) if m else (s, 0)
        groups.setdefault(base, []).append((n, s))
    return [p for items in groups.values() for _, p in sorted(items, key=lambda x: -x[0])]


def _utc_iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _extract_record(obj, base_epoch=DEMO_EPOCH):
    if not isinstance(obj, dict):
        return None
    kind = obj.get("type")
    if not isinstance(kind, str) or not kind:
        return None
    ts = obj.get("ts_utc")
    if isinstance(ts, str):
        try:
            t = parse_iso_utc(ts)
        except ValueError:
            return None
        r = obj
    elif "at" in obj:
        try:
            at = _finite(obj["at"])
        except ValueError:
            return None
        t = base_epoch + at
        r = dict(obj, ts_utc=_utc_iso(t))
    else:
        return None
    return (t, r)


def parse_text(text, base_epoch=DEMO_EPOCH):
    """Parse JSONL (live.jsonl or demo_feed.jsonl) or /api/state JSON -> (items, damaged, mode, sat_mhz)."""
    items, damaged, mode, sat_mhz = [], 0, "live", None
    stripped = text.strip()
    if not stripped:
        return items, damaged, mode, sat_mhz
    try:
        whole = json.loads(stripped, parse_constant=_reject_constant)
    except ValueError:
        whole = None
    if isinstance(whole, dict) and "sat_detection" in whole and "type" not in whole:
        if whole.get("mode") in ("demo", "live"):
            mode = whole["mode"]
        sat_mhz = _opt_finite(whole.get("sat_mhz"))
        for key in ("sat_dwell", "sat_detection", "cell", "cell_sib1", "ble"):
            seq = whole.get(key)
            if isinstance(seq, list):
                for rec in seq:
                    got = _extract_record(rec, base_epoch)
                    if got is None:
                        damaged += 1
                    else:
                        items.append(got)
            elif seq is not None:
                damaged += 1
        bands_map = whole.get("bands")
        if isinstance(bands_map, dict):
            for rec in bands_map.values():
                got = _extract_record(rec, base_epoch)
                if got is None:
                    damaged += 1
                else:
                    items.append(got)
        h = whole.get("health")
        if isinstance(h, dict):
            got = _extract_record(h, base_epoch)
            if got is not None:
                items.append(got)
        return items, damaged, mode, sat_mhz

    demo_seen = False
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line, parse_constant=_reject_constant)
        except ValueError:
            damaged += 1
            continue
        if isinstance(obj, dict) and "ts_utc" not in obj and "at" in obj:
            demo_seen = True
        got = _extract_record(obj, base_epoch)
        if got is None:
            damaged += 1
        else:
            items.append(got)
    if demo_seen and items:
        mode = "demo"
    return items, damaged, mode, sat_mhz


def read_files(paths, max_bytes=None):
    """Read rotated files oldest-first (optionally bounding total tail bytes from newest backwards)."""
    ordered = order_files(paths)
    chunks = []
    if max_bytes is None:
        for p in ordered:
            chunks.append(pathlib.Path(p).read_text(encoding="utf-8", errors="replace"))
    else:
        used = 0
        rev_chunks = []
        for p in reversed(ordered):
            with open(p, "rb") as h:
                size = h.seek(0, os.SEEK_END)
                cut = max(0, size - (max_bytes - used))
                h.seek(cut)
                raw = h.read()
            if cut:
                raw = raw.partition(b"\n")[2]
            rev_chunks.append(raw.decode("utf-8", errors="replace"))
            used += len(raw)
            if cut or used >= max_bytes:
                break
        chunks = list(reversed(rev_chunks))

    all_items, bad, mode, sat_mhz = [], 0, "live", None
    for text in chunks:
        it, d, m, sm = parse_text(text)
        all_items.extend(it)
        bad += d
        if m == "demo":
            mode = "demo"
        if sm is not None:
            sat_mhz = sm
    return all_items, bad, mode, sat_mhz


def _quantile(sorted_vals, q):
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_vals[0])
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _median(vals):
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    m = n // 2
    return float(s[m]) if n % 2 else 0.5 * (s[m - 1] + s[m])


def wilson_ci(k, n):
    if n <= 0:
        return None
    p = k / n
    z2 = Z95 * Z95
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (Z95 * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def newcombe_diff_ci(ka, na, kb, nb):
    """Newcombe hybrid-score 95% CI for proportion difference p_b - p_a."""
    if na <= 0 or nb <= 0:
        return None
    la, ua = wilson_ci(ka, na)
    lb, ub = wilson_ci(kb, nb)
    pa, pb = ka / na, kb / nb
    diff = pb - pa
    lo = diff - math.sqrt((pb - lb) ** 2 + (ua - pa) ** 2)
    hi = diff + math.sqrt((ub - pb) ** 2 + (pa - la) ** 2)
    return (max(-1.0, lo), min(1.0, hi))


def _log_comb(n, r):
    return math.lgamma(n + 1) - math.lgamma(r + 1) - math.lgamma(n - r + 1)


def two_prop_pvalue(ka, na, kb, nb):
    """Exact two-sided Fisher p-value (N <= 2000) or pooled z-test p-value (N > 2000)."""
    if na <= 0 or nb <= 0:
        return None
    total = na + nb
    K = ka + kb
    if K == 0 or K == total:
        return 1.0
    if total <= 2000:
        denom = _log_comb(total, K)
        lp_obs = _log_comb(nb, kb) + _log_comb(na, ka) - denom
        p_sum = 0.0
        for x in range(max(0, K - na), min(nb, K) + 1):
            lp = _log_comb(nb, x) + _log_comb(na, K - x) - denom
            if lp <= lp_obs + 1e-12:
                p_sum += math.exp(lp)
        return 1.0 if p_sum >= 1.0 - 1e-12 else p_sum
    p_pool = K / total
    se = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 / na + 1.0 / nb))
    if se <= 0.0:
        return 1.0
    return math.erfc(abs(kb / nb - ka / na) / (se * math.sqrt(2.0)))


def _poisson_cdf_le(k, lam):
    if lam <= 0.0:
        return 1.0
    log_lam = math.log(lam)
    lt = [-lam + j * log_lam - math.lgamma(j + 1) for j in range(k + 1)]
    m = max(lt)
    return min(1.0, math.exp(m) * sum(math.exp(x - m) for x in lt))


def _binom_cdf_le(k, n, p):
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 1.0 if k >= n else 0.0
    lp, lq = math.log(p), math.log(1.0 - p)
    lt = [_log_comb(n, j) + j * lp + (n - j) * lq for j in range(k + 1)]
    m = max(lt)
    return min(1.0, math.exp(m) * sum(math.exp(x - m) for x in lt))


def _chi2_wh(df, z):
    a = 2.0 / (9.0 * df)
    x = 1.0 - a + z * math.sqrt(a)
    return df * (x ** 3) if x > 0.0 else 0.0


def poisson_count_ci(k):
    """Exact Garwood 95% CI for a Poisson count k."""
    if k < 0:
        raise ValueError("negative Poisson count")
    ah = 0.025
    if k == 0:
        return (0.0, -math.log(ah))
    if k > 500:
        return (max(0.0, 0.5 * _chi2_wh(2 * k, -Z95)), 0.5 * _chi2_wh(2 * k + 2, Z95))
    lo, hi = 0.0, float(k)
    for _ in range(56):
        mid = 0.5 * (lo + hi)
        if _poisson_cdf_le(k - 1, mid) > 1.0 - ah:
            lo = mid
        else:
            hi = mid
    l_b = 0.5 * (lo + hi)
    lo, hi = float(k), float(k) + 10.0 * math.sqrt(k) + 15.0
    while _poisson_cdf_le(k, hi) > ah:
        hi *= 2.0
    for _ in range(56):
        mid = 0.5 * (lo + hi)
        if _poisson_cdf_le(k, mid) > ah:
            lo = mid
        else:
            hi = mid
    return (l_b, 0.5 * (lo + hi))


def _clopper_pearson_ci(k, n):
    """Exact 95% Clopper-Pearson binomial CI for k successes in n trials (Wilson fallback n > 2000)."""
    if n <= 0:
        return None
    if n > 2000:
        return wilson_ci(k, n)
    ah = 0.025
    if k == 0:
        l_b = 0.0
    else:
        lo, hi = 0.0, k / n
        for _ in range(56):
            mid = 0.5 * (lo + hi)
            if _binom_cdf_le(k - 1, n, mid) > 1.0 - ah:
                lo = mid
            else:
                hi = mid
        l_b = 0.5 * (lo + hi)
    if k == n:
        u_b = 1.0
    else:
        lo, hi = k / n, 1.0
        for _ in range(56):
            mid = 0.5 * (lo + hi)
            if _binom_cdf_le(k, n, mid) > ah:
                lo = mid
            else:
                hi = mid
        u_b = 0.5 * (lo + hi)
    return (l_b, u_b)


def poisson_rate_comparison(ka, hours_a, kb, hours_b):
    ra = (ka / hours_a) if hours_a > 0 else None
    rb = (kb / hours_b) if hours_b > 0 else None
    ca = poisson_count_ci(ka)
    cb = poisson_count_ci(kb)
    ci_a = (ca[0] / hours_a, ca[1] / hours_a) if hours_a > 0 else None
    ci_b = (cb[0] / hours_b, cb[1] / hours_b) if hours_b > 0 else None
    ratio = (rb / ra) if (ra is not None and rb is not None and ra > 0) else None
    ci_ratio = None
    if hours_a > 0 and hours_b > 0 and (ka + kb) > 0:
        p_lo, p_hi = _clopper_pearson_ci(kb, ka + kb)
        scale = hours_a / hours_b
        r_lo = (p_lo / (1.0 - p_lo)) * scale if p_lo < 1.0 else None
        r_hi = (p_hi / (1.0 - p_hi)) * scale if p_hi < 1.0 else None
        if r_lo is not None and r_hi is not None:
            ci_ratio = (r_lo, r_hi)
    return dict(
        count_a=ka, count_b=kb,
        rate_a=_r(ra, 2), ci_a=_r_ci(ci_a, 2),
        rate_b=_r(rb, 2), ci_b=_r_ci(ci_b, 2),
        ratio=_r(ratio, 2), ci_ratio=_r_ci(ci_ratio, 2),
    )


def bootstrap_diff_medians(xs, ys, rng):
    if len(xs) < 2 or len(ys) < 2:
        return None
    nx, ny = len(xs), len(ys)
    diffs = []
    for _ in range(BOOT_ITERS):
        sx = [xs[rng.randrange(nx)] for _ in range(nx)]
        sy = [ys[rng.randrange(ny)] for _ in range(ny)]
        diffs.append(_median(sy) - _median(sx))
    diffs.sort()
    return (_quantile(diffs, 0.025), _quantile(diffs, 0.975))


def sign_test_pvalue(up, down):
    """Exact and two-sided. Ties are left out."""
    n = up + down
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(min(up, down) + 1)) / 2.0 ** n)


def median_ci(values):
    """Exact 95% interval of a median, the counterpart of the sign test: it needs no shape of the distribution. Below six values there is none."""
    s, n, k, tail = sorted(values), len(values), 0, 0
    while k < n and 2 * (tail + math.comb(n, k)) <= 0.05 * 2 ** n:
        tail += math.comb(n, k)
        k += 1
    return (s[k - 1], s[n - k]) if k else None


def same_site(a, b):
    """a, b: operators and site number of a cell, from its SIB1"""
    return a[1] == b[1] and not a[0].isdisjoint(b[0])


def masts(cells, sites):
    """Groups of cells (tech, MHz, cell number) that may hang on one mast. sites: (MHz, cell number) -> operators and site number, where SIB1 was decoded.

    Sectors and carriers of one mast rise and fall together, so together they are one observation. Two cells with a site number are on one mast if it is the
    same and they share an operator. A cell without one goes with those in its group of three cell numbers (n // 3), which is how operators number the sectors
    of a site, but never joins two sites that are known to differ. That leaves fewer observations in doubt, not more. What nothing in the signal tells: two
    operators on one mast look like two. LTE and 5G can share a mast as well, so only the technology with more masts is used, LTE if they are equal."""
    known = lambda c: c[1:] in sites

    def together(a, b):
        return same_site(sites[a[1:]], sites[b[1:]]) if known(a) and known(b) else a[2] // 3 == b[2] // 3
    best = []
    for tech in sorted({c[0] for c in cells}):
        groups = []
        for c in sorted((c for c in cells if c[0] == tech), key=lambda c: (not known(c), c)):  # those with a site number first
            near = [g for g in groups if any(together(c, o) for o in g)]
            if not known(c):
                sited = [g for g in near if any(map(known, g))]
                near = [g for g in near if g not in sited[1:]]
            groups = [g for g in groups if g not in near] + [[c, *(o for g in near for o in g)]]
        best = max(groups, best, key=len)
    return best


def _dist_block(xs, ys, rng, digits=2):
    sx, sy = sorted(xs), sorted(ys)
    ma, mb = _median(sx), _median(sy)
    delta = (mb - ma) if (ma is not None and mb is not None) else None
    ci = bootstrap_diff_medians(xs, ys, rng)
    return dict(
        n_a=len(xs), n_b=len(ys),
        median_a=_r(ma, digits), iqr_a=_r(_quantile(sx, 0.75) - _quantile(sx, 0.25), digits) if sx else None,
        mean_a=_r(sum(sx) / len(sx), digits) if sx else None,
        median_b=_r(mb, digits), iqr_b=_r(_quantile(sy, 0.75) - _quantile(sy, 0.25), digits) if sy else None,
        mean_b=_r(sum(sy) / len(sy), digits) if sy else None,
        delta=_r(delta, digits), ci95=_r_ci(ci, digits),
    )


def _active_hours(times):
    if len(times) < 2:
        return 0.0
    st = sorted(times)
    active = sum(min(st[i + 1] - st[i], MAX_GAP_S) for i in range(len(st) - 1))
    return active / 3600.0


def _summarize_side(items, sat_mhz=None):
    times = [t for t, _ in items]
    surv = survey.Survey(sat_mhz)
    dwells = hits = detects = sib1_ok = thermal_pauses = 0
    sat_freqs = set()
    mib_sigmas = []
    die_temps = []
    cal_votes = []
    cell_snrs = {}
    cell_sib1_rows = []
    sites = {}
    bands_data = {}
    ble_crc = []

    for t, r in items:
        try:
            surv.add(r)
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
        kind = r.get("type")
        if kind == "sat_dwell":
            dwells += 1
            c = r.get("cells")
            if isinstance(c, int) and not isinstance(c, bool) and c >= 1:
                hits += 1
            fm = _opt_finite(r.get("fc_mhz"))
            if fm is not None:
                sat_freqs.add(round(fm, 3))
        elif kind == "sat_detection":
            detects += 1
            fm = _opt_finite(r.get("fc_mhz"))
            if fm is not None:
                sat_freqs.add(round(fm, 3))
            ms = _opt_finite(r.get("mib_sigma"))
            if ms is not None:
                mib_sigmas.append(ms)
            if r.get("sib1"):
                sib1_ok += 1
            cs = r.get("cal_source")
            if isinstance(cs, str):
                cal_votes.append(cs != "uncalibrated")
        elif kind == "health":
            dt = _opt_finite(r.get("die_temp_c"))
            if dt is not None:
                die_temps.append(dt)
            cs = r.get("cal_source")
            if isinstance(cs, str):
                cal_votes.append(cs != "uncalibrated")
            st = str(r.get("state") or "").lower()
            what = str(r.get("what") or "").lower()
            if st == "cooling" or (st == "paused" and any(w in what for w in ("warm", "hot", "cool", "temp"))):
                thermal_pauses += 1
        elif kind == "cell":
            tech = str(r.get("tech") or "")
            fm = _opt_finite(r.get("fc_mhz"))
            pci = r.get("pci")
            if fm is not None and type(pci) is int and tech:
                snr = _opt_finite(r.get("snr_db"))
                if snr is not None and snr > -99:
                    cell_snrs.setdefault((tech, round(fm, 3), pci), []).append(snr)
        elif kind == "cell_sib1":
            cell_sib1_rows.append(r)
            fm, pci, site, ops = _opt_finite(r.get("fc_mhz")), r.get("pci"), r.get("enb_id"), r.get("plmns")
            if fm is not None and type(pci) is int and type(site) is int and isinstance(ops, list) and ops:
                sites[round(fm, 3), pci] = (frozenset(map(str, ops)), site)
        elif kind == "band":
            bkey = r.get("band")
            if isinstance(bkey, str) and bkey:
                bd = bands_data.setdefault(bkey, dict(floor=[], ext=[], clipped=0, n=0, sxm=[]))
                bd["n"] += 1
                fl = _opt_finite(r.get("floor_db"))
                if fl is not None:
                    bd["floor"].append(fl)
                ex = _opt_finite(r.get("external_excess_db"))
                if ex is not None:
                    bd["ext"].append(ex)
                cl = r.get("clipped")
                if isinstance(cl, int) and not isinstance(cl, bool) and cl > 0:
                    bd["clipped"] += 1
                if bkey == "2320-2345" and isinstance(r.get("carriers"), list):
                    cv = [_opt_finite(c.get("excess_db")) for c in r["carriers"] if isinstance(c, dict)]
                    cv = [x for x in cv if x is not None]
                    if cv:
                        bd["sxm"].append(_median(cv))
        elif kind == "ble":
            ck = r.get("crc_ok")
            if isinstance(ck, int) and not isinstance(ck, bool) and ck >= 0:
                ble_crc.append(float(ck))

    two = set(carriers.D2C)
    sats = set(surv.sats) | sat_freqs
    if sats & two:
        sats |= two
    tower_rows = []
    for (tech, fm, pci), snrs in cell_snrs.items():
        if tech == "LTE" and any(abs(fm - f) < 0.5 for f in sats):
            continue
        tower_rows.append(dict(tech=tech, freq_mhz=fm, pci=pci, best_snr_db=max(snrs)))
    images = survey.sampling_images(tower_rows, cell_sib1_rows)
    clean_tower_med = {}
    for (tech, fm, pci), snrs in cell_snrs.items():
        if tech == "LTE" and (any(abs(fm - f) < 0.5 for f in sats) or (fm, pci) in images):
            continue
        clean_tower_med[(tech, fm, pci)] = _median(snrs)

    span = [survey.slot(min(times)), survey.slot(max(times))] if times else [None, None]
    cal = cal_votes[-1] if cal_votes else None
    return dict(
        span_utc=span,
        active_hours=_active_hours(times),
        dwells=dwells,
        hits=hits,
        detects=detects,
        sib1_ok=sib1_ok,
        passes=len(surv.rows("passes")),
        sat_freqs=sorted(sat_freqs),
        mib_sigmas=mib_sigmas,
        median_die_temp_c=_r(_median(die_temps), 1),
        thermal_pauses=thermal_pauses,
        clock_calibrated=cal,
        distinct_towers=len(surv.rows("towers")),
        tower_med=clean_tower_med,
        sites=sites,
        bands=bands_data,
        ble_crc=ble_crc,
    )


def compare_items(items_a, items_b, *, label_a="Before", label_b="After", mode="live", sat_mhz=None, split_meta=None, damaged_a=0, damaged_b=0):
    la, lb = clean_label(label_a, "Before"), clean_label(label_b, "After")
    rng = random.Random(BOOT_SEED)
    sa = _summarize_side(items_a, sat_mhz)
    sb = _summarize_side(items_b, sat_mhz)

    # Operators use the same carrier and cell number again on masts elsewhere. Where both runs decoded SIB1 and it names another site, it is not the same cell
    both = set(sa["tower_med"]) & set(sb["tower_med"])
    other = {c for c in both if c[1:] in sa["sites"] and c[1:] in sb["sites"] and not same_site(sa["sites"][c[1:]], sb["sites"][c[1:]])}
    groups = masts(both - other, {**sa["sites"], **sb["sites"]})
    shared = sorted(c for m in groups for c in m)
    a_vals = [sa["tower_med"][k] for k in shared]
    b_vals = [sb["tower_med"][k] for k in shared]
    p_diffs = [_median([sb["tower_med"][c] - sa["tower_med"][c] for c in m]) for m in groups]  # one value per mast
    p_ci = median_ci(p_diffs)
    towers = dict(
        distinct_a=sa["distinct_towers"],
        distinct_b=sb["distinct_towers"],
        tech=shared[0][0] if shared else None,
        n_paired=len(shared),
        n_masts=len(groups),
        improved=sum(1 for d in p_diffs if d > 1e-9),
        worsened=sum(1 for d in p_diffs if d < -1e-9),
        tied=sum(1 for d in p_diffs if abs(d) <= 1e-9),
        median_a_db=_r(_median(a_vals), 2),
        median_b_db=_r(_median(b_vals), 2),
        delta_db=_r(_median(p_diffs), 2),
        ci95_db=_r_ci(p_ci, 2),
        sign_test_p=_r(sign_test_pvalue(sum(d > 1e-9 for d in p_diffs), sum(d < -1e-9 for d in p_diffs)), 4) if p_diffs else None,
    )

    hr_a = (sa["hits"] / sa["dwells"]) if sa["dwells"] else None
    hr_b = (sb["hits"] / sb["dwells"]) if sb["dwells"] else None
    hr_delta = (hr_b - hr_a) if (hr_a is not None and hr_b is not None) else None
    hit_rate = dict(
        hits_a=sa["hits"], dwells_a=sa["dwells"], rate_a=_r(hr_a, 4), ci_a=_r_ci(wilson_ci(sa["hits"], sa["dwells"]), 4),
        hits_b=sb["hits"], dwells_b=sb["dwells"], rate_b=_r(hr_b, 4), ci_b=_r_ci(wilson_ci(sb["hits"], sb["dwells"]), 4),
        delta=_r(hr_delta, 4), ci95=_r_ci(newcombe_diff_ci(sa["hits"], sa["dwells"], sb["hits"], sb["dwells"]), 4),
        p_value=_r(two_prop_pvalue(sa["hits"], sa["dwells"], sb["hits"], sb["dwells"]), 4),
    )
    passes_rate = poisson_rate_comparison(sa["passes"], sa["active_hours"], sb["passes"], sb["active_hours"])
    detects_rate = poisson_rate_comparison(sa["detects"], sa["active_hours"], sb["detects"], sb["active_hours"])
    mib_sigma = _dist_block(sa["mib_sigmas"], sb["mib_sigmas"], rng, digits=2)

    sf_a = (sa["sib1_ok"] / sa["detects"]) if sa["detects"] else None
    sf_b = (sb["sib1_ok"] / sb["detects"]) if sb["detects"] else None
    sf_delta = (sf_b - sf_a) if (sf_a is not None and sf_b is not None) else None
    sib1_frac = dict(
        ok_a=sa["sib1_ok"], total_a=sa["detects"], rate_a=_r(sf_a, 4), ci_a=_r_ci(wilson_ci(sa["sib1_ok"], sa["detects"]), 4),
        ok_b=sb["sib1_ok"], total_b=sb["detects"], rate_b=_r(sf_b, 4), ci_b=_r_ci(wilson_ci(sb["sib1_ok"], sb["detects"]), 4),
        delta=_r(sf_delta, 4), ci95=_r_ci(newcombe_diff_ci(sa["sib1_ok"], sa["detects"], sb["sib1_ok"], sb["detects"]), 4),
        p_value=_r(two_prop_pvalue(sa["sib1_ok"], sa["detects"], sb["sib1_ok"], sb["detects"]), 4),
    )

    bands_out = {}
    clip_spike_bands = []
    for bkey in sorted(set(sa["bands"]) | set(sb["bands"])):
        ba = sa["bands"].get(bkey, dict(floor=[], ext=[], clipped=0, n=0, sxm=[]))
        bb = sb["bands"].get(bkey, dict(floor=[], ext=[], clipped=0, n=0, sxm=[]))
        cfa = (ba["clipped"] / ba["n"]) if ba["n"] else 0.0
        cfb = (bb["clipped"] / bb["n"]) if bb["n"] else 0.0
        if ba["n"] and bb["n"] and abs(cfb - cfa) >= 0.10:
            clip_spike_bands.append((bkey, round(100 * cfa, 1), round(100 * cfb, 1)))
        entry = dict(
            n_a=ba["n"], n_b=bb["n"],
            floor_db=_dist_block(ba["floor"], bb["floor"], rng, digits=2),
            external_excess_db=_dist_block(ba["ext"], bb["ext"], rng, digits=2),
            clipped_frac_a=_r(cfa, 4), clipped_frac_b=_r(cfb, 4),
        )
        if bkey == "2320-2345" and (ba["sxm"] or bb["sxm"]):
            entry["sxm_carrier_excess_db"] = _dist_block(ba["sxm"], bb["sxm"], rng, digits=2)
        bands_out[bkey] = entry
    ble_out = _dist_block(sa["ble_crc"], sb["ble_crc"], rng, digits=2)

    warnings = []
    sat_enough = (sa["dwells"] >= MIN_DWELLS and sb["dwells"] >= MIN_DWELLS
                  and sa["active_hours"] >= MIN_HOURS and sb["active_hours"] >= MIN_HOURS)
    if not sat_enough:
        warnings.append(
            "Small sample: %s has %d satellite dwells (%.2f h) and %s has %d dwells (%.2f h); "
            "collect at least %d dwells and %.1f h per side for reliable satellite comparisons."
            % (la, sa["dwells"], sa["active_hours"], lb, sb["dwells"], sb["active_hours"], MIN_DWELLS, MIN_HOURS)
        )
    freq_mismatch = bool(sa["sat_freqs"] and sb["sat_freqs"] and sa["sat_freqs"] != sb["sat_freqs"])
    if freq_mismatch:
        warnings.append(
            "Satellite frequencies changed between runs (%s vs %s MHz); satellite metrics are excluded from the verdict."
            % (", ".join("%g" % f for f in sa["sat_freqs"]), ", ".join("%g" % f for f in sb["sat_freqs"]))
        )
    if sa["median_die_temp_c"] is not None and sb["median_die_temp_c"] is not None:
        dt = sb["median_die_temp_c"] - sa["median_die_temp_c"]
        if abs(dt) >= 8.0:
            warnings.append("Die temperature shifted by %+.1f C (%.1f C vs %.1f C); heat can degrade reception." % (dt, sa["median_die_temp_c"], sb["median_die_temp_c"]))
    if sa["thermal_pauses"] or sb["thermal_pauses"]:
        warnings.append("Thermal cooling pauses occurred (%s: %d, %s: %d)." % (la, sa["thermal_pauses"], lb, sb["thermal_pauses"]))
    if sa["clock_calibrated"] is not None and sb["clock_calibrated"] is not None and sa["clock_calibrated"] != sb["clock_calibrated"]:
        warnings.append("Crystal calibration state differed between runs (%s: %s, %s: %s)." % (la, "yes" if sa["clock_calibrated"] else "no", lb, "yes" if sb["clock_calibrated"] else "no"))
    if other:
        warnings.append("%d of the shared cells %s another site number or operator in %s: not the same mast, so not compared. Did the receiver stand in the same place both times?" % (len(other), "has" if len(other) == 1 else "have", lb))
    for bk, ca, cb in clip_spike_bands:
        warnings.append("Clipped sweeps changed sharply on %s (%.1f%% vs %.1f%%); check for nearby overload." % (bk, ca, cb))

    # The masts decide, about terrestrial signals. pos_sigs, neg_sigs: what satellite metrics did meanwhile, see SAT_NOTE
    pos_sigs, neg_sigs = [], []
    lo, hi = towers["ci95_db"] or (0, 0)
    tower_sign = 1 if lo > 0 else -1 if hi < 0 else 0
    if sat_enough and not freq_mismatch:
        if hit_rate["ci95"] is not None:
            if hit_rate["ci95"][0] > 0:
                pos_sigs.append("satellite hit rate %+.1f pp" % (100 * hit_rate["delta"]))
            elif hit_rate["ci95"][1] < 0:
                neg_sigs.append("satellite hit rate %+.1f pp" % (100 * hit_rate["delta"]))
        if detects_rate["ci_ratio"] is not None:
            if detects_rate["ci_ratio"][0] > 1.0:
                pos_sigs.append("detections/h %.2fx" % detects_rate["ratio"])
            elif detects_rate["ci_ratio"][1] < 1.0:
                neg_sigs.append("detections/h %.2fx" % detects_rate["ratio"])
        if mib_sigma["ci95"] is not None:
            if mib_sigma["ci95"][0] > 0:
                pos_sigs.append("MIB sigma %+.1f" % mib_sigma["delta"])
            elif mib_sigma["ci95"][1] < 0:
                neg_sigs.append("MIB sigma %+.1f" % mib_sigma["delta"])

    tower_only = (sa["dwells"] == 0 and sb["dwells"] == 0)
    long_enough = tower_only or (sa["active_hours"] >= MIN_HOURS and sb["active_hours"] >= MIN_HOURS)
    moved = ", ".join(pos_sigs + neg_sigs)
    if tower_sign and long_enough:
        verdict, winner = ("B better (terrestrial only)", lb) if tower_sign > 0 else ("A better (terrestrial only)", la)
        reason = "%s improved reception of shared terrestrial reference signals by %.1f dB (95%% CI %.1f to %.1f dB, %d masts). Satellite reception remains inconclusive: an antenna that faces a tower can see less of the sky.%s" % (
            winner, abs(towers["delta_db"]), *sorted((abs(lo), abs(hi))), towers["n_masts"], " Satellite metrics moved: %s." % moved if moved else "")
    elif not (sat_enough or (towers["n_masts"] >= MIN_MASTS and long_enough)):
        verdict = "Too little data yet"
        reason = "A winner takes %d masts that both runs heard, and %.1f active hours on each side if satellites were looked for (%s: %.2f h; %s: %.2f h; %d shared cells on %d masts)." % (
            MIN_MASTS, MIN_HOURS, la, sa["active_hours"], lb, sb["active_hours"], towers["n_paired"], towers["n_masts"])
    else:
        verdict = "No clear difference"
        ground = "The %d shared masts show no clear change." % towers["n_masts"] if towers["n_masts"] >= MIN_MASTS else "It takes %d shared masts to name a winner, there are %d." % (MIN_MASTS, towers["n_masts"])
        reason = "Only satellite metrics moved: %s. That can be one good pass, so it names no winner. %s" % (moved, ground) if moved else ground + " Satellite metrics did not move clearly." * (not tower_only)

    return dict(
        schema="esp32-space-observatory.compare.v2",
        mode=mode,
        split=split_meta,
        verdict=verdict,
        verdict_reason=reason,
        warnings=warnings,
        runs=dict(
            a=dict(label=la, span_utc=sa["span_utc"], active_hours=_r(sa["active_hours"], 2), dwells=sa["dwells"], sat_freqs_mhz=sa["sat_freqs"], median_die_temp_c=sa["median_die_temp_c"], thermal_pauses=sa["thermal_pauses"], clock_calibrated=sa["clock_calibrated"]),
            b=dict(label=lb, span_utc=sb["span_utc"], active_hours=_r(sb["active_hours"], 2), dwells=sb["dwells"], sat_freqs_mhz=sb["sat_freqs"], median_die_temp_c=sb["median_die_temp_c"], thermal_pauses=sb["thermal_pauses"], clock_calibrated=sb["clock_calibrated"]),
        ),
        towers=towers,
        satellites=dict(verdict="inconclusive", note=SAT_NOTE, hit_rate=hit_rate, passes_per_hour=passes_rate, detections_per_hour=detects_rate, mib_sigma=mib_sigma, sib1_fraction=sib1_frac),
        bands=bands_out,
        ble=ble_out,
        stats=dict(bootstrap_seed=BOOT_SEED, bootstrap_iters=BOOT_ITERS, damaged_lines_a=damaged_a, damaged_lines_b=damaged_b),
    )


def compare_split(paths, split="auto", *, label_a="Before", label_b="After", mode=None, sat_mhz=None, max_bytes=None):
    kind, val = parse_split_spec(split)
    items, bad, det_mode, det_sat = read_files(paths, max_bytes=max_bytes)
    eff_mode = mode or det_mode
    eff_sat = sat_mhz if sat_mhz is not None else det_sat
    if not items:
        meta = dict(kind=kind, slot_utc=None, **({"spec": val[1]} if kind == "duration" else {}))
        return compare_items([], [], label_a=label_a, label_b=label_b, mode=eff_mode, sat_mhz=eff_sat, split_meta=meta, damaged_a=bad, damaged_b=0)
    t_min, t_max = min(t for t, _ in items), max(t for t, _ in items)
    if kind == "auto":
        t_split = 0.5 * (t_min + t_max)
        ia = [(t, r) for t, r in items if t < t_split]
        ib = [(t, r) for t, r in items if t >= t_split]
        meta = dict(kind="auto", slot_utc=survey.slot(t_split))
    elif kind == "duration":
        sec, spec_text = val
        t_split, t_start = t_max - sec, t_max - 2.0 * sec
        ia = [(t, r) for t, r in items if t_start <= t < t_split]
        ib = [(t, r) for t, r in items if t_split <= t <= t_max]
        meta = dict(kind="duration", spec=spec_text, slot_utc=survey.slot(t_split))
    else:
        t_split = val
        ia = [(t, r) for t, r in items if t < t_split]
        ib = [(t, r) for t, r in items if t >= t_split]
        meta = dict(kind="timestamp", slot_utc=survey.slot(t_split))
    return compare_items(ia, ib, label_a=label_a, label_b=label_b, mode=eff_mode, sat_mhz=eff_sat, split_meta=meta, damaged_a=bad, damaged_b=0)


def compare_two_sets(paths_a, paths_b, *, before_window=None, after_window=None, label_a="Before", label_b="After", mode=None, sat_mhz=None, max_bytes=None):
    wa = parse_window(before_window) if before_window else None
    wb = parse_window(after_window) if after_window else None
    ia, ba, ma, sa = read_files(paths_a, max_bytes=max_bytes)
    ib, bb, mb, sb = read_files(paths_b, max_bytes=max_bytes)
    if wa:
        ia = [(t, r) for t, r in ia if wa[0] <= t < wa[1]]
    if wb:
        ib = [(t, r) for t, r in ib if wb[0] <= t < wb[1]]
    eff_mode = mode or ("demo" if "demo" in (ma, mb) else "live")
    eff_sat = sat_mhz if sat_mhz is not None else (sa if sa is not None else sb)
    meta = dict(kind="two_sets", before_window=[survey.slot(wa[0]), survey.slot(wa[1])] if wa else None, after_window=[survey.slot(wb[0]), survey.slot(wb[1])] if wb else None)
    return compare_items(ia, ib, label_a=label_a, label_b=label_b, mode=eff_mode, sat_mhz=eff_sat, split_meta=meta, damaged_a=ba, damaged_b=bb)


def dump_json(report):
    return json.dumps(report, indent=1, allow_nan=False) + "\n"


def _row(sec, met, la, va, ca, lb, vb, cb, delta, cd, pv, unit, note=""):
    return [sec, met, la, va, ca[0] if ca else None, ca[1] if ca else None, lb, vb, cb[0] if cb else None, cb[1] if cb else None, delta, cd[0] if cd else None, cd[1] if cd else None, pv, unit, note]


def dump_csv(report):
    la, lb = report["runs"]["a"]["label"], report["runs"]["b"]["label"]
    ra, rb = report["runs"]["a"], report["runs"]["b"]
    t = report["towers"]
    sat = report["satellites"]
    rows = [
        _row("summary", "verdict", la, report["verdict"], None, lb, report["mode"], None, None, None, None, "text", report["verdict_reason"]),
        _row("overview", "active_hours", la, ra["active_hours"], None, lb, rb["active_hours"], None, _r(rb["active_hours"] - ra["active_hours"], 2), None, None, "hours", ""),
        _row("overview", "dwells", la, ra["dwells"], None, lb, rb["dwells"], None, rb["dwells"] - ra["dwells"], None, None, "count", ""),
        _row("overview", "median_die_temp_c", la, ra["median_die_temp_c"], None, lb, rb["median_die_temp_c"], None, _r(rb["median_die_temp_c"] - ra["median_die_temp_c"], 1) if (ra["median_die_temp_c"] is not None and rb["median_die_temp_c"] is not None) else None, None, None, "C", ""),
        _row("towers", "paired_snr_db", la, t["median_a_db"], None, lb, t["median_b_db"], None, t["delta_db"], t["ci95_db"], t["sign_test_p"], "dB", "tech=%s cells=%d masts=%d improved=%d worsened=%d" % (t["tech"] or "none", t["n_paired"], t["n_masts"], t["improved"], t["worsened"])),
        _row("satellites", "hit_rate", la, sat["hit_rate"]["rate_a"], sat["hit_rate"]["ci_a"], lb, sat["hit_rate"]["rate_b"], sat["hit_rate"]["ci_b"], sat["hit_rate"]["delta"], sat["hit_rate"]["ci95"], sat["hit_rate"]["p_value"], "fraction", "%d/%d vs %d/%d" % (sat["hit_rate"]["hits_a"], sat["hit_rate"]["dwells_a"], sat["hit_rate"]["hits_b"], sat["hit_rate"]["dwells_b"])),
        _row("satellites", "passes_per_hour", la, sat["passes_per_hour"]["rate_a"], sat["passes_per_hour"]["ci_a"], lb, sat["passes_per_hour"]["rate_b"], sat["passes_per_hour"]["ci_b"], sat["passes_per_hour"]["ratio"], sat["passes_per_hour"]["ci_ratio"], None, "ratio_B_over_A", "%d vs %d" % (sat["passes_per_hour"]["count_a"], sat["passes_per_hour"]["count_b"])),
        _row("satellites", "detections_per_hour", la, sat["detections_per_hour"]["rate_a"], sat["detections_per_hour"]["ci_a"], lb, sat["detections_per_hour"]["rate_b"], sat["detections_per_hour"]["ci_b"], sat["detections_per_hour"]["ratio"], sat["detections_per_hour"]["ci_ratio"], None, "ratio_B_over_A", "%d vs %d" % (sat["detections_per_hour"]["count_a"], sat["detections_per_hour"]["count_b"])),
        _row("satellites", "mib_sigma", la, sat["mib_sigma"]["median_a"], None, lb, sat["mib_sigma"]["median_b"], None, sat["mib_sigma"]["delta"], sat["mib_sigma"]["ci95"], None, "sigma", "n=%d vs %d" % (sat["mib_sigma"]["n_a"], sat["mib_sigma"]["n_b"])),
        _row("satellites", "sib1_fraction", la, sat["sib1_fraction"]["rate_a"], sat["sib1_fraction"]["ci_a"], lb, sat["sib1_fraction"]["rate_b"], sat["sib1_fraction"]["ci_b"], sat["sib1_fraction"]["delta"], sat["sib1_fraction"]["ci95"], sat["sib1_fraction"]["p_value"], "fraction", "%d/%d vs %d/%d" % (sat["sib1_fraction"]["ok_a"], sat["sib1_fraction"]["total_a"], sat["sib1_fraction"]["ok_b"], sat["sib1_fraction"]["total_b"])),
    ]
    rows.append(_row("satellites", "note", la, None, None, lb, None, None, None, None, None, "text", sat["note"]))
    for bk, bd in report["bands"].items():
        rows.append(_row("band:" + bk, "floor_db", la, bd["floor_db"]["median_a"], None, lb, bd["floor_db"]["median_b"], None, bd["floor_db"]["delta"], bd["floor_db"]["ci95"], None, "dB", "n=%d/%d" % (bd["n_a"], bd["n_b"])))
        if bd["external_excess_db"]["n_a"] or bd["external_excess_db"]["n_b"]:
            rows.append(_row("band:" + bk, "external_excess_db", la, bd["external_excess_db"]["median_a"], None, lb, bd["external_excess_db"]["median_b"], None, bd["external_excess_db"]["delta"], bd["external_excess_db"]["ci95"], None, "dB", ""))
        if "sxm_carrier_excess_db" in bd:
            sx = bd["sxm_carrier_excess_db"]
            rows.append(_row("band:" + bk, "sxm_carrier_excess_db", la, sx["median_a"], None, lb, sx["median_b"], None, sx["delta"], sx["ci95"], None, "dB", ""))
    ble = report["ble"]
    rows.append(_row("ble", "crc_ok_per_look", la, ble["median_a"], None, lb, ble["median_b"], None, ble["delta"], ble["ci95"], None, "packets", "n=%d/%d" % (ble["n_a"], ble["n_b"])))
    for w in report["warnings"]:
        rows.append(_row("warning", "confound", la, None, None, lb, None, None, None, None, None, "text", w))
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_COLS)
    w.writerows([survey.cell(c) for c in r] for r in rows)
    return out.getvalue()


def _f(v, d=2, s=False):
    return "n/a" if v is None else (("%+." + str(d) + "f") if s else ("%." + str(d) + "f")) % v


def _fci(ci, d=2, s=False):
    return "n/a" if ci is None else "[%s, %s]" % (_f(ci[0], d, s), _f(ci[1], d, s))


def _fpct(v):
    return "n/a" if v is None else "%.1f%%" % (100.0 * v)


def _fpct_ci(ci, s=False):
    return "n/a" if ci is None else "[%s, %s]%%" % (_f(100 * ci[0], 1, s), _f(100 * ci[1], 1, s))


def render_text(report):
    ra, rb = report["runs"]["a"], report["runs"]["b"]
    la, lb = ra["label"], rb["label"]
    t, sat = report["towers"], report["satellites"]
    tag = " [DEMO - synthetic signals]" if report["mode"] == "demo" else ""
    L = ["Experiment Comparison: %s (A) vs %s (B)%s" % (la, lb, tag), "Verdict: %s" % report["verdict"], "  %s" % report["verdict_reason"]]
    if report["warnings"]:
        L.append("\nWarnings:")
        L.extend("  - %s" % w for w in report["warnings"])
    sp = lambda r: ("%s to %s" % (r["span_utc"][0], r["span_utc"][1])) if r["span_utc"][0] else "n/a"
    L += [
        "\nRun overview:",
        "  %-18s %-38s %s" % ("Metric", la, lb),
        "  %-18s %-38s %s" % ("UTC span (10-min)", sp(ra), sp(rb)),
        "  %-18s %-38s %s" % ("Active duration", "%.2f h" % ra["active_hours"], "%.2f h" % rb["active_hours"]),
        "  %-18s %-38s %s" % ("Satellite dwells", ra["dwells"], rb["dwells"]),
        "  %-18s %-38s %s" % ("Sat freqs (MHz)", ", ".join("%g" % f for f in ra["sat_freqs_mhz"]) or "n/a", ", ".join("%g" % f for f in rb["sat_freqs_mhz"]) or "n/a"),
        "  %-18s %-38s %s" % ("Median die temp", ("%s C" % ra["median_die_temp_c"]) if ra["median_die_temp_c"] is not None else "n/a", ("%s C" % rb["median_die_temp_c"]) if rb["median_die_temp_c"] is not None else "n/a"),
        "  %-18s %-38s %s" % ("Thermal pauses", ra["thermal_pauses"], rb["thermal_pauses"]),
        "  %-18s %-38s %s" % ("Clock calibrated", "yes" if ra["clock_calibrated"] else "no" if ra["clock_calibrated"] is False else "n/a", "yes" if rb["clock_calibrated"] else "no" if rb["clock_calibrated"] is False else "n/a"),
        "\nPaired fixed cellular masts (terrestrial, independent of orbits):",
        "  Cells heard: %d (%s) vs %d (%s) | Compared: %d %scells on %d masts (improved %d, worsened %d, tied %d; sign test p=%s)" % (t["distinct_a"], la, t["distinct_b"], lb, t["n_paired"], t["tech"] + " " if t["tech"] else "", t["n_masts"], t["improved"], t["worsened"], t["tied"], _f(t["sign_test_p"], 4)),
        "  Median SNR of these cells: %s dB -> %s dB | Median change per mast (B - A): %s dB  95%% CI %s" % (_f(t["median_a_db"]), _f(t["median_b_db"]), _f(t["delta_db"], 2, True), _fci(t["ci95_db"], 2, True)),
    ]
    hr, pr, dr, ms, sf = sat["hit_rate"], sat["passes_per_hour"], sat["detections_per_hour"], sat["mib_sigma"], sat["sib1_fraction"]
    L += [
        "\nSatellite reception (descriptive):",
        "  %s" % sat["note"],
        "  Hit rate:       %s %s (%d/%d) vs %s %s (%d/%d) | Delta %s pp %s  p=%s" % (_fpct(hr["rate_a"]), _fpct_ci(hr["ci_a"]), hr["hits_a"], hr["dwells_a"], _fpct(hr["rate_b"]), _fpct_ci(hr["ci_b"]), hr["hits_b"], hr["dwells_b"], _f(None if hr["delta"] is None else 100 * hr["delta"], 1, True), _fpct_ci(hr["ci95"], True), _f(hr["p_value"], 4)),
        "  Passes / hour:  %s %s (%d) vs %s %s (%d) | Ratio B/A %sx %sx" % (_f(pr["rate_a"]), _fci(pr["ci_a"]), pr["count_a"], _f(pr["rate_b"]), _fci(pr["ci_b"]), pr["count_b"], _f(pr["ratio"]), _fci(pr["ci_ratio"])),
        "  Detects / hour: %s %s (%d) vs %s %s (%d) | Ratio B/A %sx %sx" % (_f(dr["rate_a"]), _fci(dr["ci_a"]), dr["count_a"], _f(dr["rate_b"]), _fci(dr["ci_b"]), dr["count_b"], _f(dr["ratio"]), _fci(dr["ci_ratio"])),
        "  MIB sigma:      med %s (IQR %s, mean %s, n=%d) vs med %s (IQR %s, mean %s, n=%d) | Delta %s %s" % (_f(ms["median_a"], 1), _f(ms["iqr_a"], 1), _f(ms["mean_a"], 1), ms["n_a"], _f(ms["median_b"], 1), _f(ms["iqr_b"], 1), _f(ms["mean_b"], 1), ms["n_b"], _f(ms["delta"], 1, True), _fci(ms["ci95"], 1, True)),
        "  SIB1 fraction:  %s %s (%d/%d) vs %s %s (%d/%d) | Delta %s pp %s  p=%s" % (_fpct(sf["rate_a"]), _fpct_ci(sf["ci_a"]), sf["ok_a"], sf["total_a"], _fpct(sf["rate_b"]), _fpct_ci(sf["ci_b"]), sf["ok_b"], sf["total_b"], _f(None if sf["delta"] is None else 100 * sf["delta"], 1, True), _fpct_ci(sf["ci95"], True), _f(sf["p_value"], 4)),
    ]
    if report["bands"]:
        L.append("\nPer-band spectrum:")
        for bk, bd in report["bands"].items():
            fl, ex = bd["floor_db"], bd["external_excess_db"]
            line = "  %-11s n=%d/%d | floor %s -> %s (%s dB %s)" % (bk, bd["n_a"], bd["n_b"], _f(fl["median_a"], 1), _f(fl["median_b"], 1), _f(fl["delta"], 2, True), _fci(fl["ci95"], 2, True))
            if ex["n_a"] or ex["n_b"]:
                line += " | ext %s -> %s (%s dB %s)" % (_f(ex["median_a"], 1), _f(ex["median_b"], 1), _f(ex["delta"], 2, True), _fci(ex["ci95"], 2, True))
            line += " | clip %.1f%% vs %.1f%%" % (100 * bd["clipped_frac_a"], 100 * bd["clipped_frac_b"])
            if "sxm_carrier_excess_db" in bd:
                sx = bd["sxm_carrier_excess_db"]
                line += " | SXM carrier %s -> %s (%s dB %s)" % (_f(sx["median_a"]), _f(sx["median_b"]), _f(sx["delta"], 2, True), _fci(sx["ci95"], 2, True))
            L.append(line)
    ble = report["ble"]
    L.append("\nBluetooth LE (crc_ok/look): %s (n=%d) vs %s (n=%d) | Delta %s %s" % (_f(ble["median_a"], 1), ble["n_a"], _f(ble["median_b"], 1), ble["n_b"], _f(ble["delta"], 1, True), _fci(ble["ci95"], 1, True)))
    L.append("\nPrivacy-safe summary (no coordinates, cell identities, clock error, frequency shift, or exact timestamps; deterministic bootstrap B=%d seed=%d)." % (BOOT_ITERS, BOOT_SEED))
    return "\n".join(L) + "\n"


def render_markdown(report):
    ra, rb = report["runs"]["a"], report["runs"]["b"]
    la, lb = ra["label"].replace("|", "/"), rb["label"].replace("|", "/")
    t, sat = report["towers"], report["satellites"]
    hr, dr, ms, sf = sat["hit_rate"], sat["detections_per_hour"], sat["mib_sigma"], sat["sib1_fraction"]
    L = [
        "# Experiment Comparison: %s vs %s" % (la, lb),
        "",
        "**Verdict:** `%s` (%s)" % (report["verdict"], report["verdict_reason"]),
        "",
    ]
    if report["warnings"]:
        L.append("## Warnings")
        L.extend("- %s" % w for w in report["warnings"])
        L.append("")
    L += [
        "| Metric | %s | %s | Delta / Ratio (95%% CI) |" % (la, lb),
        "|---|---:|---:|---:|",
        "| Active hours (dwells) | %.2f h (%d) | %.2f h (%d) | %+d dwells |" % (ra["active_hours"], ra["dwells"], rb["active_hours"], rb["dwells"], rb["dwells"] - ra["dwells"]),
        "| Terrestrial SNR (%d masts, %d cells%s) | %s dB | %s dB | %s dB %s (sign test p=%s) |" % (t["n_masts"], t["n_paired"], ", " + t["tech"] if t["tech"] else "", _f(t["median_a_db"]), _f(t["median_b_db"]), _f(t["delta_db"], 2, True), _fci(t["ci95_db"], 2, True), _f(t["sign_test_p"], 4)),
        "| Satellite hit rate | %s | %s | %s pp %s (p=%s) |" % (_fpct(hr["rate_a"]), _fpct(hr["rate_b"]), _f(None if hr["delta"] is None else 100 * hr["delta"], 1, True), _fpct_ci(hr["ci95"], True), _f(hr["p_value"], 4)),
        "| Detections / hour | %s | %s | %sx %sx |" % (_f(dr["rate_a"]), _f(dr["rate_b"]), _f(dr["ratio"]), _fci(dr["ci_ratio"])),
        "| MIB sigma (median) | %s | %s | %s %s |" % (_f(ms["median_a"], 1), _f(ms["median_b"], 1), _f(ms["delta"], 1, True), _fci(ms["ci95"], 1, True)),
        "| SIB1 decode fraction | %s | %s | %s pp %s |" % (_fpct(sf["rate_a"]), _fpct(sf["rate_b"]), _f(None if sf["delta"] is None else 100 * sf["delta"], 1, True), _fpct_ci(sf["ci95"], True)),
        "",
        sat["note"],
        "",
        "*Privacy-safe summary: no coordinates, cell IDs, clock ppm, Doppler, or exact timestamps.*",
    ]
    return "\n".join(L) + "\n"
