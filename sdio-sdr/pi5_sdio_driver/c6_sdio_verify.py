#!/usr/bin/env python3
"""c6_sdio_verify.py: judges and converts recordings of the ESP32-C6 radio (c6_sdio_read -o).

  check  FILE [--run RUN.json] [--min-rate MB_PER_S] [--min-seconds S]
         The same rules as c6_sdio_read, written a second time. A file has no clock, so the rate comes from the JSON line that c6_sdio_read printed (--run).
         Without --run the answer is "integrity only". Part S (link test) needs --run.
  export FILE BASE [--type cf32|ci8]
         BASE.sigmf-data and BASE.sigmf-meta. cf32 is in ADC steps, offset removed for 4-bit data; ci8 holds the raw codes. A file with a fault is refused.
  selftest --reader ./c6_sdio_read --frames DIR
         Positive controls and faults of every kind through BOTH programs. DIR holds the output of tests/sim_core.

Exit code 0 only for a clean pass. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, hashlib, json, os, struct, subprocess, sys, tempfile, threading, time, zlib
from datetime import datetime, timezone
import numpy as np

FRAME, HEAD, TAIL = 16384, 40, 24
HEAD_T = np.dtype([('magic', '<u4'), ('version', 'u1'), ('mode', 'u1'), ('gain', 'u1'), ('flags', 'u1'), ('seq', '<u4'), ('run', '<u4'), ('index', '<u8'), ('rate', '<u4'), ('khz', '<u4'),
                   ('dc_i', '<i2'), ('dc_q', '<i2'), ('step', '<u2'), ('reserved', '<u2')])
TAIL_T = np.dtype([(n, '<u4') for n in ('late_max', 'dropped', 'breaks', 'gain_bad', 'aborted', 'crc')])
FRAME_T = np.dtype([('h', HEAD_T), ('p', 'u1', FRAME - HEAD - TAIL), ('t', TAIL_T)])
assert HEAD_T.itemsize == HEAD and TAIL_T.itemsize == TAIL and FRAME_T.itemsize == FRAME
COUNTER, IQ4, IQ8 = 1, 2, 3
SAMPLES = {COUNTER: 4080, IQ4: 16320, IQ8: 8160}
MIN_RATE = {COUNTER: 4.0, IQ4: 1.98, IQ8: 3.96}

def faults(path):
    """Returns the frames and a dict fault -> count; an empty dict means a clean file."""
    size = os.path.getsize(path); bad = {}
    if size % FRAME: bad['truncated_frame'] = 1
    if size < FRAME: bad['no_frame'] = 1; return None, bad
    f = np.memmap(path, FRAME_T, 'r', shape=(size // FRAME,)); h, t = f['h'], f['t']
    def note(name, wrong):
        n = int(np.count_nonzero(wrong))
        if n: bad[name] = n
    note('bad_header', (h['magic'] != 0x31533643) | (h['version'] != 1) | (h['mode'] < 1) | (h['mode'] > 3))
    note('bad_crc', [zlib.crc32(f[k:k + 1].tobytes()[:-4]) != t['crc'][k] for k in range(len(f))])
    if 'bad_header' in bad: return f, bad
    n = SAMPLES[int(h['mode'][0])]
    note('run_changed', (h['run'][1:] != h['run'][:-1]) | (h['mode'][1:] != h['mode'][:-1]))
    note('seq_gap', h['seq'][1:] != (h['seq'][:-1].astype(np.uint64) + 1 & 0xffffffff))
    note('index_jump', h['index'][1:] != h['index'][:-1] + np.uint64(n))
    for name, field in (('dropped_on_chip', 'dropped'), ('ring_break', 'breaks'), ('gain_changed', 'gain_bad'), ('aborted', 'aborted')): note(name, t[field][1:] != t[field][:-1])
    if h['mode'][0] == COUNTER:
        note('counter_wrong', [(f['p'][k].view('<u4') != (np.arange(4080, dtype=np.uint64) + h['index'][k] & np.uint64(0xffffffff))).any() for k in range(len(f))])
    return f, bad

def check(a):
    f, bad = faults(a.file); out = {'file': os.path.basename(a.file), 'frames': 0 if f is None else len(f), 'faults': bad}
    mode = int(f['h']['mode'][0]) if f is not None and 'bad_header' not in bad else 0
    scope = 'integrity only'
    if a.run:
        scope = 'integrity, rate and duration'
        try:
            with open(a.run) as fh: r = json.loads(fh.read().strip().splitlines()[-1])
            need = a.min_rate if a.min_rate is not None else MIN_RATE[mode]
            out.update(payload_MB_per_s=r['payload_MB_per_s'], min_MB_per_s=need, seconds=r['seconds'])
            if r['verdict'] != 'PASS': bad['reader_did_not_pass'] = 1
            if r['frames'] != out['frames']: bad['reader_saw_other_frames'] = 1
            if not r['payload_MB_per_s'] >= need: bad['rate_too_low'] = 1
            if not r['seconds'] >= a.min_seconds: bad['too_short'] = 1
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e: bad['run_json_unusable'] = 1; out['why'] = repr(e)
    out['mode'] = {1: 'counter', 2: 'iq 4+4', 3: 'iq 8+8'}.get(mode); out['scope'] = scope; out['verdict'] = 'FAIL' if bad else 'PASS'
    print(json.dumps(out)); return 1 if bad else 0

def unpack(f):
    """Complex samples in ADC steps, and the raw codes."""
    h = f['h'][0]; p = f['p'].reshape(-1)
    if h['mode'] == IQ4: i, q = (p << 4).view('i1') >> 4, p.view('i1') >> 4
    elif h['mode'] == IQ8: w = p.view('i1').reshape(-1, 4); i, q = w[:, :2].reshape(-1), w[:, 2:].reshape(-1)
    else: raise SystemExit('counter data hold no samples')
    half = .5 if h['flags'] & 1 else 0.; s = float(h['step']) / 32
    z = np.empty(len(i), np.complex64); z.real = (i + half) * s; z.imag = (q + half) * s
    return z, np.stack([i, q], 1).astype(np.int8)

def export(a):
    f, bad = faults(a.file)
    if bad: print(json.dumps({'verdict': 'REFUSED', 'faults': bad})); return 1
    h = f['h'][0]; z, codes = unpack(f); data = (z if a.type == 'cf32' else codes).tobytes()
    end = datetime.fromtimestamp(os.path.getmtime(a.file), timezone.utc)
    meta = {'global': {'core:datatype': 'cf32_le' if a.type == 'cf32' else 'ci8', 'core:sample_rate': int(h['rate']), 'core:version': '1.0.0', 'core:sha512': hashlib.sha512(data).hexdigest(),
                       'core:author': 'c6_sdio_verify.py', 'core:hw': 'Seeed XIAO ESP32-C6, SDIO to Raspberry Pi 5', 'core:recorder': 'c6_sdio_sdr',
                       'core:description': f"gain index {h['gain']}, uncalibrated; {'units: ADC steps' if a.type == 'cf32' else 'raw codes'}; the filter only suppresses aliases, it does not flatten the band",
                       'core:extensions': [{'name': 'c6sdr', 'version': '1.0.0', 'optional': True}],
                       'c6sdr:gain_index': int(h['gain']), 'c6sdr:step_adc': float(h['step']) / 32, 'c6sdr:code_offset': .5 if h['flags'] & 1 else 0., 'c6sdr:removed_dc_adc': [h['dc_i'] / 32, h['dc_q'] / 32],
                       'c6sdr:run': int(h['run']), 'c6sdr:first_index': int(h['index'])},
            'captures': [{'core:sample_start': 0, 'core:frequency': int(h['khz']) * 1000, 'c6sdr:file_time_utc': end.strftime('%Y-%m-%dT%H:%M:%SZ')}], 'annotations': []}
    for ext, body in (('.sigmf-data', data), ('.sigmf-meta', json.dumps(meta, indent=1).encode())):
        with open(os.open(a.base + ext, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as o: o.write(body)
    lim = (-8, 7) if h['mode'] == IQ4 else (-128, 127)
    print(json.dumps({'verdict': 'PASS', 'samples': len(z), 'sample_rate': int(h['rate']), 'at_limit_percent': round(100 * float(np.mean((codes == lim[0]) | (codes == lim[1]))), 3)})); return 0

def selftest(a):
    ok = True; me = [sys.executable, '-B', os.path.abspath(__file__)]
    def say(name, good, why=''):
        nonlocal ok; ok &= bool(good); print(('PASS ' if good else 'FAIL ') + name + ('' if good else '  ' + why))
    def both(path):
        r = subprocess.run([a.reader, '-R', '-i', path], capture_output=True, text=True); p = subprocess.run(me + ['check', path], capture_output=True, text=True)
        return r.returncode, json.loads(r.stdout), p.returncode, json.loads(p.stdout)
    def seal(b, k):                      # a fault with a CRC that fits: the CRC alone must not decide
        struct.pack_into('<I', b, k * FRAME + FRAME - 4, zlib.crc32(b[k * FRAME:(k + 1) * FRAME - 4]))
    def put(off, fmt, change, k=20, crc=True):
        def go(b):
            v, = struct.unpack_from(fmt, b, k * FRAME + off); struct.pack_into(fmt, b, k * FRAME + off, change(v))
            if crc: seal(b, k)
        return go
    def cut(b): del b[20 * FRAME:21 * FRAME]
    def twice(b): b[20 * FRAME:20 * FRAME] = b[20 * FRAME:21 * FRAME]
    def later(off):                      # a chip counter that rises at frame 20 and stays up
        def go(b):
            for k in range(20, len(b) // FRAME): put(FRAME - TAIL + off, '<I', lambda v: v + 1, k)(b)
        return go
    with tempfile.TemporaryDirectory() as tmp:
        def write(b):
            p = os.path.join(tmp, 'x.bin')
            with open(p, 'wb') as fh: fh.write(b)
            return p
        for name in ('counter', 'iq4', 'iq8'):
            with open(os.path.join(a.frames, name + '.bin'), 'rb') as fh: src = fh.read(64 * FRAME)
            r, rj, p, pj = both(write(src)); say(f'{name}: clean frames pass both programs', r == p == 0 and rj['frames'] == pj['frames'] == 64, f'{rj} {pj}')
            cases = [('frame missing', cut, 'seq_gap'), ('frame doubled', twice, 'seq_gap'), ('one payload bit flipped', put(5000, 'B', lambda v: v ^ 4, crc=False), 'bad_crc'),
                     ('CRC field damaged', put(FRAME - 4, '<I', lambda v: v ^ 1, crc=False), 'bad_crc'), ('last frame cut short', lambda b: b.__delitem__(slice(-100, None)), 'truncated_frame'),
                     ('magic wrong', put(0, '<I', lambda v: v ^ 1), 'bad_header'), ('seq jumps, CRC valid', put(8, '<I', lambda v: v + 1), 'seq_gap'), ('index jumps, CRC valid', put(16, '<Q', lambda v: v + 8), 'index_jump'),
                     ('other run, CRC valid', put(12, '<I', lambda v: v + 1), 'run_changed'), ('chip dropped a frame', later(4), 'dropped_on_chip'), ('ring break on the chip', later(8), 'ring_break'),
                     ('gain changed', later(12), 'gain_changed'), ('frame given up', later(16), 'aborted')]
            if name == 'counter': cases.append(('one counter value wrong, CRC valid', put(9000, '<I', lambda v: v + 1), 'counter_wrong'))
            for what, change, want in cases:
                b = bytearray(src); change(b); r, rj, p, pj = both(write(b))
                say(f'{name}: {what} -> {want}', r == p == 1 and rj['verdict'] == pj['verdict'] == 'FAIL' and rj[want] > 0 and pj['faults'].get(want, 0) > 0, f'{r} {rj} {p} {pj}')
            b = bytearray(src); put(5000, 'B', lambda v: v ^ 4, k=0, crc=False)(b); r, rj, p, pj = both(write(b))
            say(f'{name}: frame 0 bad CRC without spurious run_changed', r == p == 1 and rj['bad_crc'] == 1 and rj['run_changed'] == 0 and pj['faults'].get('bad_crc') == 1, f'{rj} {pj}')
        for body, what in ((b'', 'empty input'), (b'\0' * FRAME * 3, 'zeros instead of frames')):
            f = write(body); r = subprocess.run([a.reader, '-R', '-i', f], capture_output=True); p = subprocess.run(me + ['check', f], capture_output=True); say(f'{what} fails', r.returncode == p.returncode == 1)
        r = subprocess.run([a.reader, '-i', os.path.join(tmp, 'none')], capture_output=True); say('missing device fails', r.returncode == 1)

        # live path: rate and duration through a pipe with a clock
        with open(os.path.join(a.frames, 'counter.bin'), 'rb') as fh: src = fh.read()
        fifo = os.path.join(tmp, 'pipe'); os.mkfifo(fifo)
        def live(rate, seconds, stop_after=1e9):
            def feed():
                try:
                    with open(fifo, 'wb', buffering=0) as o:
                        t0 = time.monotonic()
                        for k in range(len(src) // FRAME):
                            due = t0 + k * FRAME / rate / 1e6
                            if due - t0 > stop_after: time.sleep(4); return   # the stream stalls, the pipe stays open
                            time.sleep(max(0, due - time.monotonic())); o.write(src[k * FRAME:(k + 1) * FRAME])
                except BrokenPipeError: pass
            t = threading.Thread(target=feed); t.start(); rec, js = os.path.join(tmp, 'rec.bin'), os.path.join(tmp, 'run.json')
            r = subprocess.run([a.reader, '-i', fifo, '-s', str(seconds), '-o', rec], capture_output=True, text=True); t.join()
            with open(js, 'w') as fh: fh.write(r.stdout)
            p = subprocess.run(me + ['check', rec, '--run', js, '--min-seconds', str(seconds)], capture_output=True, text=True); return r.returncode, json.loads(r.stdout), p.returncode, json.loads(p.stdout)
        r, rj, p, pj = live(6.0, 2); say(f"live at 6 MB/s passes ({rj['payload_MB_per_s']} MB/s of payload measured)", r == p == 0, f'{rj} {pj}')
        r, rj, p, pj = live(3.5, 2); say(f"live at 3.5 MB/s fails the 4 MB/s limit ({rj['payload_MB_per_s']} measured, no other fault)", r == p == 1 and rj['rate_ok'] is False and rj['end'] == 'time' and not rj['seq_gap'] and 'rate_too_low' in pj['faults'], f'{rj} {pj}')
        r, rj, p, pj = live(6.0, 3, stop_after=1); say('stream that stops before the time is up fails', r == p == 1 and rj['end'] != 'time' and 'too_short' in pj['faults'], f'{rj} {pj}')

        # samples: a carrier 300 kHz above the tuned frequency must come out at +300 kHz
        for name in ('tone4', 'tone8'):
            base = os.path.join(tmp, name); r = subprocess.run(me + ['export', os.path.join(a.frames, name + '.bin'), base], capture_output=True, text=True)
            with open(base + '.sigmf-meta') as fh: m = json.load(fh)
            z = np.fromfile(base + '.sigmf-data', '<c8')[16:16 + 32000]; s = np.abs(np.fft.fft(z * np.hanning(len(z)))); s[:20] = s[-20:] = 0; fr = np.fft.fftfreq(len(z), 1 / m['global']['core:sample_rate']); k = int(np.argmax(s)); mirror = s[-k % len(z)] / s[k]
            say(f'{name}: carrier at {fr[k] / 1e3:+.1f} kHz, mirror image {20 * np.log10(mirror + 1e-9):.0f} dB, amplitude {np.sqrt(2) * np.std(z.real):.1f} ADC steps (120 less the filter\'s 0.6 dB)', r.returncode == 0 and abs(fr[k] - 3e5) < 100 and mirror < .03 and 108 < np.sqrt(2) * np.std(z.real) < 116, r.stdout + r.stderr)
        with open(os.path.join(a.frames, 'iq8.bin'), 'rb') as fh: b = bytearray(fh.read(64 * FRAME))
        cut(b); base = os.path.join(tmp, 'no'); r = subprocess.run(me + ['export', write(b), base], capture_output=True); say('export refuses a file with a hole', r.returncode == 1 and not os.path.exists(base + '.sigmf-data'))
    print('RESULT', 'PASS' if ok else 'FAIL'); return 0 if ok else 1

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True)
    c = s.add_parser('check'); c.add_argument('file'); c.add_argument('--run'); c.add_argument('--min-rate', type=float); c.add_argument('--min-seconds', type=float, default=600); c.set_defaults(go=check)
    c = s.add_parser('export'); c.add_argument('file'); c.add_argument('base'); c.add_argument('--type', choices=('cf32', 'ci8'), default='cf32'); c.set_defaults(go=export)
    c = s.add_parser('selftest'); c.add_argument('--reader', required=True); c.add_argument('--frames', required=True); c.set_defaults(go=selftest)
    a = p.parse_args(); sys.exit(a.go(a))
if __name__ == '__main__': main()
