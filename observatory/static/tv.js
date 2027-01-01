/* tv.js: 10-foot living-room TV dashboard for ESP32 Space Observatory.
   Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
   Read-only view over /api/state, /api/sky, /api/history and /api/kiosk/config.
   Guests look at a TV, so this page asks for what guests may see (observatory/guests.py): the sky of the middle of the area, not that of the antenna, and
   no coordinates, cell IDs, TACs, PLMNs, Doppler, delay, distances, serial ports or station keys.
   All text is inserted via textContent, never HTML. */
(() => {
'use strict';

const $ = s => document.querySelector(s);
const B = document.body;
const stage = $('#stage');
const RAD = Math.PI / 180;
const VIEWS = ['wall', 'sky', 'spectrum', 'decodes'];
const VIEW_NAMES = { wall: 'Wall', sky: 'Sky Dome', spectrum: 'Live Spectrum', decodes: 'Decodes & Passes' };
const SIDES = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
const called = q => q.g === 'd2c' ? q.name : q.short;
const RAMP = [[0, 0, 0], [6, 30, 44], [10, 90, 104], [28, 180, 140], [230, 220, 120], [255, 255, 245]];
const SHIFT_PATH = [[0, 0], [2, 2], [4, 0], [2, -2], [0, -4], [-2, -2], [-4, 0], [-2, 2], [0, 4]];

const params = new URLSearchParams(location.search);
const initCeiling = ['1', 'true', 'yes'].includes((params.get('ceiling') || '').toLowerCase());
const initView = initCeiling ? 'sky' : (VIEWS.includes(params.get('view')) ? params.get('view') : 'wall');
const initBand = params.get('band') || 'auto';

let C = { title: '', refresh_s: 10, show_bands: true, show_decodes: true };
let S = null;
let K = null;
let view = initView;
let ceiling = initCeiling;
let bandMode = initBand;
let activeBand = '';
let historyRows = [];
let historyBand = '';
let skew = 0;
let lastLoad = 0;
let lastAutoCycle = Date.now();
let fails = 0;
let cfgRaw = '';
let uiRev = null;
let U = 1;
let shiftIdx = 0;
let shift = [0, 0];

const now = () => Date.now() + skew;
const el = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const ago = t => {
  const s = Math.max(0, (now() - Date.parse(t)) / 1000);
  return s < 90 ? `${s.toFixed(0)} s` : s < 5400 ? `${(s / 60).toFixed(0)} min` : `${(s / 3600).toFixed(0)} h`;
};
const ramp = x => {
  const f = Math.min(0.9999, Math.max(0, x)) * (RAMP.length - 1);
  const i = Math.floor(f);
  const t = f - i;
  return RAMP[i].map((v, k) => Math.round(v + (RAMP[i + 1][k] - v) * t));
};
async function get(path) {
  const r = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout?.(10000) });
  if (!r.ok) throw new Error(r.status);
  return r.json();
}

/* ---- Stage sizing & 4 px / 3 min OLED burn-in shift ---- */
function place() {
  U = Math.min(innerWidth / 1920, innerHeight / 1080);
  B.style.setProperty('--u', `${U}px`);
  const awake = B.classList.contains('awake');
  B.className = `view-${view}${ceiling ? ' ceiling' : ''}${C.show_bands === false ? ' bands-off' : ''}${C.show_decodes === false ? ' decodes-off' : ''}${awake ? ' awake' : ''}`;
  $('#dome-cv').setAttribute('aria-label', ceiling
    ? 'Sky dome for ceiling projection. North is up, east is left, center is straight overhead'
    : 'Sky dome above the station. North is up, east is right, center is straight overhead');
  stage.style.transform = `translate(${shift[0]}px, ${shift[1]}px)`;
  for (const b of $('#view-nav').children) {
    b.setAttribute('aria-pressed', String(b.dataset.v === view));
  }
}
setInterval(() => {
  shift = SHIFT_PATH[++shiftIdx % SHIFT_PATH.length];
  place();
}, 180000);

function sheet(c) {
  const d = Math.min(devicePixelRatio || 1, 2);
  const w = c.clientWidth;
  const h = c.clientHeight;
  if (!w || !h) return null;
  const W = Math.round(w * d);
  const H = Math.round(h * d);
  if (c.width !== W || c.height !== H) {
    c.width = W;
    c.height = H;
  }
  const g = c.getContext('2d');
  g.setTransform(d, 0, 0, d, 0, 0);
  g.clearRect(0, 0, w, h);
  return [g, w, h];
}

/* ---- Band selection (auto or remote-pinned) ---- */
function bandList() {
  if (!S?.bands) return [];
  const keys = Object.keys(S.bands);
  const order = (S.choices || []).filter(c => c.includes('-') && keys.includes(c));
  const extra = keys.filter(k => !order.includes(k)).sort();
  return [...order, ...extra];
}

function chooseBand(forceCycle = false) {
  const list = bandList();
  if (!list.length) { activeBand = ''; return ''; }
  if (bandMode !== 'auto' && list.includes(bandMode)) {
    activeBand = bandMode;
    return activeBand;
  }
  if (!activeBand || !list.includes(activeBand)) {
    // Prefer 2400-2484 or 2320-2345 on initial load for an immediately rich living-room trace
    const preferred = ['2400-2484', '2320-2345', '2110-2180'].find(k => list.includes(k));
    activeBand = preferred || list[0];
    lastAutoCycle = Date.now();
    return activeBand;
  }
  if (forceCycle || Date.now() - lastAutoCycle >= 30000) {
    const idx = list.indexOf(activeBand);
    activeBand = list[(idx + 1) % list.length];
    lastAutoCycle = Date.now();
  }
  return activeBand;
}

async function loadHistory(key) {
  if (!key) { historyRows = []; historyBand = ''; return; }
  try {
    const rows = await get(`api/history?band=${encodeURIComponent(key)}`);
    if (activeBand === key) {
      historyRows = Array.isArray(rows) ? rows : [];
      historyBand = key;
    }
  } catch { /* keep previous history on transient error */ }
}

function renderBandBar() {
  const bar = $('#band-bar');
  const list = bandList();
  const items = [['auto', 'Auto'], ...list.map(k => [k, `${k} MHz`])];
  const sig = items.map(x => x[0]).join(',');
  if (bar.dataset.sig !== sig) {
    bar.dataset.sig = sig;
    bar.replaceChildren(...items.map(([v, label]) => {
      const b = el('button', label);
      b.type = 'button';
      b.dataset.v = v;
      b.onclick = () => selectBand(v);
      return b;
    }));
  }
  for (const b of bar.children) {
    b.setAttribute('aria-pressed', String(b.dataset.v === bandMode));
  }
}

/* ---- Animated Sky Dome ---- */
function drawDome() {
  if (!ceiling && (view === 'spectrum' || view === 'decodes')) return;
  const res = sheet($('#dome-cv'));
  if (!res) return;
  const [g, w, h] = res;
  const big = ceiling || view === 'sky';
  const z = (big ? 24 : 21) * U;
  const m = z * 1.65;
  const R = Math.max(40, Math.min(w, h) / 2 - m);
  const X = w / 2;
  const Y = h / 2;
  const em = '#34D399';
  const cy = '#45C8DC';
  const am = '#F2B33D';
  const dim = '#96989C';
  const fg = '#F2F2F0';
  const grid = '#1A4452';

  const sign = ceiling ? -1 : 1;
  const at = (az, up, f = 1) => [
    X + sign * f * R * (90 - up) / 90 * Math.sin(az * RAD),
    Y - f * R * (90 - up) / 90 * Math.cos(az * RAD),
  ];
  const ring = (rad, col, lw) => {
    g.beginPath(); g.arc(X, Y, rad, 0, Math.PI * 2);
    g.strokeStyle = col; g.lineWidth = lw; g.stroke();
  };
  const seg = (pts, col, lw, a = 1) => {
    if (pts.length < 2) return;
    g.globalAlpha = a; g.strokeStyle = col; g.lineWidth = lw;
    g.beginPath();
    pts.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])));
    g.stroke();
    g.globalAlpha = 1;
  };
  const setFont = (px, bold = false) => {
    g.font = `${bold ? 700 : 500} ${px}px Inter, -apple-system, "Segoe UI", Roboto, system-ui, sans-serif`;
  };

  g.lineJoin = g.lineCap = 'round';
  const grad = g.createRadialGradient(X, Y, 0, X, Y, R);
  grad.addColorStop(0, '#062028');
  grad.addColorStop(0.65, '#031217');
  grad.addColorStop(1, '#010609');
  g.fillStyle = grad;
  g.beginPath(); g.arc(X, Y, R, 0, Math.PI * 2); g.fill();

  for (let a = 0; a < 360; a += 10) {
    if (a % 90) seg([at(a, 0), at(a, 0, a % 30 ? 0.976 : 0.95)], grid, 1.5 * U);
  }
  ring(R / 3, grid, 1.4 * U);
  ring(R * 2 / 3, grid, 1.4 * U);
  seg([at(0, 0), at(180, 0)], grid, 1.3 * U);
  seg([at(90, 0), at(270, 0)], grid, 1.3 * U);
  ring(R, '#2D8593', 2.4 * U);

  // Subtle elevation degree hints along the North meridian
  setFont(13 * U, false);
  g.fillStyle = '#4B7B88';
  g.textAlign = 'left'; g.textBaseline = 'top';
  g.fillText('60\u00B0', X + 6 * U, Y - R / 3 + 4 * U);
  g.fillText('30\u00B0', X + 6 * U, Y - R * 2 / 3 + 4 * U);

  // Cardinal labels
  setFont(z, true);
  g.textAlign = 'center'; g.textBaseline = 'middle';
  ['N', 'E', 'S', 'W'].forEach((t, i) => {
    g.fillStyle = i ? dim : fg;
    const p = at(i * 90, 0, 1 + m * 0.54 / R);
    g.fillText(t, p[0], p[1]);
  });

  if (!K?.up?.length) {
    setFont(20 * U, false);
    g.fillStyle = dim;
    g.fillText('Waiting for orbital elements', X, Y + R * 0.3);
    return;
  }

  const tier = q => q.heard?.tier;
  const rank = q => ({ decoded: 2, carrier: 1 }[tier(q)] || 0);
  const up = K.up.slice().sort((a, b) => rank(a) - rank(b) || a.el - b.el);
  const r = Math.max(4, (big ? 9.2 : 7.8) * U);
  const t0 = now() / 1000 - K.epoch;
  const pulse = 0.5 + 0.5 * Math.sin(Date.now() / 750);

  const live = q => {
    const T = q.trk;
    if (!T || T.length < 2) return [q.az, q.el];
    const i = T.findIndex(p => p[0] > t0);
    if (i < 1) return [q.az, q.el];
    const a = T[i - 1], b = T[i];
    const f = (t0 - a[0]) / Math.max(1e-6, b[0] - a[0]);
    const d = ((b[1] - a[1] + 540) % 360) - 180;
    return [a[1] + d * f, Math.max(0, a[2] + (b[2] - a[2]) * f)];
  };
  const pos = new Map(up.map(q => [q, at(...live(q))]));

  // Orbital tracks: all decoded satellites + top predicted low-Earth passes
  const tracks = [
    ...up.filter(q => tier(q) === 'decoded'),
    ...up.filter(q => q.g === 'd2c' && !q.heard).slice(-12),
  ];
  for (const q of tracks) {
    for (const past of [true, false]) {
      const pts = q.trk.filter(p => (past ? p[0] < t0 : p[0] > t0)).map(p => at(p[1], Math.max(0, p[2])));
      if (past) pts.push(pos.get(q));
      else pts.unshift(pos.get(q));
      if (q.heard) {
        seg(pts, em, (past ? 3.2 : 2.2) * U, past ? 0.95 : 0.45);
      } else {
        seg(pts, cy, 1.4 * U, past ? 0.38 : 0.16);
      }
    }
  }

  // Satellite markers with subtle pulsing halo on decoded craft
  for (const q of up) {
    const [x, y] = pos.get(q);
    const k = tier(q);
    const dot = (rad, alpha, col) => {
      g.globalAlpha = alpha; g.fillStyle = col;
      g.beginPath(); g.arc(x, y, rad, 0, Math.PI * 2); g.fill();
      g.globalAlpha = 1;
    };
    const circ = (rad, col, lw, alpha = 1) => {
      g.globalAlpha = alpha;
      g.beginPath(); g.arc(x, y, rad, 0, Math.PI * 2);
      g.strokeStyle = col; g.lineWidth = lw; g.stroke();
      g.globalAlpha = 1;
    };
    if (k === 'decoded') {
      dot(r * (2.6 + 0.5 * pulse), 0.10 + 0.05 * pulse, em);
      dot(r * 1.9, 0.22, em);
      circ(r * 1.65, em, r * 0.28, 0.95);
      dot(r, 1, em);
    } else if (k === 'carrier') {
      dot(r * 1.6, 0.16, am);
      dot(r * 0.95, 1, am);
    } else {
      dot(r * 0.52, 1, '#020B0F');
      circ(r * 0.58, '#8B98A4', 1.6 * U, 0.85);
    }
  }

  // Non-overlapping labels (decoded & heard prioritized, then highest predicted)
  const ls = (big ? 19 : 17) * U;
  const lh = ls * 0.78;
  const busy = [];
  const small = [];
  const hit = (b, L) => (
    b[0] < 4 || b[2] > w - 4 || b[1] < 4 || b[3] > h - 4 ||
    L.some(o => b[0] < o[2] && o[0] < b[2] && b[1] < o[3] && o[1] < b[3])
  );
  g.textAlign = 'left'; g.textBaseline = 'alphabetic';
  for (const q of up) {
    const [x, y] = pos.get(q);
    const pad = r * (tier(q) === 'decoded' ? 2.1 : 1.25);
    (q.heard ? busy : small).push([x - pad, y - pad, x + pad, y + pad]);
  }
  for (const a of [0, 90, 180, 270]) {
    const [x, y] = at(a, 0, 1 + m * 0.54 / R);
    busy.push([x - m * 0.55, y - m * 0.55, x + m * 0.55, y + m * 0.55]);
  }
  const labelCap = (big ? 10 : 7) + up.filter(q => q.heard).length;
  for (const q of up.slice().reverse().slice(0, labelCap)) {
    const [x, y] = pos.get(q);
    const d = r * 2.0 + 5 * U;
    const isDec = tier(q) === 'decoded';
    setFont(isDec ? ls : ls * 0.9, isDec);
    const cands = q.heard ? [called(q), q.short] : [big ? called(q) : q.short];
    placed: for (const txt of cands) {
      const tw = g.measureText(txt).width;
      const spots = [
        [x + d, y + lh / 2], [x - d - tw, y + lh / 2],
        [x - tw / 2, y - d], [x - tw / 2, y + d + lh],
        [x + d * 0.85, y - d * 0.75], [x + d * 0.85, y + d * 0.75 + lh],
        [x - d * 0.85 - tw, y - d * 0.75], [x - d * 0.85 - tw, y + d * 0.75 + lh],
      ];
      for (const [bx, by] of spots) {
        const box = [bx - 5 * U, by - lh - 4 * U, bx + tw + 5 * U, by + 5 * U];
        if (hit(box, q.heard ? busy : [...busy, ...small])) continue;
        busy.push(box);
        g.fillStyle = '#020B0FE0';
        g.beginPath();
        if (g.roundRect) g.roundRect(box[0], box[1], box[2] - box[0], box[3] - box[1], 5 * U);
        else g.rect(box[0], box[1], box[2] - box[0], box[3] - box[1]);
        g.fill();
        if (isDec) {
          g.strokeStyle = '#1E5A45';
          g.lineWidth = 1.2 * U;
          g.stroke();
        }
        g.fillStyle = { decoded: em, carrier: am }[tier(q)] || dim;
        g.fillText(txt, bx, by);
        break placed;
      }
    }
  }
}

/* ---- Live Spectrum & Scrolling Waterfall ---- */
function drawSpectrum() {
  if (C.show_bands === false || view === 'sky' || view === 'decodes') return;
  const specRes = sheet($('#spec-cv'));
  const fallRes = sheet($('#fall-cv'));
  if (!specRes || !fallRes) return;
  const [g, w, h] = specRes;
  const [p, W, H] = fallRes;
  const big = view === 'spectrum';
  const fz = Math.max(11, Math.round((big ? 17 : 14) * U));
  const L = Math.round((big ? 86 : 70) * U);
  const Rpad = Math.round(10 * U);
  const topPad = Math.round(10 * U);
  const botPad = Math.round((big ? 28 : 24) * U);
  const Bline = h - botPad;

  const b = activeBand && S?.bands ? S.bands[activeBand] : null;
  g.font = `500 ${fz}px ui-monospace, "SF Mono", Menlo, monospace`;
  if (!b || !b.avg_db?.length || b.avg_db.length < 2) {
    g.fillStyle = '#96989C';
    g.fillText('Waiting for first radio sweep', L, h / 2);
    $('#spec-title').textContent = 'Live Spectrum';
    $('#spec-cap').textContent = 'waiting for sweep';
    $('#spec-meta').textContent = '';
    return;
  }

  const modeTag = bandMode === 'auto' ? 'Auto' : 'Pinned';
  $('#spec-title').textContent = `${activeBand} MHz`;
  $('#spec-cap').textContent = `${b.name || 'Radio sweep'} · ${ago(b.ts_utc)} ago · ${modeTag}`;
  const hasSpurs = Array.isArray(b.lines) && b.lines.some(q => q.internal);
  $('#spur-swatch').hidden = !hasSpurs;
  $('#ctl-swatch').hidden = !b.ctl_db;
  const peakNote = b.external_excess_db != null ? `Peak +${(+b.external_excess_db).toFixed(1)} dB` : '';
  const okCount = (historyBand === activeBand ? historyRows.filter(r => Array.isArray(r[1]) && r[1].length === b.avg_db.length).length : 0) || 1;
  $('#spec-meta').textContent = [`${okCount} ${okCount === 1 ? 'sweep' : 'sweeps'}`, peakNote].filter(Boolean).join(' \u00B7 ');

  const n = b.avg_db.length;
  const freqAt = k => b.f0_mhz + k * b.step_mhz;
  const peak = Array.isArray(b.peak_db) && b.peak_db.length === n ? b.peak_db : b.avg_db;
  const ctl = Array.isArray(b.ctl_db) && b.ctl_db.length === n ? b.ctl_db : null;
  const lo = Math.floor((Math.min(...(ctl || []), ...b.avg_db) - 1) / 5) * 5;
  const hi = Math.max(lo + 10, Math.ceil((Math.max(...peak) + 2) / 5) * 5);
  const xOf = k => L + (w - L - Rpad) * k / (n - 1);
  const yOf = v => topPad + (Bline - topPad) * (hi - v) / (hi - lo);

  // Horizontal dB grid
  const yStep = hi - lo > 35 ? 10 : 5;
  g.lineWidth = Math.max(1, U);
  g.textAlign = 'right';
  g.textBaseline = 'middle';
  for (let v = lo; v <= hi; v += yStep) {
    const yy = yOf(v);
    g.strokeStyle = '#181E27';
    g.beginPath(); g.moveTo(L, yy); g.lineTo(w - Rpad, yy); g.stroke();
    g.fillStyle = '#8C929C';
    g.fillText(`${v} dB`, L - 8 * U, yy);
  }

  // Vertical MHz grid
  const span = freqAt(n - 1) - freqAt(0);
  const fStep = [1, 2, 5, 10, 20, 50].find(s => span / s < (w - L) / (105 * U)) || 50;
  g.textAlign = 'center';
  g.textBaseline = 'top';
  for (let q = Math.ceil(freqAt(0) / fStep) * fStep; q <= freqAt(n - 1); q += fStep) {
    const xx = xOf((q - b.f0_mhz) / b.step_mhz);
    g.strokeStyle = '#181E27';
    g.beginPath(); g.moveTo(xx, topPad); g.lineTo(xx, Bline); g.stroke();
    if (xx > L + 22 * U && xx < w - Rpad - 22 * U) {
      g.fillStyle = '#8C929C';
      g.fillText(`${q}`, xx, Bline + 6 * U);
    }
  }

  const trace = (vals, col, lw, dash = []) => {
    g.save();
    g.strokeStyle = col; g.lineWidth = lw; g.setLineDash(dash);
    g.beginPath();
    vals.forEach((v, k) => (k ? g.lineTo(xOf(k), yOf(v)) : g.moveTo(xOf(k), yOf(v))));
    g.stroke();
    g.restore();
  };

  if (ctl) trace(ctl, '#6B7280', Math.max(1.2, 1.5 * U), [5 * U, 4 * U]);
  trace(peak, '#1F6B4F', Math.max(1.2, 1.6 * U));

  // Emerald gradient fill under average trace
  const fillGrad = g.createLinearGradient(0, topPad, 0, Bline);
  fillGrad.addColorStop(0, '#34D39944');
  fillGrad.addColorStop(1, '#34D39906');
  g.beginPath();
  b.avg_db.forEach((v, k) => (k ? g.lineTo(xOf(k), yOf(v)) : g.moveTo(xOf(k), yOf(v))));
  g.lineTo(xOf(n - 1), Bline);
  g.lineTo(L, Bline);
  g.closePath();
  g.fillStyle = fillGrad;
  g.fill();
  trace(b.avg_db, '#34D399', Math.max(1.8, (big ? 2.8 : 2.3) * U));

  // Internal receiver harmonic marks
  if (hasSpurs) {
    g.fillStyle = '#FF6F59';
    for (const q of b.lines) {
      if (!q.internal) continue;
      const sx = xOf((q.freq_mhz - b.f0_mhz) / b.step_mhz);
      g.fillRect(sx - 1.5 * U, Bline - 7 * U, 3 * U, 7 * U);
    }
  }

  // Scrolling waterfall aligned with spectrum MHz axis
  const okRows = historyBand === activeBand
    ? historyRows.filter(r => Array.isArray(r[1]) && r[1].length === n)
    : [];
  const rows = okRows.length ? okRows : [[b.ts_utc, b.avg_db]];
  const flat = rows.flatMap(r => r[1]).sort((a, c) => a - c);
  const z0 = flat[Math.floor(flat.length * 0.1)];
  const z1 = Math.max(z0 + 8, flat[Math.floor(flat.length * 0.995)]);
  const im = new ImageData(n, rows.length);
  rows.slice().reverse().forEach((row, ri) => {
    const vals = row[1];
    for (let k = 0; k < n; k++) {
      const [rr, gg, bb] = ramp((vals[k] - z0) / (z1 - z0));
      const idx = (ri * n + k) * 4;
      im.data[idx] = rr; im.data[idx + 1] = gg; im.data[idx + 2] = bb; im.data[idx + 3] = 255;
    }
  });
  const off = document.createElement('canvas');
  off.width = n;
  off.height = rows.length;
  off.getContext('2d').putImageData(im, 0, 0);

  const plotW = W - L - Rpad;
  const drawH = rows.length >= 6 ? H : Math.round(H * Math.max(0.35, rows.length / 6));
  p.fillStyle = '#010406';
  p.fillRect(L, 0, plotW, H);
  p.imageSmoothingEnabled = false;
  p.drawImage(off, L, 0, plotW, drawH);
  p.strokeStyle = '#1E2530';
  p.lineWidth = Math.max(1, U);
  p.strokeRect(L, 0.5, plotW, H - 1);

  p.font = g.font;
  p.fillStyle = '#8C929C';
  p.textAlign = 'right';
  p.textBaseline = 'top';
  p.fillText('newest', L - 8 * U, 4 * U);
  if (rows.length > 1) {
    p.textBaseline = 'bottom';
    p.fillText('older', L - 8 * U, Math.max(24 * U, drawH - 3 * U));
  }
}

/* ---- Privacy-safe Decodes & Overhead Rows ---- */
function safeDecodes() {
  const M = new Map();
  const add = (k, order, t, makeRow) => {
    M.set(k, [now() - Date.parse(t) > 6e5, order, -Date.parse(t), makeRow(`${ago(t)} ago`)]);
  };
  for (const r of S.sat_detection || []) {
    const named = r.match?.tier === 'doppler_consistent' && r.match.name;
    add(named ? `s${named}` : `m${r.cell}`, named ? 0 : 4, r.ts_utc, ageTxt => [
      named ? 'decoded' : 'carrier',
      named || 'a cell without a name',
      `${S.ladder[r.step - 1][0]} \u00B7 ${r.fc_mhz ?? 1992.5} MHz`,
      `${r.mib_sigma.toFixed(0)}\u03C3`,
      ageTxt,
    ]);
  }
  for (const r of S.cell || []) {
    const hasSib = r.sib1;
    const hasMib = r.tier === 'MIB';
    add(`c${r.mast}`, 2, r.ts_utc, ageTxt => [
      hasSib || hasMib ? 'decoded' : 'carrier',
      `${r.tech} tower`,
      `${hasSib ? 'SIB1 decoded' : hasMib ? 'MIB decoded' : 'sync only'} \u00B7 ${r.fc_mhz.toFixed(1)} MHz`,
      (r.snr_db ?? -99) > -99 ? `${r.snr_db.toFixed(0)} dB` : '',
      ageTxt,
    ]);
  }
  const bleOk = (S.ble || []).filter(r => r.crc_ok);
  if (bleOk.length) {
    const lastBle = bleOk.at(-1);
    const totalPkt = bleOk.reduce((sum, r) => sum + r.crc_ok, 0);
    add('b', 3, lastBle.ts_utc, ageTxt => [
      'decoded',
      'Bluetooth LE',
      `advertising \u00B7 channel ${lastBle.channel}`,
      `${totalPkt} pkt`,
      ageTxt,
    ]);
  }
  for (const hasTier of [true, false]) {
    const r = (S.addon || []).filter(x => x.value && !!x.tier === hasTier).at(-1);
    if (r) {
      add(`x${hasTier}`, 1, r.ts_utc, ageTxt => [
        r.tier || '',
        r.title,
        `${{ decoded: 'decoded', carrier: 'received' }[r.tier] || 'measured'} \u00B7 ${r.source}`,
        r.value,
        ageTxt,
      ]);
    }
  }
  const keys = [...M.keys()];
  const satCount = keys.filter(k => k[0] === 's').length;
  const towCount = keys.filter(k => k[0] === 'c').length;
  const list = [...M.values()]
    .sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2])
    .map(v => v[3]);
  return { list, satCount, towCount };
}

function fillRows(box, items, emptyText) {
  if (!box.clientHeight) return;
  const rowH = U * (view === 'decodes' ? 74 : 54);
  const fitCount = Math.max(1, Math.floor(box.clientHeight / rowH));
  if (!items.length) {
    box.replaceChildren(el('p', emptyText, 'none'));
    return;
  }
  box.replaceChildren(...items.slice(0, fitCount).map(([tier, name, sub, val, ageTxt]) => {
    const r = el('div', undefined, `row${tier ? ` tier-${tier}` : ''}`);
    const left = el('div');
    left.append(el('b', name), el('small', sub));
    const right = el('div', undefined, 'val');
    right.append(el('b', val), el('small', ageTxt));
    r.append(el('i', undefined, `dot ${tier || ''}`), left, right);
    return r;
  }));
}

/* ---- Master draw ---- */
function updateClock() {
  $('#clock').textContent = new Date(now()).toISOString().slice(11, 19) + ' UTC';
}

function draw() {
  place();
  updateClock();
  $('#title').textContent = C.title || 'ESP32 Space Observatory';
  if (!S || !K) return;

  // Apply kiosk show_bands and show_decodes switches independently across all views
  const showBands = C.show_bands !== false;
  const showDecodes = C.show_decodes !== false;
  document.body.classList.toggle('bands-off', !showBands);
  document.body.classList.toggle('decodes-off', !showDecodes);
  $('#spec-panel').hidden = view === 'wall' && !showBands;
  $('#info-panel').hidden = false;
  $('#spec-off').hidden = !(view === 'spectrum' && !showBands);
  $('#kpi-bands-card').hidden = !showBands;
  $('#dec-col').hidden = !showDecodes;
  $('#over-col').hidden = !(view === 'decodes' || (view === 'wall' && !showDecodes));

  const H = S.health || {};
  const bad = H.state === 'stopped';
  const demo = S.mode === 'demo';
  const off = fails > 2;
  $('#rx').textContent = off ? 'OFFLINE' : bad ? 'STOPPED' : 'RX ONLY';
  $('#rx').className = `tag${bad || off ? ' bad' : ''}`;
  $('#demo').hidden = $('#syn').hidden = !demo;
  $('#held').hidden = !S.paused || bad;

  // Sanitized status line: never expose serial port path
  const fixed = {
    'no board': 'No receiver connected',
    stopped: 'Stopped by the transmit audit',
    paused: 'Paused',
    cooling: 'Pausing to cool down',
    error: 'An error, the receiver starts again',
  }[H.state];
  $('#now').textContent = fixed || `Now: ${H.what || H.state || 'starting'}`;

  const { list: decList, satCount, towCount } = safeDecodes();
  const upCount = K.up.length;
  const bandCount = Object.keys(S.bands || {}).length;
  $('#k-dec').textContent = $('#s-dec').textContent = String(satCount);
  $('#k-up').textContent = $('#s-up').textContent = String(upCount);
  $('#k-tow').textContent = $('#s-tow').textContent = String(towCount);
  $('#k-bnd').textContent = String(bandCount);

  if (showDecodes && (view === 'wall' || view === 'decodes')) {
    fillRows($('#dec-rows'), decList, 'Nothing decoded yet');
  } else {
    $('#dec-rows').replaceChildren();
  }
  if (view === 'decodes' || (view === 'wall' && !showDecodes)) {
    const overItems = K.up.map(q => [
      q.heard?.tier || '',
      called(q),
      q.heard?.says || S.ladder[0][0],
      SIDES[Math.round(q.az / 45) % 8],
      `${q.el.toFixed(0)}\u00B0 up`,
    ]);
    fillRows($('#over-rows'), overItems, 'Waiting for orbital elements');
  } else {
    $('#over-rows').replaceChildren();
  }
  if (view === 'sky') {
    const topBox = $('#sky-top-rows');
    const top = K.up.slice(0, 4);
    topBox.replaceChildren(...(top.length ? top.map(q => {
      const r = el('div', undefined, 'mini-row');
      const cls = q.heard?.tier === 'decoded' ? 'em' : q.heard?.tier === 'carrier' ? 'am' : '';
      r.append(
        el('b', called(q), cls),
        el('span', `${q.el.toFixed(0)}\u00B0 ${SIDES[Math.round(q.az / 45) % 8]}`),
      );
      return r;
    }) : [el('div', 'Waiting for orbits', 'mini-row')]));
  }

  drawDome();
  if (showBands && (view === 'wall' || view === 'spectrum')) {
    renderBandBar();
    drawSpectrum();
  } else {
    $('#band-bar').replaceChildren();
    if (view === 'spectrum' && !showBands) {
      $('#spec-title').textContent = 'Live Spectrum';
      $('#spec-cap').textContent = 'hidden by kiosk settings';
      $('#spec-meta').textContent = '';
    }
    for (const id of ['#spec-cv', '#fall-cv']) {
      const cv = $(id);
      if (cv && cv.width && cv.height) cv.getContext('2d').clearRect(0, 0, cv.width, cv.height);
    }
  }
}

/* ---- View & Band switching (remote + keyboard + click) ---- */
let osdTimer = 0;
function showOsd(text, ms = 2600) {
  const o = $('#osd');
  o.textContent = text;
  o.hidden = false;
  clearTimeout(osdTimer);
  osdTimer = setTimeout(() => { o.hidden = true; }, ms);
}

function setView(next, announce = true) {
  if (!VIEWS.includes(next)) return;
  view = next;
  ceiling = false;
  const u = new URL(location.href);
  u.searchParams.delete('ceiling');
  if (view === 'wall') u.searchParams.delete('view');
  else u.searchParams.set('view', view);
  history.replaceState(null, '', u);
  draw();
  if (announce) showOsd(`View: ${VIEW_NAMES[view]}`);
}

function setCeiling(next, announce = true) {
  ceiling = Boolean(next);
  if (ceiling) view = 'sky';
  const u = new URL(location.href);
  if (ceiling) {
    u.searchParams.set('view', 'sky');
    u.searchParams.set('ceiling', '1');
  } else {
    u.searchParams.delete('ceiling');
  }
  history.replaceState(null, '', u);
  draw();
  if (announce) showOsd(ceiling ? 'Ceiling mode: on (East left, sky only)' : 'Ceiling mode: off');
}

async function selectBand(mode, announce = true) {
  bandMode = mode;
  chooseBand(false);
  if (activeBand) await loadHistory(activeBand);
  draw();
  if (announce) {
    const b = S?.bands?.[activeBand];
    const label = mode === 'auto'
      ? `Band: Auto (${activeBand || 'waiting'})`
      : `Band: ${activeBand} MHz${b?.name ? ` · ${b.name}` : ''}`;
    showOsd(label);
  }
}

function stepBand(delta) {
  const list = ['auto', ...bandList()];
  if (list.length <= 1) return;
  const cur = Math.max(0, list.indexOf(bandMode));
  const next = list[(cur + delta + list.length) % list.length];
  selectBand(next, true);
}

/* ---- Fullscreen & Wake Lock ---- */
let wakeLock = null;
const canWake = 'wakeLock' in navigator;
async function keepAwake() {
  if (canWake && !document.hidden && (!wakeLock || wakeLock.released)) {
    try { wakeLock = await navigator.wakeLock.request('screen'); } catch { wakeLock = null; }
  }
}

async function toggleFullscreen() {
  await keepAwake();
  const full = document.fullscreenElement || document.webkitFullscreenElement;
  const go = document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen;
  if (full) {
    (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    showOsd('Exited fullscreen');
  } else if (go) {
    try {
      await go.call(document.documentElement, { navigationUI: 'hide' });
      showOsd(wakeLock && !wakeLock.released ? 'Fullscreen · Screen stays awake' : 'Fullscreen');
    } catch {
      showOsd('Fullscreen blocked by browser');
    }
  } else {
    showOsd('Use your TV browser menu for fullscreen');
  }
}

/* ---- Input handlers (TV remote D-pad, keyboard, pointer) ---- */
$('#view-nav').addEventListener('click', e => {
  const btn = e.target.closest('button[data-v]');
  if (btn) { e.stopPropagation(); setView(btn.dataset.v, true); if (e.detail) btn.blur(); }      // after a click with a pointer Enter means full screen again
});
$('#band-bar').addEventListener('click', e => { e.stopPropagation(); });

document.addEventListener('keydown', e => {
  const k = e.key; if ((k === 'Enter' || k === ' ') && e.target.closest?.('button')) return;      // a button that was chosen with the Tab key is pressed
  if (k === 'ArrowRight' || k === 'PageDown' || k === 'MediaTrackNext') {
    e.preventDefault();
    setView(VIEWS[(VIEWS.indexOf(view) + 1) % VIEWS.length], true);
  } else if (k === 'ArrowLeft' || k === 'PageUp' || k === 'MediaTrackPrevious') {
    e.preventDefault();
    setView(VIEWS[(VIEWS.indexOf(view) - 1 + VIEWS.length) % VIEWS.length], true);
  } else if (k === 'ArrowUp') {
    e.preventDefault();
    stepBand(-1);
  } else if (k === 'ArrowDown') {
    e.preventDefault();
    stepBand(1);
  } else if (k >= '1' && k <= '4') {
    e.preventDefault();
    setView(VIEWS[Number(k) - 1], true);
  } else if (k === 'c' || k === 'C') {
    e.preventDefault();
    setCeiling(!ceiling, true);
  } else if (k === 'Enter' || k === ' ' || k === 'f' || k === 'F') {
    e.preventDefault();
    toggleFullscreen();
  } else if (k === 'h' || k === 'H' || k === '?') {
    e.preventDefault();
    showOsd('Left/Right or 1-4: switch view · Up/Down: switch band · C: ceiling mode · Enter/F: fullscreen · H: help', 6000);
  }
});

let cursorTimer = 0;
document.addEventListener('pointermove', e => {
  if (e.pointerType === 'mouse') {
    B.classList.add('awake');
    clearTimeout(cursorTimer);
    cursorTimer = setTimeout(() => B.classList.remove('awake'), 3000);
  }
});
document.addEventListener('click', () => { toggleFullscreen(); });
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) { keepAwake(); load(); }
});
addEventListener('resize', draw);
new ResizeObserver(() => { if (S && K) { drawDome(); if (C.show_bands !== false) drawSpectrum(); } }).observe(stage);

/* ---- Data polling ---- */
async function load() {
  lastLoad = Date.now();
  try {
    const [st, sk] = await Promise.all([get('api/state?for=guests'), get('api/sky?for=guests')]);
    S = st; K = sk;
    if (S.ui_rev && uiRev && S.ui_rev !== uiRev) { location.reload(); return; }
    if (S.ui_rev) uiRev = S.ui_rev;
    skew = S.now * 1000 - Date.now();
    fails = 0;
    const prevBand = activeBand;
    const curBand = chooseBand(false);
    const ts = S.bands?.[curBand]?.ts_utc;
    if (curBand && (historyBand !== curBand || curBand !== prevBand || !historyRows.length || ts !== historyRows.at(-1)?.[0])) {
      await loadHistory(curBand);
    }
  } catch {
    fails++;
  }
  draw();
}

async function tick() {
  try {
    const cfg = await get('api/kiosk/config');
    const raw = JSON.stringify(cfg);
    if (raw !== cfgRaw) {
      cfgRaw = raw;
      C = cfg;
      draw();
    }
    if (fails) lastLoad = 0;
  } catch {
    if (++fails === 3) draw();
  }
  const paceMs = Math.max(3, Math.min(C.refresh_s || 10, 30)) * 1000;
  if (!lastLoad || Date.now() - lastLoad >= paceMs - 500) {
    await load();
  }
  setTimeout(tick, 5000);
}

setInterval(() => {
  updateClock();
  if (S && K && !document.hidden) drawDome();
}, 1000);

keepAwake();
place();
tick();
})();
