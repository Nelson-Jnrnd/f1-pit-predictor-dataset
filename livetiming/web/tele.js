// The race as on TV: the whole timing tower on the left, the track map and one driver on the right.
import { TYRES, blind, likely, place, plural } from './alerts.js';
import { esc, pct, team, tyre, units } from './draw.js';
import { racing } from './field.js';

const sec = s => s.toFixed(1).replace('.', ',');

function gap(c, race) {
  if (c.out) return racing(race) ? 'OUT' : '';
  if (c.pit) return 'stand';
  if (!racing(race)) { // practice and qualifying: the best laps
    const first = race.cars[0].best;
    return !c.best || !first ? '–' : c.pos === 1 ? `${Math.floor(c.best / 60)}:${sec(c.best % 60).padStart(4, '0')}` : c.best >= first ? '+' + sec(c.best - first) : '–';
  }
  if (!race.started) return '';
  if (c.pos === 1) return 'leader';
  return /^LAP/i.test(c.ahead) || !c.ahead ? '–' : units(c.ahead);
}

// The same row in words, for a screen reader.
function spoken(c, race, soon) {
  const t = TYRES[c.tyre], g = gap(c, race);
  return [c.pos && !c.out && place(c.pos), c.code, c.out ? 'abandon' : c.pit ? 'au stand' : '', t && `pneus ${t[2]}, ${plural(c.age ?? 0, 'tour')}`,
    !c.out && !c.pit && (g === 'leader' ? 'en tête' : g && g !== '–' && `écart ${g}`), soon && 'arrêt probable dans les 3 tours'].filter(Boolean).join(', ');
}

// Rows keep their element and slide to their new place, so a finger always opens the car it is on.
export class Tower {
  constructor(el) { Object.assign(this, { el, rows: {} }); }
  draw(race, sel, followed) {
    const { cars } = race, h = Math.floor(this.el.parentNode.clientHeight / (cars.length || 1) * 10) / 10;
    this.el.style.setProperty('--h', h + 'px');
    for (const n of Object.keys(this.rows)) if (!cars.some(c => c.num === +n)) { this.rows[n].remove(); delete this.rows[n]; }
    cars.forEach((c, i) => {
      let r = this.rows[c.num];
      if (!r) {
        r = this.rows[c.num] = document.createElement('button'); r.type = 'button'; r.dataset.car = c.num;
        r.innerHTML = '<span></span><b></b><span></span><em></em>'; this.el.append(r);
      }
      const soon = likely(c.p3, 3) && !c.pit && !blind(race), mine = followed.has(c.num);
      r.style.transform = `translateY(${i * h}px)`; r.style.setProperty('--team', team(c));
      r.className = [c.out && 'out', c.pit && 'pit', soon && 'soon', mine && 'mine', c.num === sel && 'sel'].filter(Boolean).join(' ');
      r.setAttribute('aria-pressed', c.num === sel); r.setAttribute('aria-label', spoken(c, race, soon) + (mine ? ', suivi' : ''));
      [c.out ? '' : String(c.pos ?? ''), esc(c.code), c.out ? '' : tyre(c.tyre), esc(gap(c, race))].forEach((v, j) => { const s = r.children[j]; if (s.v !== v) { s.v = v; s.innerHTML = v; } });
    });
  }
}

const trend = t => t == null ? '' : Math.abs(t) < .1 ? 'stable' : t < 0 ? 'se rapproche' : 's\'éloigne';

export function card(n, field, followed) {
  const { race } = field, c = field.car(n);
  if (!c) return '';
  const near = (x, word) => x ? `<button type="button" data-car="${x.car.num}"><i>${word}</i><b style="--team:${team(x.car)}">${esc(x.car.code)}</b><strong>${sec(x.gap)} s</strong><small>${trend(x.trend)}</small></button>` : '';
  const head = `<button type="button" id="detail" style="--team:${team(c)}" aria-label="Fiche de ${esc(c.code)}"><span>${c.out ? '–' : c.pos ?? ''}</span><b>${esc(c.code)}</b>${followed.has(c.num) ? '<s>★</s>' : ''}<em>${tyre(c.tyre)}${c.age ?? ''}</em><u>›</u></button>`;
  if (c.out) return `${head}<p>${racing(race) ? 'Abandon.' : 'Éliminé.'}</p>`;
  if (!racing(race)) return `${head}<p>${c.pit ? 'Au stand.' : 'En piste.'}</p>`;
  if (race.finished) return `${head}<p>${c.stops ? plural(c.stops, 'arrêt') : 'Aucun arrêt'}.</p>`;
  const [front, back] = race.started ? field.around(n) : [], g = field.ghost(n), hide = blind(race);
  const words = c.pit ? 'Au stand.' : hide ? 'Course neutralisée : pas d\'estimation d\'arrêt.'
    : g ? `S'il s'arrête : <b>${place(g.pos)}</b>${g.ahead ? `, ${sec(g.ahead.gap)} s derrière ${esc(g.ahead.car.code)}` : ''}${g.behind ? `${g.ahead ? ' et' : ','} ${sec(g.behind.gap)} s devant ${esc(g.behind.car.code)}` : ''}` : '';
  const chance = (p, laps) => `<b class="${likely(p, laps) ? 'hot' : ''}">${pct(p)}</b> d'ici ${laps} tours`;
  return `${head}<div class="around">${near(front, 'Devant')}${near(back, 'Derrière')}</div>${words ? `<p>${words}</p>` : ''}${c.p3 == null || c.pit || hide ? '' : `<p>Arrêt : ${chance(c.p3, 3)}, ${chance(c.p8, 8)}</p>`}`;
}

// ---- the track map, on a canvas

export class TrackMap {
  constructor(canvas) { Object.assign(this, { canvas, shown: {}, spots: {} }); }
  // The car nearest to a touch, or nothing.
  at(x, y) {
    const near = Object.entries(this.spots).map(([n, s]) => [Math.min(...s.map(([a, b]) => Math.hypot(a - x, b - y))), +n]).sort((a, b) => a[0] - b[0])[0];
    return near?.[0] < 34 ? near[1] : null;
  }
  size() {
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight, d = Math.min(devicePixelRatio || 1, 2.5);
    if (this.w !== w || this.h !== h || this.d !== d) { Object.assign(this, { w, h, d, fit: null }); this.canvas.width = w * d; this.canvas.height = h * d; }
    return w && h;
  }
  // Turn the circuit so that it fills the space it is given.
  frame(line) {
    if (this.fit && this.line === line) return this.fit;
    this.line = line; let best = null;
    for (let a = 0; a < 180; a += 5) {
      const r = a * Math.PI / 180, c = Math.cos(r), s = Math.sin(r), X = line.map(([x, y]) => x * c - y * s), Y = line.map(([x, y]) => -(x * s + y * c));
      const x0 = Math.min(...X), x1 = Math.max(...X), y0 = Math.min(...Y), y1 = Math.max(...Y), k = Math.min((this.w - 60) / (x1 - x0), (this.h - 60) / (y1 - y0));
      if (!best || k > best.k * 1.02) best = { k, c, s, x: this.w / 2 - k * (x0 + x1) / 2, y: this.h / 2 - k * (y0 + y1) / 2 };
    }
    return this.fit = best;
  }
  draw(field, sel, dt = 0) {
    if (!this.size()) return;
    const g = this.canvas.getContext('2d'), { race, track: { line } } = field, { w, h, d, shown } = this, f = this.frame(line), R = 6;
    const to = p => { const n = line.length, i = (p % 1 + 1) % 1 * n, a = Math.floor(i) % n, b = (a + 1) % n, u = i - Math.floor(i), x = line[a][0] + (line[b][0] - line[a][0]) * u, y = line[a][1] + (line[b][1] - line[a][1]) * u; return [f.x + f.k * (x * f.c - y * f.s), f.y - f.k * (x * f.s + y * f.c)]; };
    const path = (a, b) => { g.beginPath(); const n = Math.max(2, Math.ceil((b - a) * line.length)); for (let i = 0; i <= n; i++) g[i ? 'lineTo' : 'moveTo'](...to(a + (b - a) * i / n)); g.stroke(); };
    const ring = (x, y, r, fill, ink, width) => { g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = fill; g.fill(); g.lineWidth = width; g.strokeStyle = ink; g.stroke(); };
    g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, w, h); g.lineJoin = g.lineCap = 'round'; g.textAlign = 'center'; g.textBaseline = 'middle';

    // A car glides to its new estimate instead of jumping.
    const cars = [];
    for (const c of race.cars) {
      const at = field.place(c.num); let s = shown[c.num];
      if (!at) { delete shown[c.num]; continue; }
      if (s == null || dt <= 0) s = at.p; else { const e = ((at.p - s) % 1 + 1.5) % 1 - .5; s = Math.abs(e) > .12 ? at.p : s + e * Math.min(1, dt * 6); }
      cars.push({ c, p: shown[c.num] = (s % 1 + 1) % 1, sure: at.sure, me: c.num === sel });
    }
    cars.sort((a, b) => a.me - b.me || b.c.pos - a.c.pos);
    const mine = cars.find(x => x.me), ghost = mine && field.ghost(sel);

    g.strokeStyle = { red: '#ff4238', sc: '#ffd21f', vsc: '#ffd21f' }[race.finished ? '' : race.track] || '#5b6070'; g.lineWidth = 9; path(0, 1);
    g.strokeStyle = '#2b2e38'; g.lineWidth = 6; path(0, 1);
    if (ghost?.p != null) { g.strokeStyle = 'rgba(255,79,180,.75)'; g.lineWidth = 2; g.setLineDash([2, 7]); path(mine.p - ((mine.p - ghost.p) % 1 + 1) % 1, mine.p); g.setLineDash([]); }
    { const a = to(0), b = to(.002), u = Math.atan2(b[1] - a[1], b[0] - a[0]) + Math.PI / 2, x = 8 * Math.cos(u), y = 8 * Math.sin(u); g.beginPath(); g.moveTo(a[0] - x, a[1] - y); g.lineTo(a[0] + x, a[1] + y); g.strokeStyle = '#fff'; g.lineWidth = 2.5; g.stroke(); }

    const taken = [], spots = this.spots = {};
    for (const x of cars) {
      const [a, b] = x.xy = to(x.p), r = x.me ? R + 3 : x.c.pit ? R - 2 : R;
      g.globalAlpha = x.sure ? x.c.pit ? .6 : 1 : .35; ring(a, b, r, team(x.c), x.me ? '#fff' : '#0b0c10', x.me ? 3 : 1.5); g.globalAlpha = 1;
      spots[x.c.num] = [x.xy]; taken.push([a - r, b - r, 2 * r, 2 * r]);
    }
    if (ghost?.p != null) {
      const [x, y] = to(ghost.p); g.setLineDash([4, 3]); ring(x, y, R + 3, '#0b0c10', '#ff4fb4', 2.5); g.setLineDash([]);
      taken.push([x - 10, y - 10, 20, 20]); this.tag(g, taken, x, y, `${place(ghost.pos)} ?`, '#ff4fb4', '#0b0c10', 11, true);
    }
    for (const { c, xy, me } of cars.reverse()) {
      const at = this.tag(g, taken, ...xy, c.code, me ? '#fff' : 'rgba(20,22,29,.88)', me ? '#0b0c10' : '#fff', me ? 13 : 11, me);
      if (at) spots[c.num].push(at);
    }
  }
  // A name goes where nothing is yet. Without room, only the chosen car keeps its name.
  tag(g, taken, x, y, text, bg, ink, size, must) {
    g.font = `700 ${size}px Titillium,sans-serif`; const tw = g.measureText(text).width + 8, th = size + 5, r = 11;
    const at = [[r, -th / 2], [-r - tw, -th / 2], [-tw / 2, -r - th], [-tw / 2, r], [r, -r - th], [-r - tw, r], [r, r], [-r - tw, -r - th]].map(([a, b]) => [x + a, y + b, tw, th]);
    const inside = at.filter(b => b[0] > 1 && b[1] > 1 && b[0] + tw < this.w - 1 && b[1] + th < this.h - 1);
    const free = inside.find(b => !taken.some(k => k[0] < b[0] + tw && b[0] < k[0] + k[2] && k[1] < b[1] + th && b[1] < k[1] + k[3])) || must && (inside[0] || at[0]);
    if (!free) return null;
    taken.push(free); g.fillStyle = bg; g.beginPath(); g.roundRect(...free, 4); g.fill(); g.fillStyle = ink; g.fillText(text, free[0] + tw / 2, free[1] + th / 2 + 1);
    return [free[0] + tw / 2, free[1] + th / 2];
  }
}
