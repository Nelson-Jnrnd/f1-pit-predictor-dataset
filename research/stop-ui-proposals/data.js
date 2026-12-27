// The only file that knows where the forecasts come from and how they are stored.
// The views receive plain objects, so new forecasts only mean new files in data/.
const SEASONS = [2025, 2024];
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
};

async function getJSON(url) {
  const reply = await fetch(url);
  if (!reply.ok) throw new Error(`${url}: ${reply.status}`);
  return reply.json();
}

// Rows are read by field name, so columns may be added or reordered.
function toRace(season, raw) {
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
    return { number, code: car.code, team: car.team, laps, last: Math.max(...laps.keys()) };
  });
  return { id: `${season}-${raw.round}`, season, name: COUNTRIES[short] || short, laps: raw.laps, doubtful: raw.doubtful, cars };
}

const loadSeason = async season => (await getJSON(`data/races-${season}.json`)).map(raw => toRace(season, raw));
const loadCalibration = () => getJSON('data/calibration.json');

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
function trend(car, lap, horizon) {
  const now = car.laps.get(lap), before = car.laps.get(lap - 3);
  if (!now || !before || now.stops !== before.stops) return 0;
  return Math.round((now[horizon] - before[horizon]) * 100);
}
