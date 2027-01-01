/* new.js: what is new since yesterday, whether today is better than the day before, and in which part of the sky the antenna hears something. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
   All of it comes from /api/records (observatory/records.py), a file on this computer that nobody else gets. */
(() => {
'use strict';
const { $, el, put, get, post, now, num, whole, canvas, rows, plural, press, span, stamp, utc, slow, own, newest, faster, state, show, onView } = window.Observatory;
const DAY = 86400, WAYS = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'], sec = () => now() / 1000, rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize), sum = L => L.reduce((a, b) => a + b, 0), small = () => matchMedia('(max-width: 640px)').matches;
const font = (g, weight = 400) => { g.font = `${weight} ${.875 * rem()}px -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, system-ui, sans-serif`; };
let R = null, open = false, all = false, map = 'd2c', asked = 0;

/* ---- what is new. Only a proven satellite counts; one whose number fits is in the list, in another colour ---- */
function fresh() {
  const young = !R.since || sec() - R.since < DAY, P = R.craft.filter(c => c[4] > 4).length, M = R.craft.length - P, most = small() ? 8 : 18, L = R.craft.slice().sort((a, b) => (b[4] > 4) - (a[4] > 4) || b[1] - a[1]);
  put($('#n-when'), young ? 'Your first day' : `Since yesterday, ${utc(now()).slice(0, 5)} UTC`); put($('#n-head'), P ? `${whole(P)} new satellite${P === 1 ? '' : 's'}` : 'No new satellite');
  put($('#n-more'), [M && `${M} more ${M === 1 ? 'has a number that fits, but is' : 'have a number that fits, but are'} not proven`, R.masts.length && plural(R.masts.length, 'new phone mast')].filter(Boolean).join(', ') || (young ? 'The first one is worth the wait.' : 'That is normal once a station has met most of them.'));
  rows($('#n-craft'), all ? L : L.slice(0, most), c => c[0], () => { const b = el('button', '', el('i', 'dot'), el('b'), el('span')), li = el('li', '', b); b.type = 'button'; b.onclick = () => { const [name, first, last, n, step, db] = li.of; show({ name, first, last, n, step, db }); }; return li; },
    (li, c) => { const b = li.firstChild; b.className = c[4] > 4 ? 'decoded' : 'carrier'; put(b.children[1], c[0]); put(b.children[2], `${span(sec() - c[1])} ago`); }, 'Each satellite that this station reads for the first time appears here.');
  $('#n-all').hidden = L.length <= most; put($('#n-all'), all ? 'Show fewer' : `Show all ${L.length}`);
  put($('#n-fleet'), R.fleet ? `You have met ${whole(R.read)} of the ${whole(R.fleet)} satellites that can talk to phones.` : ''); $('#n-met').style.width = `${R.fleet ? 100 * R.read / R.fleet : 0}%`; $('#n-met').parentNode.hidden = !R.fleet;
  const B = [R.first ? ['First one', R.first.name || 'a broadcast without a name', R.first.t] : ['First one', 'not yet'], ...(R.best ? [['Strongest', R.best.name, R.best.t]] : [])]; $('#n-best').replaceChildren(...B.flatMap(([k, v, t]) => [el('dt', '', k), el('dd', '', v, t && el('small', '', stamp(t)))]));
}

/* ---- today and the day before ---- */
function pace() {
  const [a, b] = R.days, share = d => d.looks ? 100 * d.hits / d.looks : 0, w = $('#n-better'); put(w, R.better === null ? 'Too early to compare' : ['Worse than the day before', 'As good as the day before', 'Better than the day before'][R.better + 1]); w.className = `verdict ${R.better === 1 ? 'decoded' : R.better === -1 ? 'carrier' : ''}`;
  /* an older version made longer looks, and more of those read something: that share says nothing about the antenna */
  const F = [[whole(a.satellites), 'satellites', whole(b.satellites)], [whole(a.broadcasts), 'broadcasts', whole(b.broadcasts)], [`${num(share(a), 0)}%`, 'of the looks read one', !a.log && !b.log && `${num(share(b), 0)}%`]], t = JSON.stringify([F, b.looks]), box = $('#n-pair');
  if (box.said !== t) { box.said = t; box.replaceChildren(...F.map(([v, k, was]) => el('p', '', el('b', '', v), el('span', '', k), b.looks && was ? el('span', 'was', `${was} the day before`) : null))); } hours();
}
function hours() {
  const [g, w, h] = canvas($('#n-hours')); if (!w || !R) return; const q = rem(), H = new Map(R.hours.map(v => [v[0], v])), last = Math.floor(sec() / 3600), L = 1.7 * q, T = 1.6 * q, B = h - 1.7 * q, W = (w - L) / 24, top = Math.max(4, ...R.hours.map(v => v[3])) * 1.04, y = v => B - v / top * (B - T), x = k => L + k * W; font(g); g.textBaseline = 'middle';
  const step = top > 40 ? 20 : top > 17 ? 10 : top > 8 ? 5 : 2; for (let v = 0; v <= top; v += step) { g.fillStyle = '#8D9095'; g.fillText(v, 0, y(v)); g.fillStyle = v ? '#14171B' : '#2B3038'; g.fillRect(L, Math.round(y(v)), w - L, 1); }
  for (let k = 0; k < 24; k++) { const v = H.get(last - 23 + k); if (v?.[3]) { g.fillStyle = '#34D399'; g.beginPath(); g.roundRect(x(k) + W * .14, y(v[3]), W * .72, B - y(v[3]), [3, 3, 0, 0]); g.fill(); } }
  g.strokeStyle = '#A9AFB8'; g.lineWidth = 1.6; g.beginPath(); let on = false; for (let k = 0; k < 24; k++) { const v = H.get(last - 47 + k); if (!v) { on = false; continue; } on ? g.lineTo(x(k), y(v[3])) : g.moveTo(x(k), y(v[3])); g.lineTo(x(k + 1), y(v[3])); on = true; } g.stroke();
  /* every sixth hour, unless its label would touch the edge or "now" */
  const end = w - g.measureText('now').width - .6 * q; g.textAlign = 'center'; g.fillStyle = '#8D9095'; for (let k = 0; k < 24; k++) if ((last - 23 + k) % 6 === 0) { const t = `${String((last - 23 + k) % 24).padStart(2, '0')}:00`, half = g.measureText(t).width / 2; if (x(k) - half > 0 && x(k) + half < end) g.fillText(t, x(k), h - .6 * q); } g.textAlign = 'right'; g.fillText('now', w, h - .6 * q); g.textAlign = 'left';
  const m = R.before && R.before.until / 3600 - (last - 23); if (m > 0 && m < 24) { const X = x(m), t = 'antenna moved', n = g.measureText(t).width; g.setLineDash([4, 4]); g.strokeStyle = '#F2F2F0'; g.lineWidth = 1; g.beginPath(); g.moveTo(X, T - .3 * q); g.lineTo(X, B); g.stroke(); g.setLineDash([]); g.fillStyle = '#F2F2F0'; g.fillText(t, Math.min(w - n, Math.max(L, X - n / 2)), .6 * q); }
}

/* ---- the window: the sky from below, straight up in the middle, north at the top ---- */
const WIDE = [1, 1, 1, 1, 1, 2, 2, 3, 9], NEED = 12, INK = { d2c: [[12, 40, 34], [18, 108, 82], [52, 211, 153], [214, 255, 240]], gnss: [[12, 34, 52], [24, 92, 140], [92, 200, 255], [226, 245, 255]] };      /* high up the fields are narrow, so several are drawn as one; satellites that must have stood in a field before it says something */
const field = w => WIDE.flatMap((n, e) => Array.from({ length: 36 / n }, (_, i) => { const Q = Array.from({ length: n }, (_, k) => w[e * 36 + i * n + k] || [0, 0]); return { el: e * 10, az: i * n * 10, wide: n * 10, c: sum(Q.map(q => q[0])), r: sum(Q.map(q => q[1])) }; }));
/* the share of each field together with that of its neighbours, which count half: a single field has seen too few satellites, and a window has no sharp corners */
const near = (() => { let L = null; return F => { if (L) return L; const D = Math.PI / 180, P = F.map(f => { const e = Math.min(90, f.el + 5) * D, a = (f.az + f.wide / 2) * D; return [Math.cos(e) * Math.sin(a), Math.cos(e) * Math.cos(a), Math.sin(e)]; }); return L = P.map((p, i) => P.flatMap((q, k) => k !== i && p[0] * q[0] + p[1] * q[1] + p[2] * q[2] > .955 ? [k] : [])); }; })();
const soft = F => { const N = near(F); return F.map((f, i) => ({ ...f, c: f.c + sum(N[i].map(k => F[k].c)) / 2, r: f.r + sum(N[i].map(k => F[k].r)) / 2 })); };
const source = () => map === 'before' ? R.before.d2c : R.window[map], ink = (x, who) => { const L = INK[who] || INK.d2c, f = Math.min(.9999, Math.max(0, x)) * (L.length - 1), i = Math.floor(f); return `rgb(${L[i].map((v, k) => Math.round(v + (L[i + 1][k] - v) * (f - i))).join()})`; };
function sight() {
  const box = $('#n-whose'), C = [['d2c', R.before ? 'Now' : 'ESP32'], ...(R.before && Object.keys(R.before.d2c).length ? [['before', 'Before you moved it']] : []), ...(Object.keys(R.window.gnss).length ? [['gnss', 'GPS module']] : [])]; if (!C.some(c => c[0] === map)) map = 'd2c'; if (box.said !== C.join()) { box.said = C.join(); box.replaceChildren(...C.map(([v, name]) => { const b = el('button', '', name); b.type = 'button'; b.dataset.v = v; return b; })); } box.hidden = C.length < 2; press(box, map);
  const [g, w, h] = canvas($('#n-window')); if (!w) return; const q = rem(), raw = field(source()), F = soft(raw), X = w / 2, Y = h / 2, O = Math.min(w, h) / 2 - 1.5 * q, D = Math.PI / 180, known = F.filter(f => f.c >= NEED), most = Math.max(.02, ...known.map(f => f.r / f.c)), at = e => O * (90 - e) / 90; font(g); g.textAlign = 'center'; g.textBaseline = 'middle';
  for (const f of F) { const a = (f.az - 90) * D, z = (f.az + f.wide - 90) * D, far = at(f.el), near = Math.max(0, at(f.el + 10)), gap = .7; g.beginPath(); g.arc(X, Y, far - gap, a + gap / far, z - gap / far); g.arc(X, Y, near + gap, z - gap / (near + gap), a + gap / (near + gap), true); g.closePath(); g.fillStyle = f.c < NEED ? '#07090C' : f.r ? ink(.12 + .88 * f.r / f.c / most, map === 'gnss' ? 'gnss' : 'd2c') : '#1A1E25'; g.fill(); }
  g.fillStyle = '#F2F2F0'; font(g, 600); ['N', 'E', 'S', 'W'].forEach((s, i) => g.fillText(s, X + (O + .8 * q) * Math.sin(i * 90 * D), Y - (O + .8 * q) * Math.cos(i * 90 * D))); font(g);
  for (const e of [30, 60]) { g.strokeStyle = '#000A'; g.lineWidth = 2; g.beginPath(); g.arc(X, Y, at(e), 0, 7); g.stroke(); const t = `${e}\u00B0`, n = g.measureText(t).width, x = X - at(e) * Math.SQRT1_2, y = Y - at(e) * Math.SQRT1_2; g.fillStyle = '#000B'; g.beginPath(); g.roundRect(x - n / 2 - 5, y - .62 * q, n + 10, 1.24 * q, 5); g.fill(); g.fillStyle = '#D5D7D9'; g.fillText(t, x, y); }
  $('#n-swatch').style.background = `linear-gradient(90deg, ${[0, .5, 1].map(x => ink(.12 + .88 * x, map === 'gnss' ? 'gnss' : 'd2c')).join()})`; put($('#n-words'), words(raw));
  const W = map === 'before' ? R.before : R.window; put($('#n-since'), !W.since ? 'It starts with the first look at the satellites.' : map === 'before' ? `Recorded for ${span(W.until - W.since)}, until ${stamp(W.until)} UTC.` : `Recorded for ${span(sec() - W.since)}${R.before ? ', since you moved the antenna' : ''}. ${map === 'gnss' ? 'The GPS module has an antenna of its own.' : 'It gets sharper with every day.'}`);
}
/* the picture in words: the best direction, and those from which next to nothing comes although satellites were there. Not before half a day is over and half of the directions have seen enough: a few passes in one direction would make that one the best */
function words(F) {
  const W = map === 'before' ? R.before : R.window, long = W.since && (W.until || sec()) - W.since > DAY / 2, part = L => ({ c: sum(L.map(f => f.c)), r: sum(L.map(f => f.r)) }), rate = q => q.r / q.c, best = L => L.reduce((a, b) => rate(b) > rate(a) ? b : a), A = WAYS.map((name, i) => { const L = F.filter(f => f.el >= 10 && f.el < 80 && Math.floor(((f.az + f.wide / 2) / 45 + .5) % 8) === i); return { name, L, ...part(L) }; }).filter(q => q.c >= 30);
  if (!long || A.length < WAYS.length / 2 || !sum(A.map(q => q.r))) return 'It takes a day or two until this says something.'; const top = best(A), high = best([['low above the horizon', 10, 30], ['30\u00B0 to 60\u00B0 up', 30, 60], ['high up', 60, 80]].map(([name, a, z]) => ({ name, ...part(top.L.filter(f => f.el >= a && f.el < z)) })).filter(q => q.c >= 8).concat({ name: '', c: 1, r: 0 })), deaf = A.filter(q => rate(q) < .1 * rate(top)).map(q => q.name);
  return `Best towards the ${top.name}${high.name ? `, ${high.name}` : ''}.${deaf.length ? ` Next to nothing from the ${deaf.length > 1 ? `${deaf.slice(0, -1).join(', ')} and ${deaf.at(-1)}` : deaf[0]}, although satellites were there.` : A.length === WAYS.length ? ' It hears something from every side.' : ''}`;
}

/* ---- how can I receive better? First what is wrong at this station, then what helps everywhere ---- */
function tips() {
  const S = state(); if (!S) return; const H = S.health || {}, mean = L => sum(L) / L.length, C = Object.values(S.bands).filter(b => b.ctl_db), L = [];
  if (slow(H)) L.push(own(H) && newest(H) ? ['Tell us about this computer', `Only ${num(H.looks_per_s)} snapshots per second arrive, although the board has the newest firmware and can send up to ${own(H)}. Does it share a USB hub with others? If not, please tell us which computer this is.`, () => window.open('https://github.com/Keven-Crick/esp32-space-observatory/issues/new/choose', '_blank', 'noopener'), 'Write to us']
    : [own(H) ? 'Flash the new firmware' : 'Use the other socket', `${own(H) ? 'The board' : 'This one'} delivers ${num(H.looks_per_s)} snapshots per second. ${faster(H)}. More snapshots find more satellites.${own(H) ? ' You can flash it at ListenToSpace.com/#get.' : ''}`]);
  if (C.length > 2 && C.every(b => mean(b.avg_db) - mean(b.ctl_db) < .5)) L.push(['Check the plug of the antenna', 'With the antenna switched off, every band looks the same as with it. Is the plug pressed on, and is ANTENNA=1 in the file .env?']);
  L.push(['Mind the glass', 'Many modern windows have an invisible metal coating that blocks much of the signal. Try the same place with the window open.']);
  L.push(['Aim with a signal that stands still', S.choices.includes('2320-2345') ? 'SiriusXM stands in the southern sky all day. Turn the antenna until the number is highest.' : 'A phone mast shows within a second whether the antenna works.', () => { location.hash = '#aim'; }]);
  L.push(['Change one thing, then wait a day', 'Satellites come and go, so an hour says little. Tell this page when you have moved the antenna: the map starts anew, and the old one stays to compare.']);
  rows($('#n-tips'), L.slice(0, 4), q => q[0], q => { const li = el('li', '', el('b', '', q[0]), el('p')); if (q[2]) { const b = el('button', '', q[3] || 'Aim now'); b.type = 'button'; b.onclick = q[2]; li.append(b); } return li; }, (li, q) => put(li.children[1], q[1]), '');
}

function draw() { if (!R || !open) return; fresh(); pace(); sight(); tips(); }
async function load() { if (!open || document.hidden) return; if (!state()) { setTimeout(load, 500); return; } try { R = await get('api/records'); } catch { return; } draw(); }
$('#n-all').onclick = () => { all = !all; fresh(); }; $('#n-whose').onclick = e => { if (e.target.dataset?.v) { map = e.target.dataset.v; sight(); } };
/* it cannot be undone, so it asks once more */
$('#n-moved').onclick = async () => { const b = $('#n-moved'); if (sec() - asked > 6) { asked = sec(); put(b, 'Start a new map? Press again'); setTimeout(() => put(b, 'I have moved the antenna'), 6000); return; } asked = 0; const a = await post('api/records/moved', {}); put(b, a.error || 'A new map has begun'); map = 'd2c'; await load(); };
onView(v => { open = v === 'new'; load(); }); setInterval(load, 30000); document.addEventListener('visibilitychange', load); addEventListener('resize', draw);
})();
