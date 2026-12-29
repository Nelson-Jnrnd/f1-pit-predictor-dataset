// The page: where the pictures come from, what the phone remembers, and what is on screen.
import { TRACK, blind, missed, news, remember, silent } from './alerts.js';
import { esc, map, row, sheet, spoken, story } from './draw.js';

const $ = id => document.getElementById(id);
const FILE = document.body.dataset.replay;            // a replay page that needs no server
const TABS = [['course', 'Course', 'M4 6h16M4 12h16M4 18h16'], ['carte', 'Carte', 'M3 7h10M3 12h16M3 17h7M16 4v16'], ['fil', 'Fil', 'M12 4v16M12 7h7M12 13h5M12 7a1 1 0 1 0 0-.1'], ['reglages', 'Réglages', 'M4 8h9M17 8h3M4 16h3M11 16h9M15 6v4M9 14v4']];
const ALONE = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true, APPLE = /iPhone|iPad/.test(navigator.userAgent);

// ---- what this phone remembers
const save = JSON.parse((() => { try { return localStorage.getItem('live'); } catch { } })() || '{}');
const mine = { horizon: 3, delay: 0, awake: true, alerts: true, ...save, followed: new Set(save.followed) };
const keep = () => { try { localStorage.setItem('live', JSON.stringify({ ...mine, followed: [...mine.followed] })); } catch { } };

let race = null, cars = {}, before = null, told = {}, moves = {};
let mode = 'wait', tab = 'course', opened = null, player = null;
let soon = 0, stay = false, touched = null;
let source = null, heard = 0, linked = false, away = null, install = null, said = '';

function show(name) {
  mode = name;
  for (const id of ['wait', 'door', 'home', 'race']) $(id).hidden = id !== name;
  $('toasts').replaceChildren();
  scrollTo(0, 0);
  wake();
}

// ---- the picture

const clear = () => { race = { messages: [], cars: [] }; cars = {}; };

function take({ cars: moved = {}, ...rest }) {
  Object.assign(race, rest);
  for (const [n, c] of Object.entries(moved)) cars[n] = { ...cars[n], ...c };
  race.cars = Object.values(cars).sort((a, b) => a.out - b.out || (a.pos ?? 99) - (b.pos ?? 99));
}

// Compare with the previous picture: alerts, and arrows for the places won or lost during the last lap.
function compare(quiet) {
  if (before && !quiet && mode === 'race') {
    if (mine.alerts) news(before, race, mine.followed, told).forEach(toast);
    for (const c of race.cars) {
      const was = before.cars[c.num]?.pos;
      if (was && c.pos && was !== c.pos) moves[c.num] = { way: Math.sign(was - c.pos), until: race.lap + 1 };
    }
  }
  if (quiet) { told = silent(race); moves = {}; }
  before = remember(race);
}

function toast({ text, num, strong }) {
  const el = document.createElement('button');
  el.type = 'button'; el.textContent = text; el.className = strong ? 'strong' : '';
  el.onclick = () => { el.remove(); if (num) open(num); };
  $('toasts').append(el);
  while ($('toasts').children.length > 2) $('toasts').firstChild.remove();
  setTimeout(() => el.remove(), 8000);
  if (navigator.userActivation?.hasBeenActive) navigator.vibrate?.(strong ? [200, 100, 200] : 120);
}

// ---- drawing

// A finger or a keyboard may be on a button about to be replaced: wait for the finger, give the focus back.
function put(el, html) {
  if (el.html === html || el.contains(touched)) return;
  const old = document.activeElement, key = el.contains(old) && (old.id ? '#' + old.id : old.dataset.car ? `[data-car="${old.dataset.car}"]` : old.dataset.add ? `[data-add="${old.dataset.add}"]` : null);
  el.html = html; el.innerHTML = html;
  if (key) el.querySelector(key)?.focus({ preventScroll: true });
}
addEventListener('pointerdown', e => { touched = e.target; }, true);
for (const e of ['click', 'pointercancel']) addEventListener(e, () => { touched = null; }, true);
addEventListener('pointerup', () => setTimeout(() => { touched = null; }, 60), true); // the click comes just after

function draw() {
  if (mode !== 'race' || !race) return;
  $('lap').textContent = race.finished ? 'Arrivée' : race.started ? `Tour ${race.lap}${race.laps ? '/' + race.laps : ''}` : 'Avant le départ';
  $('name').textContent = [race.name, race.session !== 'Race' && race.session, race.rain && 'pluie'].filter(Boolean).join(', ');
  $('back').hidden = FILE || !(race.finished || player);
  // The status takes the place of the race's name: nothing moves under the finger when it changes.
  const status = !race.finished && TRACK[race.track];
  if (status) $('name').textContent = status + (blind(race) ? ', chances cachées' : '');
  document.querySelector('header').className = status ? race.track : '';
  state();
  ({ course, carte, fil, reglages })[tab]();
  if (opened) drawSheet();
}

function state() {
  if (!race) return;
  const silence = Math.round((Date.now() - heard) / 1000) + (race.silence || 0), quiet = silence > 20 && race.started && !race.finished;
  const [text, bad] = player ? ['Rejeu'] : soon > Date.now() ? [`Reprise dans ${Math.ceil((soon - Date.now()) / 1000)} s`] : !linked ? [`Coupé, ${silence} s`, true] : race.connected === false || quiet ? [`F1 muette, ${silence} s`, true]
    : race.finished ? ['Terminé'] : [(race.replay ? 'Simulé' : 'En direct') + (mine.delay ? ` −${mine.delay} s` : '')];
  $('state').textContent = text; $('state').className = bad ? 'bad' : '';
  $('state').setAttribute('aria-label', `${text}. Régler le décalage avec la télé`);
}

function course() {
  for (const h of [3, 8]) $('h' + h).setAttribute('aria-pressed', h === mine.horizon);
  // Rows are kept and moved, never rebuilt: a finger already on a row still opens the right car.
  const list = $('cars'), hide = blind(race), horizon = race.finished ? 0 : mine.horizon;
  $('tip').hidden = !!mine.read;
  race.cars.forEach((c, i) => {
    let el = list.querySelector(`:scope>[data-car="${c.num}"]`);
    if (!el) { el = document.createElement('li'); el.dataset.car = c.num; el.innerHTML = '<button type="button" class="row"></button>'; }
    if (list.children[i] !== el) list.insertBefore(el, list.children[i] || null);
    const move = moves[c.num]?.until > race.lap ? moves[c.num].way : 0;
    put(el.firstChild, row(c, horizon, mine.followed.has(c.num), move, hide));
    el.firstChild.setAttribute('aria-label', spoken(c, horizon, hide));
    el.className = (c.out ? 'out' : '') + (mine.followed.has(c.num) ? ' mine' : '');
  });
  while (list.children.length > race.cars.length) list.lastChild.remove();
  $('ends').hidden = !race.finished; $('within').hidden = race.finished;
  $('about').textContent = race.finished ? '' : race.forecast
    ? 'Barre foncée : au moins 40 % dans les 3 tours, ou 50 % dans les 8. En 2026, ces alertes étaient justes 40 % et 58 % du temps. L\'écart est celui avec la voiture de devant.'
    : 'Pas de chances d\'arrêt pour cette séance.';
}
const carte = () => put($('map'), race.started ? map(race, mine.followed) : '<p class="soft">La carte se remplit à partir du premier tour.</p>');
const fil = () => { $('f0').setAttribute('aria-pressed', !mine.all); $('f1').setAttribute('aria-pressed', !!mine.all); put($('feed'), story(race, mine.all)); };

function reglages() {
  const names = race.cars.filter(c => mine.followed.has(c.num)).map(c => c.code);
  put($('v-reglages'), `
    ${FILE || player ? '' : `<h2>Retard de la télé</h2>
    <p>Les données arrivent souvent avant l'image. L'app peut attendre ta télé, pour ne rien te gâcher.</p>
    <div class="delay"><button type="button" data-add="-5">−5</button><button type="button" data-add="-1">−1</button><b>${mine.delay} s</b><button type="button" data-add="1">+1</button><button type="button" data-add="5">+5</button></div>
    <button type="button" class="main" id="sync">Le premier passe la ligne sur ma télé</button>
    <p class="soft" id="synced" role="status">${said || 'Appuie à cet instant : l\'app calcule le retard toute seule. Valable jusqu\'à un tour de retard.'}</p>`}
    <h2>Pilotes suivis</h2>
    <p>${names.length ? names.join(', ') + '.' : 'Personne pour l\'instant : les alertes portent sur les 3 premiers.'} Touche une voiture puis « Suivre ».</p>
    <h2>Pendant la course</h2>
    <label class="switch"><input type="checkbox" id="alerts" ${mine.alerts ? 'checked' : ''}><span>Alertes à l'écran<small>Arrêts, abandons, safety car, drapeau rouge</small></span></label>
    <label class="switch"><input type="checkbox" id="awake" ${mine.awake ? 'checked' : ''}><span>Garder l'écran allumé<small>${navigator.wakeLock ? 'Pose le téléphone à côté de la télé' : 'Ce navigateur ne le permet pas'}</small></span></label>
    ${FILE ? '' : how()}${FILE || player || race.finished ? '' : '<button type="button" id="leave">Accueil et rediffusions</button>'}`);
}
const how = () => ALONE ? '' : `<h2>Comme une app</h2>${install ? '<button type="button" id="install">Installer sur ce téléphone</button>'
  : APPLE ? '<p>Dans Safari : touche Partager, puis « Sur l\'écran d\'accueil ».</p>' : '<p>Dans le menu du navigateur : « Ajouter à l\'écran d\'accueil ».</p>'}`;

function drawSheet() {
  const c = cars[opened];
  if (c) put($('sheet'), sheet(c, race, mine.followed.has(c.num)));
}
function open(num) { opened = +num; drawSheet(); if (!$('sheet').open) { $('sheet').showModal(); layer('sheet'); } }

function go(name) {
  tab = name;
  for (const [id] of TABS) { $('v-' + id).hidden = id !== tab; $('t-' + id).setAttribute('aria-current', id === tab ? 'page' : 'false'); }
  scrollTo(0, 0); draw();
}

// ---- between races

async function home(chosen) {
  stay = chosen === true; stop();
  const r = await fetch('home').catch(() => null);
  if (r?.status === 401) return show('door');
  if (!r?.ok) { $('waiting').textContent = 'Serveur injoignable. Nouvel essai dans 5 secondes…'; show('wait'); return setTimeout(home, 5000); }
  const { next, replays } = await r.json(), day = (d, o) => new Intl.DateTimeFormat('fr', o).format(new Date(d)), n = next[0];
  const left = n && Math.ceil((new Date(n.start) - Date.now()) / 864e5), when = left > 1 ? `dans ${left} jours` : left === 1 ? 'dans moins de 24 h' : 'aujourd\'hui';
  $('home').innerHTML = `<h1>Live F1</h1>
    ${n ? `<div class="card"><small>Prochaine course, ${when}</small><b>${esc(n.name)}</b><span>${day(n.start, { weekday: 'long', day: 'numeric', month: 'long' })} à ${day(n.start, { hour: '2-digit', minute: '2-digit' })}, heure de ton téléphone</span>
      <p>Ouvre l'app ce jour-là : elle passe en direct toute seule.</p></div>` : ''}
    <button type="button" id="last" hidden></button>
    <h2>Revoir une course</h2><p class="soft">Depuis le départ, sans dévoiler la suite.</p>
    <ul class="replays">${replays.map(x => `<li><button type="button" data-replay="${esc(x.id)}"><b>${esc(x.name)}</b><span>${day(x.date, { day: 'numeric', month: 'long', year: 'numeric' })}</span></button></li>`).join('')}</ul>
    ${how()}`;
  show('home'); live();
}
// Back from the phone closes the car, then leaves the replay, before it leaves the app.
const layer = name => { try { history.pushState({ layer: name }, ''); } catch { } };
addEventListener('popstate', e => { if ($('sheet').open) $('sheet').close(); else if (player && !FILE && e.state?.layer !== 'replay') home(); });
$('home').onclick = async e => {
  const b = e.target.closest('button');
  if (b?.id === 'last') { stay = false; show('race'); go('course'); }
  if (b?.id === 'install') install.prompt();
  if (b?.dataset.replay) {
    b.disabled = true; b.lastChild.textContent = 'Chargement…';
    try { stop(); await replay('replays/' + encodeURIComponent(b.dataset.replay)); }
    catch { b.disabled = false; b.lastChild.textContent = 'Échec du chargement. Touche pour réessayer.'; live(); }
  }
};
$('login').onsubmit = async e => {
  e.preventDefault();
  const r = await fetch('login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password: $('password').value }) }).catch(() => null);
  if (r?.ok) { $('password').value = ''; $('refused').textContent = ''; home(); }
  else $('refused').textContent = !r ? 'Serveur injoignable.' : r.status === 429 ? 'Trop d\'essais. Attends une minute.' : 'Mauvais mot de passe.';
};

// ---- live

function stop() {
  source?.close(); source = null; linked = false;
  if (player) { clearInterval(player); player = null; $('player').hidden = true; document.body.classList.remove('playing'); }
}

function live() {
  source?.close();
  const me = source = new EventSource(`live?delay=${mine.delay}`);
  let first = true;
  const got = e => {
    if (me !== source) return;
    if (e.type === 'picture') clear();
    take(JSON.parse(e.data)); heard = Date.now(); linked = true; soon = 0;
    compare(e.type === 'picture');
    if (first) { first = false; back(); }
    if (mode === 'home') {
      const running = race.name && !race.finished;
      if (running && !stay) { show('race'); go('course'); }
      else if (race.name) { $('last').hidden = false; $('last').className = running ? 'main' : ''; $('last').textContent = running ? `Revenir au direct : ${race.name}` : `Voir l'arrivée : ${race.name}`; }
    }
    draw();
  };
  // The server has just started and waits for the TV: keep what is on screen.
  me.addEventListener('soon', e => { soon = Date.now() + e.data * 1000; heard = Date.now(); linked = true; state(); });
  me.addEventListener('picture', got); me.addEventListener('changes', got);
  me.onerror = () => { linked = false; state(); if (me.readyState === EventSource.CLOSED && me === source) setTimeout(() => me === source && again(), 3000); };
}
// A stream closed for good: the server restarted, or it wants the password again.
async function again() {
  const r = await fetch('home').catch(() => null);
  if (r?.status === 401) { stop(); show('door'); } else live();
}
setInterval(() => {
  if (!source) return;
  state();
  if (!document.hidden && heard && Date.now() - heard > 25000) { heard = Date.now() - 1; linked = false; live(); } // the server speaks at least every 10 seconds
}, 1000);

// Some hosts stop a server that gets no request for a while, and an open stream does not count as one.
setInterval(() => { if (source && !document.hidden) fetch('health').catch(() => { }); }, 300000);

// ---- the phone goes to sleep and comes back

document.addEventListener('visibilitychange', () => {
  if (document.hidden) { if (mode === 'race' && source && race?.started && !race.finished) away ??= { ...before, at: Date.now() }; return; }
  wake();
  if (source && (mode === 'race' || mode === 'home')) live(); // a phone cuts the stream while asleep, often without saying so
});
addEventListener('offline', () => { linked = false; state(); });
addEventListener('online', () => { if (source) live(); });
function back() {
  const was = away; away = null;
  if (!was || race.lap <= was.lap) return;
  const lines = missed(was, race, mine.followed);
  if (!lines.length) return;
  $('away').hidden = false;
  $('away').innerHTML = `<h2>Pendant ton absence, tours ${was.lap} à ${race.lap}</h2><ul>${lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul><button type="button">C'est vu</button>`;
  go('course');
}
$('away').onclick = e => { if (e.target.closest('button')) $('away').hidden = true; };

let lock = null;
async function wake() {
  const want = mine.awake && mode === 'race' && !document.hidden;
  try {
    if (want && (!lock || lock.released)) lock = await navigator.wakeLock?.request('screen');
    else if (!want && lock) { await lock.release(); lock = null; }
  } catch { } // refused, for example in battery saver
}

// ---- replay

async function replay(file) {
  const r = await fetch(file);
  if (!r.ok) throw new Error(r.status);
  const frames = await r.json(), speeds = [1, 5, 20, 60], start = frames[0][0], end = frames.at(-1)[0];
  let at = -1, clock = start, speed = 20, playing = false, last = 0;
  const goTo = (t, jump) => {
    clock = Math.max(start, Math.min(t, end));
    if (at >= 0 && frames[at][0] > clock) at = -1;
    if (at < 0) clear();
    while (at + 1 < frames.length && frames[at + 1][0] <= clock) { if (frames[at + 1][1].full) clear(); take(frames[++at][1]); if (!jump) compare(); }
    if (jump) compare(true);
    $('seek').value = clock; $('seek').setAttribute('aria-valuetext', `Tour ${race.lap}`); draw();
  };
  const play = on => { playing = on; last = performance.now(); $('play').textContent = on ? '❚❚' : '▶'; $('play').setAttribute('aria-label', on ? 'Pause' : 'Lancer'); };
  $('seek').min = start; $('seek').max = end; $('speed').textContent = '×' + speed;
  $('play').onclick = () => { if (at === frames.length - 1) goTo(start, true); play(!playing); };
  $('speed').onclick = () => { speed = speeds[(speeds.indexOf(speed) + 1) % speeds.length]; $('speed').textContent = '×' + speed; };
  $('seek').oninput = e => goTo(+e.target.value, true);
  player = setInterval(() => { const now = performance.now(); if (playing) { goTo(clock + (now - last) / 1000 * speed); if (at === frames.length - 1) play(false); } last = now; }, 250);
  $('player').hidden = false; $('away').hidden = true; document.body.classList.add('playing');
  if (!FILE) layer('replay');
  show('race'); goTo(start, true); go('course'); play(!FILE);
}

// ---- touches

$('tabs').innerHTML = TABS.map(([id, name, d]) => `<button type="button" id="t-${id}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>${name}</button>`).join('');
$('tabs').onclick = e => { const id = e.target.closest('button')?.id; if (id) go(id.slice(2)); };
for (const h of [3, 8]) $('h' + h).onclick = () => { mine.horizon = h; keep(); draw(); };
$('f0').onclick = () => { mine.all = false; keep(); draw(); };
$('f1').onclick = () => { mine.all = true; keep(); draw(); };
for (const id of ['cars', 'map', 'feed']) $(id).onclick = e => { const n = e.target.closest('[data-car]')?.dataset.car; if (n) open(n); };
$('state').onclick = () => go('reglages');
$('back').onclick = () => player ? history.back() : home();
$('sheet').onclick = e => {
  const b = e.target.closest('button');
  if (e.target === $('sheet') || b?.id === 'close') return $('sheet').close();
  if (b?.id === 'follow') { mine.followed.has(opened) ? mine.followed.delete(opened) : mine.followed.add(opened); keep(); draw(); }
  if (b?.dataset.car) open(b.dataset.car);
};
$('sheet').onclose = () => { opened = null; if (history.state?.layer === 'sheet') history.back(); };
$('tip').onclick = e => { if (e.target.closest('button')) { mine.read = true; keep(); draw(); } };
const delay = (s, text = '') => { said = text; mine.delay = Math.max(0, Math.min(120, Math.round(s))); keep(); draw(); live(); };
$('v-reglages').onclick = async e => {
  const b = e.target.closest('button');
  if (b?.dataset.add) delay(mine.delay + +b.dataset.add);
  if (b?.id === 'leave') await home(true);
  if (b?.id === 'install') install.prompt();
  if (b?.id === 'sync') {
    const { ago } = await fetch('sync').then(r => r.json()).catch(() => ({}));
    if (ago == null) { said = 'Aucune course en cours. Réessaie après le départ.'; draw(); }
    else if (ago > 120) { said = 'La mesure dépasse 2 minutes. Réessaie au prochain passage sur la ligne.'; draw(); }
    else delay(ago, ago < 1 ? 'Ta télé est presque en direct : aucun retard à attendre.' : `Réglé : ta télé a ${Math.round(ago)} s de retard. L'app attend maintenant autant.`);
  }
};
$('v-reglages').onchange = e => { mine[e.target.id] = e.target.checked; keep(); wake(); };
addEventListener('beforeinstallprompt', e => { e.preventDefault(); install = e; if (mode === 'home') home(stay); });

if (FILE) replay(FILE);
else { navigator.serviceWorker?.register('sw.js').catch(() => { }); home(); }
