// Where every car is at a given second, and what follows from it. Nothing here touches the page.
// The pictures say when each car passed its latest timing point; between two points it moves at the pace of its last lap.
const STOPPED = ['sc', 'vsc', 'red'], RING = { length: 5000, pace: 90, ring: true, line: Array.from({ length: 120 }, (_, i) => [500 * Math.sin(i * Math.PI / 60), 500 * Math.cos(i * Math.PI / 60)]) };
const LATE = 2.5; // seconds a car may run past the next point while its passage is on the way to us
const number = text => /^\+?\d+(\.\d+)?$/.test(text || '') ? parseFloat(text) : null;
const turn = p => (p % 1 + 1) % 1;
const before = (list, t) => { let a = 0, b = list.length; while (a < b) { const m = (a + b) >> 1; list[m][0] <= t ? a = m + 1 : b = m; } return a - 1; };
export const racing = race => race.session === 'Race' || race.session === 'Sprint';

// Seconds behind the leader for every running car, or null. A lapped car is reached through the car ahead of it.
export function behind(race) {
  const out = {}; let last = 0;
  for (const c of race.cars) {
    if (c.out) continue;
    let s = c.pos === 1 ? 0 : number(c.gap);
    if (s == null && last != null && number(c.ahead) != null) s = last + number(c.ahead);
    out[c.num] = last = s;
  }
  return out;
}

// Where a car would come out if it stopped now, for a stop that costs `loss` seconds.
// Cars in the pits are losing time as well: those ahead are counted ahead, and never named as neighbours.
export function rejoin(race, num, loss, s = behind(race)) {
  const me = race.cars.find(c => c.num === num);
  if (!me || me.out || me.pit || s[num] == null || !race.started || race.finished) return null;
  const mine = s[num] + loss, others = race.cars.filter(c => !c.out && !c.pit && c.num !== num && s[c.num] != null).map(c => ({ car: c, gap: s[c.num] - mine }));
  const front = others.filter(o => o.gap <= 0).sort((a, b) => b.gap - a.gap), back = others.filter(o => o.gap > 0).sort((a, b) => a.gap - b.gap);
  const pits = race.cars.filter(c => !c.out && c.pit && s[c.num] != null && s[c.num] <= s[num]).length;
  return { pos: front.length + pits + 1, ahead: front[0] && { car: front[0].car, gap: -front[0].gap }, behind: back[0] };
}

export class Field {
  constructor() { this.reset(); }
  reset() { Object.assign(this, { race: { cars: [] }, passes: {}, whole: false, track: RING, t: 0, rate: 1, laps: {}, seconds: {} }); }
  // A replay knows its passages in advance, so cars move exactly between two points.
  load(frames) {
    this.reset(); this.whole = true;
    for (const [, { cars = {} }] of frames) for (const [n, c] of Object.entries(cars)) if (c.at) this.pass(n, c.at);
  }
  pass(n, at) { const l = this.passes[n] ??= []; if (!l.length || l.at(-1)[0] < at[0]) { l.push(at); if (!this.whole && l.length > 60) l.shift(); } }
  take(race) {
    if (!this.whole && this.race.points?.length !== race.points?.length) this.passes = {};
    this.race = race; this.seconds = behind(race);
    for (const c of race.cars) {
      if (c.at && !this.whole) this.pass(c.num, c.at);
      if (race.started && !c.pit && this.seconds[c.num] != null) (this.laps[c.num] ??= {})[c.lap] ??= this.seconds[c.num];
    }
    const paces = race.cars.map(c => c.last).filter(Boolean).sort((a, b) => a - b);
    this.pace = paces[paces.length >> 1] || this.track.pace;
  }
  // Time flows by itself between two pictures. Small differences are made up gently, large ones at once.
  tick(dt) { this.t += dt * this.rate; }
  sync(t) { const e = t - this.t; this.t += Math.abs(e) > 3 ? e : e * .3; }

  car(n) { return this.race.cars.find(c => c.num === +n); }
  lapTime(c) { return c.last && c.last < this.pace * 1.6 ? c.last : this.pace; }

  // Share of the lap done, or null when unknown. `sure` is false for a car not heard of for too long.
  place(n) {
    const c = this.car(n), { race, t } = this, F = race.points || [], N = F.length, grid = -(c?.pos || 20) * 8 / this.track.length;
    if (!c || c.out || !N || !racing(race) && c.pit) return null;
    if (!race.started) return racing(race) ? { p: turn(grid), sure: true } : null;
    const list = this.passes[n] || [], i = before(list, t), next = list[i + 1], T = this.lapTime(c);
    if (i < 0) {
      if (!racing(race) || t > 150 && !next) return null;
      return { p: turn(next ? grid + (F[next[1]] - grid) * Math.max(t, 0) / next[0] : Math.min(grid + Math.max(t, 0) / T * .8, F[0])), sure: true };
    }
    const [t0, q] = list[i], from = q === N - 1 ? 0 : F[q];
    if (q >= N || race.finished && !next && t - t0 > 15) return null; // home: no news after the flag
    if (next && next[1] < N) return { p: turn(from + (turn(F[next[1]] - from) || 1) * (t - t0) / (next[0] - t0)), sure: true };
    // The first point of a lap is often not announced: the next one counts then.
    const to = q >= N - 2 ? q === N - 1 ? F[Math.min(1, N - 1)] : 1 + F[0] : F[q + 1];
    let slow = 1;
    if (i && STOPPED.includes(race.track)) { const [a, b] = list[i - 1], r = (t0 - a) / ((turn(F[q] - F[b]) || 1) * T); if (r > 1 && r < 3) slow = r; }
    return { p: turn(Math.min(from + (t - t0) / T / slow, to + LATE / T)), sure: t - t0 < T * .6 };
  }

  // The car one pit stop behind itself: whoever is around it is who it would meet.
  ghost(n) {
    const { race } = this, me = this.car(n);
    if (!me || !racing(race) || STOPPED.includes(race.track) || me.stops && !(me.age >= 2) || race.lap < 2 || race.lap >= race.laps) return null;
    const r = rejoin(race, +n, race.loss || 22, this.seconds), at = r && this.place(n);
    return r && { ...r, p: at && turn(at.p - (race.loss || 22) / this.lapTime(me)) };
  }

  // Seconds per lap over the last laps: negative when `back` is closing in. Null if one of them stopped in between.
  trend(front, back, n = 5) {
    const a = this.laps[front] || {}, b = this.laps[back] || {};
    const g = Object.keys(b).map(Number).filter(l => a[l] != null).sort((x, y) => x - y).slice(-n).map(l => [l, b[l] - a[l]]);
    if (g.length < 3 || g.some(([l, s], i) => i && (l - g[i - 1][0] !== 1 || Math.abs(s - g[i - 1][1]) > 5))) return null;
    return (g.at(-1)[1] - g[0][1]) / (g.at(-1)[0] - g[0][0]);
  }
  around(n) {
    const on = this.race.cars.filter(c => !c.out), i = on.findIndex(c => c.num === +n), s = this.seconds;
    const side = (x, a, b) => x && i >= 0 && s[x.num] != null && s[n] != null ? { car: x, gap: Math.abs(s[x.num] - s[n]), trend: this.trend(a, b) } : null;
    return [side(on[i - 1], on[i - 1]?.num, n), side(on[i + 1], n, on[i + 1]?.num)];
  }
}
export { RING };
