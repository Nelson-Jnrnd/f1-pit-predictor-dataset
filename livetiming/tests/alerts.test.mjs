// Run with: node --test livetiming/tests/alerts.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import { missed, news, remember, silent } from '../web/alerts.js';

const car = (num, code, pos, more) => ({ num, code, pos, pit: false, out: false, stops: 0, p3: .1, sets: [['MEDIUM', 1]], ...more });
const race = (cars, more) => ({ lap: 10, track: 'green', finished: false, neutral: [], cars, ...more });
const four = (...more) => race(['LEC', 'HAM', 'NOR', 'VER'].map((c, i) => car(i + 1, c, i + 1, more[i])));
const texts = (a, b, followed = new Set(), told = {}) => news(remember(a), b, followed, told).map(x => x.text);

test('without followed drivers, the first three count', () => {
  assert.deepEqual(texts(four(), four({ pit: true }, {}, {}, { pit: true })), ['LEC rentre au stand']);
  assert.deepEqual(texts(four(), four({ pit: true }, {}, {}, { pit: true }), new Set([4])), ['VER rentre au stand']);
});
test('new tyres are told once the feed knows them, even when the car lost its place', () => {
  const told = {}, inside = four({ pit: true }), unknown = four({ pos: 9, stops: 1, sets: [['MEDIUM', 1], [null, 11]] }), known = four({ pos: 9, stops: 1, sets: [['MEDIUM', 1], ['HARD', 11]] });
  unknown.cars.push(unknown.cars.shift()); known.cars.push(known.cars.shift());
  texts(four(), inside, new Set(), told);
  assert.deepEqual(texts(inside, unknown, new Set(), told), []);
  assert.deepEqual(texts(unknown, known, new Set(), told), ['LEC repart 9e en durs']);
});
test('a likely stop is told once per set, together for all cars', () => {
  const told = {}, likely = four({ p3: .5 }, { p3: .45 });
  assert.deepEqual(texts(four(), likely, new Set(), told), ['Arrêt probable dans les 3 tours : LEC 50 %, HAM 45 %']);
  assert.deepEqual(texts(four(), likely, new Set(), told), []);
  assert.deepEqual(texts(four(), likely, new Set(), silent(likely)), []);
});
test('track status, without the yellow flags', () => {
  const as = track => race([], { track });
  assert.deepEqual([texts(as('green'), as('yellow')), texts(as('yellow'), as('sc')), texts(as('sc'), as('green'))], [[], ['Safety car'], ['Piste libre']]);
});
test('no chances while the race is neutral, no pit alerts outside a race', () => {
  const sc = four({ p3: .9 }); Object.assign(sc, { track: 'sc', forecast: true });
  assert.deepEqual(texts(four(), sc), ['Safety car']);
  assert.deepEqual(texts(four(), { ...four({ pit: true }), session: 'Qualifying' }), []);
});
test('coming back', () => {
  const now = four({ stops: 1, pos: 2, sets: [['MEDIUM', 1], ['HARD', 12]] }, { pos: 1 }, {}, { stops: 1 });
  now.neutral = [['vsc', 12, 13]];
  assert.deepEqual(missed(remember(four()), now, new Set([1])), ['Safety car virtuelle au tour 12', "LEC s'est arrêté : pneus durs, maintenant 2e", 'Autres arrêts : VER', 'HAM est en tête']);
});
