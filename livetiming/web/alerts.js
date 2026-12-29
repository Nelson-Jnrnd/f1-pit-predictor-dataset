// What is worth telling: compares two pictures of the race. Nothing here touches the page.
export const TRACK = { sc: 'Safety car', vsc: 'Safety car virtuelle', red: 'Drapeau rouge', yellow: 'Drapeau jaune' };
export const TYRES = { SOFT: ['S', '#e0322b', 'tendres'], MEDIUM: ['M', '#f2c200', 'médiums'], HARD: ['H', '#ffffff', 'durs'], INTERMEDIATE: ['I', '#35a845', 'intermédiaires'], WET: ['W', '#2f7de0', 'pluie'] };
export const CUT = { 3: 0.4, 8: 0.5 }; // from this chance on, the bar is solid: same cuts as the race map
export const likely = (p, laps) => p != null && Math.round(p * 100) >= CUT[laps] * 100; // rounded as shown, so 40 % always looks the same
// The model never learned to expect the rush to the pits of a neutral race: its chances are far too low there.
export const blind = race => !!race.forecast && ['sc', 'vsc', 'red'].includes(race.track);
export const place = n => n === 1 ? '1er' : `${n}e`;
export const plural = (n, word) => `${n} ${word}${n > 1 ? 's' : ''}`;

const neutral = track => track === 'yellow' ? 'green' : track;

export function watched(race, followed) {
  const mine = race.cars.filter(c => followed.has(c.num));
  return new Set((mine.length ? mine : race.cars.slice(0, 3)).map(c => c.num));
}

// What must be remembered of a picture to compare it with the next one.
export const remember = race => ({
  track: race.track, lap: race.lap, finished: race.finished, neutral: (race.neutral || []).length,
  cars: Object.fromEntries(race.cars.map(c => [c.num, { pit: c.pit, out: c.out, p3: c.p3, stops: c.stops, pos: c.pos }])),
});

// `told` keeps, per car, the stint already announced as close to a stop, and the stops whose new tyres are awaited.
export function news(before, race, followed, told) {
  const out = [], close = [], who = watched(race, followed);
  if (race.finished) return before.finished ? out : [{ text: `Arrivée : ${race.cars.slice(0, 3).map(c => c.code).join(', ')}` }];
  if (neutral(before.track) !== neutral(race.track)) out.push({ text: neutral(race.track) === 'green' ? 'Piste libre' : TRACK[race.track], strong: neutral(race.track) !== 'green' });
  if (/Practice|Qualifying|Shootout/.test(race.session)) return out; // in practice and qualifying, cars go in and out all the time
  for (const c of race.cars) {
    const was = before.cars[c.num], t = told[c.num] ??= {};
    if (!was) continue;
    // A car that comes in while it is watched stays watched until it is out again.
    if (who.has(c.num) && c.pit && !was.pit && !c.out) { out.push({ num: c.num, text: `${c.code} rentre au stand` }); t.waiting = true; }
    if (c.out) t.waiting = false;
    const last = c.sets.at(-1);
    if (t.waiting && !c.pit && last[0]) {
      t.waiting = false;
      if (c.stops) out.push({ num: c.num, text: `${c.code} repart ${c.pos ? place(c.pos) : ''} en ${TYRES[last[0]][2]}` });
    }
    if (!who.has(c.num)) continue;
    if (c.out && !was.out) out.push({ num: c.num, text: `${c.code} abandonne` });
    if (!blind(race) && likely(c.p3, 3) && !likely(was.p3, 3) && t.close !== c.stops) {
      t.close = c.stops;
      close.push(c);
    }
  }
  // Rivals often get there on the same lap: one message for all of them.
  if (close.length) out.push({ num: close[0].num, text: `Arrêt probable dans les 3 tours : ${close.map(c => `${c.code} ${Math.round(c.p3 * 100)} %`).join(', ')}` });
  return out;
}

// After a jump or a new connection, what is already on screen is not news.
export const silent = race => Object.fromEntries(race.cars.map(c => [c.num, { close: likely(c.p3, 3) ? c.stops : undefined, waiting: false }]));

// What happened between two pictures, for someone who comes back to the page.
export function missed(before, race, followed) {
  const who = watched(race, followed), lines = [], mine = [], others = [];
  for (const [kind, from] of (race.neutral || []).slice(before.neutral)) lines.push(`${TRACK[kind]} au tour ${from}`);
  for (const c of race.cars) {
    const was = before.cars[c.num];
    if (!was) continue;
    if (c.out && !was.out) lines.push(`${c.code} a abandonné`);
    if (c.stops > was.stops) (who.has(c.num) ? mine : others).push(c);
  }
  for (const c of mine) lines.push(`${c.code} s'est arrêté${c.sets.at(-1)[0] ? ` : pneus ${TYRES[c.sets.at(-1)[0]][2]}` : ''}, maintenant ${place(c.pos)}`);
  if (others.length) lines.push(`${mine.length ? 'Autres arrêts' : 'Arrêts'} : ${others.map(c => c.code).join(', ')}`);
  const first = race.cars.find(c => c.pos === 1);
  if (first && before.cars[first.num]?.pos !== 1) lines.push(`${first.code} est en tête`);
  return lines;
}
