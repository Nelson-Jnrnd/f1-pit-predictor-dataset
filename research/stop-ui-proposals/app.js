// State, controls and routing shared by the three proposals.
{
  const $ = id => document.getElementById(id);
  const VIEWS = { duel, peloton, course };
  const seasons = new Map();
  let race = null, me = null, lap = 1, horizon = 8, truth = false, timer = null, saved = {};
  try { saved = JSON.parse(localStorage.getItem('stop-ui')) || {}; } catch {}
  if (saved.horizon === 3) horizon = 3;

  const viewName = () => (VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : 'duel');
  const act = {
    redraw: () => draw(),
    follow: car => { me = car; draw(); },
    goto: l => { const n = clamp(l); if (n !== lap) { lap = n; draw(); } },
  };
  const clamp = l => Math.min(race.laps - 1, Math.max(1, l));

  function draw() {
    if (!race) return;
    const name = viewName();
    if (document.body.dataset.view !== name) { document.body.dataset.view = name; $('view').innerHTML = ''; about(name); }
    $('car').value = me.number;
    $('lap').value = lap;
    $('lapn').textContent = `${lap} / ${race.laps}`;
    for (const h of [3, 8]) $(`h${h}`).setAttribute('aria-pressed', h === horizon);
    const track = Math.max(0, ...running(race, lap).map(x => x.row.track));
    const notes = [];
    if (track) notes.push(`${['', 'VSC en cours', 'Safety car en piste', 'Drapeau rouge'][track]} : les chances à 3 tours sont peu fiables dans cette situation.`);
    if (race.doubtful >= 5) notes.push(`Données douteuses : ${race.doubtful} arrêts de cette course semblent être de simples passages par les stands.`);
    $('alert').hidden = !notes.length;
    $('alert').textContent = notes.join(' ');
    VIEWS[name].draw($('view'), { race, lap, me, horizon, truth }, act);
    try { localStorage.setItem('stop-ui', JSON.stringify({ race: race.id, car: me.number, lap, horizon })); } catch {}
  }

  function about(name) {
    const a = VIEWS[name].about;
    $('about').innerHTML = `<h2>${a.title}</h2><p>${a.text}</p><dl><div><dt>Ce qu'on gagne</dt><dd>${a.gain}</dd></div><div><dt>Ce qu'on perd</dt><dd>${a.cost}</dd></div></dl>`;
    for (const link of document.querySelectorAll('nav a')) link.toggleAttribute('aria-current', link.hash === `#${name}`);
  }

  function setRace(next, wanted = {}) {
    race = next;
    lap = clamp(wanted.lap || Math.round(race.laps * 0.3));
    $('lap').max = race.laps - 1;
    $('car').innerHTML = [...race.cars].sort((a, b) => a.code.localeCompare(b.code)).map(c => `<option value="${esc(c.number)}">${esc(c.code)}, ${esc(c.team)}</option>`).join('');
    const field = running(race, lap);
    me = race.cars.find(c => c.number === (wanted.car || me?.number)) || field[Math.min(4, field.length - 1)]?.car || race.cars[0];
    $('race').value = race.id;
    draw();
  }

  function listRaces() {
    $('race').innerHTML = SEASONS.filter(s => seasons.has(s)).map(s => `<optgroup label="${s}">${seasons.get(s).map(r => `<option value="${esc(r.id)}">${esc(r.name)} ${s}</option>`).join('')}</optgroup>`).join('');
    if (race) $('race').value = race.id;
  }

  function play(on) {
    clearInterval(timer);
    timer = on ? setInterval(() => (lap >= race.laps - 1 ? play(false) : act.goto(lap + 1)), 900) : null;
    $('play').textContent = on ? '❚❚' : '▶';
    $('play').setAttribute('aria-label', on ? 'Mettre en pause' : 'Lancer la lecture');
  }

  function limits(c) {
    // Every figure comes from calibration.json, so a retrained model updates the text.
    const period = Object.keys(c.levels).sort().pop(), l = c.levels[period], p = v => `${Math.round(v * 100)}\u00a0%`;
    const line = (name, laps, v) => `« ${name} » (${LEVELS[laps].at * 100} % ou plus à ${laps} tours) était juste ${p(v.right)} du temps en ${period}, contre ${p(v.chance_level)} au hasard, et repérait ${p(v.stops_flagged)} des arrêts.`;
    $('limits').innerHTML = [
      line('Imminent', 3, l.imminent), line('Probable', 8, l.probable),
      'Une voiture sans alerte peut quand même s\'arrêter.',
      "L'outil prédit ce que les équipes vont faire, pas ce qu'elles devraient faire.",
      "Les écarts en secondes et le temps perdu aux stands ne sont pas dans les données. Aucune des trois vues ne dit donc si un undercut passerait.",
    ].map(t => `<li>${esc(t)}</li>`).join('');
  }

  const fail = () => { if (!race) $('view').innerHTML = '<p class="wait">Les données n\'ont pas pu être chargées. Recharge la page.</p>'; };
  $('race').onchange = e => { play(false); const [s] = e.target.value.split('-'); setRace(seasons.get(+s).find(r => r.id === e.target.value)); };
  $('car').onchange = e => race && act.follow(race.cars.find(c => c.number === e.target.value));
  $('lap').oninput = e => { if (race) { play(false); act.goto(+e.target.value); } };
  $('prev').onclick = () => { if (race) { play(false); act.goto(lap - 1); } };
  $('next').onclick = () => { if (race) { play(false); act.goto(lap + 1); } };
  $('play').onclick = () => race && play(!timer);
  for (const h of [3, 8]) $(`h${h}`).onclick = () => { horizon = h; draw(); };
  $('truth').onclick = e => {
    truth = !truth;
    e.currentTarget.setAttribute('aria-pressed', truth);
    e.currentTarget.textContent = truth ? 'Cacher les vrais arrêts' : 'Voir les vrais arrêts';
    draw();
  };
  addEventListener('hashchange', () => { draw(); scrollTo(0, 0); });
  let width = innerWidth;
  addEventListener('resize', () => { if (innerWidth !== width) { width = innerWidth; draw(); } });

  // Show the first season as soon as it is there, then add the others to the list.
  (async () => {
    const first = SEASONS.find(s => String(saved.race).startsWith(`${s}-`)) || SEASONS[0];
    seasons.set(first, await loadSeason(first));
    const races = seasons.get(first), old = races.find(r => r.id === saved.race);
    listRaces();
    if (old) setRace(old, saved);
    else setRace(races.find(r => r.id === '2025-4') || races[0], { lap: 12 });
    for (const s of SEASONS) if (!seasons.has(s)) { seasons.set(s, await loadSeason(s)); listRaces(); }
  })().catch(fail);
  loadCalibration().then(limits).catch(() => { $('limits').innerHTML = "<li>Les chiffres de fiabilité n'ont pas pu être chargés.</li>"; });
}
