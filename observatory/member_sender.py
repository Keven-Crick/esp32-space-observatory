# Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
"""Opt-in native receiver sender for the ListenToSpace member network (candidate only)."""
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
import threading
import time

HOST = 'listentospace.com'
REPORT = '/api/v1/report'
SLOT = 600
AUDIT_AGE = 120
STATUS = {204: 'accepted for public sharing', 409: 'already accepted this window',
          401: 'credential expired or not enrolled', 404: 'network intake unavailable',
          400: 'summary rejected', 415: 'summary rejected', 429: 'rate limited',
          503: 'network intake unavailable'}


def credential(path):
    """An externally provisioned credential; don't follow symlinks or read shared files."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('unsafe credential permissions')
        raw = f.read(66)
    if not re.fullmatch(rb'[0-9a-f]{64}\n?', raw):
        raise ValueError('invalid credential format')
    return raw.rstrip(b'\n').decode('ascii')


def submit(body, bearer, path=REPORT):
    # No redirect handler, response body handling, proxy discovery or environmental URL.
    # PROTOCOL_TLS_CLIENT verifies the peer and hostname; do not consult SSLKEYLOGFILE.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    conn = http.client.HTTPSConnection(HOST, 443, timeout=9, context=context)
    try:
        conn.request('POST', path, body=body, headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer ' + bearer, 'Accept': 'application/json'})
        with conn.getresponse() as answer:
            return answer.status
    finally:
        conn.close()


def _create_private(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as out:
        out.write(value + '\n'); out.flush(); os.fsync(out.fileno())


def auto_directory(*, create=True):
    d = Path.home() / '.config' / 'listentospace' / 'station'
    if create:
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = d.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('station credential directory must be private')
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
        if code != 409 or _credential_pair(d) != (proof, report):
            raise ValueError('automatic station enrollment unavailable or revoked')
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
        raise ValueError('automatic station enrollment unavailable or revoked')
    if _credential_pair(d) != (proof, report):
        raise ValueError('station no longer opted in')
    _overwrite_key(d / 'report.key', report, candidate)
    pending.unlink(missing_ok=True)


def _overwrite_key(path, previous, replacement):
    # Open only the existing inode: never restore an unlinked opt-in pathname.
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077
                or not os.path.samestat(st, path.lstat())
                or os.read(fd, 66) not in (previous.encode('ascii'), (previous + '\n').encode('ascii'))):
            raise ValueError('station credential changed')
        data = (replacement + '\n').encode('ascii')
        if os.pwrite(fd, data, 0) != len(data):
            raise OSError('short credential write')
        os.ftruncate(fd, len(data)); os.fsync(fd)
    finally:
        os.close(fd)


def open_enrollment(d):
    # Bootstrap is only reached for a freshly explicit CLI opt-in, never in the background.
    for f in (d / 'join.key', d / 'report.key'):
        try:
            _create_private(f, secrets.token_hex(32))
        except FileExistsError:
            pass
    renew_enrollment(d)
    return d / 'report.key'


def withdraw_public():
    # Withdrawal never enrolls or renews a credential.
    d = auto_directory(create=False)
    return submit(b'{"v":4,"visibility":"withdraw"}', credential(d / 'report.key'))


def utc_epoch(value):
    d = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('naive timestamp')
    return d.timestamp()


class Sender:
    def __init__(self, token_path, grid, stop, catalog, look):
        if grid is not None and not re.fullmatch(r'[A-R]{2}[0-9]{2}', grid):
            raise ValueError('use a four-character coarse Maidenhead grid')
        self.path = Path(token_path).expanduser()
        self.grid, self.stop, self.catalog, self.look = grid, stop, catalog, look
        self.lock = threading.Lock()
        self.health, self.audit_at, self.chip = 'offline', 0., None
        self.windows = {}
        self.status, self.accepted_slot = 'waiting for live audited scans', None
        self.first_full = int(time.time()) // SLOT + 1
        self.enabled_file = False
        threading.Thread(target=self.run, name='listentospace-member', daemon=True).start()

    def read_status(self):
        with self.lock:
            return {'sharing': self.enabled_file, 'visibility': 'public', 'state': self.status,
                    'last_privately_accepted_utc_slot': self.accepted_slot}

    def observe(self, r):
        # Only connect this listener to the live Receiver emitter, never Store/replay/add-ons.
        k = r.get('type')
        if k not in ('health', 'sat_dwell', 'sat_detection'):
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
                audit = r.get('tx_audit')
                if (isinstance(audit, dict) and audit.get('rx_only') is True
                        and type(audit.get('after_boot_blocked')) is int and audit['after_boot_blocked'] == 0):
                    if self.health == 'idle':
                        self.audit_at = ts  # full receive round ended with a fresh board audit
                return
            slot = int(ts) // SLOT
            if not self.enabled_file or slot < self.first_full or self.chip != 'esp32c6' or self.health != 'receiving':
                return
            w = self.windows.setdefault(slot, [0, 0, {}])
            if k == 'sat_dwell':
                w[0] = min(1000, w[0] + 1)
            else:
                w[1] = min(1000, w[1] + 1)
                sib = r.get('sib1')
                n = sib.get('enb_id') if isinstance(sib, dict) else None
                # receiver.block only emits a complete zero-padded parsed SIB1 behind CRC-24A;
                # the DCI corroboration is a separate positive flag. Never retain its raw hex.
                if type(n) is int and n > 0 and sib.get('dci_1a_confirmed') is True and len(w[2]) < 64:
                    w[2][n] = ts

    def ids(self, candidates):
        if not candidates:
            return []
        matches = {n: [] for n in candidates}
        counts = {}
        for c in self.catalog():
            if c.gid != 'd2c':
                continue
            counts[c.norad] = counts.get(c.norad, 0) + 1
            if c.name.startswith('STARLINK-') and c.name[9:].isdigit():
                n = int(c.name[9:]); group = matches.get(n)
                if group is not None and c.name == f'STARLINK-{n}':
                    group.append(c)
        allowed = set()
        for n, options in matches.items():
            if len(options) != 1:
                continue
            c = options[0]; stamp = candidates[n]
            if (type(c.norad) is not int or not 10000 <= c.norad <= 99999 or counts[c.norad] != 1
                    or not -14400 <= stamp - c.sat.epoch <= 259200):
                continue
            el, *_ = self.look(c.sat, stamp)
            if math.isfinite(el) and el > 0:
                allowed.add(c.norad)
        return sorted(allowed)[:8]

    def run(self):
        attempted = None
        renew_after = 0
        while not self.stop.wait(5):
            now = time.time(); current = int(now) // SLOT
            try:
                bearer = credential(self.path)
            except (OSError, ValueError):
                with self.lock:
                    self.enabled_file = False
                    self.windows.clear()
                    self.status = 'sharing off or credential file unavailable'
                continue
            with self.lock:
                if not self.enabled_file:
                    self.first_full = current + 1
                    self.enabled_file = True
                self.windows = {s: data for s, data in self.windows.items() if current - 1 <= s <= current}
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
                    self.status = 'sharing active; no audited scans in the closed window'
                    continue
                looks, detections, candidates = v[0], v[1], dict(v[2]); attempted = obs
            try:
                ids = self.ids(candidates)[:detections]
            except (AttributeError, OSError, ValueError, OverflowError):
                ids = []  # measured scan counts are separate even without verified attribution
            report = {'v': 4, 'visibility': 'public', 'rx_only': True, 'slot': obs, 'dwells': looks, 'detections': detections, 'catalog_ids': ids}
            if self.grid is not None:
                report['grid'] = self.grid
            # Recheck operator consent and board status immediately before the one submission.
            try:
                bearer = credential(self.path)
                with self.lock:
                    latest = time.time()
                    if (self.stop.is_set() or self.health not in ('idle', 'receiving')
                            or not 0 <= latest - self.audit_at <= AUDIT_AGE or obs not in self.windows
                            or int(latest) // SLOT != current or latest - current * SLOT >= 300):
                        continue
                fresh = {n: stamp for n, stamp in candidates.items() if 0 <= latest - stamp < 120}
                try:
                    recent = sorted(set(self.ids(fresh)).intersection(ids))
                except (AttributeError, OSError, ValueError, OverflowError):
                    recent = []
                report['recent_catalog_ids'] = recent
                code = submit(json.dumps(report, separators=(',', ':'), allow_nan=False).encode(), bearer)
            except (OSError, ValueError, http.client.HTTPException):
                code = 503
            finally:
                bearer = None
            renewed = False
            if code == 401 and time.time() >= renew_after and self.path.is_file():
                # Credential validity is bounded. Renew a still-opted-in, non-revoked identity
                # for the next window, not a replay of this submitted window.
                renew_after = time.time() + 86400
                try:
                    renew_enrollment(self.path.parent)
                    renewed = True
                except (OSError, ValueError, http.client.HTTPException):
                    pass
            with self.lock:
                self.status = 'credential renewed; waiting for next window' if renewed else STATUS.get(code, 'network intake unavailable')
                if code == 204:
                    self.accepted_slot = obs
