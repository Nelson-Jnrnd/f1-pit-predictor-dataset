// Run with: node --test livetiming/tests/field.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Field, rejoin } from '../web/field.js';

const car = (num, pos, ahead, gap, more = {}) => ({ num, pos, ahead, gap, code: 'C' + num, lap: 10, last: 80, stops: 0, out: false, pit: false, ...more });
const race = (cars, more = {}) => ({ session: 'Race', started: true, lap: 11, laps: 50, track: 'green', loss: 20, points: [.25, .5, .75, 1], cars, ...more });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`);

test('a car moves at the pace of its last lap, and waits near the next point', () => {
  const f = new Field(); f.take(race([car(1, 1, '', 'LAP 11', { at: [800, 0] })]));
  f.t = 808; near(f.place(1).p, .25 + 8 / 80);
  f.t = 850; near(f.place(1).p, .5 + 2.5 / 80); assert.equal(f.place(1).sure, false);
});

test('past the line, a first point that was not announced does not hold the car', () => {
  const f = new Field(); f.take(race([car(1, 1, '', 'LAP 11', { at: [800, 3] })]));
  f.t = 830; near(f.place(1).p, 30 / 80);
});

test('a replay places the cars exactly between two passages', () => {
  const f = new Field(), at = (t, q) => [0, { cars: { 1: { at: [t, q] } } }]; f.load([at(800, 2), at(840, 0)]);
  f.take(race([car(1, 1, '', 'LAP 11')])); f.t = 820; near(f.place(1).p, 0);
});

test('under a safety car, cars slow down with the last stretch', () => {
  const f = new Field(), slow = more => race([car(1, 1, '', 'LAP 11', more)], { track: 'sc' });
  f.take(slow({ at: [760, 0] })); f.take(slow({ at: [800, 1] })); // 40 seconds for a quarter that takes 20
  f.t = 810; near(f.place(1).p, .5 + 10 / 80 / 2);
});

test('before the start the cars stand on the grid, and nobody is placed without news', () => {
  const f = new Field(); f.take(race([car(1, 1), car(2, 2)], { started: false })); assert.ok(f.place(1).p > f.place(2).p && f.place(2).p > .99);
  f.take(race([car(1, 1)])); f.t = 900; assert.equal(f.place(1), null);
  f.take(race([car(1, 1, '', '', { at: [800, 0], out: true })])); assert.equal(f.place(1), null);
});

test('what a stop would cost now', () => {
  const r = race([car(1, 1, '', 'LAP 11'), car(2, 2, '+15.0', '+15.0'), car(3, 3, '+3.0', '+18.0'), car(4, 4, '+7.0', '+25.0'), car(5, 5, '1L', '1L')]);
  const out = rejoin(r, 1, 20); assert.equal(out.pos, 3); assert.equal(out.ahead.car.num, 3); near(out.ahead.gap, 2); near(out.behind.gap, 5);
  const f = new Field(); f.take({ ...r, cars: r.cars.map(c => ({ ...c, at: [800, 1] })) }); f.t = 800; near(f.ghost(1).p, .25);
  f.take({ ...r, track: 'sc' }); assert.equal(f.ghost(1), null);
  f.take({ ...r, session: 'Qualifying' }); assert.equal(f.ghost(1), null);
});

test('a gap that shrinks, and no trend across a stop', () => {
  const f = new Field(), at = (lap, gap) => f.take(race([car(1, 1, '', 'LAP', { lap }), car(2, 2, '+' + gap, '+' + gap, { lap })]));
  at(8, 9); at(9, 8.5); at(10, 8); near(f.around(1)[1].trend, -.5); assert.equal(f.around(1)[0], null);
  at(11, 30); assert.equal(f.around(1)[1].trend, null);
});
