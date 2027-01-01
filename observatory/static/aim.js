/* aim.js: one signal, live, for somebody who holds an antenna in one hand and looks at a phone or a laptop. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
   GET /api/aim has the targets, POST /api/rx/aim starts and stops, GET /api/aim/live sends the values, about ten a second (observatory/aim.py). They live in the memory of this page and nowhere else.
   Green is the radio of the ESP32, blue is a GPS module: that is another receiver with another antenna. */
(() => {
'use strict';
const { $, el, put, get, post, now, span, num, canvas, onView, state: station } = window.Observatory;
/* What a real antenna gives that nobody touches (ESP32-C6, 31 December 2026): 1.4 to 6 dB, and it jitters by up to 0.6 dB. So a change of less than CALM dB is no trend, and up to EVEN dB below the best is as good as the best. The best, the words and the curve are the mean of SLOW seconds: the highest jitter would be a best that no place reaches again. A best below FAINT is no good place: so much is there without any signal, too (0.0 to 0.4 dB on an ESP32-S3 between two satellites). DRIFT: the same as EVEN for a GPS module, whose mean of the four strongest wandered by 2.8 dB-Hz within two minutes. FULL: where the dial ends, as long as nothing is stronger */
const CALM = 1, EVEN = 1.5, SLOW = 1.5, FAINT = .5, DRIFT = 3, FULL = { siriusxm: 10, satellite: 5, masts: 10, mast: 10, gnss: 50 }, MINUTE = 60, SYSTEM = { GP: 'GPS', BD: 'BDS', GA: 'GAL', GL: 'GLO', GQ: 'QZS' }, mean = L => L.reduce((a, b) => a + b, 0) / L.length;
let info = null, target = null, source = null, values = [], best = null, state = null, mine = false, open = false, busy = false, refused = '', drawn = 0, eased = 0, said = 0, raf = 0, audio = null, loud = false, beeped = 0, wake = null;
const chosen = () => info?.targets.find(t => t.id === target), kind = () => chosen()?.kind || 'masts', gnss = () => kind() === 'gnss', running = () => !!info?.on && info.on === target && state?.state !== 'ended', counts = () => gnss() && values.length && values.at(-1).r.sats.every(q => q[2] === null), unit = () => counts() ? '' : gnss() ? ' dB-Hz' : ' dB', full = () => Math.max(counts() ? 16 : FULL[kind()], best ? best.v * (gnss() ? 1.06 : 1.25) : 0);
/* one number for each value: how far the target stands above the quiet parts of the band, or the mean of the four strongest satellites, of which a position needs four. A module that does not say how strong they are is judged by how many it hears */
const level = r => !r.sats ? r.db : r.sats.some(q => q[2] !== null) ? [0, 1, 2, 3].reduce((s, i) => s + (r.sats[i]?.[2] || 0), 0) / 4 : r.sats.length;

/* ---- what comes in ---- */
function take(r) {
  if (Array.isArray(r)) { values = []; best = null; r.forEach(take); return; }
  if (r.state) { state = r; if (info) info.on = r.state === 'ended' ? null : r.id; if (r.state === 'starting') { values = []; best = null; } if (r.state !== 'ended') target = r.id; else mine = false; targets(); return; }
  const v = { t: r.t, v: level(r), r }; values.push(v); while (values[0].t < r.t - MINUTE - 2) values.shift();
  /* m: for the needle, the number and the sound. c: calm, see SLOW. Until there are so many seconds, the best follows */
  const over = s => mean(values.filter(q => q.t > r.t - s).map(q => q.v)); v.m = over(r.sats ? .1 : .45); v.c = r.sats ? v.m : over(SLOW); if (!best || v.c > best.v || !r.sats && r.t - values[0].t < SLOW) best = { v: v.c, t: r.t }; if (loud) beep(v.m);
}
function listen() {
  if (source || !open || document.hidden) return; source = new EventSource('api/aim/live'); source.onmessage = e => { refused = ''; take(JSON.parse(e.data)); show(); };
  source.onerror = () => { if (source?.readyState === 2) { source = null; refused = 'Too many pages are listening. Close one of them, then load this page again.'; show(); } };
}
function hush() { source?.close(); source = null; }
async function ask() { if (!open || document.hidden) return; try { info = await get('api/aim'); } catch { return; } if (!chosen()) target = info.on || info.targets[0].id; if (info.on) target = info.on; targets(); show(); }
async function order(id) {
  busy = true; show(); const a = await post('api/rx/aim', { target: id }); busy = false; refused = a.error && station()?.health?.state === 'no board' ? 'The board does not answer' : a.error || '';      /* without a board the server repeats the words of the operating system, and the page Now says what to do */
  if (!a.error) { mine = !!id; if (info) info.on = id; if (id) { state = { state: 'starting', id }; values = []; best = null; stay(); } else { state = null; wake?.release?.(); wake = null; } } show();
}
/* the wake lock exists only on https and on localhost. Elsewhere the phone may lock, and the server waits a minute for it */
async function stay() { try { wake = await navigator.wakeLock?.request('screen'); } catch { wake = null; } }

/* ---- targets ---- */
function targets() {
  if (!info) return; const box = $('#targets'), sign = JSON.stringify(info.targets.map(t => [t.id, t.name])); if (box.said !== sign) { box.said = sign; box.replaceChildren(...info.targets.map(t => { const [name, ...more] = t.name.split(', '), b = el('button', '', name, more.length ? el('small', '', `${t.kind === 'mast' ? 'one mast, ' : ''}${more.join(', ')}`) : null); b.type = 'button'; b.dataset.id = t.id; b.onclick = () => { if (t.id === target) return; const on = running(); target = t.id; values = []; best = null; if (on) order(t.id); else state = null; targets(); show(); b.scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'smooth' }); }; return b; })); }
  for (const b of box.children) b.setAttribute('aria-pressed', b.dataset.id === target); put($('#good'), chosen()?.good_for || ''); $('#no-mast').hidden = info.targets.some(t => t.kind === 'masts' || t.kind === 'mast');      /* a board without an antenna switch has no whole band in this list */
}

/* ---- words ---- */
/* the last half second against the second and a half before it */
function trend() { const t = values.at(-1).t, a = values.filter(q => q.t > t - .6), b = values.filter(q => q.t <= t - .6 && q.t > t - 2.2), d = a.length && b.length ? mean(a.map(q => q.v)) - mean(b.map(q => q.v)) : 0; return d > CALM ? '\u25B2 rising' : d < -CALM ? '\u25BC falling' : 'steady'; }
function show() {
  if (!open) return; const v = values.at(-1), on = running(), live = on && v && now() / 1000 - v.t < 4, go = $('#a-go'), r = v?.r, off = best && v ? best.v - v.c : 0, near = counts() ? 1.5 : gnss() ? DRIFT : EVEN;
  put(go, on ? 'Stop' : 'Start'); go.classList.toggle('stop', on); go.disabled = busy; $('#a-reset').hidden = !best; $('#a-reset').disabled = !on;
  put($('#a-state'), !on ? v ? 'last value' : '' : !v ? 'getting ready' : !live ? 'waiting' : gnss() ? r.valid ? 'position found' : 'searching' : r.clip ? 'too strong' : trend());
  put($('#a-unit'), !v ? '' : counts() ? 'satellites heard' : gnss() ? 'dB-Hz, mean of the four strongest' : 'dB over the background');
  const word = refused || (state?.state === 'ended' && state.why) || (!on ? v ? 'Stopped' : 'Choose a target, then press Start' : !v ? 'The board finishes what it is doing, then it is yours' : !live ? 'No new values. It goes on by itself' : off < near ? best.v < FAINT ? 'Hardly a signal yet' : 'As good as your best' : 'below your best'), [far, says] = $('#a-word').children; put(far, word === 'below your best' ? `${num(off)}${unit() || ' satellites'} ` : ''); put(says, word);      /* a screen reader says when the words change, and leaves out the number: it changes ten times a second */
  put($('#a-best'), best ? `Best: ${num(best.v)}${unit()}, ${now() / 1000 - best.t < 1.5 ? 'just now' : `${span(now() / 1000 - best.t)} ago`}` : '');
  put($('#a-own'), !v ? '' : gnss() ? [r.valid ? `Position from ${r.used} satellites` : `${r.sats.length} heard, a position needs four strong ones`, r.pps && 'the pulse is there'].filter(Boolean).join(', ') : r.clip ? 'The signal is stronger than the board can show. Take a weaker target, or go further away from the mast.' : r.own === null ? best.v < FAINT ? 'Too weak to stand out from the noise. That is no fault: the station reads weaker signals than this. Try another place or another target.' : '' : v.c - r.own < .6 ? `With the antenna switched off it is the same. ${kind() === 'satellite' ? 'Between two satellites that is normal. Whether the antenna works, a phone mast shows at once.' : 'Is the antenna plugged in?'}` : `Without the antenna: ${num(r.own)} dB`);
  const mineToo = !/^(localhost|127\.|\[::1\])/.test(location.hostname); put($('#a-rest'), gnss() && r && r.pps === null ? '' : `While you aim, the station does nothing else, so it finds no new satellites. ${on && info?.left_s ? `It ends by itself in ${span(Math.max(60, info.left_s))}` : 'It ends by itself after 15 minutes'}, or a minute after this page is closed.`);
  const p = $('#a-phone'), t = mineToo ? wake ? '' : 'Your phone may lock its screen meanwhile. Unlock it, and this page goes on.' : info?.open ? `phone ${info.open}` : 'host'; if (p.said !== t) { p.said = t; p.replaceChildren(...(t.startsWith('phone ') ? ['With a phone in your hand it is easier. In the same network, open ', el('b', '', `${info.open}#aim`)] : t === 'host' ? ['With a phone in your hand it is easier. For that, start the observatory with ', el('b', '', '--host 0.0.0.0'), ' and open it under the address of this computer.'] : [t])); }
  bars(live ? r : null); if (!on || !v) number(v ? v.m : null); paint();
}
function number(v) { const e = $('#a-value'), [a, b] = v === null ? ['\u2013'] : num(v).split('.'), t = `${a}.${b}`; if (e.said === t) return; e.said = t; e.replaceChildren(a, ...(b && !counts() ? [el('small', '', `.${b}`)] : [])); }
/* every satellite of the GPS module, the four that count first */
function bars(r) {
  const box = $('#a-sats'); box.hidden = !gnss() || !r?.sats.length; if (box.hidden) return; const L = r.sats.slice(0, 12); while (box.children.length > L.length) box.lastChild.remove(); while (box.children.length < L.length) box.append(el('div', '', el('b'), el('i'), el('span'), el('span')));
  L.forEach(([k, n, s], i) => { const [b, bar, a, z] = box.children[i].children; put(b, s === null ? '' : String(s)); bar.style.height = `${s === null ? 40 : Math.min(100, s * 2)}%`; box.children[i].className = i < 4 ? 'top' : ''; put(a, SYSTEM[k] || k); put(z, String(n)); });
}

/* ---- pictures ---- */
const mix = (a, b, f) => a.map((v, i) => Math.round(v + (b[i] - v) * f)), INK = { radio: [[14, 74, 58], [52, 211, 153], [226, 255, 243]], module: [[16, 58, 92], [92, 200, 255], [232, 247, 255]] }, ink = x => { const [a, b, c] = INK[gnss() ? 'module' : 'radio']; return `rgb(${(x < .7 ? mix(a, b, x / .7) : mix(b, c, (x - .7) / .3)).join()})`; };
function paint() { if (!raf && open) raf = requestAnimationFrame(tick); }
function tick(t) {
  raf = 0; if (!open || document.hidden) return; const v = values.at(-1), on = running(), dt = Math.min(.1, (t - drawn) / 1000 || 0); drawn = t; eased += ((v ? v.m : 0) - eased) * (1 - Math.exp(-dt / .11));
  dial(v); trace(v); if (on && v && t - said > 110) { said = t; number(v.m); } if (on || Math.abs((v ? v.m : 0) - eased) > .02) raf = requestAnimationFrame(tick);
}
function dial(v) {
  const [g, w, h] = canvas($('#gauge')); if (!w) return; const X = w / 2, Y = h * .555, R = Math.min(w / 2, h * .555) - 8, N = 72, hi = full(), at = x => (135 + 270 * Math.min(1, Math.max(0, x))) * Math.PI / 180, own = (!gnss() && v?.r.own || 0) / hi, x = eased / hi; g.lineCap = 'round'; g.lineWidth = Math.max(2.4, R * .021);
  for (let i = 0; i <= N; i++) { const q = i / N, a = at(q), lit = v && q <= x, long = lit ? .8 : .845; g.strokeStyle = lit ? q <= own ? '#5B626C' : ink(q) : '#1B1F25'; g.beginPath(); g.moveTo(X + R * .93 * Math.cos(a), Y + R * .93 * Math.sin(a)); g.lineTo(X + R * long * Math.cos(a), Y + R * long * Math.sin(a)); g.stroke(); }
  if (best) { const a = at(best.v / hi), c = Math.cos(a), s = Math.sin(a); g.fillStyle = '#F2F2F0'; g.beginPath(); g.moveTo(X + R * .955 * c, Y + R * .955 * s); for (const k of [-1, 1]) g.lineTo(X + R * 1.03 * c - k * R * .035 * s, Y + R * 1.03 * s + k * R * .035 * c); g.closePath(); g.fill(); }
}
function trace(v) {
  const [g, w, h] = canvas($('#trace')); if (!w) return; const rem = parseFloat(getComputedStyle(document.documentElement).fontSize), hi = full(), L = 2.6 * rem, Rr = 0, T = .8 * rem, B = h - 1.5 * rem, end = v && running() ? Math.min(now() / 1000, v.t + 1) : v ? v.t : now() / 1000, x = t => w - Rr - (end - t) / MINUTE * (w - L - Rr), y = q => B - Math.max(0, q) / hi * (B - T); g.font = `${.875 * rem}px -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, system-ui, sans-serif`; g.textBaseline = 'middle';
  const step = [1, 2, 5, 10, 20].find(s => hi / s < (B - T) / (1.9 * rem)) || 20; for (let q = 0; q <= hi; q += step) { g.strokeStyle = q ? '#14171B' : '#2B3038'; g.lineWidth = 1; g.beginPath(); g.moveTo(L, y(q)); g.lineTo(w, y(q)); g.stroke(); g.fillStyle = '#8D9095'; g.fillText(q, 0, y(q)); }
  g.textAlign = 'center'; for (const s of [15, 30, 45]) g.fillText(`${s} s`, x(end - s), h - .55 * rem); g.textAlign = 'left'; if (!v) return;
  const dash = (q, c, name, up) => { g.setLineDash([6, 5]); g.strokeStyle = c; g.lineWidth = 1.4; g.beginPath(); g.moveTo(L, y(q)); g.lineTo(w, y(q)); g.stroke(); g.setLineDash([]); if (!name) return; const t = g.measureText(name).width; g.fillStyle = '#000B'; g.fillRect(L + 4, y(q) + (up ? -1.45 : .25) * rem, t + 8, 1.2 * rem); g.fillStyle = c; g.fillText(name, L + 8, y(q) + (up ? -.85 : .85) * rem); };
  if (!gnss() && v.r.own !== null) dash(v.r.own, '#7B818A', B - T > 8 * rem && 'without the antenna', true);      /* below the curve, and without its name on a phone: there it stands above, in words */
  g.save(); g.beginPath(); g.rect(L, 0, w - L, h); g.clip(); const P = values.filter((q, i) => gnss() || i % 2 === 0 || i === values.length - 1), path = () => { g.beginPath(); P.forEach((q, i) => i && q.t - P[i - 1].t < 3 ? g.lineTo(x(q.t), y(q.c)) : g.moveTo(x(q.t), y(q.c))); }, c = gnss() ? '92,200,255' : '52,211,153', f = g.createLinearGradient(0, T, 0, B); f.addColorStop(0, `rgba(${c},.34)`); f.addColorStop(1, `rgba(${c},.02)`);
  g.lineJoin = 'round'; path(); g.lineTo(x(P.at(-1).t), B); g.lineTo(x(P[0].t), B); g.fillStyle = f; g.fill(); path(); g.strokeStyle = `rgb(${c})`; g.lineWidth = 2.4; g.stroke(); g.restore();
  if (best) dash(best.v, '#F2F2F0', `best ${num(best.v)}`, y(best.v) > 2.2 * rem); g.fillStyle = '#F2F2F0'; g.beginPath(); g.arc(Math.min(w - 5, x(v.t)), y(v.c), 4.5, 0, 7); g.fill();
}

/* ---- sound: the closer to the best, the higher and the faster ---- */
function beep(v) {
  const near = Math.min(1, Math.max(0, best.v)) * (1 - Math.min(1, Math.max(0, (best.v - v) / (full() * .4)))), t = performance.now();      /* slow and low as long as even the best is hardly a signal */ if (t - beeped < 640 - 520 * near) return; beeped = t;
  const o = audio.createOscillator(), g = audio.createGain(), a = audio.currentTime; o.type = 'triangle'; o.frequency.value = 330 * 2 ** (1.7 * near); g.gain.setValueAtTime(0, a); g.gain.linearRampToValueAtTime(.3, a + .008); g.gain.setValueAtTime(.3, a + .05); g.gain.linearRampToValueAtTime(0, a + .085); o.connect(g).connect(audio.destination); o.start(a); o.stop(a + .1);
}
$('#a-sound').onclick = () => { loud = !loud; audio ||= new AudioContext(); if (loud) audio.resume(); $('#a-sound').setAttribute('aria-pressed', loud); put($('#a-sound'), loud ? 'Sound is on' : 'Sound is off'); };
$('#a-go').onclick = () => order(running() ? null : target); $('#a-reset').onclick = () => { const v = values.at(-1); best = v ? { v: v.c, t: v.t } : null; show(); };

onView(v => {
  const was = open; open = v === 'aim'; if (open === was) return;
  if (open) { ask(); listen(); show(); } else { hush(); if (mine && running()) order(null); }      /* whoever leaves this page does not aim any more, and the station can go on */
});
document.addEventListener('visibilitychange', () => { if (document.hidden) hush(); else if (open) { ask(); listen(); if (mine) stay(); } });
setInterval(ask, 5000); setInterval(() => { if (open && !document.hidden && values.length) show(); }, 500); addEventListener('resize', paint);
})();
