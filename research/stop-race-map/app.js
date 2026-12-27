// State and controls.
{
  const $ = id => document.getElementById(id);
  const MAX = 6;
  const START = '2025-4'; // first race shown: it has every estimate, undercut included
  const seasons = new Map();
  let race = null, chosen = [], only = false, lap = 1, horizon = 8, truth = false, timer = null, saved = {};
  try { saved = JSON.parse(localStorage.getItem('race-map-2')) || {}; } catch {}
  if (saved.horizon === 3) horizon = 3;

  const act = {
    toggle: car => {
      if (chosen.includes(car)) chosen = chosen.filter(c => c !== car);
      else if (chosen.length < MAX) chosen = [...chosen, car];
      if (!chosen.length) only = false;
      draw();
    },
    goto: l => { const n = clamp(l); if (n !== lap) { lap = n; draw(); } },
  };
  const clamp = l => Math.min(race.laps - 1, Math.max(1, l));

  function draw() {
    if (!race) return;
    $('chips').innerHTML = chosen.map((c, i) => `<button type="button" data-car="${esc(c.number)}" style="--c:var(--c${i})" aria-label="Retirer ${esc(c.code)}">${esc(c.code)} <span aria-hidden="true">×</span></button>`).join('');
    const rest = race.cars.filter(c => !chosen.includes(c)).sort((x, y) => x.code.localeCompare(y.code));
    $('add').innerHTML = `<option value="">${chosen.length < MAX ? 'Ajouter une voiture' : `${MAX} voitures au maximum`}</option>` + rest.map(c => `<option value="${esc(c.number)}">${esc(c.code)}, ${esc(c.team)}</option>`).join('');
    $('add').disabled = chosen.length >= MAX;
    $('only').disabled = !chosen.length;
    $('only').setAttribute('aria-pressed', only);
    $('lap').value = lap;
    $('lapn').textContent = `${lap} / ${race.laps}`;
    for (const h of [3, 8]) $(`h${h}`).setAttribute('aria-pressed', h === horizon);
    const track = Math.max(0, ...running(race, lap).map(x => x.row.track));
    const notes = [];
    if (track) notes.push(`${['', 'VSC en cours', 'Safety car en piste', 'Drapeau rouge'][track]} : les chances à 3 tours sont peu fiables dans cette situation.`);
    if (race.doubtful >= 5) notes.push(`Données douteuses : ${race.doubtful} arrêts de cette course semblent être de simples passages par les stands.`);
    $('alert').hidden = !notes.length;
    $('alert').textContent = notes.join(' ');
    const state = { race, lap, chosen, only, horizon, truth };
    map.draw($('view'), state, act);
    compare.draw($('panel'), state);
    try { localStorage.setItem('race-map-2', JSON.stringify({ race: race.id, cars: chosen.map(c => c.code), lap, horizon })); } catch {}
  }

  function setRace(next, wanted = {}) {
    race = next;
    lap = clamp(wanted.lap || Math.round(race.laps * 0.3));
    $('lap').max = race.laps - 1;
    const field = running(race, lap), codes = wanted.cars || chosen.map(c => c.code);
    // Follow the driver, because a car number can change hands between seasons.
    chosen = codes.map(code => race.cars.find(c => c.code === code)).filter(Boolean).slice(0, MAX);
    if (!chosen.length && !wanted.cars) chosen = [field[1], field[2]].filter(Boolean).map(x => x.car);
    if (!chosen.length) only = false;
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
    // The middle of the scale is where the stated chances have been furthest from what happened.
    const seen = Object.keys(c.levels).filter(k => /^\d+$/.test(k)).sort().map(k => [k, c.within_8[k]?.find(b => b.band === '40-50%')]).filter(x => x[1]);
    const middle = seen.length ? [`Pour 40 à 50\u00a0% annoncés à 8 tours, l'arrêt a eu lieu dans ${seen.map(([k, b]) => `${p(b.seen)} des cas en ${k}`).join(' et ')}.${seen.every(([, b]) => b.seen < 0.4) ? ' Les chances sont donc trop hautes au milieu de l\'échelle.' : ''}`] : [];
    $('limits').innerHTML = [
      line('Imminent', 3, l.imminent), line('Probable', 8, l.probable),
      ...middle,
      ...(period === '2026' ? ["2026 était le test final, joué une seule fois avec le modèle figé. Les courses sont rejouées après coup, pas suivies en direct."] : []),
      'Une voiture sans alerte peut quand même s\'arrêter.',
      "L'outil prédit ce que les équipes vont faire, pas ce qu'elles devraient faire.",
      "Lis les chances d'undercut et d'overcut comme des chances, pas comme un oui ou un non. Elles viennent de vraies tentatives, donc de moments où une équipe a jugé que ça valait le coup.",
      "Pas d'estimation à 8 secondes d'écart ou plus, sur pneus pluie, sous safety car ou drapeau rouge, sur des pneus de moins de 5 tours, ni dans les 15 derniers tours.",
    ].map(t => `<li>${esc(t)}</li>`).join('');
  }

  const fail = () => { if (!race) $('view').innerHTML = '<p class="wait">Les données n\'ont pas pu être chargées. Recharge la page.</p>'; };
  $('race').onchange = e => { play(false); const [s] = e.target.value.split('-'); setRace(seasons.get(+s).find(r => r.id === e.target.value)); };
  const find = n => race.cars.find(c => c.number === n);
  $('add').onchange = e => { if (race && e.target.value) act.toggle(find(e.target.value)); };
  $('chips').onclick = e => { const b = e.target.closest('button'); if (b) { act.toggle(find(b.dataset.car)); ($('chips').querySelector('button') || $('add')).focus(); } };
  $('only').onclick = () => { only = !only; draw(); };
  $('lap').oninput = e => { if (race) { play(false); act.goto(+e.target.value); } };
  $('prev').onclick = () => { if (race) { play(false); act.goto(lap - 1); } };
  $('next').onclick = () => { if (race) { play(false); act.goto(lap + 1); } };
  $('play').onclick = () => race && play(!timer);
  for (const h of [3, 8]) $(`h${h}`).onclick = () => { horizon = h; draw(); };
  $('truth').onclick = e => {
    truth = !truth;
    e.currentTarget.setAttribute('aria-pressed', truth);
    draw();
  };
  let width = innerWidth;
  addEventListener('resize', () => { if (innerWidth !== width) { width = innerWidth; draw(); } });

  // Show the first season as soon as it is there, then add the others to the list.
  (async () => {
    const first = SEASONS.find(s => (saved.race || START).startsWith(`${s}-`)) || SEASONS[0];
    seasons.set(first, await loadSeason(first));
    const races = seasons.get(first), old = races.find(r => r.id === saved.race);
    listRaces();
    if (old) setRace(old, saved);
    else setRace(races.find(r => r.id === START) || races[0], { lap: 12 });
    for (const s of SEASONS) if (!seasons.has(s)) { seasons.set(s, await loadSeason(s)); listRaces(); }
  })().catch(fail);
  loadReliability().then(r => {
    const period = Object.keys(r.seasons).sort().pop(), { undercut, overcut } = r.seasons[period];
    compare.reliability = { period, undercut: undercut.green, overcut: overcut.green };
    const table = (name, rows) => rows.map(b => { const [lo, hi] = b.range.match(/[\d.]+/g).map(v => Math.round(v * 100)); return `<tr><td>${name}</td><td>${lo} à ${hi} %</td><td>${pct(b.seen)}</td><td>${Number(b.n)}</td></tr>`; }).join('');
    $('seen').innerHTML = `<summary>Undercut et overcut : annoncé et observé en ${esc(period)}</summary><table><thead><tr><th>Type</th><th>Annoncé</th><th>Observé</th><th>Cas</th></tr></thead><tbody>${table('Undercut', undercut.green.table)}${table('Overcut', overcut.green.table)}</tbody></table>`;
    draw();
  }).catch(() => { $('seen').innerHTML = "<summary>La fiabilité des undercuts n'a pas pu être chargée.</summary>"; });
  loadCalibration().then(limits).catch(() => { $('limits').innerHTML = "<li>Les chiffres de fiabilité n'ont pas pu être chargés.</li>"; });
}
