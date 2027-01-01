/* card.js: a picture of this station to show around. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
   It is drawn in this browser and sent nowhere. The Earth and the orbits on it are decoration, made from the fixed numbers below, never from where a satellite is: a real sky would be as good as an address (observatory/guests.py).
   Only what draw() names can get on it: the board, the counts of one day, which kinds of signal there were, and that day. The names of the satellites and the area only if the owner asks for them. */
(() => {
'use strict';
const SIZE = { wide: [1920, 1080], tall: [1080, 1350] }, D = Math.PI / 180, { cos, sin, PI, hypot, min, max, round } = Math, INK = { starlink: '#34D399', siriusxm: '#F2B33D', navigation: '#5CC8FF' }, SANS = '-apple-system, BlinkMacSystemFont, "SF Pro Display", Inter, "Segoe UI", system-ui, sans-serif', FACE = [24, -38];
const SAYS = { starlink: ['Starlink Direct to Cell', 'satellites that also talk to phones'], siriusxm: ['SiriusXM', 'carrier energy on SiriusXM satellite frequencies (not decoded)'], navigation: ['Navigation satellites', 'heard by an optional GPS module, not by the ESP32'] };
/* kind, radius in Earth radii, inclination, node, where its satellite is, length of the trail, in degrees */
const ORBITS = [['starlink', 1.17, 53, 12, 38, 150], ['starlink', 1.17, 53, 74, 112, 130], ['starlink', 1.24, 43, 232, 66, 160], ['starlink', 1.2, 70, 318, 128, 120], ['starlink', 1.17, 53, 150, 20, 90], ['navigation', 1.62, 55, 40, 150, 130], ['navigation', 1.62, 55, 268, 62, 120], ['siriusxm', 1.9, 0, 0, 292, 150]];

/* seen from above FACE: x to the right, y up, z towards the eye */
function turn(x, y, z) { const a = -FACE[1] * D, b = FACE[0] * D, u = x * cos(a) - y * sin(a), v = x * sin(a) + y * cos(a); return [v, z * cos(b) - u * sin(b), u * cos(b) + z * sin(b)]; }
let dots = null;
function land() {                                             /* a dot for every 2.4 degrees of land */
  if (dots) return dots; const c = document.createElement('canvas'), w = c.width = 720, h = c.height = 360, g = c.getContext('2d', { willReadFrequently: true }); g.fillStyle = '#fff'; g.beginPath();
  for (const p of window.Sky3D.land()) p.forEach(([x, y], i) => i ? g.lineTo((x + 180) * 2, (90 - y) * 2) : g.moveTo((x + 180) * 2, (90 - y) * 2)); g.fill('evenodd'); const px = g.getImageData(0, 0, w, h).data; dots = [];
  for (let la = -84; la <= 84; la += 2.4) { const n = max(1, round(150 * cos(la * D))); for (let i = 0; i < n; i++) { const lo = -180 + 360 * (i + .5) / n; if (px[(Math.floor((90 - la) * 2) * w + Math.floor((lo + 180) * 2)) * 4 + 3] > 127) dots.push(turn(cos(la * D) * cos(lo * D), cos(la * D) * sin(lo * D), sin(la * D))); } }
  return dots;
}
function earth(g, X, Y, R) {
  let f = g.createRadialGradient(X, Y, R * .97, X, Y, R * 1.3); f.addColorStop(0, 'rgba(70,170,220,.34)'); f.addColorStop(.25, 'rgba(60,150,210,.12)'); f.addColorStop(1, 'rgba(40,120,200,0)'); g.fillStyle = f; g.beginPath(); g.arc(X, Y, R * 1.3, 0, 7); g.fill();
  f = g.createRadialGradient(X - R * .42, Y - R * .5, R * .05, X, Y, R); f.addColorStop(0, '#12303F'); f.addColorStop(.55, '#07141D'); f.addColorStop(1, '#02060A'); g.fillStyle = f; g.beginPath(); g.arc(X, Y, R, 0, 7); g.fill();
  for (const [x, y, z] of land()) { if (z < .03) continue; const lit = max(0, -.45 * x + .55 * y + .7 * z); g.globalAlpha = min(1, .16 + .95 * lit * min(1, z * 3)); g.fillStyle = lit > .78 ? '#DDF6FF' : '#8CC4DC'; g.beginPath(); g.arc(X + R * x, Y - R * y, R * .0088 * (.55 + .55 * z), 0, 7); g.fill(); } g.globalAlpha = 1;
  f = g.createLinearGradient(X - R, Y - R, X + R, Y + R); f.addColorStop(0, 'rgba(190,240,255,.95)'); f.addColorStop(.45, 'rgba(90,180,220,.35)'); f.addColorStop(.75, 'rgba(60,140,200,0)'); g.strokeStyle = f; g.lineWidth = R * .008; g.beginPath(); g.arc(X, Y, R, 0, 7); g.stroke();
}
function orbit(g, X, Y, R, [kind, r, inc, node, place, trail]) {
  const at = a => { const x = cos(a * D), y = sin(a * D) * cos(inc * D), z = sin(a * D) * sin(inc * D), n = node * D; return turn((x * cos(n) - y * sin(n)) * r, (x * sin(n) + y * cos(n)) * r, z * r); }, seen = p => p[2] > 0 || hypot(p[0], p[1]) > 1, c = INK[kind]; g.strokeStyle = c; g.lineCap = 'butt';
  const step = (a, b, w, k) => { const p = at(a), q = at(b); if (!seen(p) || !seen(q)) return; g.globalAlpha = k * (p[2] > 0 ? 1 : .45); g.lineWidth = w; g.beginPath(); g.moveTo(X + R * p[0], Y - R * p[1]); g.lineTo(X + R * q[0], Y - R * q[1]); g.stroke(); };
  for (let a = 0; a < 360; a += 1.5) step(a, a + 1.6, R * .0028, .2); for (let a = 0; a < trail; a += 1.5) step(place - trail + a, place - trail + a + 1.6, R * (.003 + .006 * a / trail), (a / trail) ** 1.6);
  const p = at(place), q = at(place + 1); if (!seen(p)) { g.globalAlpha = 1; return; } const x = X + R * p[0], y = Y - R * p[1], s = R * .034 * (p[2] > 0 ? 1 : .8), f = g.createRadialGradient(x, y, 0, x, y, s * 2.6); f.addColorStop(0, c); f.addColorStop(.35, `${c}66`); f.addColorStop(1, `${c}00`); g.globalAlpha = .75; g.fillStyle = f; g.beginPath(); g.arc(x, y, s * 2.6, 0, 7); g.fill();
  g.globalAlpha = 1; g.save(); g.translate(x, y); g.rotate(Math.atan2(p[1] - q[1], q[0] - p[0]) + PI / 2); for (const k of [-1, 1]) { g.fillStyle = '#7EA2E8'; g.fillRect(k * s * .75 - s * .5, -s * .2, s, s * .4); g.fillStyle = '#0B1630'; g.fillRect(k * s * .75 - s * .02, -s * .2, s * .04, s * .4); } g.fillStyle = '#FFFFFF'; g.fillRect(-s * .19, -s * .24, s * .38, s * .48); g.restore();
}

/* q: { board, day, demo, satellites, cells, broadcasts, kinds: [..], names: [..] or null, area: { name, km } or null } */
function draw(canvas, shape, q) {
  const [W, H] = SIZE[shape], wide = shape === 'wide', g = canvas.getContext('2d'); canvas.width = W; canvas.height = H; g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
  /* what the owner has ticked needs room: with a wide card the big number gives it, with a tall one the Earth */
  const more = (q.area ? 42 : 0) + (q.names?.length ? 88 : 0), big = wide ? 250 - more * .5 : 190, X = wide ? 1392 : 540, Y = wide ? 520 : 392 - more * .5, R = wide ? 300 : 214 - more * .33, M = wide ? 96 : 72, count = n => n.toLocaleString('en-US'), many = (n, one, more) => n === 1 ? one : more;
  /* small stars, the same on every card, and none behind the text */
  let seed = 7; const chance = () => (seed = seed * 16807 % 2147483647) / 2147483647; for (let i = 0; i < 170; i++) { const x = (wide ? .46 : 0) * W + chance() * W * (wide ? .54 : 1), y = chance() * (wide ? H : Y + R * 1.45), s = chance(); if (hypot(x - X, y - Y) < R * 1.05) continue; g.globalAlpha = .12 + .5 * s * s; g.fillStyle = '#CFE3F2'; g.beginPath(); g.arc(x, y, .7 + 1.1 * s, 0, 7); g.fill(); } g.globalAlpha = 1;
  const O = ORBITS.filter(o => q.kinds.includes(o[0])); g.save(); earth(g, X, Y, R); for (const o of O) orbit(g, X, Y, R, o); g.restore(); g.globalAlpha = 1;
  const say = (t, x, y, size, weight = 400, ink = '#F2F2F0', room = 1e9) => { g.textBaseline = 'alphabetic'; g.fillStyle = ink; do g.font = `${weight} ${size}px ${SANS}`; while (g.measureText(t).width > room && (size -= 1) > 14); g.fillText(t, x, y); return g.measureText(t).width; }, room = wide ? 860 : W - 2 * M;
  /* as many names as fit into two lines, and how many there are besides */
  const roll = (N, size) => { g.font = `400 ${size}px ${SANS}`; const L = ['']; let i = 0; for (; i < N.length; i++) { const left = N.length - i - 1, t = `${L.at(-1)}${L.at(-1) ? ' ' : ''}${N[i]}${left ? ',' : ''}`; if (g.measureText(L.length > 1 && left ? `${t} and ${left} more` : t).width <= (wide ? 780 : room)) L[L.length - 1] = t; else if (L.length < 2) { L.push(''); i--; } else break; } if (i < N.length) L[1] = `${L[1].replace(/,$/, '')} and ${N.length - i} more`; return L; };
  let y = wide ? 118 : 88; g.letterSpacing = '0px'; const w = say('ESP32 Space Observatory', M, y, wide ? 34 : 30, 600); if (q.demo) { const t = 'Demo, invented signals', s = wide ? 24 : 22; g.font = `600 ${s}px ${SANS}`; const b = g.measureText(t).width; const bx = wide ? M + w + 28 : W - M - b - 28; g.fillStyle = '#F2B33D'; g.beginPath(); g.roundRect(bx, y - s * 1.12, b + 28, s * 1.55, s); g.fill(); say(t, bx + 14, y, s, 600, '#000'); }
  y += wide ? 268 - more * .5 : 690 - more * 1.12; g.letterSpacing = `${-big * .04}px`; const n = say(count(q.satellites), M - big * .05, y, big, 600); g.letterSpacing = '0px';
  if (wide) { y += 72; say(`${many(q.satellites, 'satellite', 'satellites')} received`, M, y, 56, 600); y += 50; } else { say(many(q.satellites, 'satellite', 'satellites'), M + n + 26, y - 62, 54, 600); say('received', M + n + 26, y, 54, 600); y += 58; }
  say(`with an ${q.board}, on ${q.day} (UTC)`, M, y, wide ? 32 : 30, 400, '#B8BABD', room); if (q.area) { y += 42; say(`in the area ${q.area.name}, about ${q.area.km[0]} by ${q.area.km[1]} km`, M, y, wide ? 32 : 30, 400, '#B8BABD', room); }
  y += wide ? 98 - more * .1 : 84; const half = wide ? 400 : (W - 2 * M) / 2; [[q.cells, 'cells detected'], [q.broadcasts, 'broadcasts decoded']].forEach(([v, t], i) => { say(count(v), M + i * half, y, wide ? 62 : 56, 600); say(t, M + i * half, y + 40, 26, 400, '#8D9095', half - 20); }); y += 40;
  if (q.names?.length) { y += 20; for (const l of roll(q.names, 24)) { y += 34; say(l, M, y, 24, 400, '#B8BABD'); } }
  y += wide ? 74 - more * .06 : 66; for (const k of q.kinds) { const [name, what] = SAYS[k]; g.fillStyle = INK[k]; g.beginPath(); g.arc(M + 9, y - 10, 9, 0, 7); g.fill(); say(name, M + 36, y, 29, 600); if (wide) say(what, M + 36, y + 34, 24, 400, '#8D9095', room); else say(what, M + 36, y + 32, 23, 400, '#8D9095', room - 36); y += wide ? 84 - more * .05 : 78; }
  const foot = H - (wide ? 72 : 52); say('Receive only', M, foot, 26, 400, '#8D9095'); g.textAlign = 'right'; say('listentospace.com', W - M, foot, 26, 600, '#B8BABD'); g.textAlign = 'left';
}

/* the picture as a file, with nothing in it but pixels. Browsers may write what they like into a PNG: only its head, its data and its end are kept */
async function file(canvas) {
  const b = new Uint8Array(await (await new Promise(ok => canvas.toBlob(ok, 'image/png'))).arrayBuffer()), v = new DataView(b.buffer), parts = [b.subarray(0, 8)];
  for (let i = 8; i < b.length;) { const n = v.getUint32(i) + 12, k = String.fromCharCode(...b.subarray(i + 4, i + 8)); if (['IHDR', 'IDAT', 'IEND'].includes(k)) parts.push(b.subarray(i, i + n)); i += n; } return new Blob(parts, { type: 'image/png' });
}

/* ---- the dialog. Both boxes are off whenever it opens: what they add is decided anew for each picture ---- */
const { $, put, get, area, chip, press, state } = window.Observatory; let R = null, shape = 'wide', day = 0, url = null, made = null, newest = 0;
/* From a change on there is nothing to save until its picture is ready, neither by the buttons nor from the preview. The picture before can show what was just taken off, the area for example, and of two that are made at the same time the older one can be ready last */
async function make() {
  const mine = ++newest, go = $('#card-save'), give = $('#card-give'), pic = $('#card-img'); go.removeAttribute('href'); give.disabled = true; made = null; pic.onload = null; pic.setAttribute('aria-busy', true); [pic.width, pic.height] = SIZE[shape];
  await new Promise(ok => requestAnimationFrame(() => setTimeout(ok))); if (mine !== newest) return;      /* first the dialog and the pressed button show, then the drawing keeps a slow computer busy for up to a second */
  const S = state(), d = R.dates[day], c = document.createElement('canvas'), say = new Date(`${d.day}T12:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  draw(c, shape, { board: S.health?.chip ? chip(S.health) : 'ESP32', day: say, demo: S.mode === 'demo', satellites: d.proven.length, cells: d.cells, broadcasts: d.broadcasts, kinds: [d.proven.length && 'starlink', d.sxm && 'siriusxm', d.gnss && 'navigation'].filter(Boolean), names: $('#card-names').checked ? d.proven : null, area: S.site.set && $('#card-area').checked ? area(S.site.lat, S.site.lon) : null });
  const b = await file(c); if (mine !== newest) return; if (url) URL.revokeObjectURL(url); url = URL.createObjectURL(b); made = new File([b], `esp32-space-observatory-${d.day}.png`, { type: 'image/png' }); pic.onload = () => pic.removeAttribute('aria-busy'); pic.src = go.href = url; go.download = made.name; give.hidden = !navigator.canShare?.({ files: [made] }); give.disabled = false; put($('#card-note'), d.proven.length ? '' : 'No proven satellite on this day yet.');
}
$('#card-open').onclick = async () => {
  try { R = await get('api/records'); } catch { return; } const S = state(), [now, before] = R.dates.map(d => d.proven.length), a = area(S.site.lat, S.site.lon); day = now || !before ? 0 : 1; $('#card-day').hidden = !now || !before; press($('#card-day'), String(day));
  put($('#card-grid'), `My area, ${a.name}`); put($('#card-size'), `Shows your area, about ${a.km[0]} by ${a.km[1]} km.`); $('#card-area').parentNode.hidden = !S.site.set; $('#card-names').checked = $('#card-area').checked = false; $('#card-img').removeAttribute('src'); $('#card').showModal(); await make();
};
$('#card-shape').onclick = e => { if (e.target.dataset?.v) { shape = e.target.dataset.v; press($('#card-shape'), shape); make(); } }; $('#card-day').onclick = e => { if (e.target.dataset?.v) { day = +e.target.dataset.v; press($('#card-day'), String(day)); make(); } }; $('#card-names').onchange = $('#card-area').onchange = make;
$('#card-give').onclick = () => navigator.share({ files: [made] }).catch(() => { /* closed without choosing */ }); $('#card').onclick = e => { if (e.target === $('#card')) $('#card').close(); };
})();
