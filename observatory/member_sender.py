# Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
"""Public, opt-in sharing with ListenToSpace.com: one small report every 10 minutes, only with --share-listentospace-public or SHARE_LISTENTOSPACE_PUBLIC=1. What is in it: docs/JOIN_LISTENTOSPACE.md
With --preview-listentospace-public every report is shown instead of sent."""
import datetime
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import sys
import statistics
import threading
import time

import attribution
from gnss_pipe import GNSS

HOST, COINCIDENCES = 'listentospace.com', '/api/v1/coincidences.json'
REPORT = '/api/v1/report'
SLOT = 600
AUDIT_AGE = 120
BLOCK = 24  # windows, 4 h of UTC
NEAR = {'1805-1880', '1930-1990', '2110-2170', '2110-2180'}  # cellular bands beside the satellite frequency: same antenna, same switch
CHIPS = ('esp32c6', 'esp32s3')  # the two whose firmware images are audited, SECURITY.md
SIRIUSXM, CARRIER_DB = (2330, 2335, 2342), 0.6  # the satellite carriers, SDARS in decoders/bands.py, in whole MHz; how many dB over the quiet edges one of them needs, here and on the local page
GNSS_TAIL = 4 << 20  # bytes at the end of gnss.jsonl, several times the 15 minutes that can matter
ORIGIN = {'gnss': 'from the GPS module, not from the radio of the ESP32', 'siriusxm': 'carrier energy on SiriusXM satellite frequencies (not decoded)'}
STATUS = {204: 'accepted for public sharing', 409: 'already accepted this window',
          401: 'credential expired or not enrolled', 404: 'network intake unavailable',
          400: 'summary rejected', 415: 'summary rejected', 429: 'rate limited',
          503: 'network intake unavailable'}
FAILURES = (OSError, ValueError, RuntimeError, http.client.HTTPException)


def window(slot):
    """when a ten-minute window begins, UTC"""
    return time.strftime('%H:%M', time.gmtime(slot * SLOT))


def reason(e):
    """Why enrolling or withdrawing failed, in words that can be posted in an issue: never a key, a path of this computer, or anything that the server wrote."""
    if isinstance(e, ssl.SSLError):  # an OSError as well, so it comes first
        return 'TLS: ' + ', '.join(filter(None, (getattr(e, 'reason', None) or type(e).__name__, getattr(e, 'verify_message', None))))
    if isinstance(e, OSError):
        what = e.strerror or ('timed out' if isinstance(e, TimeoutError) else type(e).__name__)
        return what if e.filename is None else 'station key folder: ' + what
    if isinstance(e, http.client.HTTPException):
        return 'no valid HTTP answer: ' + type(e).__name__
    return str(e)  # the messages of this file, and that there is no home directory


_REPARSE_POINT = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x0400)


def _is_reparse(info):
    return bool(getattr(info, 'st_file_attributes', 0) & _REPARSE_POINT)


def _check_not_link(path, err):
    """On Windows, O_NOFOLLOW is absent; refuse symlinks, NTFS junctions and reparse points explicitly."""
    p = Path(path)
    if os.path.islink(p):
        raise ValueError(err)
    try:
        li = os.lstat(p)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(li.st_mode) or _is_reparse(li):
        raise ValueError(err)
    return li


def _private(info, kind):
    """Owner-only check; Windows has no getuid and reports mode 0o777, so only the type is checked there
    (the credential lives under the user profile, whose NTFS ACLs are the protection, and symlinks/reparse points are refused)."""
    if not kind(info.st_mode): return False
    if sys.platform == 'win32': return not _is_reparse(info)
    return info.st_uid == os.getuid() and not info.st_mode & 0o077


def credential(path):
    """An externally provisioned credential; don't follow symlinks or read shared files."""
    p = Path(path)
    if sys.platform == 'win32':
        linfo = _check_not_link(p, 'unsafe credential permissions')
        if linfo is not None and not stat.S_ISREG(linfo.st_mode):
            raise ValueError('unsafe credential permissions')
    fd = os.open(p, os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(f.fileno())
        if not _private(info, stat.S_ISREG):
            raise ValueError('unsafe credential permissions')
        if sys.platform == 'win32':
            li = p.lstat()
            if os.path.islink(p) or stat.S_ISLNK(li.st_mode) or _is_reparse(li) or not os.path.samestat(info, li):
                raise ValueError('unsafe credential permissions')
        raw = f.read(67)
    if not re.fullmatch(rb'[0-9a-f]{64}\r?\n?', raw):
        raise ValueError('invalid credential format')
    return raw.rstrip(b'\r\n').decode('ascii')


def connect():
    # No redirect handler, proxy discovery or environmental URL.
    # PROTOCOL_TLS_CLIENT verifies the peer and hostname; do not consult SSLKEYLOGFILE.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    return http.client.HTTPSConnection(HOST, 443, timeout=9, context=context)


def coincidences():
    """what the site shows everybody about satellites that several stations reported in the same ten minutes. Asked without a key, and nothing about this station is in the question"""
    conn = connect()
    try:
        conn.request('GET', COINCIDENCES, headers={'Accept': 'application/json'})
        with conn.getresponse() as answer:
            return json.loads(answer.read(1 << 18)) if answer.status == 200 else {}
    finally:
        conn.close()


def agreeing(answer, reports, listed):
    """{catalogue number: [how many other stations, slot]} of the craft that this station reported and others, too, in the same ten minutes. answer: from coincidences(), which names the stations with a cell.
    reports: slot -> catalogue numbers that this station reported. listed: whether it has a cell itself, and so is one of those in the answer"""
    if not answer.get('sample_window'):
        return {}
    slot = int(utc_epoch(answer['sample_window'])) // SLOT - 1
    return {c['catalog_id']: [len(c['stations']) - listed, slot] for c in answer['coincidences'] if c['catalog_id'] in reports.get(slot, ()) and len(c['stations']) > listed}


def submit(body, bearer, path=REPORT):
    conn = connect()
    try:
        conn.request('POST', path, body=body, headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer ' + bearer, 'Accept': 'application/json'})
        with conn.getresponse() as answer:
            return answer.status
    finally:
        conn.close()


def _create_private(path, value):
    p = Path(path)
    if sys.platform == 'win32':
        _check_not_link(p, 'unsafe credential permissions')
        _check_not_link(p.parent, 'station credential directory must be private (mode 0700)')
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'wb') as out:   # binary: text mode would write CRLF on Windows
        out.write(value.encode('ascii') + b'\n'); out.flush(); os.fsync(out.fileno())


def _tighten(d):
    """Our own folder, but open to others (made by hand, or copied): 0700. Changes the opened folder and follows no link. What it cannot mend, auto_directory refuses."""
    if sys.platform == 'win32': return   # no O_DIRECTORY/fchmod/mode bits; profile ACLs apply
    try:
        fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return
    try:
        st = os.fstat(fd)
        if st.st_uid == os.getuid() and st.st_mode & 0o077 and os.path.samestat(st, d.lstat()):
            os.fchmod(fd, 0o700)
    except OSError:
        pass
    finally:
        os.close(fd)


def auto_directory(*, create=True):
    home = Path.home()
    d = home / '.config' / 'listentospace' / 'station'
    err = 'station credential directory must be private (mode 0700)'
    if sys.platform == 'win32':
        for part in (home / '.config', home / '.config' / 'listentospace', d):
            _check_not_link(part, err)
    if create:
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
        _tighten(d)
    info = d.lstat()
    if sys.platform == 'win32' and (os.path.islink(d) or stat.S_ISLNK(info.st_mode) or _is_reparse(info)):
        raise ValueError(err)
    if not _private(info, stat.S_ISDIR):
        raise ValueError(err)
    return d


def _register(proof, report):
    body = json.dumps({'v': 1, 'consent': True,
                       'report_digest': hashlib.sha256(bytes.fromhex(report)).hexdigest()},separators=(',', ':')).encode()
    return submit(body, proof, '/api/v1/enroll')


def _credential_pair(d):
    return credential(d / 'join.key'), credential(d / 'report.key')


def renew_enrollment(d):
    """Renew only a still-present pair; use one recoverable pending report key."""
    proof, report = _credential_pair(d)
    pending = d / 'report.pending'
    try:
        candidate = credential(pending)
    except FileNotFoundError:
        code = _register(proof, report)
        if code == 204:
            return
        if code != 409:
            raise ValueError(f'ListenToSpace enrollment returned HTTP {code}')
        if _credential_pair(d) != (proof, report):
            raise ValueError('station no longer opted in')
        try:
            _create_private(pending, secrets.token_hex(32))
        except FileExistsError:
            pass
        candidate = credential(pending)
    if _credential_pair(d) != (proof, report):
        raise ValueError('station no longer opted in')
    code = _register(proof, candidate)
    if code == 409:
        # This pending verifier is definitively unusable. Retain the one pending
        # pathname and advance it once, and only while the original pair exists.
        if _credential_pair(d) != (proof, report):
            raise ValueError('station no longer opted in')
        fresh = secrets.token_hex(32)
        _overwrite_key(pending, candidate, fresh)
        candidate = fresh
        if _credential_pair(d) != (proof, report):
            raise ValueError('station no longer opted in')
        code = _register(proof, candidate)
    if code != 204:
        raise ValueError(f'ListenToSpace enrollment returned HTTP {code}')
    if _credential_pair(d) != (proof, report):
        raise ValueError('station no longer opted in')
    _overwrite_key(d / 'report.key', report, candidate)
    pending.unlink(missing_ok=True)


def _overwrite_key(path, previous, replacement):
    # Open only the existing inode: never restore an unlinked opt-in pathname.
    p = Path(path)
    if sys.platform == 'win32':
        linfo = _check_not_link(p, 'unsafe credential permissions')
        if linfo is not None and not stat.S_ISREG(linfo.st_mode):
            raise ValueError('unsafe credential permissions')
    fd = os.open(p, os.O_RDWR | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    try:
        st = os.fstat(fd)
        li = p.lstat()
        prev_b = previous.encode('ascii')
        if (not _private(st, stat.S_ISREG)
                or (sys.platform == 'win32' and (os.path.islink(p) or stat.S_ISLNK(li.st_mode) or _is_reparse(li)))
                or not os.path.samestat(st, li)
                or os.read(fd, 67) not in (prev_b, prev_b + b'\n', prev_b + b'\r\n')):
            raise ValueError('station credential changed')
        data = (replacement + '\n').encode('ascii')
        if hasattr(os, 'pwrite'):
            written = os.pwrite(fd, data, 0)
        else:
            os.lseek(fd, 0, os.SEEK_SET)   # os.pwrite does not exist on Windows
            written = os.write(fd, data)
        if written != len(data):
            raise OSError('short credential write')
        os.ftruncate(fd, len(data)); os.fsync(fd)
    finally:
        os.close(fd)


def open_enrollment(d):
    """-> the key for reports, and why ListenToSpace has not taken it yet (None: it has). Raises if something is wrong with the keys on this computer."""
    # Bootstrap is only reached for an explicit opt-in, the option or .env, never in the background.
    for f in (d / 'join.key', d / 'report.key'):
        try:
            _create_private(f, secrets.token_hex(32))
        except FileExistsError:
            pass
    _credential_pair(d)
    try:
        renew_enrollment(d)
    except FAILURES as e:  # no network yet, a clock not set yet, a busy site: no reason to keep the receiver off. Sender enrolls when a report gets 401
        return d / 'report.key', reason(e)
    return d / 'report.key', None


def withdraw_public():
    """Take back all that is public of this station, its card and its history. The history outlives the report key, which ends 30 days after its last renewal: only a key that the site no longer takes is renewed first."""
    d, order = auto_directory(create=False), b'{"v":4,"visibility":"withdraw"}'
    code = submit(order, credential(d / 'report.key'))
    if code == 401:
        renew_enrollment(d)
        code = submit(order, credential(d / 'report.key'))
    return code


def grid_centre(g):
    return (ord(g[1]) - 65) * 10 + int(g[3]) - 89.5, (ord(g[0]) - 65) * 20 + int(g[2]) * 2 - 179.0


def grid_of(lat, lon):
    x, y = (lon + 180) % 360, min(lat + 90, 179.999)
    return '%c%c%d%d' % (65 + int(x // 20), 65 + int(y // 10), x % 20 // 2, y % 10)


def no_history(lat, lon, grid):
    """Why this station cannot be on the reception map, or ''. The map says that satellites were decoded in this cell, for a year, so the antenna has to be in it. The place is compared here and goes nowhere."""
    if grid is None:
        return 'it needs a cell, --share-coarse-grid or SHARE_COARSE_GRID'
    if not (lat or lon):
        return 'it needs LAT and LON in .env, without them no satellite gets its name'
    own = grid_of(lat, lon)
    return '' if own == grid else f'LAT and LON are in cell {own}, not in {grid}'


def snr_db(r, el):
    """Strength of one decode in dB with the distance taken out, as if the craft stood 360 km straight above, using cell-centre elevation el (never antenna elevation). mib_sigma alone is no measure:
    it has a ceiling of sqrt(480 * pbch), and pbch, the blocks that the schedule happened to catch, runs from about 10 to 300 at one and the same signal."""
    m2, top = r['mib_sigma'] ** 2, 480 * r['pbch']
    s = 6371 * math.sin(math.radians(el))
    return 10 * math.log10(min(m2, top) / max(top - m2, 0.01 * top)) + 20 * math.log10((math.sqrt(s * s + 2 * 6371 * 360 + 360 ** 2) - s) / 360)


def utc_epoch(value):
    d = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('naive timestamp')
    return d.timestamp()


def gnss_window(path, slot):
    """What a GPS module heard in one closed window -> the block of the report or None, and why there is none. path: gnss.jsonl, one line a second (docs/OPTIONAL_HARDWARE.md). A satellite counts if it had a signal in 60 different seconds,
    and so does a position. Of a line only h, valid, mode, used and prn are read, and only whole numbers within their limits get out of it, whatever else somebody's program writes there.
    GPS and BeiDou are always in the block. Another system is there only with a satellite: an empty list would say that none was heard, also of a module that cannot hear that system."""
    begin, last, seconds, fixed, heard = slot * SLOT, None, set(), {}, {name: {} for name, *_ in GNSS}
    whole = lambda v, low, high: type(v) is int and low <= v <= high  # neither true nor 3.0
    try:
        with open(path, 'rb') as f:  # one look at its end: what is appended meanwhile, or takes its place, does not matter
            f.seek(max(0, f.seek(0, os.SEEK_END) - GNSS_TAIL))
            lines = f.read(GNSS_TAIL).splitlines()
    except FileNotFoundError:
        return None, 'there is no gnss.jsonl in DATA_DIR, so no program writes down what the GPS module hears'
    except OSError as e:
        return None, 'gnss.jsonl cannot be read: ' + (e.strerror or type(e).__name__)
    for line in reversed(lines):
        try:
            q = json.loads(line)
            h, prn = q['h'], q['prn']
        except (ValueError, KeyError, TypeError, RecursionError):
            continue
        if type(h) not in (int, float) or not 0 < h < 1e11 or type(prn) is not dict:
            continue
        last = last or h
        if h < begin:
            break
        if h >= begin + SLOT:  # the window that runs already
            continue
        second = int(h)
        seconds.add(second)
        if whole(q.get('valid'), 1, 1) and whole(q.get('mode'), 2, 3) and whole(q.get('used'), 0, 64):
            fixed[second] = max(fixed.get(second, (0, 0)), (q['mode'], q['used']))
        for name, letters, highest, _ in GNSS:
            for n in (n for k in letters if type(prn.get(k)) is list for n in prn[k]):
                if whole(n, 1, highest):
                    heard[name].setdefault(n, set()).add(second)
    if len(seconds) < 300:
        return None, ('gnss.jsonl has no line of a GPS module' if last is None
                      else f'the last line of gnss.jsonl is from {time.strftime("%Y-%m-%d %H:%M", time.gmtime(last))} UTC' if last < begin
                      else f'gnss.jsonl has lines for only {len(seconds)} of the {SLOT} seconds, 300 are needed')
    fix = next((k for k in (3, 2) if sum(mode >= k for mode, _ in fixed.values()) >= 60), 0)  # a position in 3D is one in 2D as well
    used = statistics.median_low([n for mode, n in fixed.values() if mode >= fix]) if fix else 0
    named = {name: sorted(n for n, s in found.items() if len(s) >= 60) for name, found in heard.items()}
    return {'fix': fix, 'used': used, **{name: numbers for name, numbers in named.items() if numbers or name in ('gps', 'beidou')}}, ''


def sweep(r):
    """One sweep of 2320-2345 MHz -> {MHz: dB over the quiet edges} of the satellite carriers. None without the antenna switch as a control: then the board's own noise could pass for a carrier."""
    return {m: q['excess_db'] for q in r['carriers'] for m in SIRIUSXM if q['from_mhz'] <= m <= q['to_mhz'] and math.isfinite(q['excess_db'])} if r.get('control') else None


def proof(r):
    """One look for the modulation of these carriers, on a board without the switch (Receiver.sdars) -> those that it proved. Noise of the board does not have it."""
    return {m for q in r['carriers'] for m in SIRIUSXM if q['found'] is True and int(q['mhz']) == m}


def siriusxm_window(looks):
    """Carrier energy on SiriusXM satellite frequencies in one closed window (not decoded) -> the block of the report or None, and why there is none. looks: what sweep() and proof() gave.
    With a control the levels decide, and none found is an answer, too. Without one a carrier has to be proven, and no proof in a short look says nothing."""
    measured, looked = ([q for q in looks if type(q) is kind] for kind in (dict, set))
    if measured:
        levels = {m: [s[m] for s in measured if m in s] for m in SIRIUSXM}
        return [m for m in SIRIUSXM if levels[m] and statistics.median(levels[m]) >= CARRIER_DB], ''
    if proven := sorted(set().union(*looked)):
        return proven, ''
    return None, ('no carrier was proven in this window. That was a short look, so it does not mean that there is none' if looked
                  else 'this board has no antenna switch, and in this window it did not look for the modulation of the carriers. That needs NumPy' if looks
                  else 'no sweep of 2320-2345 MHz in this window. Only REGION=US has them')


def shown(body):
    """A report for its owner to read: exactly the bytes that would be sent, on a line of their own. Below it, where the parts come from that could be taken for more than they are."""
    return '. This would become public:\n' + body.decode() + ''.join(f'\n{k}: {v}' for k, v in ORIGIN.items() if k in json.loads(body))


class Sender:
    def __init__(self, token_path, grid, stop, centre=None, history=False, *, gnss=None, siriusxm=False, preview=False):
        # centre(norad, t): elevation of a craft seen from the centre of the published cell, never from the antenna
        # history: this station also agrees to daily totals of its cell on the reception map, for a year
        # gnss: the file gnss.jsonl, if this station also agrees to show the satellites that its GPS module hears. siriusxm: the same for carrier energy on those frequencies
        # preview: put every report together and show it. No key is read and nothing is sent, so token_path may be None
        if grid is not None and not re.fullmatch(r'[A-R]{2}[0-9]{2}', grid):
            raise ValueError('use a four-character coarse Maidenhead grid')
        self.path = None if preview else Path(token_path).expanduser()
        self.gnss, self.siriusxm, self.preview = gnss, siriusxm, preview
        self.grid, self.stop, self.centre, self.clock_ok = grid, stop, centre, False
        self.history = history and grid is not None
        self.lock = threading.Lock()
        self.health, self.audit_at, self.chip = 'offline', 0., None
        self.windows = {}  # slot -> [dwells, detections, {catalogue number: time}, looks at the SiriusXM band]
        self.blocks = {}  # only with a cell: 4 h block -> [windows, dwells, SIB1, strengths per band, antenna]
        self.sealed = 0  # first unsealed 4 h block; late emits for earlier blocks never mutate published numbers
        self.status, self.accepted_slot = 'waiting for live audited scans', None
        self.last = None  # the last report that was sent, or in a preview would have been: for the page of the owner
        self.reported, self.others = {}, {}  # slot -> catalogue numbers in the reports that were accepted; and what agreeing() says about them
        self.first_full = int(time.time()) // SLOT + 1
        self.enabled_file = False
        threading.Thread(target=self.run, name='listentospace-member', daemon=True).start()

    def read_status(self):
        with self.lock:
            last = {'last_report': self.last} if self.last else {}
            if self.preview:
                return {'sharing': False, 'visibility': 'public', 'state': 'preview, nothing is sent; ' + self.status.removeprefix('sharing active; '),
                        'last_accepted_utc_slot': None, **last}
            return {'sharing': self.enabled_file, 'visibility': 'public', 'state': self.status,
                    'last_accepted_utc_slot': self.accepted_slot, **last}

    def log(self, slot, text):
        print(time.strftime('%H:%M:%S', time.gmtime(time.time())), f'ListenToSpace public window {window(slot)}Z: {text}', flush=True)

    def key(self):
        """the key for reports, read anew each time: without the file nothing is sent. A preview has none"""
        return None if self.preview else credential(self.path)

    def send(self, body, bearer):
        """submit, and for the log why there was no answer. Only here is a preview different: it asks nobody, and goes on as if the report had been accepted, so that the next one is what the next report would be"""
        self.failure = None
        if self.preview:
            return 204
        try:
            return submit(body, bearer)
        except FAILURES as e:
            self.failure = reason(e)
            raise

    def observe(self, r):
        # Only connect this listener to the live Receiver emitter, never Store/replay/add-ons.
        k = r.get('type')
        if k not in ('health', 'sat_dwell', 'sat_detection', 'band', 'sdars'):
            return
        try:
            ts = utc_epoch(r['ts_utc'])
        except (KeyError, TypeError, ValueError, OverflowError):
            return
        now = time.time()
        if not 0 <= now - ts <= SLOT:
            return
        with self.lock:
            if k == 'health':
                self.health = r.get('state')
                if self.health not in ('receiving', 'idle'):
                    self.audit_at = 0.
                    self.windows.clear()
                    self.first_full = int(now) // SLOT + 1
                    self.status = 'receiver offline or paused'
                if 'chip' in r:
                    self.chip = r['chip']
                if 'clock' in r:
                    self.clock_ok = str(r['clock']).startswith(('measured', 'set by'))
                audit = r.get('tx_audit')
                if (isinstance(audit, dict) and audit.get('rx_only') is True
                        and type(audit.get('after_boot_blocked')) is int and audit['after_boot_blocked'] == 0):
                    if self.health == 'idle':
                        self.audit_at = ts  # full receive round ended with a fresh board audit
                return
            slot = int(ts) // SLOT
            if not self.enabled_file or slot < self.first_full or self.chip not in CHIPS or self.health not in ('receiving', 'idle'):  # idle: a look is told when it is decoded, and that can be after its round
                return
            own = None if self.grid is None or slot // BLOCK < self.sealed else self.blocks.setdefault(slot // BLOCK, [set(), 0, 0, ([], [], []), []])
            if k == 'sdars':
                if self.siriusxm:
                    self.windows.setdefault(slot, [0, 0, {}, []])[3].append(proof(r))
                return
            if k == 'band':
                ex = r.get('external_excess_db')
                if own and r.get('band') in NEAR and isinstance(ex, (int, float)) and not isinstance(ex, bool) and math.isfinite(ex):
                    own[4].append(ex)
                if self.siriusxm and r.get('band') == '2320-2345':
                    self.windows.setdefault(slot, [0, 0, {}, []])[3].append(sweep(r))
                return
            w = self.windows.setdefault(slot, [0, 0, {}, []])
            if k == 'sat_dwell':
                w[0] = min(1000, w[0] + 1)
                if own:
                    own[0].add(slot)
                    own[1] += 1
            else:
                w[1] = min(1000, w[1] + 1)
                sib, match = r.get('sib1') or {}, r.get('match') or {}
                if own:
                    own[2] += bool(sib)
                # A cell number is not a craft: only attribution.py's highest verdict leaves the station
                # (number, orbit at receive time, motion, and names here that agree with the sky).
                # The DCI corroboration is a separate positive flag. Nothing else of the record is kept.
                n = match.get('norad') if match.get('tier') == attribution.MOVING else None
                if type(n) is int and 10000 <= n <= 339999 and sib.get('dci_1a_confirmed') is True and len(w[2]) < 64:
                    w[2][n] = ts
                    if own and self.centre:
                        e = self.centre(n, ts)
                        ms_v, pb = r.get('mib_sigma'), r.get('pbch')
                        if (isinstance(e, (int, float)) and not isinstance(e, bool) and math.isfinite(e) and e >= 5
                                and isinstance(ms_v, (int, float)) and not isinstance(ms_v, bool) and math.isfinite(ms_v) and ms_v > 0
                                and isinstance(pb, int) and not isinstance(pb, bool) and pb > 0):
                            own[3][(e >= 20) + (e >= 45)].append(snr_db(r, e))

    def reception(self, obs):
        """How well this station receives, over the complete 4 h blocks of the last 24 h. A block counts with 12 of its 24 windows, a strength with 12 decodes.
        Nothing finer than a block may leave: from a strength every ten minutes, receivers in the neighbourhood could find this one."""
        last = (obs + 1) // BLOCK
        self.sealed = max(self.sealed, last)
        # After a gap the server gives the station a new label. No number that was public under the old one may follow it there.
        first = last - 6 if self.accepted_slot == obs - 1 else last
        self.blocks = {b: v for b, v in self.blocks.items() if b >= first}
        full = {b: v for b, v in self.blocks.items() if b < last and len(v[0]) >= 12}
        middle = lambda v, low, high: max(low, min(high, round(statistics.median(v)))) if len(v) >= 12 else None
        looks = sum(v[1] for v in full.values())
        return {'sib1_per_10_dwells': min(640, round(10 * sum(v[2] for v in full.values()) / looks)) if looks else None,
                'bands_db': [middle([x for v in full.values() for x in v[3][k]], -40, 40) for k in range(3)],
                'high_db': [middle(full[b][3][2], -40, 40) if b in full else None for b in range(last - 6, last)],
                'ant_db': middle([x for v in full.values() for x in v[4]], 0, 60), 'clock_ok': self.clock_ok}

    def extras(self, obs, sweeps):
        """-> the parts of a report that have a switch of their own, and for the log why one that is switched on is not there"""
        found = {}
        if self.gnss:
            found['gnss'] = gnss_window(self.gnss, obs)
        if self.siriusxm:
            found['siriusxm'] = siriusxm_window(sweeps)
        return {k: block for k, (block, _) in found.items()}, ''.join(f'; no {k}: {why}' for k, (_, why) in found.items() if why)

    def report(self, obs, looks, detections, candidates, latest, *, gnss=None, siriusxm=None):
        """All that leaves the station: counts, and catalogue numbers of craft (the latest 32). No cell number, Doppler, time or place; not even latest, the moment in which it is put together.
        With a cell also how well it receives (reception above); its elevations are those at the centre of the cell. With history also the consent to it, which adds no measurement.
        gnss and siriusxm come from extras above. Each is there or not: a report without one takes back what was public of it."""
        ids = sorted(sorted(candidates, key=candidates.get)[-min(32, detections):]) if detections else []
        r = {'v': 6, 'visibility': 'public', 'rx_only': True, 'slot': obs, 'dwells': looks, 'detections': detections, 'catalog_ids': ids}
        if self.grid is not None:
            r.update(grid=self.grid, **self.reception(obs), **({'history': True} if self.history else {}))
        return {**r, **{k: v for k, v in (('gnss', gnss), ('siriusxm', siriusxm)) if v is not None}}

    def run(self):
        attempted = None
        submit, due = self.send, int(time.time()) // SLOT + 2  # due: the slot in which the next window has to be sent
        renew_after = 0
        while not self.stop.wait(5):
            now = time.time(); current = int(now) // SLOT
            if current >= due and now - current * SLOT >= 300:  # too late for the last window. If it was not sent, say so: a headless station has nobody at its page
                due = current + 1
                if attempted != current - 1:
                    with self.lock:
                        why = self.status
                    self.log(current - 1, ('no preview: ' if self.preview else 'not sent: ') + why.removeprefix('sharing active; '))
                if self.reported.get(current - 1):  # by now the others have sent theirs. Once per window; a question that fails is not asked again
                    try:
                        self.others = {k: v for k, v in {**self.others, **agreeing(coincidences(), self.reported, self.grid is not None)}.items() if v[1] > current - 6}
                    except (*FAILURES, KeyError, TypeError):
                        pass
            try:
                self.key()
            except (OSError, ValueError):
                with self.lock:
                    self.enabled_file = False
                    self.windows.clear()
                    self.blocks.clear()
                    self.status = 'sharing off or credential file unavailable'
                continue
            with self.lock:
                if not self.enabled_file:
                    self.first_full = current + 1
                    self.enabled_file = True
                self.windows = {s: data for s, data in self.windows.items() if current - 1 <= s <= current}
                self.blocks = {b: v for b, v in self.blocks.items() if b >= current // BLOCK - 6}
                if self.health not in ('idle', 'receiving') or not 0 <= now - self.audit_at <= AUDIT_AGE:
                    self.status = 'receiver offline or waiting for a fresh audit'
                    continue
                obs = current - 1
                if now - current * SLOT >= 300 or attempted == obs or obs < self.first_full:
                    if attempted != obs:
                        self.status = 'sharing active; waiting for a complete live window'
                    continue
                v = self.windows.get(obs)
                if not v or not v[0]:
                    self.status = 'sharing active; no audited scans in the closed window' if self.chip in (None, *CHIPS) else 'only an ESP32-C6 or ESP32-S3 can share'
                    continue
                looks, detections, candidates, sweeps = v[0], v[1], dict(v[2]), list(v[3]); attempted = obs
            parts, missing = self.extras(obs, sweeps)
            self.failure = 'sharing off or credential file unavailable'  # unless the request is made
            # Recheck operator consent and board status immediately before the one submission.
            try:
                bearer = self.key()
                with self.lock:
                    latest = time.time()
                    if (self.stop.is_set() or self.health not in ('idle', 'receiving')
                            or not 0 <= latest - self.audit_at <= AUDIT_AGE or obs not in self.windows
                            or int(latest) // SLOT != current or latest - current * SLOT >= 300):
                        attempted = None
                        continue
                    body = json.dumps(self.report(obs, looks, detections, candidates, latest, **parts), separators=(',', ':'), allow_nan=False).encode()
                code = submit(body, bearer)
            except (OSError, ValueError, http.client.HTTPException):
                code = 503
            finally:
                bearer = None
            renewed = False
            if code == 401 and time.time() >= renew_after and self.path.is_file():
                # Credential validity is bounded. Renew a still-opted-in, non-revoked identity
                # for the next window, not a replay of this submitted window. If that fails, the next window tries again.
                try:
                    renew_enrollment(self.path.parent)
                    renewed, renew_after = True, time.time() + 86400
                except (OSError, ValueError, http.client.HTTPException):
                    pass
            with self.lock:
                said = 'credential renewed; waiting for next window' if renewed else STATUS.get(code, 'network intake unavailable')
                if code == 204:
                    self.accepted_slot = obs
                    if not self.preview:
                        self.reported = {s: ids for s, ids in {**self.reported, obs: json.loads(body)['catalog_ids']}.items() if s > obs - 6}
                result = 'not sent: ' + self.failure if self.failure else 'accepted (204)' if code == 204 else f'{said} ({code})'
                if not self.failure:
                    self.last = {'accepted': code == 204 and not self.preview, 'report': json.loads(body)}
                if self.preview and not self.failure:
                    said, result = 'the last report is in the terminal', 'preview, nothing was sent'
                self.status = said + missing
            self.log(obs, result + missing + (shown(body) if self.preview and not self.failure else ''))
