// One picture of the race comes in, from the live server or from a replay file. The page only draws it.
const $ = id => document.getElementById(id);
const TYRES = { SOFT: ['S', '#e0322b', 'tendres'], MEDIUM: ['M', '#f2c200', 'médiums'], HARD: ['H', '#ffffff', 'durs'], INTERMEDIATE: ['I', '#35a845', 'intermédiaires'], WET: ['W', '#2f7de0', 'pluie'] };
const TRACK = { sc: 'Safety car', vsc: 'Safety car virtuelle', red: 'Drapeau rouge', yellow: 'Drapeau jaune' };
const CUT = { 3: 0.4, 8: 0.5 }; // from this chance on, the bar is solid: same cuts as the race map
let horizon = 3, open = new Set(), race = null, cars = {}, heard = 0, linked = false;

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
const plural = (n, word) => `${n} ${word}${n > 1 ? 's' : ''}`;
const pct = p => (p < 0.01 ? '<1' : p > 0.99 ? '>99' : Math.round(p * 100)) + ' %';
const tyre = name => { const t = TYRES[name]; return t ? `<span class="tyre" style="--t:${t[1]}" title="Pneus ${t[2]}">${t[0]}</span>` : '<span class="tyre" title="Pneu pas encore annoncé">?</span>'; };
const gap = car => {
  const g = car.pos === 1 || /^LAP/i.test(car.gap) ? 'leader' : (car.ahead || car.gap || '–');
  return g.replace('.', ',').replace(/(\d+) ?L(AP)?S?$/i, (_, n) => plural(+n, 'tour'));
};

function chance(car) {
  if (car.out) return '<span class="chance none"><em>abandon</em></span>';
  if (car.pit) return '<span class="chance none"><em>au stand</em></span>';
  const p = car['p' + horizon];
  if (p == null) return '<span class="chance none"><em>–</em></span>';
  return `<span class="chance${p >= CUT[horizon] ? ' hot' : ''}"><u style="--p:${p}"></u><em>${pct(p)}</em></span>`;
}

function details(car) {
  const seen = race.laps || 1, sets = car.sets.filter(s => s[1] <= Math.max(car.lap, 1));
  const strip = sets.map(([name, from], i) => {
    const to = sets[i + 1] ? sets[i + 1][1] : Math.max(car.lap, from) + 1, t = TYRES[name];
    return `<span style="width:${(to - from) / seen * 100}%;${t ? `--t:${t[1]}` : ''}">${t ? t[0] : '?'}</span>`;
  }).join('');
  const p = car.p3 == null ? '' : `<p>Arrêt dans les 3 tours : <b>${pct(car.p3)}</b>. Dans les 8 tours : <b>${pct(car.p8)}</b>. Plus aucun arrêt : <b>${pct(car.none)}</b>.</p>`;
  return `<div class="more">${p}<p>${esc(car.team)}. ${car.stops ? plural(car.stops, 'arrêt') : 'Aucun arrêt'}. Écart avec le premier : ${car.pos === 1 ? 'aucun' : esc(car.gap.replace('.', ',')) || 'inconnu'}.</p><div class="sets" role="img" aria-label="Pneus utilisés">${strip}</div></div>`;
}

function state() {
  if (!race) return;
  const silence = Math.round((Date.now() - heard) / 1000) + (race.silence || 0);
  const lost = !linked || race.connected === false;
  $('state').className = lost ? 'lost' : '';
  $('state').textContent = race.file ? `Rejeu, ${race.time?.slice(11, 19) || ''} UTC`
    : lost ? `Connexion perdue. Dernières données il y a ${silence} s.`
      : race.finished ? 'Course terminée' : `${race.replay ? 'Rejeu' : 'En direct'}${silence > 15 ? `, rien reçu depuis ${silence} s` : ''}`;
}

function draw() {
  if (!race) return;
  $('name').textContent = race.name || 'Live timing';
  $('lap').textContent = race.finished ? 'Arrivée' : race.started ? `Tour ${race.lap}${race.laps ? '/' + race.laps : ''}` : 'Avant le départ';
  $('track').hidden = !TRACK[race.track] || race.finished;
  $('track').textContent = TRACK[race.track] || '';
  for (const h of [3, 8]) $('h' + h).setAttribute('aria-pressed', h === horizon);
  // Keep the focus on the same car when the order changes.
  const focus = document.activeElement?.dataset?.car;
  $('cars').innerHTML = race.cars.map(c => `<li><button class="row${c.out ? ' out' : ''}" type="button" data-car="${c.num}" aria-expanded="${open.has(c.num)}">
    <span class="car"><i>${c.out ? '' : c.pos ?? ''}</i><b style="--team:#${/^[0-9a-f]{6}$/i.test(c.color) ? c.color : '888888'}">${esc(c.code)}</b></span>
    <span class="set">${tyre(c.tyre)}${c.age ?? ''}</span><span class="gap">${c.out ? '' : esc(gap(c))}</span>${chance(c)}</button>${open.has(c.num) ? details(c) : ''}</li>`).join('');
  if (focus) document.querySelector(`[data-car="${focus}"]`)?.focus({ preventScroll: true });
  $('about').textContent = race.forecast
    ? 'La barre pleine signale au moins 40 % dans les 3 tours, ou 50 % dans les 8. En 2026, ces alertes étaient justes 40 % et 58 % du temps. Les chances changent à chaque passage sur la ligne.'
    : 'Pas de chances d\'arrêt pour cette séance.';
  $('control').hidden = !race.messages.length;
  $('messages').innerHTML = race.messages.map(m => `<li><small>${m.lap ? 'Tour ' + m.lap : ''}</small><span lang="en">${esc(m.text)}</span></li>`).join('');
  state();
}

$('cars').onclick = e => {
  const n = +e.target.closest('.row')?.dataset.car;
  if (!n) return;
  open.has(n) ? open.delete(n) : open.add(n);
  draw();
};
for (const h of [3, 8]) $('h' + h).onclick = () => { horizon = h; draw(); };

// Apply a change to the picture. A car that never appeared before is added.
function take({ cars: moved = {}, ...rest }) {
  Object.assign(race, rest);
  for (const [n, c] of Object.entries(moved)) cars[n] = { ...cars[n], ...c };
  race.cars = Object.values(cars).sort((a, b) => a.out - b.out || (a.pos ?? 99) - (b.pos ?? 99));
}
const clear = () => { race = { messages: [], cars: [] }; cars = {}; };

function live() {
  const source = new EventSource('live'); // the browser reconnects by itself
  const got = e => { take(JSON.parse(e.data)); heard = Date.now(); linked = true; draw(); };
  source.addEventListener('picture', e => { clear(); got(e); });
  source.addEventListener('changes', got);
  source.onerror = () => { linked = false; state(); if (!race) $('state').textContent = 'Serveur injoignable, nouvel essai…'; };
  setInterval(state, 1000);
}

async function replay(file) {
  const frames = await (await fetch(file)).json(), speeds = [1, 5, 20, 60];
  let at = -1, clock = 0, speed = 20, playing = false, last = 0;
  const go = t => {
    clock = Math.max(frames[0][0], Math.min(t, frames.at(-1)[0]));
    if (at >= 0 && frames[at][0] > clock) at = -1;
    if (at < 0) { clear(); race.file = race.connected = true; }
    while (at + 1 < frames.length && frames[at + 1][0] <= clock) take(frames[++at][1]);
    linked = true; $('seek').value = clock; draw();
  };
  const play = on => { playing = on; last = performance.now(); $('play').textContent = on ? '❚❚' : '▶'; $('play').setAttribute('aria-label', on ? 'Pause' : 'Lancer'); };
  $('player').hidden = false; $('seek').min = frames[0][0]; $('seek').max = frames.at(-1)[0]; $('speed').textContent = '×' + speed;
  $('play').onclick = () => play(!playing);
  $('speed').onclick = () => { speed = speeds[(speeds.indexOf(speed) + 1) % speeds.length]; $('speed').textContent = '×' + speed; };
  $('seek').oninput = e => go(+e.target.value);
  setInterval(() => { const now = performance.now(); if (playing) { go(clock + (now - last) / 1000 * speed); if (at === frames.length - 1) play(false); } last = now; }, 250);
  go((frames.find(f => f[1].lap >= 12) || frames[0])[0]); // open in the middle of the action, before the first stops
}
document.body.dataset.replay ? replay(document.body.dataset.replay) : live();
