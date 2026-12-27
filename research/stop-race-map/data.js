// The only file that knows where the forecasts come from and how they are stored.
// The views receive plain objects, so new forecasts only mean new files in data/.
const SEASONS = [2026, 2025, 2024];
const UNDERCUT_SEASONS = [2025, 2024]; // seasons that have a data/undercut-<season>.json
const LEVELS = { 3: { at: 0.4, name: 'imminent' }, 8: { at: 0.5, name: 'probable' } };
const TYRES = {
  0: { letter: 'S', name: 'tendres', color: '#e0322b' },
  1: { letter: 'M', name: 'médiums', color: '#f2c200' },
  2: { letter: 'H', name: 'durs', color: '#ffffff' },
  3: { letter: 'I', name: 'intermédiaires', color: '#35a845' },
  4: { letter: 'W', name: 'pluie', color: '#2f7de0' },
};
const COUNTRIES = {
  Australian: 'Australie', Chinese: 'Chine', Japanese: 'Japon', Bahrain: 'Bahreïn', 'Saudi Arabian': 'Arabie saoudite',
  'Emilia Romagna': 'Émilie-Romagne', Spanish: 'Espagne', Canadian: 'Canada', Austrian: 'Autriche',
  British: 'Grande-Bretagne', Belgian: 'Belgique', Hungarian: 'Hongrie', Dutch: 'Pays-Bas', Italian: 'Italie',
  Azerbaijan: 'Azerbaïdjan', Singapore: 'Singapour', 'United States': 'États-Unis', 'Mexico City': 'Mexico',
  Barcelona: 'Barcelone', Brazilian: 'Brésil', 'São Paulo': 'Brésil', 'Bahrain in Malaysia': 'Bahreïn, en Malaisie',
};

async function getJSON(url) {
  const reply = await fetch(url);
  if (!reply.ok) throw new Error(`${url}: ${reply.status}`);
  return reply.json();
}

// Rows are read by field name, so columns may be added or reordered.
function toRace(season, raw, times, pairs) {
  const index = Object.fromEntries(raw.fields.map((name, i) => [name, i]));
  const short = raw.name.replace(' Grand Prix', '');
  const cars = Object.entries(raw.cars).map(([number, car]) => {
    const laps = new Map();
    for (const row of car.rows) {
      const get = name => row[index[name]];
      laps.set(get('lap'), {
        lap: get('lap'), position: get('position'), 3: get('p3') / 1000, 8: get('p8') / 1000, none: get('none') / 1000,
        tyre: TYRES[get('compound')] || null, age: get('age'), stops: get('stops'),
        mustChange: !!get('must_change'), track: get('track'), nextStop: get('next_stop') || null,
      });
    }
    return { number, code: car.code, team: car.team, laps, times: times?.[number] || [], last: Math.max(...laps.keys()) };
  });
  return { id: `${season}-${raw.round}`, season, name: COUNTRIES[short] || short, laps: raw.laps, doubtful: raw.doubtful, cars, pairs };
}

// Pairs are keyed by lap and car numbers. "behind" is the car that would try to get past.
function toPairs(raw) {
  const pairs = new Map(), index = Object.fromEntries(raw.fields.map((name, i) => [name, i]));
  for (const row of raw.rows) {
    const get = name => (name in index ? row[index[name]] ?? null : null);
    const kind = name => (get(name) === null ? null : {
      chance: get(name) / 1000, gain: get(`${name}_gain`), low: get(`${name}_low`), high: get(`${name}_high`),
    });
    pairs.set(`${get('lap')}-${get('behind')}-${get('ahead')}`, { undercut: kind('undercut'), overcut: kind('overcut') });
  }
  return pairs;
}

async function loadSeason(season) {
  const [races, gaps, pairs] = await Promise.all([
    getJSON(`data/races-${season}.json`), getJSON(`data/gaps-${season}.json`), UNDERCUT_SEASONS.includes(season) ? getJSON(`data/undercut-${season}.json`) : [],
  ]);
  const byRound = list => new Map(list.map(x => [x.round, x]));
  const times = byRound(gaps), estimates = byRound(pairs);
  return races.map(raw => {
    const e = estimates.get(raw.round);
    return { ...toRace(season, raw, times.get(raw.round)?.cars, e ? toPairs(e) : new Map()), pitLoss: e?.pit_loss ?? null };
  });
}
const loadCalibration = () => getJSON('data/calibration.json');
const loadReliability = () => getJSON('data/undercut-fiabilite.json');

// Shared helpers for the views.
const esc = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
const pct = p => (p < 0.01 ? '<1' : p > 0.99 ? '>99' : Math.round(p * 100)) + '\u00a0%';
const plural = (n, word) => `${n} ${word}${n > 1 ? 's' : ''}`;
const flagged = (row, horizon) => row[horizon] >= LEVELS[horizon].at;
const running = (race, lap) => race.cars.filter(c => c.laps.has(lap))
  .map(car => ({ car, row: car.laps.get(lap) })).sort((a, b) => a.row.position - b.row.position);
const tyreIcon = row => row.tyre
  ? `<i class="tyre" style="--t:${row.tyre.color}" title="Pneus ${row.tyre.name}">${row.tyre.letter}</i>`
  : '<i class="tyre pit" title="Au stand">–</i>';
const tyreText = row => row.tyre ? `${row.tyre.name}, ${plural(row.age, 'tour')}` : 'au stand';
const stopText = row => row.nextStop ? (row.nextStop - row.lap === 1 ? "s'arrête au tour suivant" : `s'arrête dans ${row.nextStop - row.lap} tours`) : "ne s'arrête plus";
// Seconds between two cars when each finished this lap. Positive: a crossed the line after b.
function gap(a, b, lap) {
  const x = a.times[lap - 1], y = b.times[lap - 1];
  return x == null || y == null ? null : (x - y) / 10;
}
const seconds = s => `${Math.abs(s).toFixed(1).replace('.', ',')}\u00a0s`;
